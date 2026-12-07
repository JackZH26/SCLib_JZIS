"""Stage a source-proved WN packet and review view, without activating either."""

from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys

from ingestion.materials_ner import aps_wn_reviewed_overlay as overlay
from ingestion.materials_ner import aps_review as review, aps_case_reuse as reuse
from ingestion.materials_ner import aps_ner_audit as audit
from ingestion.materials_ner.aps_control import read_object
from ingestion.materials_ner.contract import digest
from aps_ner_vp_repair_stage import require_guard, runtime_pin, save

PARENT = "f8479821c5d2a6d02bed10ee6b28c2a538e6b05a12faf2896f348a3fa9274b23"
ACTIVE = "e59b2c7cb86fcdbc4f7242ea1e89ff5e82e8522010172e6d5bf2e8df5982f2b9"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_wn_reviewed_stage_" + reason)


def runtime_delta(root, candidate):
    software = root.parent / "materials-aps-ner-software"
    require(
        (software / "current").resolve().name == ACTIVE
        and candidate not in {ACTIVE, PARENT},
        "inactive_new_candidate_required",
    )
    parent, release = software / "releases" / PARENT, software / "releases" / candidate
    original = json.loads((parent / "manifest.json").read_bytes())["files"]
    contents = {n: (parent / "site" / n).read_bytes() for n in original}
    require(
        all(sha256(raw).hexdigest() == original[n] for n, raw in contents.items()),
        "parent_changed",
    )
    builder_path = Path(__file__).with_name("aps_ner_prepare_wn_reviewed_release.py")
    spec = importlib.util.spec_from_file_location(
        "wn_source_freezer_verification", builder_path
    )
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    site = Path(__file__).resolve().parents[1]
    transformed = builder.transform(
        contents, {n: (site / n).read_bytes() for n in builder.MODULES}
    )
    files = json.loads((release / "manifest.json").read_bytes())["files"]
    require(
        files == {n: sha256(raw).hexdigest() for n, raw in transformed.items()},
        "candidate_transform_changed",
    )
    require(len(files) == 281, "candidate_inventory_changed")
    return dict(
        parent_release=PARENT,
        candidate_release=candidate,
        file_count=len(files),
        changed_files=sorted(n for n in original if files[n] != original[n]),
        added_files=sorted(set(files) - set(original)),
        builder_sha256=sha256(builder_path.read_bytes()).hexdigest(),
    )


