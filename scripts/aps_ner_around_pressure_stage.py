"""Stage one source-bound pressure repair and an fifteen-plus-one audit plan.

This entry has no provider client and cannot update the active queue or reviews.
"""

from collections import Counter
from copy import deepcopy
import argparse
import json
from pathlib import Path
import sqlite3

from aps_ner_around_pressure_preview import BATCH, SHEET, ROW, RELEASE, INDETERMINATE
from aps_ner_vp_repair_stage import fingerprint, require_guard, runtime_pin, save

PROPOSAL = "78ce60c2fe216374d0c5adfde6790f8ac90d7a4f084c08a553896ed1ca2e49cf"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_around_pressure_stage_" + reason)


def check_partition(plan, fresh_id):
    reused, fresh = plan["reused_cases"], plan["fresh_row_ids"]
    ids = {r["row_id"] for r in reused}
    require(
        len(reused) == len(ids) == 15 and fresh == [fresh_id] and fresh_id not in ids,
        "exact_fifteen_plus_one_required",
    )
    require(
        Counter(r["source_verdict"]["verdict"] for r in reused)
        == dict(correct=14, indeterminate=1)
        and all(r["source_verdict"]["source_checked"] is True for r in reused)
        and next(
            (
                r["source_verdict"]["verdict"]
                for r in reused
                if r["row_id"] == INDETERMINATE
            ),
            None,
        )
        == "indeterminate",
        "retained_indeterminate_or_verified_reuse_changed",
    )


