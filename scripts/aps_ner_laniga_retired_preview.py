"""Inspect the old row binding and retain a genuine criterion-scope review gap."""

from copy import deepcopy
from hashlib import sha256
import importlib.util
from pathlib import Path

RELEASE = "387017535042ce7d49afbccdb1688350caabb90ae22cdb51e9e4e788049fc939"
INSPECTION = "c850ed2e8b2cd95e5764afbb34d8a1b20cca0eb7b6589f40f9e63619dd1665ce"
ROW = "4e8dbf37ed2cd6b64d2228a5ed5f702913058e4564463d75b72429b908944e6b"
BLOCKS = ("main:b00039", "main:b00044", "main:b00046")
QUESTION = (
    "Verify whether the explicit 90%-of-normal-state-resistance Tc definition in the "
    "high-pressure phase-diagram passage also applies to this ambient-pressure Figure 1(c) "
    "candidate. Preserve the distinction from the upper-critical-field definition. "
    "Do not transplant a definition across measurements without source support. "
    "The original candidate fields remain unchanged; use indeterminate if applicability "
    "cannot be resolved. A prior response is not supplied as a verdict to follow."
)


def require(ok, reason):
    if not ok:
        raise ValueError("aps_laniga_preview_" + reason)


def extend_case(case, bundle, scope):
    from ingestion.materials_ner.contract import digest

    require(
        case["row_id"] == ROW
        and case["doi"] == "10.1103/cbbg-r8ns"
        and case["core_to_verify"]["criterion"]["criterion"] == "unspecified"
        and case["core_to_verify"]["criterion"]["criterion_raw"] is None
        and case["core_to_verify"]["tc"]["approximate"] is True
        and case["core_to_verify"]["tc"]["value"] == 1.98
        and case["core_to_verify"]["pressure"]["regime"] == "explicit_ambient",
        "original_ambient_case_required",
    )
    blocks = {b["id"]: b for b in bundle["blocks"]}
    old_ids = {b["id"] for b in case["original_context"]}
    require(not old_ids.intersection(BLOCKS), "new_context_must_be_materially_new")
    bindings = {}
    for identity in BLOCKS:
        block = blocks[identity]
        require(
            sha256(block["text"].encode()).hexdigest() == block["sha256"]
            and any(
                p["block_id"] == identity
                and p["start_char"] == 0
                and p["end_char"] == len(block["text"])
                for p in scope["passages"]
            ),
            "new_context_outside_original_paid_scope",
        )
        bindings[identity] = dict(
            block_id=identity,
            block_sha256=block["sha256"],
            start_char=0,
            end_char=len(block["text"]),
            text=block["text"],
            locator=block["locator"],
        )
    require(
        "upper critical field" in blocks[BLOCKS[0]]["text"]
        and "phase diagram" in blocks[BLOCKS[1]]["text"]
        and "high-pressure phase diagram" in blocks[BLOCKS[2]]["text"]
        and "TC is defined as the temperature where resistance drops to 90% of the normal-state value."
        in blocks[BLOCKS[2]]["text"],
        "criterion_scope_source_changed",
    )
    projected = deepcopy(case)
    projected["original_context"] += [deepcopy(blocks[k]) for k in BLOCKS]
    projected["source_scope_question"] = QUESTION
    return projected, dict(
        schema="aps-laniga-criterion-context-proposal/1",
        original_case_sha256=digest(case),
        proposed_case_sha256=digest(projected),
        original_paid_scope_sha256=digest(scope),
        bundle_sha256=digest(bundle),
        source_ranges=bindings,
        candidate_fields_changed=False,
        definition_applied_to_ambient_candidate=False,
        applicability_resolved=False,
        original_verdict_reusable=False,
        dispatch_authorized=False,
        scientific_acceptance=False,
        published=False,
    )


