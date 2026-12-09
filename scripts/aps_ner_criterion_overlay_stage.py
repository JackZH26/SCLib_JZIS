"""Stage two criterion changes without activating or paying to re-audit a held batch."""

from collections import Counter
from copy import deepcopy
from pathlib import Path
import sqlite3

from aps_ner_criterion_source_preview import (
    BATCH,
    SHEET,
    DECISION,
    RELEASE,
    INDETERMINATE,
)
from aps_ner_vp_repair_stage import require_guard, runtime_pin, fingerprint, save

PROPOSAL = "734ff289577ef272ae96f3c65bf9027d483b336c3cb54b831c6d9f8fcee7d6e6"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_criterion_stage_" + reason)


def check_partition(plan, fresh_ids):
    reused, fresh = plan["reused_cases"], plan["fresh_row_ids"]
    ids = {r["row_id"] for r in reused}
    require(
        len(reused) == len(ids) == 6
        and len(fresh) == len(set(fresh)) == 2
        and set(fresh) == set(fresh_ids)
        and not ids.intersection(fresh),
        "exact_six_plus_two_required",
    )
    require(
        Counter(r["source_verdict"]["verdict"] for r in reused)
        == dict(correct=5, indeterminate=1)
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
        "negative_or_verified_reuse_changed",
    )


