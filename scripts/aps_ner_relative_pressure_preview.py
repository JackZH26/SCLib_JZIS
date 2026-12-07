"""Trace four retained paid cases and stage a source-bound review view offline.

The immutable earlier inspection supplies the archive/compiler replay. This
component verifies the actual historical request bytes and projects existing
limitations; it is not a new review sheet, dispatch plan or scientific verdict.
"""

from copy import deepcopy
from hashlib import sha256
import importlib.util
from pathlib import Path
import sqlite3

RELEASE = "387017535042ce7d49afbccdb1688350caabb90ae22cdb51e9e4e788049fc939"
INSPECTION = "0f80beeb838d27f611b877d074dbf99c2f3c79854086357b4bd652c92d1628e2"
BATCH = "53b04197a34bd897df8fbd382e418c8fbd554d00ab57970126e9105c6f657594"
SHEET = "2a18ad00e531467a9907c2b9ea01bcf3d5d1e1e45df37ea07606a71d79cc0543"
INVENTORY = "94d83deadb9a67a9aa0a7f643205e488bf18a4513a9955344a5489841759d40d"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_relative_pressure_preview_" + reason)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def preview(root):
    from ingestion.materials_ner import aps_review as review, aps_ner_audit as audit
    from ingestion.materials_ner.aps_control import read_object
    from ingestion.materials_ner.contract import canonical, digest
    from aps_ner_vp_repair_stage import require_guard, runtime_pin, fingerprint, save
    from aps_ner_around_source_compatibility import cache_state

    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(RELEASE)
    before, cache = fingerprint(root), cache_state(root)
    require(
        Path(before["active_release"]).name == RELEASE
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
    inspection = read_object(
        root
        / "reports"
        / (
            "aps-relative-pressure-uncertainty-source-inspection-"
            + INSPECTION
            + ".json"
        )
    )
    require(
        digest(inspection) == INSPECTION and inspection["runtime_release"] == RELEASE,
        "prior_source_inspection_changed",
    )
    pointer = read_object(
        root / "state/campaign/incomplete-audit-current" / (BATCH + ".json")
    )
    require(
        pointer == inspection["prior_incomplete_reference"], "partial_pointer_changed"
    )
    partial = read_object(root / pointer["report_path"])
    require(
        digest(partial) == pointer["report_sha256"]
        and digest(partial["source_inventory"]) == INVENTORY,
        "partial_inventory_changed",
    )
    inventory = partial["source_inventory"]
    folder = root / "reviews" / BATCH / SHEET
    sheet, source = (
        read_object(folder / "sheet.json"),
        read_object(folder / "source-audit-input.json"),
    )
    require(
        digest(sheet) == SHEET
        and digest(source) == inventory["source_input_sha256"]
        and review._audit_input(root, sheet, SHEET) == source,
        "historical_view_changed",
    )
    policy = inventory["original_policy"]
    chunks = audit.chunks(source, policy)
    module_path = (
        Path(__file__).resolve().parents[1]
        / "ingestion/ingestion/materials_ner/aps_relative_pressure_review.py"
    )
    proposal = load("ingestion.materials_ner._relative_pressure_preview", module_path)
    targets = {}
    original_source_pin = digest(source)
    cases = {c["row_id"]: c for c in source["cases"]}
    for rid in ("r1", "r2", "r3", "r4"):
        target = inspection["all_paper_candidates"][rid]
        row = target["row"]
        require(
            next(r for r in sheet["rows"] if r["row_id"] == row["row_id"]) == row,
            "source_row_changed",
        )
        case = cases[row["row_id"]]
        observations = []
        for piece in chunks:
            if row["row_id"] not in {c["row_id"] for c in piece["cases"]}:
                continue
            job = audit.job_id(source, piece, policy=policy)
            body = audit.request_body(piece, policy=policy)
            raw_request = (
                root / "ner/campaign/attempts" / job / "request.json"
            ).read_bytes()
            require(raw_request == canonical(body).encode(), "actual_request_changed")
            prior = next(c for c in inventory["chunks"] if c["job_id"] == job)
            require(
                prior["state"] == ("retired" if rid == "r4" else "verified"),
                "prior_state_changed",
            )
            paid_case = next(c for c in piece["cases"] if c["row_id"] == row["row_id"])
            require(
                paid_case["core_to_verify"] == row["core"]
                and proposal.FIELD not in paid_case["core_to_verify"]
                and "limitations" not in paid_case["core_to_verify"]
                and any(
                    a["quote"] == proposal.LITERAL
                    for a in paid_case["anchors"].values()
                ),
                "paid_projection_not_proven",
            )
            observations.append(
                dict(
                    job_id=job,
                    original_state=prior["state"],
                    request_sha256=sha256(raw_request).hexdigest(),
                    unchanged_prior_part=deepcopy(prior),
                    original_source_anchor_present=True,
                    retained_limitation_absent_from_core=True,
                )
            )
        require(len(observations) == 1, "one_original_paid_case_required")
        projected, proof = proposal.propose(
            target["original_fact"],
            target["original_candidate"],
            row,
            case,
            inspection["source_bundle"],
            inspection["paid_scope"],
        )
        targets[rid] = dict(
            original_row_id=row["row_id"],
            original_case_sha256=digest(case),
            actual_prior_requests=observations,
            projected_case=projected,
            proof=proof,
        )
    changed_ids = {t["original_row_id"] for t in targets.values()}
    unchanged = {
        key: digest(case) for key, case in cases.items() if key not in changed_ids
    }
    require(
        len(changed_ids) == 4
        and len(unchanged) == 11
        and digest(source) == original_source_pin,
        "candidate_scope_changed",
    )
    excluded = {
        rid: dict(
            origin=t["original_fact"]["origin"],
            original_fact_sha256=digest(t["original_fact"]),
            candidate_sha256=digest(t["original_candidate"]),
            projected=False,
        )
        for rid, t in inspection["all_paper_candidates"].items()
        if rid not in targets
    }
    require(
        set(excluded) == {"r5", "r6", "r7"}
        and {rid: v["origin"] for rid, v in excluded.items()}
        == {"r5": "computed", "r6": "computed", "r7": "cited"},
        "nonexperimental_scope_changed",
    )
    require(
        fingerprint(root) == before and cache_state(root) == cache, "production_changed"
    )
    result = dict(
        schema="aps-relative-pressure-review-preview/1",
        runtime_release=RELEASE,
        source_inspection_sha256=INSPECTION,
        source_inventory_sha256=INVENTORY,
        sheet_sha256=SHEET,
        original_audit_input_sha256=original_source_pin,
        module_sha256=sha256(module_path.read_bytes()).hexdigest(),
        review_projector_sha256=sha256(Path(review.__file__).read_bytes()).hexdigest(),
        protected_state_sha256=digest(before),
        source_proposals=targets,
        unchanged_case_sha256=unchanged,
        excluded_same_paper_candidates=excluded,
        prior_negative_and_retired_evidence_preserved=True,
        original_candidate_identities_preserved=True,
        all_four_case_views_require_fresh_review=True,
        provider_calls=0,
        dispatch_authorized=False,
        production_integrated=False,
        native_compatibility_verified=False,
        new_sheet_created=False,
        source_review_complete=False,
        scientific_acceptance=False,
        published=False,
        cache_journal_unchanged=True,
    )
    path = (
        root
        / "reports"
        / ("aps-relative-pressure-review-preview-" + digest(result) + ".json")
    )
    save(root, path, result)
    path.chmod(0o600)
    return dict(
        report_path=str(path),
        report_sha256=digest(result),
        projected_cases=4,
        unchanged_cases=11,
        provider_calls=0,
    )
