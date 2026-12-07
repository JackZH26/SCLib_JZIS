"""Stage four qualifiers and partition an incomplete audit without dispatch."""

from collections import Counter
from copy import deepcopy
from pathlib import Path
import sqlite3

from aps_ner_vp_repair_stage import require_guard, runtime_pin, fingerprint, save
from aps_ner_partial_case_partition import partition

ACTIVE = "387017535042ce7d49afbccdb1688350caabb90ae22cdb51e9e4e788049fc939"
PREVIEW = "edbc535dc9d528ae8d107a4c857bb594e299fa5389fd1e8e38f5945007758476"
BATCH = "53b04197a34bd897df8fbd382e418c8fbd554d00ab57970126e9105c6f657594"
PARTIAL = "17ac864ad76d64c20801b19cf139e5fbada3dc3861fdd6797cd817db38f63fe3"
BLOCKED = "4e8dbf37ed2cd6b64d2228a5ed5f702913058e4564463d75b72429b908944e6b"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_relative_stage_" + reason)


def stage(root, candidate_release):
    from ingestion.materials_ner import aps_relative_pressure_overlay as overlay
    from ingestion.materials_ner import (
        aps_candidate_repair as repair,
        aps_review as review,
    )
    from ingestion.materials_ner.aps_control import read_object
    from ingestion.materials_ner.contract import digest
    from aps_ner_around_source_compatibility import cache_state

    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(candidate_release)
    before, cache = fingerprint(root), cache_state(root)
    require(
        Path(before["active_release"]).name == ACTIVE
        and candidate_release != ACTIVE
        and before["status"]["state"] == "awaiting_incomplete_source_resolution"
        and before["status"]["phase_papers"] == 500,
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
            "ledger_changed",
        )
    preview = read_object(
        root / "reports" / ("aps-relative-pressure-review-preview-" + PREVIEW + ".json")
    )
    require(digest(preview) == PREVIEW, "preview_changed")
    basis = read_object(
        root / "state/campaign/incomplete-audit-current" / (BATCH + ".json")
    )
    require(basis["report_sha256"] == PARTIAL, "partial_basis_changed")
    partial, old_sheet, old_source, inventory = overlay.historical_source(root, basis)
    old_rows = {
        rid: next(r for r in old_sheet["rows"] if r["row_id"] == t["original_row_id"])
        for rid, t in preview["source_proposals"].items()
    }
    require(set(old_rows) == set(overlay.RESULTS), "four_old_rows_required")
    parent_path = root / old_rows["r1"]["packet_path"]
    require(
        all(root / r["packet_path"] == parent_path for r in old_rows.values()),
        "single_parent_required",
    )
    path = overlay.build_packet(
        root, root / "ner/campaign", parent_path, historical_basis=basis
    )
    packet = read_object(path)
    compilation = repair.verify_packet(root, root / "ner/campaign", path, packet)[0][1]
    require(
        sum(overlay.FIELD in c for c in compilation["records"]) == 4,
        "four_changes_required",
    )
    with sqlite3.connect(
        (root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        rows = db.execute(
            "SELECT doi,packet_path,state FROM papers WHERE batch_id=? ORDER BY ordinal",
            (BATCH,),
        ).fetchall()
    require(
        rows and all(state == "awaiting_source_review" for _, _, state in rows),
        "queue_state_changed",
    )
    selected = {doi: digest(read_object(Path(p))) for doi, p, _ in rows}
    require(
        selected[packet["doi"]] == digest(read_object(parent_path)),
        "queued_parent_changed",
    )
    selected[packet["doi"]] = digest(packet)
    sheet = review._sheet(root, BATCH, selected, None, None, 4)
    source = review._audit_input(root, sheet, digest(sheet))
    require(
        len(sheet["rows"]) == len(old_sheet["rows"]) == 98
        and len(source["cases"]) == len(old_source["cases"]) == 15,
        "full_denominator_changed",
    )
    changed_rows = {}
    for rid, old_row in old_rows.items():
        matches = [
            r
            for r in sheet["rows"]
            if r["doi"] == old_row["doi"] and r["result_id"] == rid
        ]
        require(len(matches) == 1, "new_row_missing")
        row = matches[0]
        case = next(c for c in source["cases"] if c["row_id"] == row["row_id"])
        expected = deepcopy(preview["source_proposals"][rid]["projected_case"])
        expected["row_id"] = row["row_id"]
        require(
            case == expected
            and row["row_id"] != old_row["row_id"]
            and row["candidate_sha256"] != old_row["candidate_sha256"]
            and row["source_result_sha256"] == old_row["source_result_sha256"],
            "source_projection_changed",
        )
        changed_rows[old_row["row_id"]] = row["row_id"]
    plan = partition(old_source, source, inventory, changed_rows)
    require(
        len(plan["reused_verified_cases"]) == 6
        and Counter(c["aggregate_verdict"] for c in plan["reused_verified_cases"])
        == dict(correct=5, indeterminate=1)
        and len(plan["changed_cases"]) == 4
        and len(plan["never_attempted_cases"]) == 4
        and [c["row_id"] for c in plan["blocked_paid_cases"]] == [BLOCKED],
        "partial_partition_changed",
    )
    unchanged = {
        c["row_id"]: digest(c)
        for c in source["cases"]
        if c["row_id"] not in changed_rows.values()
    }
    require(
        unchanged == preview["unchanged_case_sha256"], "eleven_original_cases_changed"
    )
    require(
        fingerprint(root) == before and cache_state(root) == cache,
        "protected_state_changed",
    )
    report = dict(
        schema="aps-relative-pressure-overlay-staging/1",
        runtime_release=candidate_release,
        active_release=ACTIVE,
        source_preview_sha256=PREVIEW,
        historical_partial=basis,
        historical_partial_sha256=digest(partial),
        original_inventory_sha256=digest(inventory),
        packet_path=str(path.relative_to(root)),
        packet_sha256=digest(packet),
        capsule_sha256=packet["offline_repair"],
        sheet_sha256=digest(sheet),
        source_input_sha256=digest(source),
        partial_partition_sha256=digest(plan),
        changed_rows=changed_rows,
        verified_reuse=6,
        changed_cases=4,
        never_attempted_cases=4,
        blocked_unchanged_retired_cases=[BLOCKED],
        old_negative_and_retired_history_preserved=True,
        provider_calls=0,
        dispatch_authorized=False,
        native_compatibility_verified=False,
        production_changed=False,
        scientific_acceptance=False,
        published=False,
        protected_state_sha256=digest(before),
        cache_journal_unchanged=True,
    )
    pin = digest(report)
    folder = root / "reports/relative-pressure-staging" / pin
    for name, value in [
        ("sheet.json", sheet),
        ("source-audit-input.json", source),
        ("partial-case-partition.json", plan),
    ]:
        save(root, folder / name, value)
        (folder / name).chmod(0o600)
    output = (
        root / "reports" / ("aps-relative-pressure-overlay-staging-" + pin + ".json")
    )
    save(root, output, report)
    output.chmod(0o600)
    return dict(
        report_path=str(output),
        report_sha256=pin,
        sheet_sha256=digest(sheet),
        capsule_sha256=packet["offline_repair"],
        provider_calls=0,
        dispatch_authorized=False,
    )
