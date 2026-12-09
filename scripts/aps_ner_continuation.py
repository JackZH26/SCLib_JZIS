"""Bounded mainline continuation, independent of historical batch acceptance.

This controller never admits data to production. Paper exceptions retain their
paid evidence and become separate tasks; financial/integrity failures stop it.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys

PARENT = "de97638916678753c49a307060d123014d51e14fb5b73357ad6171d415950f58"
SCHEMA = "aps-mainline-continuation/1"
FORMAT_FAILURES = {"aps_xml_parse_failed", "aps_xml_format_unrecognized", "aps_xml_full_article_required",
                   "aps_xml_no_body_text", "aps_pdf_encrypted", "aps_pdf_first_page_text_missing_needs_ocr"}


def local_source_failure(packet):
    """Only parsing/window-size failures; never DOI, bytes, IO or policy errors."""
    if packet.get("state") != "source_held":
        return False
    reason = packet.get("reason", "")
    fixed = {"ValueError: aps_source_passage_cannot_fit_input_limit",
             "ValueError: aps_source_title_exhausts_character_limit"}
    if reason in fixed or reason.startswith(("ValueError: aps_table_exceeds_source_character_limit: ",
                                            "ValueError: aps_table_exceeds_input_limit: ")):
        return True
    holds = packet.get("source_format_holds", [])
    return (reason == "ValueError: aps_explicit_main_xml_or_pdf_member_required" and bool(holds)
            and all(item.get("reason") in FORMAT_FAILURES for item in holds))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def pin(value):
    return sha(encoded(value))


def read(path):
    if path.is_symlink():
        raise ValueError("continuation_symlink")
    return json.loads(path.read_bytes())


def once(path, value):
    raw = encoded(value)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.exists():
        if path.is_symlink() or path.read_bytes() != raw:
            raise ValueError("continuation_immutable_changed")
    else:
        with path.open("xb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        path.chmod(0o600)
        descriptor = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    return {"path": str(path), "sha256": sha(raw)}


def stamp():
    return datetime.now(timezone.utc).isoformat()


def rows(root):
    with sqlite3.connect(root / "state/campaign/queue.sqlite3") as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute("SELECT * FROM papers ORDER BY ordinal")]


def verify_scope(plan, current):
    if (plan["schema"] != SCHEMA or plan["parent_release"] != PARENT
            or plan["automatic_paid_retry"] is not False or plan["published"] is not False
            or plan["key_slot"] != "key-03" or len(current) != 28307
            or plan["start"] < 500 or not 0 < plan["end"] - plan["start"] <= 20):
        raise ValueError("continuation_scope_invalid")
    if pin(current[:500]) != plan["original500_sha256"]:
        raise ValueError("continuation_original500_changed")
    if pin([[r["ordinal"], r["doi"]] for r in current]) != plan["inventory_sha256"]:
        raise ValueError("continuation_inventory_changed")
    selected = current[plan["start"]:plan["end"]]
    if [[r["ordinal"], r["doi"], r["batch_id"]] for r in selected] != plan["selected"]:
        raise ValueError("continuation_selected_identity_changed")
    return selected


def bootstrap(root):
    """Use verified immutable base code; do not replace the science release."""
    folder = Path(__file__).resolve().parent
    manifest = read(folder / "capsule.json")
    for name, digest in manifest["files"].items():
        if sha((folder / name).read_bytes()) != digest:
            raise ValueError("continuation_code_changed")
    if manifest["parent_release"] != PARENT:
        raise ValueError("continuation_parent_changed")
    release = root.parent / "materials-aps-ner-software/releases" / PARENT
    raw = (release / "manifest.json").read_bytes()
    if sha(raw) != PARENT:
        raise ValueError("continuation_parent_manifest_changed")
    site = release / "site"
    for name, digest in json.loads(raw)["files"].items():
        path = site / name
        if path.is_symlink() or sha(path.read_bytes()) != digest:
            raise ValueError("continuation_parent_bytes_changed")
    sys.path[:0] = [str(folder), str(site / "ingestion"), str(site / "scripts")]
    from ingestion.materials_ner import aps_capacity
    aps_capacity.MIN_FREE = max(aps_capacity.MIN_FREE, 100 * 1024**3)
    import aps_ner_continuation_dispatch as dispatch
    dispatch.bind()
    spec = importlib.util.spec_from_file_location("aps_exception_tasks", folder / "aps_exception_tasks.py")
    tasks = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tasks)
    return tasks


def ledger(root, relevant=()):
    from ingestion.materials_ner import aps_ner_budget as budget
    from ingestion.materials_ner.aps_throughput import verify_inventory
    with closing(budget.open_ledger(root / "ner/campaign")) as db:
        verify_inventory(root, db)
        entries = [dict(row) for row in db.execute("SELECT * FROM attempts ORDER BY job_id")]
        hold = db.execute("SELECT reason FROM campaign_hold WHERE id=1").fetchone()
    counts = {}
    for row in entries:
        counts[row["state"]] = counts.get(row["state"], 0) + 1
    result = dict(schema="aps-exception-ledger-summary/1", full_scan_verified=True,
                  ledger_sha256=pin(entries), campaign_hold=hold[0] if hold else None,
                  state_counts=counts, settled_costs_known=all(r["assessed"] is not None for r in entries),
                  orphan_count=0, relevant_job_states={r["job_id"]: r["state"] for r in entries
                                                      if r["job_id"] in relevant})
    if hold or set(counts) - {"settled"} or not result["settled_costs_known"]:
        raise ValueError("continuation_global_accounting_hold")
    return result, entries


def admission(root, plan):
    from ingestion.materials_ner import aps_control as control, aps_ner_budget as budget
    from ingestion.materials_ner.api_runtime import load_runtime
    if plan["capsule_sha256"] != sha((Path(__file__).resolve().parent / "capsule.json").read_bytes()):
        raise ValueError("continuation_plan_code_changed")
    current = rows(root)
    selected = verify_scope(plan, current)
    cfg = read(root / "control/campaign.json")
    if pin(cfg) != plan["campaign_policy_sha256"]:
        raise ValueError("continuation_campaign_policy_changed")
    control.check_scope(root, "model")
    runtime = load_runtime(Path(cfg["profile_path"]))
    if runtime.profile["key_slot"] != "key-03":
        raise ValueError("continuation_key_changed")
    funds = budget.validate_budget(root / "control/campaign-budget.json", runtime.profile)
    with closing(budget.open_ledger(root / "ner/campaign")) as db:
        budget.campaign_admission(db, funds, 27_500_000)
    summary, entries = ledger(root)
    old = {r["job_id"]: r for r in entries}
    baseline = read(Path(plan["ledger_baseline"]["path"]))
    if sha(Path(plan["ledger_baseline"]["path"]).read_bytes()) != plan["ledger_baseline"]["sha256"]:
        raise ValueError("continuation_baseline_changed")
    if any(old.get(r["job_id"]) != r for r in baseline):
        raise ValueError("continuation_prior_ledger_changed")
    return cfg, selected, summary


def require_parent(root, plan):
    if os.environ.get("SCLIB_APS_RESOURCE_ROOT") != str(root):
        raise ValueError("continuation_resource_supervisor_required")
    intent = read(root / "state/campaign/continuations" / pin(plan) / "run-intent.json")
    if intent["pid"] != os.getppid() or intent["plan_sha256"] != pin(plan):
        raise ValueError("continuation_parent_identity_changed")
    with (root / "state/campaign/controller.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        fcntl.flock(lock, fcntl.LOCK_UN)
        raise ValueError("continuation_parent_lock_required")


def replay_paid(root, packet):
    """Read-only exact replay of this paper's known-cost provider evidence."""
    from ingestion.materials_ner import aps_ner as ner, aps_ner_budget as budget
    from ingestion.materials_ner.contract import digest
    jobs = [r["job_id"] for r in packet.get("attempts", [])]
    summary, entries = ledger(root, jobs)
    by_job = {r["job_id"]: r for r in entries}
    refs = []
    for receipt in packet.get("attempts", []):
        job = receipt["job_id"]
        entry = by_job[job]
        directory = root / "ner/campaign/attempts" / job
        cfg = json.loads(entry["config_json"])
        if json.loads(entry["receipt_json"]) != receipt:
            raise ValueError("continuation_receipt_changed")
        request, context, intent, http, raw = [read(directory / name) for name in
            ("request.json", "job.json", "dispatch-intent.json", "http-receipt.json", "provider-response.json")]
        raw_sha = sha((directory / "provider-response.json").read_bytes())
        model = raw.get("model") or ""
        if (ner.logical_job_id(context) != job or context["doi"].lower() != packet["doi"].lower()
                or context["bag_sha256"] != packet["bag_sha256"]
                or context["key_slot"] != "key-03" or context["account_ref"] != cfg["account_ref"]
                or context["request_body_sha256"] != digest(request)
                or context["scope_sha256"] != digest(read(directory / "scope.json"))
                or intent != {"job_id": job, "request_body_sha256": digest(request)}
                or http != receipt["http"] or http["http_status"] != 200
                or http["request_body_sha256"] != digest(request)
                or http["response_sha256"] != raw_sha or receipt["response_sha256"] != raw_sha
                or raw["id"] != receipt["response_id"] or raw["service_tier"] != "default"
                or model != receipt["model_returned"] or receipt["model_requested"] != request["model"]
                or not (model == request["model"] or model.startswith(request["model"] + "-"))
                or raw["usage"] != receipt["usage"]
                or receipt["budget"]["budget_configuration_sha256"] != digest(cfg)
                or receipt["budget"]["reserved"] != entry["reserved"]
                or receipt["budget"]["estimated_upper_cost"] != entry["assessed"]
                or budget.usage_cost(cfg, raw["usage"]) != entry["assessed"]):
            raise ValueError("continuation_paid_identity_or_cost_changed")
        if receipt.get("candidates_sha256") and digest(read(directory / "candidates.json")) != receipt["candidates_sha256"]:
            raise ValueError("continuation_candidates_changed")
        for path in sorted(directory.glob("*.json")):
            refs.append(dict(path=str(path.relative_to(root)), sha256=sha(path.read_bytes())))
    return jobs, summary, refs