def replay(root, candidate):
    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(candidate)
    runtime = runtime_delta(root, candidate)
    o = overlay.o
    workdir = root / "ner/campaign"
    with sqlite3.connect(
        (root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        original_path = (
            root
            / db.execute(
                "SELECT packet_path FROM papers WHERE ordinal=477 AND doi=?", (o.DOI,)
            ).fetchone()[0]
        )
    parent = read_object(original_path)
    require(digest(parent) == o.PACKET, "current_queue_source_changed")
    inspection, projection, subset_proof = overlay.retained_context(root)
    # build_packet derives from real paid sources and final/partial history in
    # this new runtime before it writes any new candidate artifact.
    packet_path = overlay.build_packet(root, workdir, original_path)
    packet = read_object(packet_path)
    capsule = read_object(
        workdir / "repairs" / packet["offline_repair"] / "repair.json"
    )
    old_folder = root / "reviews" / o.BATCH / o.SHEET
    old_sheet = read_object(old_folder / "sheet.json")
    old_source = read_object(old_folder / "source-audit-input.json")
    old_decision = read_object(old_folder / ("decision-" + o.DECISION + ".json"))
    require(
        (digest(old_sheet), digest(old_source), digest(old_decision))
        == (o.SHEET, o.SOURCE, o.DECISION),
        "retained_history_changed",
    )
    coverage = deepcopy(old_sheet["coverage"])
    require(coverage[o.DOI]["receipts"] == [o.PACKET], "source_receipt_scope")
    coverage[o.DOI]["receipts"] = [digest(packet)]
    selectors = {
        doi: c["receipts"][0]
        for doi, c in coverage.items()
        if c["status"] in {"candidates", "no_target_in_processed_windows"}
    }
    # This runs the real repair route, source reader and continuous-window gate.
    sheet = review._sheet(root, o.BATCH, selectors, coverage, None, 4)
    source = review._audit_input(root, sheet, digest(sheet))
    require(
        len(sheet["rows"]) == len(old_sheet["rows"]) == 98
        and len(source["cases"]) == len(old_source["cases"]) == 15,
        "denominator_changed",
    )
    old_rows = {r["row_id"]: r for r in old_sheet["rows"]}
    rows = {r["row_id"]: r for r in sheet["rows"]}
    added, removed = set(rows) - set(old_rows), set(old_rows) - set(rows)
    require(
        len(added) == 1 and removed == {o.TARGET}, "only_target_identity_may_change"
    )
    target_id = added.pop()
    target = rows[target_id]
    require(
        target["core"] == projection["core"]
        and target["source_result_sha256"] == o.FACTS["1:r2"]
        and overlay.FIELD in target,
        "new_review_core_changed",
    )
    for rid in set(rows).intersection(old_rows):
        a, b = old_rows[rid], rows[rid]
        allowed = (
            {"packet_path", "packet_sha256", "candidate_path"}
            if a["doi"] == o.DOI
            else set()
        )
        require(
            {k: v for k, v in a.items() if k not in allowed}
            == {k: v for k, v in b.items() if k not in allowed},
            "other_review_row_changed",
        )
    cases = {c["row_id"]: c for c in source["cases"]}
    old_cases = {c["row_id"]: c for c in old_source["cases"]}
    require(
        all(cases[k] == v for k, v in old_cases.items() if k != o.TARGET),
        "other_fourteen_cases_changed",
    )
    require(
        cases[target_id][overlay.FIELD]["new_payment_authorized"] is False,
        "missing_paid_scope_contract",
    )
    plan = reuse.build(root, sheet, prior=inspection["prior_audit"])
    require(
        plan["fresh_row_ids"] == [target_id] and len(plan["reused_cases"]) == 14,
        "exact_history_partition_changed",
    )
    require(
        {r["source_verdict"]["verdict"] for r in plan["reused_cases"]}
        == {"correct", "indeterminate"},
        "old_indeterminate_removed",
    )
    chunk = audit.payload([cases[target_id]])
    try:
        audit.paid_chunk(root, source, chunk, None, None, policy=audit.ROW_POLICY)
    except ValueError as exc:
        require(
            str(exc) == "aps_wn_overlay_protected_source_new_payment_denied",
            "dispatch_refusal_changed",
        )
        refusal = str(exc)
    else:
        raise ValueError("aps_wn_reviewed_stage_new_payment_accepted")
    from ingestion.materials_ner import aps_wn_scoped_case_audit as scoped

    response = scoped.compose(root, sheet)
    require(response["provider_generated"] is False, "new_provider_response_fabricated")
    decision = {
        **response["audit"],
        "schema": "aps-source-review/2",
        "reviewer": "Disclosed finite source-claim reuse of retained model-assisted audit",
        "reviewer_kind": "model_assisted",
        "reviewer_provenance": dict(
            model="gpt-6-luna",
            version=response["model"],
            method=scoped.POLICY,
            run_id=response["id"],
            input_sha256=digest(source),
            response_filename=digest(response) + ".json",
            response_sha256=digest(response),
        ),
    }
    require(
        {
            v: sum(r["verdict"] == v for r in decision["records"])
            for v in ("correct", "incorrect", "indeterminate")
        }
        == {"correct": 14, "incorrect": 0, "indeterminate": 1},
        "scoped_counts_changed",
    )
    require(
        all(
            next(r for r in decision["records"] if r["row_id"] == old["row_id"]) == old
            for old in old_decision["records"]
            if old["row_id"] != o.TARGET
        ),
        "historical_verdict_changed",
    )
    loaded = {}
    release = root.parent / "materials-aps-ner-software/releases" / candidate
    manifest = read_object(release / "manifest.json")["files"]
    for name, module in tuple(sys.modules.items()):
        if name == "ingestion" or name.startswith("ingestion."):
            path = Path(module.__file__).resolve(strict=True)
            require(path.is_relative_to(release / "site"), "mixed_current_runtime")
            key = str(path.relative_to(release / "site"))
            loaded[key] = sha256(path.read_bytes()).hexdigest()
            require(manifest[key] == loaded[key], "loaded_module_changed")
    inventory = dict(
        candidate_release=candidate,
        packet_sha256=digest(packet),
        sheet_sha256=digest(sheet),
        source_sha256=digest(source),
        reuse_plan_sha256=digest(plan),
        scoped_response_sha256=digest(response),
        staged_decision_sha256=digest(decision),
    )
    stage = root / "reports/wn-reviewed-staging" / digest(inventory)
    for name, value in (
        ("sheet.json", sheet),
        ("source-audit-input.json", source),
        ("case-reuse-plan.json", plan),
        ("inventory.json", inventory),
        ("scoped-review-manifest.json", response),
        ("staged-decision.json", decision),
        ("audit-runs/" + digest(response) + ".json", response),
    ):
        save(root, stage / name, value)
    # Exercise the real new _reviewer route against the separate private folder.
    # It independently recomposes the response; no evaluation or final registration.
    reviewer_kind, checked_provenance = review._reviewer(root, stage, sheet, decision)
    require(
        reviewer_kind == "model_assisted"
        and checked_provenance["scoped_claim_reuse"] == response["scoped_claim_reuse"],
        "real_reviewer_route_changed",
    )
    save(root, stage / "verified-reviewer-provenance.json", checked_provenance)
    return dict(
        schema="aps-wn-reviewed-context-staging/1",
        runtime=runtime,
        candidate_release=candidate,
        loaded_current_modules=loaded,
        packet_path=str(packet_path.relative_to(root)),
        packet_sha256=digest(packet),
        capsule_sha256=digest(capsule),
        stage_path=str(stage.relative_to(root)),
        inventory=inventory,
        original_target_row_id=o.TARGET,
        new_target_row_id=target_id,
        all_candidate_count=11,
        unchanged_candidate_count=10,
        all_review_rows=98,
        source_case_count=15,
        exact_reused_cases=14,
        unregistered_scoped_cases=1,
        original_subset_proof_sha256=digest(subset_proof),
        staged_verdict_counts={"correct": 14, "incorrect": 0, "indeterminate": 1},
        actual_reviewer_route_verified=True,
        provider_generated=False,
        final_evaluation_registered=False,
        historical_decision_sha256=o.DECISION,
        historical_verdict_counts={
            v: sum(x["verdict"] == v for x in old_decision["records"])
            for v in ("correct", "incorrect", "indeterminate")
        },
        new_source_verdict=None,
        source_history_replayed_in_new_runtime=True,
        original_paid_scopes_unchanged=True,
        original_provider_facts_unchanged=True,
        same_source_payment_denied_at_real_dispatch=True,
        refusal=refusal,
        global_dedup_scan_completed=False,
        installed=False,
        queue_changed=False,
        native_compatibility_verified=False,
        provider_calls=0,
        scientific_acceptance=False,
        published=False,
    )
