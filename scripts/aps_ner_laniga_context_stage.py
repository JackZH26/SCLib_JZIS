"""Stage a genuine source-context extension alongside four pressure qualifiers."""

from collections import Counter
from pathlib import Path
import sqlite3

from aps_ner_vp_repair_stage import require_guard, runtime_pin, fingerprint, save
from aps_ner_partial_case_partition import partition

ACTIVE = "387017535042ce7d49afbccdb1688350caabb90ae22cdb51e9e4e788049fc939"
PARENT = "8de81769c37c3bbcd5a6cecd3753575757066dcc679ee75a6c719716622025ad"
BATCH = "53b04197a34bd897df8fbd382e418c8fbd554d00ab57970126e9105c6f657594"
RELATIVE_STAGE = "f1603ac333aa0859df7562cfa019f192c74ba01b5b42f1f1f92b379c7099dc16"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_laniga_stage_" + reason)


def stage(root, candidate_release):
    from ingestion.materials_ner import aps_laniga_context_overlay as overlay
    from ingestion.materials_ner import aps_relative_pressure_overlay as pressure
    from ingestion.materials_ner import (
        aps_candidate_repair as repair,
        aps_review as review,
    )
    from ingestion.materials_ner import aps_ner_audit as audit
    from ingestion.materials_ner.aps_control import read_object
    from ingestion.materials_ner.contract import digest, canonical
    from aps_ner_around_source_compatibility import cache_state

    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(candidate_release)
    before, cache = fingerprint(root), cache_state(root)
    require(
        Path(before["active_release"]).name == ACTIVE
        and candidate_release not in {ACTIVE, PARENT}
        and before["status"]["phase_papers"] == 500
        and before["status"]["state"] == "awaiting_incomplete_source_resolution",
        "baseline_changed",
    )
    workdir = root / "ner/campaign"
    with sqlite3.connect(
        (workdir / "budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        require(
            db.execute(
                "SELECT state,count(*),sum(assessed) FROM attempts GROUP BY state"
            ).fetchall()
            == [("settled", 3518, 5136959800)]
            and db.execute("SELECT count(*) FROM campaign_hold").fetchone()[0] == 0,
            "ledger_changed",
        )
    old_stage = read_object(
        root
        / "reports"
        / ("aps-relative-pressure-overlay-staging-" + RELATIVE_STAGE + ".json")
    )
    require(
        digest(old_stage) == RELATIVE_STAGE and old_stage["runtime_release"] == PARENT,
        "pressure_stage_changed",
    )
    folder = root / "reports/relative-pressure-staging" / RELATIVE_STAGE
    old_staged_source = read_object(folder / "source-audit-input.json")
    require(
        digest(old_staged_source) == old_stage["source_input_sha256"],
        "staged_source_changed",
    )
    basis = old_stage["historical_partial"]
    history, old_sheet, old_source, inventory = pressure.historical_source(root, basis)
    old_la = next(r for r in old_sheet["rows"] if r["row_id"] == overlay.ROW)
    la_path = overlay.build_packet(
        root, workdir, root / old_la["packet_path"], historical_basis=basis
    )
    la = read_object(la_path)
    la_compilations = repair.verify_packet(root, workdir, la_path, la)
    require(
        set(la_compilations) == {0, 1} and not la_compilations[1][1]["records"],
        "empty_second_window_lost",
    )
    prior_la = read_object(root / old_la["packet_path"])
    require(la["attempts"][1] == prior_la["attempts"][1], "second_paid_attempt_changed")
    old_pressure_packet = read_object(root / old_stage["packet_path"])
    old_pressure_capsule = read_object(
        workdir / "repairs" / old_stage["capsule_sha256"] / "repair.json"
    )
    require(
        digest(old_pressure_packet) == old_stage["packet_sha256"]
        and digest(old_pressure_capsule) == old_stage["capsule_sha256"],
        "pressure_artifact_changed",
    )
    ta_path = pressure.build_packet(
        root,
        workdir,
        root / old_pressure_capsule["parent_packet_path"],
        historical_basis=basis,
    )
    ta = read_object(ta_path)
    ta_compilation = repair.verify_packet(root, workdir, ta_path, ta)[0][1]
    prior_compilation = read_object(
        workdir / "repairs" / old_stage["capsule_sha256"] / "candidates-0.json"
    )
    require(
        ta_compilation == prior_compilation
        and digest(prior_compilation)
        == old_pressure_packet["attempts"][0]["candidates_sha256"]
        and ta["offline_repair"] != old_pressure_packet["offline_repair"],
        "pressure_replay_compatibility_failed",
    )
    with sqlite3.connect(
        (root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        rows = db.execute(
            "SELECT doi,packet_path,state FROM papers WHERE batch_id=? ORDER BY ordinal",
            (BATCH,),
        ).fetchall()
    require(
        rows and all(s == "awaiting_source_review" for _, _, s in rows), "queue_changed"
    )
    selected = {doi: digest(read_object(Path(p))) for doi, p, _ in rows}
    require(
        selected[la["doi"]] == digest(prior_la)
        and selected[ta["doi"]] == old_pressure_capsule["parent_packet_sha256"],
        "queued_parent_changed",
    )
    selected.update({la["doi"]: digest(la), ta["doi"]: digest(ta)})
    sheet = review._sheet(root, BATCH, selected, None, None, 4)
    source = review._audit_input(root, sheet, digest(sheet))
    require(
        len(sheet["rows"]) == len(old_sheet["rows"]) == 98
        and len(source["cases"]) == len(old_source["cases"]) == 15,
        "denominator_changed",
    )
    new_la = next(
        r for r in sheet["rows"] if r["doi"] == overlay.DOI and r["result_id"] == "r1"
    )
    la_case = next(c for c in source["cases"] if c["row_id"] == new_la["row_id"])
    preview = read_object(
        root
        / "reports"
        / ("aps-laniga-retired-review-preview-" + overlay.PREVIEW + ".json")
    )
    require(
        digest(preview) == overlay.PREVIEW
        and {**la_case, "row_id": overlay.ROW} == preview["proposed_case"]
        and new_la["source_result_sha256"] == old_la["source_result_sha256"]
        and new_la["row_id"] != overlay.ROW,
        "la_source_projection_changed",
    )
    prior_other = {
        c["row_id"]: c for c in old_staged_source["cases"] if c["row_id"] != overlay.ROW
    }
    new_other = {
        c["row_id"]: c for c in source["cases"] if c["row_id"] != new_la["row_id"]
    }
    require(prior_other == new_other, "fourteen_staged_cases_changed")
    changed = {**old_stage["changed_rows"], overlay.ROW: new_la["row_id"]}
    plan = partition(old_source, source, inventory, changed)
    require(
        len(plan["reused_verified_cases"]) == 6
        and Counter(c["aggregate_verdict"] for c in plan["reused_verified_cases"])
        == dict(correct=5, indeterminate=1)
        and len(plan["changed_cases"]) == 5
        and len(plan["never_attempted_cases"]) == 4
        and not plan["blocked_paid_cases"],
        "complete_partition_changed",
    )
    # Validate actual serializer output without creating a job, reservation or attempt.
    request_views = []
    chunks = audit.chunks(source, audit.ROW_POLICY)
    found = []
    for chunk in chunks:
        body = audit.request_body(chunk, policy=audit.ROW_POLICY)
        payload_bytes = len(canonical(body).encode())
        require(
            payload_bytes + 1024 <= 60000 and len(chunk["cases"]) <= 8,
            "serialized_request_limit",
        )
        for case in chunk["cases"]:
            if case["row_id"] == new_la["row_id"]:
                found.append(case)
                require(
                    not case.get("context_part")
                    and case["source_scope_question"] == overlay.QUESTION
                    and case["anchors"] == la_case["anchors"]
                    and case["core_to_verify"] == la_case["core_to_verify"]
                    and [chunk["contexts"][p] for p in case["context_ids"]]
                    == la_case["original_context"],
                    "request_dropped_new_source",
                )
        request_views.append(dict(payload=body, utf8_bytes=payload_bytes))
    require(len(found) == 1, "la_request_missing_or_split")
    require(
        fingerprint(root) == before and cache_state(root) == cache,
        "protected_state_changed",
    )
    report = dict(
        schema="aps-laniga-context-overlay-staging/1",
        runtime_release=candidate_release,
        active_release=ACTIVE,
        parent_candidate_release=PARENT,
        prior_pressure_stage_sha256=RELATIVE_STAGE,
        source_preview_sha256=overlay.PREVIEW,
        historical_partial=basis,
        historical_partial_sha256=digest(history),
        original_inventory_sha256=digest(inventory),
        la_packet_path=str(la_path.relative_to(root)),
        la_packet_sha256=digest(la),
        la_capsule_sha256=la["offline_repair"],
        ta_packet_path=str(ta_path.relative_to(root)),
        ta_packet_sha256=digest(ta),
        ta_capsule_sha256=ta["offline_repair"],
        pressure_compilation_unchanged=True,
        second_paid_window_unchanged=True,
        sheet_sha256=digest(sheet),
        source_input_sha256=digest(source),
        partial_partition_sha256=digest(plan),
        request_views_sha256=digest(request_views),
        request_views_are_dispatch_plan=False,
        changed_rows=changed,
        verified_reuse=6,
        changed_cases=5,
        never_attempted_cases=4,
        blocked_unchanged_retired_cases=[],
        fourteen_prior_staged_cases_unchanged=True,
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
    output_folder = root / "reports/laniga-context-staging" / pin
    for name, value in [
        ("sheet.json", sheet),
        ("source-audit-input.json", source),
        ("partial-case-partition.json", plan),
        ("request-serialization-previews.json", request_views),
    ]:
        save(root, output_folder / name, value)
        (output_folder / name).chmod(0o600)
    path = root / "reports" / ("aps-laniga-context-overlay-staging-" + pin + ".json")
    save(root, path, report)
    path.chmod(0o600)
    return dict(
        report_path=str(path),
        report_sha256=pin,
        sheet_sha256=digest(sheet),
        la_capsule_sha256=la["offline_repair"],
        provider_calls=0,
        dispatch_authorized=False,
    )
