"""Stage one immutable VP repair and price only its genuinely changed cases.

The queue, review pointers, judgments, ledger and controller remain unchanged.
The new composite row-bound audit policy is a proposal, not a dispatch entry.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3

PREVIEW = "e41c3aea09d1471e0fc45a31ae9d4e0d7126fe5bd1b22e0283ef25bc8c83240d"
ORIGINAL = "ce799db48b3c3964458bb3bbd60ca1f04d469d953b6cd4b1b2711ab664ec0545"
AUDITOR = "7d6e1bcac6546d3266d459343f11d9f26befcec3b9ce9c0345d400c819ef0cef"
COMPOSITE_POLICY = "responses_case_reuse_source_audit/2"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_vp_stage_" + reason)


def module(name):
    path = Path(__file__).with_name(name + ".py")
    spec = importlib.util.spec_from_file_location(name + "_staging", path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def check_partition(reuse_plan, expected_fresh):
    reused, fresh = reuse_plan["reused_cases"], reuse_plan["fresh_row_ids"]
    reused_ids = {r["row_id"] for r in reused}
    require(
        len(reused) == len(reused_ids) == 6 and len(fresh) == len(set(fresh)) == 3,
        "finite_partition_required",
    )
    require(
        set(fresh) == set(expected_fresh) and not reused_ids.intersection(fresh),
        "changed_cases_must_be_fresh",
    )
    require(
        all(
            r["source_verdict"]["verdict"] == "correct"
            and r["source_verdict"]["source_checked"] is True
            for r in reused
        ),
        "expected_prior_correct_cases_changed",
    )


def check_unattempted(rows, known_input_pins, fresh_pin, planned_jobs):
    require(
        all(r["state"] == "settled" and r["assessed"] is not None for r in rows),
        "unsettled_ledger",
    )
    require(
        not {r["job_id"] for r in rows}.intersection(planned_jobs),
        "new_request_already_attempted",
    )
    require(fresh_pin not in known_input_pins, "same_fresh_scope_already_attempted")


def runtime_pin(expected):
    from ingestion.materials_ner import aps_ner_audit
    from ingestion.materials_ner.aps_control import read_object

    release = Path(aps_ner_audit.__file__).resolve().parents[4]
    manifest = release / "manifest.json"
    require(
        release.name == expected
        and hashlib.sha256(manifest.read_bytes()).hexdigest() == expected,
        "wrong_frozen_runtime",
    )
    for name, pin in read_object(manifest)["files"].items():
        require(
            hashlib.sha256((release / "site" / name).read_bytes()).hexdigest() == pin,
            "runtime_file_changed",
        )


def fingerprint(root):
    from ingestion.materials_ner.aps_control import read_object
    from ingestion.materials_ner.contract import digest

    rows = {}
    for name, query in [
        ("ner/campaign/budget.sqlite3", "SELECT * FROM attempts ORDER BY job_id"),
        ("state/campaign/queue.sqlite3", "SELECT * FROM papers ORDER BY ordinal"),
    ]:
        with sqlite3.connect((root / name).as_uri() + "?mode=ro", uri=True) as db:
            db.row_factory = sqlite3.Row
            rows[name] = digest([dict(r) for r in db.execute(query)])
            if "budget" in name:
                rows["campaign_holds"] = digest(
                    [dict(r) for r in db.execute("SELECT * FROM campaign_hold")]
                )
    paths = list((root / "state/campaign").glob("*.json"))
    for prefix in (
        "control",
        "state/campaign/review-current",
        "state/campaign/audit-current",
        "state/campaign/incomplete-audit-current",
        "state/campaign/complete-reviews",
        "state/campaign/cohort500-measurement",
    ):
        paths.extend((root / prefix).rglob("*"))
    files = {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(set(paths))
        if p.is_file() and p.name != "resources.json"
    }
    return dict(
        rows=rows,
        files=files,
        active_release=str(
            (root.parent / "materials-aps-ner-software/current").resolve()
        ),
        status=read_object(root / "state/campaign/status.json"),
    )


def save(root, path, value):
    from ingestion.materials_ner.aps_capacity import capacity_write
    from ingestion.materials_ner.contract import canonical

    capacity_write(root, path, canonical(value).encode())


def require_guard(root):
    import fcntl
    import aps_ner_cohort500 as cohort

    cohort.supervised(root)
    with (root / "state/campaign/controller.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        fcntl.flock(lock, fcntl.LOCK_UN)
    raise ValueError("aps_vp_stage_parent_controller_lock_required")


def stage(root):
    from ingestion.materials_ner import aps_candidate_repair as repair
    from ingestion.materials_ner import aps_review as review, aps_case_reuse as reuse
    from ingestion.materials_ner import aps_retained_quarantine as retained
    from ingestion.materials_ner.aps_control import read_object
    from ingestion.materials_ner.contract import digest

    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(ORIGINAL)
    before = fingerprint(root)
    require(Path(before["active_release"]).name == ORIGINAL, "active_release_changed")
    require(
        before["status"].get("state") == "held"
        and before["status"].get("reason")
        == "source_audit_failed:campaign-1796578862795751000-audit.log",
        "controller_state_changed",
    )
    proposal = read_object(
        root / "reports" / ("aps-method-literal-preview-" + PREVIEW + ".json")
    )
    require(digest(proposal) == PREVIEW, "proposal_changed")
    source = module("aps_ner_method_literal")
    require(source.preview(root) == proposal, "proposal_not_replayed")
    context = repair.repair_context_version(root, source.BATCH, 4)
    expanded = proposal["source_qualified_protocol_proposal"]
    changes = {str(proposal["window"]): expanded["changes"]}
    plan = dict(
        schema="aps-presentation-repair-plan/1",
        audit_context_version=context,
        audit_request_policy=COMPOSITE_POLICY,
        source_preview_sha256=PREVIEW,
        packets=[dict(packet_path=proposal["original_packet_path"], windows=changes)],
    )
    base_path = root / proposal["original_packet_path"]
    with sqlite3.connect(
        (root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        rows = [
            dict(r)
            for r in db.execute(
                "SELECT * FROM papers WHERE batch_id=? ORDER BY ordinal",
                (source.BATCH,),
            )
        ]
    require(
        len(rows) == 20 and [r["ordinal"] for r in rows] == list(range(400, 420)),
        "batch_queue_changed",
    )
    require(
        all(r["state"] == "awaiting_source_review" for r in rows),
        "batch_not_reviewable",
    )
    target = next(r for r in rows if r["doi"] == source.DOI)
    require(target["packet_path"] == str(base_path), "target_active_packet_changed")
    path = repair.build_packet(root, root / "ner/campaign", base_path, changes)
    packet = read_object(path)
    repaired = repair.verify_packet(root, root / "ner/campaign", path, packet)
    require(
        digest(repaired[proposal["window"]][1])
        == expanded["proposed_candidates_sha256"],
        "staged_candidates_changed",
    )
    selected = {r["doi"]: digest(read_object(Path(r["packet_path"]))) for r in rows}
    selected[source.DOI] = digest(packet)
    sheet = review._sheet(root, source.BATCH, selected, None, None, context)
    inherited = retained.capture(root, sheet)
    if inherited:
        sheet = review._sheet(
            root, source.BATCH, selected, None, None, context, inherited
        )
    reuse_plan = reuse.build(root, sheet)
    reuse.verify(root, sheet, reuse_plan)
    expected_fresh = [
        r["row_id"]
        for r in sheet["rows"]
        if r["doi"] == source.DOI and r["result_id"] in expanded["changes"]
    ]
    check_partition(reuse_plan, expected_fresh)
    audit_input = review._audit_input(root, sheet, digest(sheet))
    fresh = reuse.fresh_input(audit_input, reuse_plan)
    folder = root / "reports/vp-repair-staging" / digest(plan)
    artifacts = {
        digest(plan) + ".json": plan,
        "sheet.json": sheet,
        "source-audit-input.json": audit_input,
        "case-reuse-plan.json": reuse_plan,
        "fresh-input.json": fresh,
    }
    for name, value in artifacts.items():
        save(root, folder / name, value)
    # A second construction must reuse the same immutable capsule and packet.
    require(
        repair.build_packet(root, root / "ner/campaign", base_path, changes) == path,
        "packet_staging_not_idempotent",
    )
    require(fingerprint(root) == before, "active_state_changed_during_staging")
    report = dict(
        schema="aps-vp-repair-staging/1",
        source_preview_sha256=PREVIEW,
        root=str(root),
        plan_sha256=digest(plan),
        stage_directory=str(folder.relative_to(root)),
        artifact_sha256={name: digest(value) for name, value in artifacts.items()},
        original_packet_path=str(base_path.relative_to(root)),
        staged_packet_path=str(path.relative_to(root)),
        staged_packet_sha256=digest(packet),
        repair_capsule_sha256=packet["offline_repair"],
        old_audit=reuse_plan["prior_audit"],
        source_context_version=context,
        eligible_cases=len(audit_input["cases"]),
        reused_cases=len(reuse_plan["reused_cases"]),
        fresh_row_ids=expected_fresh,
        before_state_sha256=digest(before),
        active_queue_changed=False,
        active_review_changed=False,
        old_negative_judgments_preserved=True,
        proposed_audit_policy=COMPOSITE_POLICY,
        audit_policy_implemented=False,
        dispatch_authorized=False,
        provider_calls=0,
        scientific_acceptance=False,
        published=False,
    )
    out = root / "reports" / ("aps-vp-repair-staging-" + digest(report) + ".json")
    save(root, out, report)
    return dict(
        report_path=str(out),
        report_sha256=digest(report),
        staged_packet_sha256=digest(packet),
        reused_cases=6,
        fresh_cases=3,
        active_queue_changed=False,
        provider_calls=0,
    )


def price(root, staged_report):
    from ingestion.materials_ner import aps_ner_audit as audit, aps_case_reuse as reuse
    from ingestion.materials_ner import aps_ner_budget as budget
    from ingestion.materials_ner.aps_control import read_object
    from ingestion.materials_ner.contract import canonical, digest

    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(AUDITOR)
    before = fingerprint(root)
    require(Path(before["active_release"]).name == ORIGINAL, "active_release_changed")
    path = Path(staged_report)
    require(path.resolve().is_relative_to(root), "stage_report_outside_root")
    staged = read_object(path)
    require(
        path.name == "aps-vp-repair-staging-" + digest(staged) + ".json"
        and staged["root"] == str(root),
        "stage_report_changed",
    )
    folder = root / staged["stage_directory"]
    artifacts = {name: read_object(folder / name) for name in staged["artifact_sha256"]}
    require(
        all(
            digest(artifacts[name]) == pin
            for name, pin in staged["artifact_sha256"].items()
        ),
        "staged_artifact_changed",
    )
    reuse_plan = artifacts["case-reuse-plan.json"]
    reuse.verify(root, artifacts["sheet.json"], reuse_plan)
    fresh = reuse.fresh_input(artifacts["source-audit-input.json"], reuse_plan)
    require(fresh == artifacts["fresh-input.json"], "fresh_scope_changed")
    check_partition(reuse_plan, staged["fresh_row_ids"])
    funds = read_object(root / "control/campaign-budget.json")
    variants = {}
    for policy in (audit.ENUM_POLICY, audit.ROW_POLICY):
        requests = []
        for piece in audit.chunks(fresh, policy):
            body = audit.request_body(piece, policy=policy)
            bound = len(canonical(body).encode()) + 1024
            require(bound <= 60000, "input_budget_exceeded")
            requests.append(
                dict(
                    job_id=audit.job_id(fresh, piece, policy=policy),
                    request_sha256=digest(body),
                    chunk_sha256=digest(piece),
                    row_ids=[c["row_id"] for c in piece["cases"]],
                    source_chars=sum(
                        len(c["text"]) for c in piece["contexts"].values()
                    ),
                    input_upper_bound=bound,
                    output_upper_bound=12000,
                    worst_nanodollars=budget.maximum_cost(funds, bound, 12000),
                )
            )
        variants[policy] = dict(
            requests=requests,
            worst_nanodollars=sum(r["worst_nanodollars"] for r in requests),
        )
    with sqlite3.connect(
        (root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        rows = [dict(r) for r in db.execute("SELECT * FROM attempts ORDER BY job_id")]
        require(
            db.execute("SELECT COUNT(*) FROM campaign_hold").fetchone()[0] == 0,
            "campaign_hold",
        )
    all_ids = {r["job_id"] for r in rows}
    known_inputs = set()
    for attempt in (root / "ner/campaign/attempts").iterdir():
        require(
            attempt.is_dir() and not attempt.is_symlink() and attempt.name in all_ids,
            "orphan_attempt",
        )
        job = read_object(attempt / "job.json")
        if job.get("input_sha256"):
            known_inputs.add(job["input_sha256"])
    check_unattempted(
        rows,
        known_inputs,
        digest(fresh),
        {r["job_id"] for v in variants.values() for r in v["requests"]},
    )
    spent = sum(r["assessed"] for r in rows)
    worst = variants[audit.ROW_POLICY]["worst_nanodollars"]
    require(
        all(
            spent + worst < budget.amount(funds[k])
            for k in ("phase_cap_usd", "daily_cap_usd", "full_cap_usd")
        ),
        "insufficient_scope_budget",
    )
    require(fingerprint(root) == before, "active_state_changed_during_pricing")
    result = dict(
        schema="aps-vp-fresh-case-request-plan/1",
        stage_report_sha256=digest(staged),
        target_input_sha256=digest(artifacts["source-audit-input.json"]),
        fresh_input_sha256=digest(fresh),
        reused_cases=6,
        fresh_cases=3,
        variants=variants,
        hypothetical_full_scope_row_bound_requests=len(
            audit.chunks(artifacts["source-audit-input.json"], audit.ROW_POLICY)
        ),
        recommended_fresh_policy=audit.ROW_POLICY,
        proposed_composite_policy=COMPOSITE_POLICY,
        composite_policy_implemented=False,
        estimated_current_spend_nanodollars=spent,
        dispatch_authorized=False,
        provider_calls=0,
        scientific_acceptance=False,
    )
    out = (
        root
        / "reports"
        / ("aps-vp-fresh-case-request-plan-" + digest(result) + ".json")
    )
    save(root, out, result)
    return dict(
        report_path=str(out),
        report_sha256=digest(result),
        row_bound_requests=len(variants[audit.ROW_POLICY]["requests"]),
        worst_nanodollars=worst,
        reused_cases=6,
        fresh_cases=3,
        dispatch_authorized=False,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--price-staged-report", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            price(args.root, args.price_staged_report)
            if args.price_staged_report
            else stage(args.root)
        )
    )