def stage(root, candidate_release):
    from ingestion.materials_ner import aps_tc_value_criterion_overlay as overlay
    from ingestion.materials_ner import (
        aps_candidate_repair as repair,
        aps_case_reuse as reuse,
    )
    from ingestion.materials_ner import (
        aps_review as review,
        aps_retained_quarantine as retained,
    )
    from ingestion.materials_ner.aps_control import read_object
    from ingestion.materials_ner.aps_transfer import read_local_manifest
    from ingestion.materials_ner.contract import digest

    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(candidate_release)
    before = fingerprint(root)
    require(
        Path(before["active_release"]).name == RELEASE
        and candidate_release != RELEASE
        and before["status"]["phase_papers"] == 500
        and before["status"]["state"] == "awaiting_incomplete_source_resolution",
        "production_baseline_changed",
    )
    with sqlite3.connect(
        (root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        require(
            db.execute(
                "SELECT state,count(*),sum(assessed) FROM attempts GROUP BY state"
            ).fetchall()
            == [("settled", 3518, 5136959800)]
            and db.execute("SELECT count(*) FROM campaign_hold").fetchone()[0] == 0,
            "ledger_baseline_changed",
        )
    proposal = read_object(
        root
        / "reports"
        / ("aps-tc-value-criterion-source-proposal-" + PROPOSAL + ".json")
    )
    require(digest(proposal) == PROPOSAL, "source_proposal_changed")
    reference = read_object(root / "state/campaign/audit-current" / (BATCH + ".json"))
    evaluation, old_sheet, old_input, decision = reuse.prior_source(
        root, BATCH, reference
    )
    require(
        digest(old_sheet) == SHEET
        and digest(decision) == DECISION
        and {
            k: evaluation["metric"][k]
            for k in ("correct", "incorrect", "indeterminate")
        }
        == dict(correct=6, incorrect=1, indeterminate=1),
        "historical_audit_changed",
    )
    targets = proposal["source_proposals"]
    basis = dict(
        batch_id=BATCH,
        sheet_sha256=SHEET,
        decision_sha256=DECISION,
        rows={rid: p["row_id"] for rid, p in targets.items()},
    )
    old_rows = {
        rid: next(r for r in old_sheet["rows"] if r["row_id"] == row_id)
        for rid, row_id in basis["rows"].items()
    }
    require(
        set(old_rows) == {"r1", "r2"}
        and old_rows["r1"]["packet_path"] == old_rows["r2"]["packet_path"],
        "single_original_paper_required",
    )
    parent_path = root / old_rows["r1"]["packet_path"]
    manifest = read_local_manifest(root, BATCH)
    require(
        all((root / e["object_path"]).is_file() for e in manifest["entries"]),
        "original_archives_not_local",
    )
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
        {r["doi"] for r in rows} == {e["doi"] for e in manifest["entries"]}
        and all(r["state"] == "awaiting_source_review" for r in rows),
        "batch_queue_changed",
    )
    target = next(r for r in rows if r["ordinal"] == 439)
    require(
        target["doi"] == proposal["doi"] and target["packet_path"] == str(parent_path),
        "parent_queue_changed",
    )
    args = dict(window=0, historical_basis=basis)
    path = overlay.build_packet(root, root / "ner/campaign", parent_path, **args)
    packet = read_object(path)
    compiled = repair.verify_packet(root, root / "ner/campaign", path, packet)[0][1]
    for row in compiled["records"]:
        rid = row["result_id"]
        require(rid in targets, "unexpected_sibling")
        projected = deepcopy(row)
        proof = projected.pop("source_semantic_overlay")
        projected["source_result_sha256"] = digest(targets[rid]["proposed_fact"])
        require(
            projected == targets[rid]["proposed_candidate"]
            and proof["source_block_sha256"]
            == targets[rid]["original_source"]["block_sha256"]
            and proof["history"]["prior_verdict"] == targets[rid]["prior_verdict"],
            "source_proposal_mismatch",
        )
    selected = {r["doi"]: digest(read_object(Path(r["packet_path"]))) for r in rows}
    selected[target["doi"]] = digest(packet)
    context = repair.repair_context_version(root, BATCH, 4)
    require(context == 4, "source_context_changed")
    sheet = review._sheet(root, BATCH, selected, None, None, context)
    inherited = retained.capture(root, sheet)
    if inherited:
        sheet = review._sheet(root, BATCH, selected, None, None, context, inherited)
    changed_rows = [
        r
        for r in sheet["rows"]
        if r["doi"] == target["doi"] and r["result_id"] in targets
    ]
    require(
        len(changed_rows) == 2
        and all(
            r["row_id"] != old_rows[r["result_id"]]["row_id"]
            and r["candidate_sha256"] != old_rows[r["result_id"]]["candidate_sha256"]
            for r in changed_rows
        ),
        "two_new_case_identities_required",
    )
    plan = reuse.build(root, sheet)
    reuse.verify(root, sheet, plan)
    fresh_ids = [r["row_id"] for r in changed_rows]
    check_partition(plan, fresh_ids)
    source = review._audit_input(root, sheet, digest(sheet))
    require(
        len(source["cases"]) == 8
        and {
            c["row_id"]: digest(c)
            for c in source["cases"]
            if c["row_id"] not in fresh_ids
        }
        == proposal["unchanged_case_sha256"],
        "six_unchanged_cases_changed",
    )
    fresh = reuse.fresh_input(source, plan)
    require(len(fresh["cases"]) == 2, "fresh_input_scope_changed")
    report = dict(
        schema="aps-tc-value-criterion-staging/1",
        runtime_release=candidate_release,
        active_release=RELEASE,
        source_proposal_sha256=PROPOSAL,
        batch_id=BATCH,
        parent_packet_path=str(parent_path.relative_to(root)),
        staged_packet_path=str(path.relative_to(root)),
        staged_packet_sha256=digest(packet),
        repair_capsule_sha256=packet["offline_repair"],
        old_audit=reference,
        old_verdicts={rid: t["prior_verdict"] for rid, t in targets.items()},
        old_source_input_sha256=digest(old_input),
        changed_row_ids=sorted(fresh_ids),
        eligible_cases=8,
        reused_cases=6,
        fresh_cases=2,
        reused_verdict_counts=dict(correct=5, indeterminate=1),
        retained_indeterminate=proposal["retained_indeterminate"],
        retained_quarantines=inherited,
        source_context_version=context,
        sample_limit=None,
        maximum_correct_after_two_fresh_passes=7,
        denominator=8,
        maximum_accuracy=0.875,
        batch_threshold_reachable=False,
        dispatch_authorized=False,
        before_state_sha256=digest(before),
        active_queue_changed=False,
        active_review_changed=False,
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
    folder = root / "reports/criterion-staging" / digest(report)
    for name, value in artifacts.items():
        save(root, folder / name, value)
    require(fingerprint(root) == before, "production_state_changed")
    out = (
        root
        / "reports"
        / ("aps-tc-value-criterion-staging-" + digest(report) + ".json")
    )
    save(root, out, report)
    return dict(
        report_path=str(out),
        report_sha256=digest(report),
        staged_packet_sha256=digest(packet),
        staged_directory=str(folder),
        reused_cases=6,
        fresh_cases=2,
        provider_calls=0,
        dispatch_authorized=False,
    )
