"""Prepare a bounded continuation checkpoint by replaying the current phase.

No model dispatch, phase change, budget change, scientific override or SQL write.
The frozen source reviewer may recover journalled Mac evictions from the VPS;
its existing 200-paper cache, original-byte checks and eviction receipts apply.
Run every substantial operation under the frozen resource supervisor.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError("aps_cohort_checkpoint_" + reason)


def read(path):
    return json.loads(Path(path).read_bytes())


def reference(root, name):
    ref = read(root / "state/campaign" / name)
    return ref, read_reference(root, ref)


def read_reference(root, ref):
    path = Path(ref["report_path"])
    require(path.resolve().is_relative_to(root.resolve()), "report_outside_archive")
    value = read(path)
    require(digest(value) == ref["report_sha256"], "report_changed")
    return value


def queue_rows(root):
    with sqlite3.connect(
        (root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute("SELECT * FROM papers ORDER BY ordinal")]


def snapshot(root):
    rows = queue_rows(root)
    cfg = read(root / "control/campaign.json")
    require(
        cfg["phase_papers"] == 400 and cfg["papers"] == len(rows) == 28307,
        "phase_scope",
    )
    require(
        read(root / "state/campaign/status.json")["state"]
        == "awaiting_phase_calibration",
        "phase_state",
    )
    require([r["ordinal"] for r in rows] == list(range(len(rows))), "queue_order")
    require(
        all(
            r["state"] in {"awaiting_source_review", "reused_awaiting_review"}
            for r in rows[:400]
        ),
        "prior_extraction_incomplete",
    )
    require(
        all(r["state"] == "captured" for r in rows[400:420])
        and all(r["state"] == "pending" for r in rows[420:]),
        "future_queue_changed",
    )
    files = {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted((root / "state/campaign/audit-current").glob("*.json"))
    }
    files.update(
        {
            str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted((root / "state/campaign/review-current").glob("*.json"))
        }
    )
    for name in [
        "control/campaign.json",
        "control/campaign-budget.json",
        "control/throughput.json",
        "control/local-cache.json",
        "state/campaign/status.json",
    ]:
        files[name] = hashlib.sha256((root / name).read_bytes()).hexdigest()
    with sqlite3.connect(
        (root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        require(
            not db.execute("SELECT 1 FROM attempts WHERE state!='settled'").fetchone(),
            "unsettled_cost",
        )
        money = dict(
            attempts=db.execute("SELECT count(*) FROM attempts").fetchone()[0],
            settled_nanodollars=db.execute(
                "SELECT sum(assessed) FROM attempts"
            ).fetchone()[0],
        )
        require(not db.execute("SELECT 1 FROM campaign_hold").fetchone(), "budget_hold")
    return dict(
        queue_sha256=digest(rows),
        controls_and_pointers=files,
        packets={r["doi"]: digest(read(r["packet_path"])) for r in rows[:400]},
        budget=money,
    )


def publish(root, kind, value):
    path = root / "reports" / f"{kind}-{digest(value)}.json"
    encoded = canonical(value).encode()
    if path.exists():
        require(path.read_bytes() == encoded, "immutable_report_changed")
    else:
        with path.open("xb") as stream:
            path.chmod(0o600)
            stream.write(encoded)
    ref = dict(report_path=str(path), report_sha256=digest(value))
    print(canonical(ref), flush=True)
    return ref


def audit_batch(root, batch):
    import httpx
    from ingestion.materials_ner import aps_review
    from ingestion.materials_ner.aps_audit_context_upgrade import required_context

    before = snapshot(root)
    papers = [r for r in queue_rows(root)[:400] if r["batch_id"] == batch]
    require(papers, "batch_outside_prior_phase")
    expected = {r["doi"]: before["packets"][r["doi"]] for r in papers}
    prepared_ref, prepared = reference(root, f"review-current/{batch}.json")
    audit_ref, evaluation = reference(root, f"audit-current/{batch}.json")
    sheet_path = (
        Path(prepared["sheet_path"])
        if "sheet_sha256" not in evaluation
        else root / "reviews" / batch / evaluation["sheet_sha256"] / "sheet.json"
    )
    sheet = read(sheet_path)
    require(
        sheet["batch_id"] == batch and digest(sheet) == sheet_path.parent.name,
        "sheet_identity",
    )
    require(
        set(sheet["coverage"]) == set(expected)
        and all(
            data["receipts"] == [expected[doi]]
            for doi, data in sheet["coverage"].items()
        ),
        "stale_packet_scope",
    )
    needed = required_context(root, batch)
    require(
        needed is None
        or sheet.get("review_context_policy") == f"aps-source-review-context/{needed}",
        "context_upgrade_missing",
    )
    old_post = httpx.post

    def forbidden(*args, **kwargs):
        raise ValueError("aps_cohort_checkpoint_provider_dispatch_forbidden")

    httpx.post = forbidden
    try:
        if "sheet_sha256" in evaluation:
            decision_path = (
                sheet_path.parent / f"decision-{evaluation['decision_sha256']}.json"
            )
            replay = aps_review.evaluate_review(root, batch, decision_path)
            require(
                digest(replay) == audit_ref["report_sha256"],
                "full_source_replay_changed",
            )
            require(
                replay["scientific_acceptance"] is True
                and replay["metric"]["threshold_met"],
                "batch_scientific_gate",
            )
            decision = read(decision_path)
            require(sheet["sampling"]["limit"] is None, "sampled_batch")
            eligible = {
                r["row_id"]
                for r in sheet["rows"]
                if r["status"] == "eligible_for_source_audit"
            }
            require(
                set(sheet["sample_row_ids"])
                == eligible
                == {r["row_id"] for r in decision["records"]},
                "individual_adjudication_incomplete",
            )
            dispositions = replay["row_dispositions"]
            for record in decision["records"]:
                require(
                    record["verdict"] == "correct"
                    or dispositions[record["row_id"]] == "quarantined",
                    "negative_promoted",
                )
            require(
                set(dispositions.values()) <= {"accepted", "quarantined"},
                "unadjudicated_disposition",
            )
            handoff = read(replay["private_handoff"])
            require(
                digest(handoff) == Path(replay["private_handoff"]).stem,
                "handoff_changed",
            )
            require(
                {r["row_id"] for r in handoff["rows"]}
                == {rid for rid, state in dispositions.items() if state == "accepted"},
                "handoff_includes_quarantined",
            )
        else:
            require(
                evaluation
                == dict(
                    state="no_eligible_candidates_requires_coverage_review",
                    batch_id=batch,
                    scientific_acceptance=False,
                    provider_calls=0,
                ),
                "unknown_empty_batch",
            )
            versions = {
                None: 1,
                **{f"aps-source-review-context/{v}": v for v in range(2, 8)},
            }
            replay = aps_review._sheet(
                root,
                batch,
                expected,
                sheet["coverage"],
                sheet["sampling"]["limit"],
                versions[sheet.get("review_context_policy")],
                sheet.get("retained_source_quarantines"),
            )
            require(
                replay == sheet
                and not sheet["sample_row_ids"]
                and all(r["status"] == "held" for r in sheet["rows"]),
                "empty_batch_changed",
            )
            dispositions = {r["row_id"]: "quarantined" for r in sheet["rows"]}
        require(snapshot(root) == before, "active_evidence_or_budget_changed")
    finally:
        httpx.post = old_post
    return publish(
        root,
        "aps-cohort-prior-batch-replay",
        dict(
            schema="aps-cohort-prior-batch-replay/1",
            at=datetime.now(timezone.utc).isoformat(),
            batch_id=batch,
            papers=len(papers),
            ordinal_first=min(r["ordinal"] for r in papers),
            ordinal_last=max(r["ordinal"] for r in papers),
            prepared_review=prepared_ref,
            current_source_audit=audit_ref,
            snapshot_sha256=digest(before),
            full_original_source_replay_passed=True,
            individual_adjudication_complete="sheet_sha256" in evaluation,
            zero_eligible_requires_retained_coverage="sheet_sha256" not in evaluation,
            row_dispositions=dispositions,
            candidate_counts=dict(Counter(dispositions.values())),
            scientific_verdicts_unchanged=True,
            provider_calls=0,
            new_cost_nanodollars=0,
            phase_expansion=False,
            scientific_acceptance=False,
            published=False,
        ),
    )


def closure_rows(source, diagnostic, followup, old_rows, current_rows, dispositions):
    """Map every prior diagnostic to its unchanged or versioned current row.

    This classifies evidence status only. An uncertain no-target window remains
    explicitly unresolved; it cannot silently become a correct negative.
    """
    cases = {c["row_id"]: c for c in source["cases"]}
    judgments = {r["row_id"]: r for r in diagnostic["records"]}
    require(
        {r["row_id"] for r in followup["rows"]} == set(diagnostic["requires_followup"]),
        "followup_incomplete",
    )
    require(
        len(followup["rows"]) == len(diagnostic["requires_followup"]),
        "duplicate_followup",
    )
    current = {(r["doi"], r["window"], r["result_id"]): r for r in current_rows}
    require(len(current) == len(current_rows), "ambiguous_current_row")
    results = []
    for item in followup["rows"]:
        rid = item["row_id"]
        case = cases[rid]
        require(
            item["case_sha256"] == digest(case)
            and item["original_diagnostic"] == judgments[rid]
            and item["original_context_sha256"] == digest(case["original_context"]),
            "followup_source_changed",
        )
        old = old_rows.get(rid)
        if old is None:
            require(
                case["core_to_verify"]["review_kind"] == "no_target_window",
                "missing_candidate_row",
            )
            outcome = dict(
                state="unresolved_no_target_window",
                current_row_id=None,
                disposition="quarantined",
            )
        else:
            row = current[(old["doi"], old["window"], old["result_id"])]
            require(
                row["source_result_sha256"] == old["source_result_sha256"],
                "original_fact_changed",
            )
            state = dispositions[row["row_id"]]
            require(state in {"accepted", "quarantined"}, "current_row_not_adjudicated")
            require(
                state != "accepted" or row["status"] == "eligible_for_source_audit",
                "held_promoted",
            )
            changed = row["candidate_sha256"] != old["candidate_sha256"]
            if state == "accepted":
                require(
                    changed, "diagnostic_negative_promoted_without_versioned_repair"
                )
            outcome = dict(
                state="repaired_and_source_accepted"
                if state == "accepted"
                else "retained_quarantine",
                current_row_id=row["row_id"],
                disposition=state,
                versioned_candidate_changed=changed,
                original_candidate_sha256=old["candidate_sha256"],
                candidate_sha256=row["candidate_sha256"],
            )
        results.append(
            dict(
                row_id=rid,
                doi=case["doi"],
                original_verdict=judgments[rid]["verdict"],
                old_resolution=item["resolution"],
                **outcome,
            )
        )
    return results


def diagnostics(root):
    import httpx
    from ingestion.materials_ner import aps_coverage_calibration as coverage

    before = snapshot(root)
    ref, diagnostic = reference(root, "coverage-phase400-current.json")
    source = read(diagnostic["input_path"])
    require(digest(source) == diagnostic["input_sha256"], "diagnostic_input_changed")
    follow_ref, followup = reference(root, "coverage-phase400-followup-current.json")
    require(followup["diagnostic_report"] == ref, "diagnostic_followup_pointer")
    old_post = httpx.post
    httpx.post = lambda *a, **kw: (_ for _ in ()).throw(
        ValueError("provider_forbidden")
    )
    try:
        require(
            coverage.verify(
                root, source, diagnostic["chunks"], policy=diagnostic["schema"]
            )
            == diagnostic["records"],
            "diagnostic_replay_changed",
        )
    finally:
        httpx.post = old_post
    old_rows = {}
    for binding in source["source_reviews"]:
        sheet = read(
            root
            / "reviews"
            / binding["batch_id"]
            / binding["sheet_sha256"]
            / "sheet.json"
        )
        require(digest(sheet) == binding["sheet_sha256"], "old_sheet_changed")
        old_rows.update({r["row_id"]: r for r in sheet["rows"]})
    current_rows, dispositions = [], {}
    for batch in sorted({r["batch_id"] for r in queue_rows(root)[:400]}):
        _, evaluation = reference(root, f"audit-current/{batch}.json")
        if "sheet_sha256" in evaluation:
            sheet = read(
                root / "reviews" / batch / evaluation["sheet_sha256"] / "sheet.json"
            )
            require(
                digest(sheet) == evaluation["sheet_sha256"], "current_sheet_changed"
            )
            dispositions.update(evaluation["row_dispositions"])
        else:
            _, prepared = reference(root, f"review-current/{batch}.json")
            sheet = read(prepared["sheet_path"])
            require(
                digest(sheet) == prepared["sheet_sha256"], "current_empty_sheet_changed"
            )
            dispositions.update({r["row_id"]: "quarantined" for r in sheet["rows"]})
        current_rows.extend(sheet["rows"])
    rows = closure_rows(
        source, diagnostic, followup, old_rows, current_rows, dispositions
    )
    require(snapshot(root) == before, "active_evidence_or_budget_changed")
    return publish(
        root,
        "aps-cohort-diagnostic-closure",
        dict(
            schema="aps-cohort-diagnostic-closure/1",
            at=datetime.now(timezone.utc).isoformat(),
            diagnostic=ref,
            original_followup=follow_ref,
            snapshot_sha256=digest(before),
            rows=rows,
            counts=dict(Counter(r["state"] for r in rows)),
            prior_diagnostic_replayed=True,
            current_source_replay_required=True,
            provider_calls=0,
            scientific_acceptance=False,
            phase_expansion=False,
            published=False,
        ),
    )


def validate_replay_set(snapshot_sha, batches, replays):
    require(
        len(replays) == len(batches)
        and {r["batch_id"] for r in replays} == set(batches),
        "replay_batch_scope",
    )
    for replay in replays:
        require(
            replay["schema"] == "aps-cohort-prior-batch-replay/1"
            and replay["snapshot_sha256"] == snapshot_sha
            and replay["full_original_source_replay_passed"] is True
            and replay["scientific_verdicts_unchanged"] is True
            and replay["provider_calls"] == replay["new_cost_nanodollars"] == 0
            and replay["phase_expansion"] is False
            and replay["scientific_acceptance"] is False
            and replay["published"] is False,
            "replay_evidence_changed",
        )


def validate_resource(receipt):
    require(
        receipt["exit_code"] == 0
        and receipt["emergency_hold"] is None
        and 0 <= receipt["mean_cpu_cores"] <= 0.6
        and 0 <= receipt["peak_rss_bytes"] < 768 * 1024**2,
        "replay_resource_failed",
    )


def aggregate(root, diagnostic_path):
    """Bind fresh new-200 replays to the unchanged prior-200 admission proof.

    This is a prerequisite checkpoint, not a phase transition. It deliberately
    leaves resource/capacity admission, new scope integration and activation to
    the separately tested bounded continuation controller.
    """
    from ingestion.materials_ner.aps_resources import write_state

    before = snapshot(root)
    snapshot_sha = digest(before)
    papers = queue_rows(root)[:400]
    chain_path = root / "state/campaign/cohort-checkpoint-chain-state.json"
    chain = read(chain_path)
    require(
        chain["state"] == "completed" and chain["snapshot_sha256"] == snapshot_sha,
        "source_replay_incomplete_or_stale",
    )
    script = Path(chain["script"])
    require(
        script.resolve().is_relative_to(root.resolve())
        and hashlib.sha256(script.read_bytes()).hexdigest() == chain["script_sha256"],
        "replay_implementation_changed",
    )
    old_batches = sorted({r["batch_id"] for r in papers[:200]})
    new_batches = sorted({r["batch_id"] for r in papers[200:]})
    require(not set(old_batches) & set(new_batches), "batch_crosses_prior_boundary")
    replays = [read_reference(root, r["report"]) for r in chain["completed"]]
    validate_replay_set(snapshot_sha, new_batches, replays)
    resources = []
    for item in chain["completed"]:
        path = Path(item["resources"])
        require(path.resolve().is_relative_to(root.resolve()), "resource_outside_root")
        resource = read(path)
        validate_resource(resource)
        resources.append(dict(path=str(path), sha256=digest(resource), **resource))
    prior_ref, prior = reference(root, "phase400-current.json")
    require(
        prior_ref["report_sha256"]
        == "364202c33dcd6c275cab76c7d1928a3e8491abcc0cdd6a21d96dad9bac72020d"
        and prior["phase400_ready"] is True,
        "prior_admission_changed",
    )
    evidence = prior["evidence"]
    require(
        evidence["packet_sha256"]
        == {r["doi"]: before["packets"][r["doi"]] for r in papers[:200]}
        and all(
            evidence[k] is True
            for k in (
                "all_current_reviews_replayed",
                "all_eligible_individually_adjudicated",
                "coverage_and_followups_replayed",
                "unchanged_quarantines_preserved",
            )
        ),
        "prior_packet_or_acceptance_changed",
    )
    current_old = [reference(root, f"audit-current/{b}.json")[0] for b in old_batches]
    require(current_old == evidence["source_audits"], "prior_source_audit_changed")
    by_batch = {r["batch_id"]: r for r in replays}
    all_rows, disposition_counts, verdicts = [], Counter(), Counter()
    source_negatives = []
    empty_batches = []
    for batch in sorted(old_batches + new_batches):
        prepared_ref, prepared = reference(root, f"review-current/{batch}.json")
        audit_ref, evaluation = reference(root, f"audit-current/{batch}.json")
        if batch in by_batch:
            require(
                by_batch[batch]["current_source_audit"] == audit_ref
                and by_batch[batch]["prepared_review"] == prepared_ref,
                "fresh_audit_binding_changed",
            )
        if "sheet_sha256" in evaluation:
            folder = root / "reviews" / batch / evaluation["sheet_sha256"]
            sheet = read(folder / "sheet.json")
            decision = read(folder / f"decision-{evaluation['decision_sha256']}.json")
            require(
                digest(sheet) == evaluation["sheet_sha256"]
                and digest(decision) == evaluation["decision_sha256"]
                and read(folder / "final-decision.json")
                == {
                    "sheet_sha256": evaluation["sheet_sha256"],
                    "decision_sha256": evaluation["decision_sha256"],
                },
                "current_decision_changed",
            )
            dispositions = evaluation["row_dispositions"]
            verdicts.update(r["verdict"] for r in decision["records"])
            source_negatives.extend(
                dict(batch_id=batch, **r)
                for r in decision["records"]
                if r["verdict"] != "correct"
            )
        else:
            sheet = read(prepared["sheet_path"])
            require(digest(sheet) == prepared["sheet_sha256"], "empty_sheet_changed")
            dispositions = {r["row_id"]: "quarantined" for r in sheet["rows"]}
            empty_batches.append(batch)
        if batch in by_batch:
            require(
                by_batch[batch]["row_dispositions"] == dispositions,
                "fresh_dispositions_changed",
            )
        all_rows.extend(sheet["rows"])
        disposition_counts.update(dispositions.values())
    require(len({r["row_id"] for r in all_rows}) == len(all_rows), "duplicate_row")
    require(
        all(r["disposition"] == "quarantined" for r in source_negatives),
        "source_negative_promoted",
    )
    diagnostic_ref = dict(
        report_path=str(diagnostic_path), report_sha256=digest(read(diagnostic_path))
    )
    diagnostic = read_reference(root, diagnostic_ref)
    require(
        diagnostic["schema"] == "aps-cohort-diagnostic-closure/1"
        and diagnostic["snapshot_sha256"] == snapshot_sha
        and diagnostic["prior_diagnostic_replayed"] is True
        and diagnostic["provider_calls"] == 0,
        "diagnostic_closure_stale",
    )
    source = read_reference(root, diagnostic["diagnostic"])
    source_input = read(source["input_path"])
    require(digest(source_input) == source["input_sha256"], "diagnostic_input_changed")
    require(
        {r["row_id"] for r in diagnostic["rows"]} == set(source["requires_followup"])
        and len(diagnostic["rows"]) == len(source["requires_followup"])
        and set(empty_batches) - set(old_batches)
        <= {b["batch_id"] for b in source_input["source_reviews"]},
        "diagnostic_scope_incomplete",
    )
    require(snapshot(root) == before, "active_evidence_or_budget_changed")
    ref = publish(
        root,
        "aps-cohort-continuation-checkpoint",
        dict(
            schema="aps-cohort-continuation-checkpoint/1",
            at=datetime.now(timezone.utc).isoformat(),
            prior_phase=400,
            snapshot=before,
            snapshot_sha256=snapshot_sha,
            unchanged_prior200_admission=prior_ref,
            unchanged_prior200_audits=current_old,
            prior200_originals_downloaded_for_this_checkpoint=False,
            fresh_replay_reports=[r["report"] for r in chain["completed"]],
            fresh_replay_papers=sum(r["papers"] for r in replays),
            replay_resources=resources,
            replay_implementation_sha256=chain["script_sha256"],
            source_release=chain["release"],
            diagnostic_closure=diagnostic_ref,
            diagnostic_counts=diagnostic["counts"],
            unresolved_no_target_windows=[
                r
                for r in diagnostic["rows"]
                if r["state"] == "unresolved_no_target_window"
            ],
            candidate_count=len(all_rows),
            disposition_counts=dict(disposition_counts),
            source_verdicts=dict(verdicts),
            retained_source_negatives=source_negatives,
            provider_calls=0,
            new_cost_nanodollars=0,
            all_prior_publication_holds_retained=True,
            required_next=[
                "bounded_next100_controller_and_scope_integration",
                "fresh_resource_and_capacity_admission",
                "unchanged_budget_and_daily_atomic_admission",
                "new_cohort_source_packing_and_end_to_end_measurement",
            ],
            phase_expansion=False,
            scientific_acceptance=False,
            published=False,
        ),
    )
    write_state(root / "state/campaign/cohort-checkpoint-current.json", ref)
    return ref


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("operation", choices=["diagnostics", "audit", "aggregate"])
    parser.add_argument("--batch")
    parser.add_argument("--diagnostic-report", type=Path)
    args = parser.parse_args()
    if args.operation == "diagnostics":
        diagnostics(args.root)
    elif args.operation == "aggregate":
        require(args.diagnostic_report is not None, "diagnostic_required")
        aggregate(args.root, args.diagnostic_report)
    else:
        require(args.batch is not None, "batch_required")
        audit_batch(args.root, args.batch)


if __name__ == "__main__":
    main()