def stage(root, candidate_release):
    from ingestion.materials_ner import aps_pressure_approximation_overlay as overlay
    from ingestion.materials_ner import aps_candidate_repair as repair
    from ingestion.materials_ner import aps_review as review, aps_case_reuse as reuse
    from ingestion.materials_ner import aps_retained_quarantine as retained
    from ingestion.materials_ner import aps_case_audit_v2 as composite
    from ingestion.materials_ner import aps_ner_audit as audit, aps_ner_budget as budget
    from ingestion.materials_ner.aps_control import read_object
    from ingestion.materials_ner.contract import canonical, digest

    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(candidate_release)
    before = fingerprint(root)
    require(
        Path(before["active_release"]).name == RELEASE
        and candidate_release != RELEASE
        and before["status"]["phase_papers"] == 500
        and before["status"]["state"] == "awaiting_incomplete_source_resolution",
        "active_runtime_state_changed",
    )
    proposal = read_object(
        root / "reports" / ("aps-around-pressure-source-proposal-" + PROPOSAL + ".json")
    )
    require(digest(proposal) == PROPOSAL, "proposal_changed")
    from ingestion.materials_ner.aps_transfer import read_local_manifest

    manifest = read_local_manifest(root, BATCH)
    require(
        all((root / e["object_path"]).is_file() for e in manifest["entries"]),
        "original_archives_not_local",
    )
    with sqlite3.connect(
        (root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        require(
            db.execute(
                "SELECT state,count(*),sum(assessed) FROM attempts GROUP BY state"
            ).fetchall()
            == [("settled", 3517, 5135566625)]
            and db.execute("SELECT count(*) FROM campaign_hold").fetchone()[0] == 0,
            "ledger_baseline_changed",
        )
    reference = read_object(root / "state/campaign/audit-current" / (BATCH + ".json"))
    evaluation, old_sheet, old_input, decision = reuse.prior_source(
        root, BATCH, reference
    )
    require(
        evaluation["sheet_sha256"] == SHEET
        and evaluation["metric"]["correct"] == 14
        and evaluation["metric"]["indeterminate"] == 1
        and evaluation["metric"]["incorrect"] == 1
        and not evaluation["scientific_acceptance"],
        "current_negative_scope_changed",
    )
    old_row = next(r for r in old_sheet["rows"] if r["row_id"] == ROW)
    old_verdict = next(r for r in decision["records"] if r["row_id"] == ROW)
    require(
        old_verdict == proposal["prior_negative"]
        and old_verdict["verdict"] == "incorrect",
        "old_negative_changed",
    )
    basis = dict(
        batch_id=BATCH, sheet_sha256=SHEET, decision_sha256=digest(decision), row_id=ROW
    )
    parent_path = root / old_row["packet_path"]
    with sqlite3.connect(
        (root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        rows = [
            dict(r)
            for r in db.execute(
                "SELECT * FROM papers WHERE batch_id=? ORDER BY ordinal", (BATCH,)
            )
        ]
    require(
        len(rows) == 19
        and [r["ordinal"] for r in rows] == list(range(480, 499))
        and all(r["state"] == "awaiting_source_review" for r in rows),
        "batch_queue_changed",
    )
    target = next(r for r in rows if r["doi"] == old_row["doi"])
    require(target["packet_path"] == str(parent_path), "parent_queue_changed")
    args = dict(window=old_row["window"], result_id="r3", negative_basis=basis)
    path = overlay.build_packet(root, root / "ner/campaign", parent_path, **args)
    packet = read_object(path)
    replayed = repair.verify_packet(root, root / "ner/campaign", path, packet)
    compilation = replayed[old_row["window"]][1]
    revised = next(r for r in compilation["records"] if r["result_id"] == "r3")
    proof = revised["source_semantic_overlay"]
    require(
        proof["source_block_sha256"] == proposal["original_source"]["block_sha256"]
        and revised["graph"]["states"][0]["conditions"][0]["quantity"]
        == proposal["proposed_fact"]["pressure"],
        "source_proposal_mismatch",
    )
    require(
        {
            r["result_id"]: digest(r)
            for r in compilation["records"]
            if r["result_id"] != "r3"
        }
        == proposal["unchanged_sibling_candidate_sha256"],
        "unselected_candidate_changed",
    )
    projected = deepcopy(revised)
    del projected["source_semantic_overlay"]
    projected["quantity_evidence_bindings"].pop()
    projected["source_result_sha256"] = digest(proposal["proposed_fact"])
    require(
        projected == proposal["proposed_candidate"], "proposal_full_candidate_changed"
    )
    selected = {r["doi"]: digest(read_object(Path(r["packet_path"]))) for r in rows}
    selected[old_row["doi"]] = digest(packet)
    context = repair.repair_context_version(root, BATCH, 4)
    require(context == 4, "review_context_changed")
    sheet = review._sheet(root, BATCH, selected, None, None, context)
    inherited = retained.capture(root, sheet)
    if inherited:
        sheet = review._sheet(root, BATCH, selected, None, None, context, inherited)
    new_row = next(
        r
        for r in sheet["rows"]
        if r["doi"] == old_row["doi"] and r["result_id"] == "r3"
    )
    require(
        new_row["row_id"] != ROW
        and new_row["candidate_sha256"] != old_row["candidate_sha256"],
        "changed_case_identity_required",
    )
    plan = reuse.build(root, sheet)
    reuse.verify(root, sheet, plan)
    check_partition(plan, new_row["row_id"])
    source = review._audit_input(root, sheet, digest(sheet))
    require(
        len(source["cases"]) == 16
        and {
            c["row_id"]: digest(c)
            for c in source["cases"]
            if c["row_id"] != new_row["row_id"]
        }
        == proposal["unchanged_case_sha256"],
        "other_fifteen_cases_changed",
    )
    fresh = reuse.fresh_input(source, plan)
    pieces = composite.preflight_attempts(root, fresh)
    funds = read_object(root / "control/campaign-budget.json")
    requests = []
    for piece in pieces:
        body = audit.request_body(piece, policy=audit.ROW_POLICY)
        bound = len(canonical(body).encode()) + 1024
        require(bound <= 60000, "request_input_bound")
        requests.append(
            dict(
                job_id=audit.job_id(fresh, piece, policy=audit.ROW_POLICY),
                request_sha256=digest(body),
                chunk_sha256=digest(piece),
                row_ids=[c["row_id"] for c in piece["cases"]],
                input_upper_bound=bound,
                output_upper_bound=12000,
                source_chars=sum(len(c["text"]) for c in piece["contexts"].values()),
                worst_nanodollars=budget.maximum_cost(funds, bound, 12000),
            )
        )
    with sqlite3.connect(
        (root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        attempted = {r[0] for r in db.execute("SELECT job_id FROM attempts")}
    require(
        len(requests) == 1 and requests[0]["row_ids"] == [new_row["row_id"]],
        "single_changed_case_request_required",
    )
    require(
        not attempted.intersection(r["job_id"] for r in requests),
        "new_scope_already_attempted",
    )
    require(
        overlay.build_packet(root, root / "ner/campaign", parent_path, **args) == path,
        "packet_not_idempotent",
    )
    report = dict(
        schema="aps-around-pressure-staging/1",
        runtime_release=candidate_release,
        active_release=RELEASE,
        proposal_sha256=PROPOSAL,
        batch_id=BATCH,
        parent_packet_path=str(parent_path.relative_to(root)),
        staged_packet_path=str(path.relative_to(root)),
        staged_packet_sha256=digest(packet),
        repair_capsule_sha256=packet["offline_repair"],
        old_audit=reference,
        old_negative=old_verdict,
        old_source_input_sha256=digest(old_input),
        new_row_id=new_row["row_id"],
        eligible_cases=16,
        reused_cases=15,
        fresh_cases=1,
        reused_verdict_counts=dict(correct=14, indeterminate=1),
        source_context_version=context,
        sample_limit=None,
        requests=requests,
        worst_nanodollars=sum(r["worst_nanodollars"] for r in requests),
        retained_quarantines=inherited,
        before_state_sha256=digest(before),
        proposed_audit_policy=composite.POLICY,
        active_queue_changed=False,
        active_review_changed=False,
        dispatch_authorized=False,
        native_compatibility_verified=False,
        provider_calls=0,
        scientific_acceptance=False,
        published=False,
    )
    artifacts = {
        "sheet.json": sheet,
        "source-audit-input.json": source,
        "case-reuse-plan.json": plan,
        "fresh-input.json": fresh,
    }
    report["artifact_sha256"] = {
        name: digest(value) for name, value in artifacts.items()
    }
    folder = root / "reports/around-pressure-staging" / digest(report)
    for name, value in artifacts.items():
        save(root, folder / name, value)
    require(fingerprint(root) == before, "active_state_changed")
    out = root / "reports" / ("aps-around-pressure-staging-" + digest(report) + ".json")
    save(root, out, report)
    return dict(
        report_path=str(out),
        report_sha256=digest(report),
        staged_packet_sha256=digest(packet),
        staged_directory=str(folder),
        reused_cases=15,
        fresh_cases=1,
        requests=len(requests),
        worst_nanodollars=report["worst_nanodollars"],
        provider_calls=0,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--candidate-release", required=True)
    args = parser.parse_args()
    print(json.dumps(stage(args.root, args.candidate_release)))