def preview(root):
    from aps_ner_vp_repair_stage import require_guard, runtime_pin, fingerprint, save
    from aps_ner_around_source_compatibility import cache_state
    from ingestion.materials_ner.aps_control import read_object
    from ingestion.materials_ner.contract import digest
    from ingestion.materials_ner import aps_ner_audit as audit
    from ingestion.materials_ner import aps_review as review
    from ingestion.materials_ner.aps_transfer import read_local_manifest

    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(RELEASE)
    before, cache = fingerprint(root), cache_state(root)
    require(
        Path(before["active_release"]).name == RELEASE
        and before["status"]["phase_papers"] == 500
        and before["status"]["state"] == "awaiting_incomplete_source_resolution",
        "production_changed",
    )
    source = read_object(
        root
        / "reports"
        / ("aps-laniga-retired-source-inspection-" + INSPECTION + ".json")
    )
    require(
        digest(source) == INSPECTION
        and source["protected_state_sha256"] == digest(before),
        "inspection_changed",
    )
    module_path = (
        Path(__file__).resolve().parents[1]
        / "ingestion/ingestion/materials_ner/aps_retired_row_diagnostic.py"
    )
    spec = importlib.util.spec_from_file_location(
        "ingestion.materials_ner._retired_row_preview", module_path
    )
    diagnostic = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(diagnostic)
    directory = root / "ner/campaign/attempts" / source["retired_job_id"]
    body = read_object(directory / "request.json")
    require(digest(body) == source["retained_request_body_sha256"], "request_changed")
    raw, http = audit.retained_return(directory, body)
    require(
        raw == source["retained_response"] and http == source["http_receipt"],
        "response_changed",
    )
    result = diagnostic.diagnose(
        raw,
        source["retired_chunk"],
        source["original_retired_part"]["binding_failures"],
    )
    local = next(r for r in result["rows"] if r["row_id"] == ROW)
    require(
        local["local_binding_valid"]
        and not local["scientific_verdict_accepted"]
        and len(result["rows"]) == len(result["retained_records"]) == 2,
        "row_diagnostic_changed",
    )
    target = source["all_paper_candidates"]["r1"]
    packet = source["original_packet"]
    entry = next(
        e
        for e in read_local_manifest(root, packet["batch_id"])["entries"]
        if e["doi"] == packet["doi"]
    )
    replayed = review._read_candidates(
        root,
        root / "ner/campaign",
        entry,
        root / target["row"]["packet_path"],
        packet,
        4,
    )
    require(
        next(r for r in replayed if r["row_id"] == ROW) == target["row"],
        "source_core_or_anchors_changed",
    )
    proposed, context_proof = extend_case(
        target["original_case"],
        source["source_bundle"],
        source["windows"][0]["paid_scope"],
    )
    require(
        fingerprint(root) == before and cache_state(root) == cache,
        "protected_state_changed",
    )
    report = dict(
        schema="aps-laniga-retired-review-preview/1",
        source_inspection_sha256=INSPECTION,
        runtime_release=RELEASE,
        protected_state_sha256=digest(before),
        diagnostic=result,
        original_row_id=ROW,
        original_candidate_sha256=target["row"]["candidate_sha256"],
        original_fact_sha256=target["row"]["source_result_sha256"],
        proposed_case=proposed,
        context_proof=context_proof,
        diagnostic_module_sha256=sha256(module_path.read_bytes()).hexdigest(),
        rationale="The row is locally bound within its old paid case, but that case omitted the later criterion-scope passages. Local syntax/binding validation alone does not resolve scientific applicability.",
        original_response_and_retirement_preserved=True,
        prior_verdict_reusable=False,
        provider_calls=0,
        dispatch_authorized=False,
        production_changed=False,
        scientific_verdict_accepted=False,
        scientific_acceptance=False,
        published=False,
    )
    path = (
        root
        / "reports"
        / ("aps-laniga-retired-review-preview-" + digest(report) + ".json")
    )
    save(root, path, report)
    path.chmod(0o600)
    return dict(
        report_path=str(path),
        report_sha256=digest(report),
        local_binding_valid=True,
        scientific_verdict_accepted=False,
        original_verdict_reusable=False,
        provider_calls=0,
    )