def worker(root, plan_path, ordinal):
    tasks = bootstrap(root)
    from ingestion.materials_ner import aps_ner as ner, aps_resources as resources
    from ingestion.materials_ner.aps_transfer import verify_local_batch
    plan = read(plan_path)
    require_parent(root, plan)
    cfg, selected, _ = admission(root, plan)
    matches = [row for row in selected if row["ordinal"] == ordinal]
    if len(matches) != 1 or matches[0]["state"] != "captured":
        raise ValueError("continuation_paper_not_fresh_captured")
    row = matches[0]
    manifest = verify_local_batch(root, row["batch_id"], row["doi"])
    entry = next(e for e in manifest["entries"] if e["doi"].lower() == row["doi"].lower())
    folder = root / "state/campaign/continuations" / pin(plan)
    intent = folder / "papers" / f"{ordinal}-intent.json"
    if intent.exists():
        raise ValueError("continuation_paper_no_automatic_reentry")
    resources.before_dispatch()
    once(intent, dict(ordinal=ordinal, doi=row["doi"], batch_id=row["batch_id"],
                      bag_sha256=entry["sha256"], at=stamp(), automatic_paid_retry=False))
    with sqlite3.connect(root / "state/campaign/queue.sqlite3") as db:
        changed = db.execute("UPDATE papers SET state='processing' WHERE ordinal=? AND state='captured'",
                             (ordinal,)).rowcount
        if changed != 1:
            raise ValueError("continuation_queue_cas_failed")
    packet = ner.run_batch_member(root, row["batch_id"], row["doi"], profile_path=Path(cfg["profile_path"]),
              budget_path=root / "control/campaign-budget.json", dispatch_guard=resources.before_dispatch)
    if hasattr(packet.get("attempts"), "diagnostic"):
        once(folder / "papers" / f"{ordinal}-dispatch-diagnostic.json", packet["attempts"].diagnostic())
    packet_ref = once(folder / "papers" / f"{ordinal}-result.json", packet)
    jobs, summary, refs = replay_paid(root, packet)
    state = packet["state"]
    task = None
    if state != "awaiting_source_review":
        states = {r["state"] for r in packet.get("attempts", [])}
        source_local = local_source_failure(packet)
        if not source_local and (state != "held" or not states or states - {"candidates_for_source_review",
                "invalid_scientific_output", "provider_incomplete_or_refused"}):
            raise ValueError("continuation_unclassified_paper_failure")
        reason = dict(code="source_recovery_required" if source_local else "paper_scientific_output_hold",
                      receipt_states=sorted(states), original_source_failure=packet.get("reason"),
                      scope="paper", source_identity_verified=True,
                      source_integrity_verified=True, global_control_verified=True, paid_job_ids=jobs)
        decision = tasks.classify_failure(reason, summary, None if source_local else packet)
        if decision["action"] != "defer_paper":
            raise ValueError("continuation_exception_not_admitted")
        refs.append(dict(path=str(Path(packet_ref["path"]).relative_to(root)), sha256=packet_ref["sha256"]))
        task = tasks.archive_task(root, campaign_id="aps-full-20261204", doi=row["doi"], ordinal=ordinal,
            stage="extraction", reason=reason, evidence_refs=refs, paid_job_ids=jobs,
            origin=dict(capture_id=entry["capture_id"], bag_sha256=entry["sha256"], paid_job_ids=jobs))
        state = "deferred_exception"
    elif len(packet["attempts"]) != packet["total_windows"]:
        raise ValueError("continuation_incomplete_window_count")
    with sqlite3.connect(root / "state/campaign/queue.sqlite3") as db:
        changed = db.execute("UPDATE papers SET state=?,packet_path=?,details=? WHERE ordinal=? AND state='processing'",
            (state, packet.get("receipt_path"), encoded(dict(windows=packet.get("total_windows"),
             candidates=sum(r.get("eligible_rows", 0) for r in packet.get("attempts", [])),
             continuation_sha256=pin(plan), exception_task=task)).decode(), ordinal)).rowcount
        if changed != 1:
            raise ValueError("continuation_result_queue_cas_failed")
    verify_scope(plan, rows(root))
    result = dict(ordinal=ordinal, doi=row["doi"], state=state, packet=packet_ref, exception_task=task,
                  at=stamp(), scientific_acceptance=False, published=False)
    once(folder / "papers" / f"{ordinal}-complete.json", result)
    print(json.dumps(result), flush=True)


def prepare(root, start, end):
    bootstrap(root)
    current = rows(root)
    if not 500 <= start < end <= 28307 or end - start > 20:
        raise ValueError("continuation_prepare_bounds")
    selected = current[start:end]
    if any(r["state"] != "captured" or r["packet_path"] for r in selected):
        raise ValueError("continuation_prepare_requires_unattempted_capture")
    _, entries = ledger(root)
    if any(r["doi"].lower() in {p["doi"].lower() for p in selected} for r in entries):
        raise ValueError("continuation_prior_paid_doi_requires_task")
    baseline = once(root / "state/campaign/continuation-baselines" / (pin(entries) + ".json"), entries)
    throughput = read(root / "state/campaign/throughput.json")
    once(root / "state/campaign/continuation-baselines" / (pin(throughput) + "-throughput.json"), throughput)
    plan = dict(schema=SCHEMA, parent_release=PARENT, start=start, end=end,
        user_authorization="2026-12-08: archive paper exceptions as separate subtasks and continue mainline",
        key_slot="key-03", automatic_paid_retry=False, published=False,
        original500_sha256=pin(current[:500]), inventory_sha256=pin([[r["ordinal"],r["doi"]] for r in current]),
        selected=[[r["ordinal"],r["doi"],r["batch_id"]] for r in selected],
        campaign_policy_sha256=pin(read(root / "control/campaign.json")), ledger_baseline=baseline,
        capsule_sha256=sha((Path(__file__).resolve().parent / "capsule.json").read_bytes()))
    verify_scope(plan, current)
    result = once(root / "control/continuations" / (pin(plan) + ".json"), plan)
    print(json.dumps(result), flush=True)


def run(root, plan_path):
    bootstrap(root)
    from ingestion.materials_ner import aps_resources as resources
    import aps_ner_guard_cooldown
    guard, _ = aps_ner_guard_cooldown.load(root)
    plan = read(plan_path)
    if plan["capsule_sha256"] != sha((Path(__file__).resolve().parent / "capsule.json").read_bytes()):
        raise ValueError("continuation_plan_code_changed")
    folder = root / "state/campaign/continuations" / pin(plan)
    with (root / "state/campaign/controller.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (folder / "run-intent.json").exists():
            raise ValueError("continuation_controller_no_automatic_reentry")
        once(folder / "run-intent.json", dict(at=stamp(), pid=os.getpid(), plan_sha256=pin(plan)))
        try:
            for ordinal in range(plan["start"], plan["end"]):
                admission(root, plan)
                state = dict(state="running", ordinal=ordinal, pid=os.getpid(), at=stamp(),
                             plan_path=str(plan_path), plan_sha256=pin(plan), original500_preserved=True)
                resources.write_state(folder / "status.json", state)
                resources.write_state(root / "state/campaign/continuation-current.json", state)
                output = root / "reports" / f"continuation-{pin(plan)[:16]}-ner-{ordinal}.log"
                result = guard.guarded_process(root,
                    [sys.executable, "-B", str(Path(__file__).resolve()), "worker", "--root", str(root),
                     "--plan", str(plan_path), "--ordinal", str(ordinal)], output=output,
                    env={"SCLIB_APS_PROJECT_DIR": str(root.parent.parent), "PYTHONDONTWRITEBYTECODE": "1"})
                once(folder / "papers" / f"{ordinal}-resources.json", result)
                if result["exit_code"]:
                    raise ValueError("continuation_worker_global_hold:" + output.name)
            # Downstream work is durable and independent of the next extraction
            # slice. It cannot publish or count as acceptance merely by existing.
            selected = verify_scope(plan, rows(root))
            for batch in sorted({r["batch_id"] for r in selected}):
                once(root / "state/campaign/downstream-tasks" / (pin(dict(plan=pin(plan), batch=batch)) + ".json"),
                     dict(schema="aps-downstream-task/1", batch_id=batch, plan_sha256=pin(plan),
                          papers=[r["doi"] for r in selected if r["batch_id"] == batch
                                  and r["state"] in {"awaiting_source_review", "reused_awaiting_review"}],
                          deferred_papers=[dict(doi=r["doi"], details=json.loads(r["details"])) for r in selected
                                           if r["batch_id"] == batch and r["state"] == "deferred_exception"],
                          batch_paper_denominator=sum(r["batch_id"] == batch for r in selected),
                          state="pending_source_scientific_coverage_version_acceptance", mainline_blocking=False,
                          automatic_paid_retry=False, scientific_acceptance=False, published=False))
            status = dict(state="completed_extraction_slice", at=stamp(), plan_path=str(plan_path),
                          plan_sha256=pin(plan), papers=len(selected), scientific_acceptance=False, published=False)
        except BaseException as exc:
            status = dict(state="global_hold", at=stamp(), plan_path=str(plan_path),
                          reason=str(exc)[:300], automatic_reentry=False)
            resources.write_state(folder / "status.json", status)
            resources.write_state(root / "state/campaign/continuation-current.json", status)
            raise
        resources.write_state(folder / "status.json", status)
        resources.write_state(root / "state/campaign/continuation-current.json", status)
        print(json.dumps(status), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "worker", "run"))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--ordinal", type=int)
    parser.add_argument("--start", type=int, default=500)
    parser.add_argument("--end", type=int, default=520)
    args = parser.parse_args()
    os.umask(0o077)
    if args.action == "prepare":
        prepare(args.root, args.start, args.end)
    elif args.action == "worker":
        worker(args.root, args.plan, args.ordinal)
    else:
        run(args.root, args.plan)


if __name__ == "__main__":
    main()
