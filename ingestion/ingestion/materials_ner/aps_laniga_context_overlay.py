"""Replay two original windows and add a source-scope question, never a verdict."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from .aps_capacity import capacity_write
from .aps_control import read_object
from .aps_pressure_suffix_overlay import checked
from .aps_relative_pressure_overlay import historical_source
from .contract import canonical, digest

SCHEMA = "aps-laniga-criterion-context-overlay-capsule/1"
PROOF = "aps-laniga-criterion-context-overlay-source/1"
FIELD = "laniga_criterion_context_overlay"
ROW = "4e8dbf37ed2cd6b64d2228a5ed5f702913058e4564463d75b72429b908944e6b"
DOI = "10.1103/cbbg-r8ns"
BLOCKS = ("main:b00039", "main:b00044", "main:b00046")
PREVIEW = "dbb4981b6a5cfe05e5b8285b8ddc7bc7b66436d5a5068bb2eb42742cba53a73f"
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
        raise ValueError("aps_laniga_overlay_" + reason)


def compiler_identity():
    folder = Path(__file__).parent
    return {
        n: sha256((folder / n).read_bytes()).hexdigest()
        for n in (
            "aps_laniga_context_overlay.py",
            "aps_relative_pressure_overlay.py",
            "aps_relative_pressure_review.py",
            "aps_candidate_repair.py",
            "aps_partial_audit.py",
            "aps_review.py",
            "aps_ner.py",
            "aps_ner_source.py",
            "core_tc.py",
            "contract.py",
        )
    }


def extend(case, bundle, scope):
    require(
        case["row_id"] == ROW
        and case["doi"] == DOI
        and case["core_to_verify"]["criterion"]
        == {"criterion": "unspecified", "criterion_raw": None, "parameters": []}
        and case["core_to_verify"]["tc"]["approximate"] is True
        and case["core_to_verify"]["tc"]["value"] == 1.98
        and case["core_to_verify"]["pressure"]["regime"] == "explicit_ambient",
        "ambient_candidate_changed",
    )
    blocks = {b["id"]: b for b in bundle["blocks"]}
    require(
        len(blocks) == len(bundle["blocks"])
        and not set(BLOCKS).intersection(b["id"] for b in case["original_context"]),
        "source_gap_required",
    )
    ranges = {}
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
            "original_paid_range_changed",
        )
        ranges[identity] = dict(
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
        "criterion_scope_changed",
    )
    projected = deepcopy(case)
    projected["original_context"] += [deepcopy(blocks[k]) for k in BLOCKS]
    projected["source_scope_question"] = QUESTION
    proof = dict(
        schema="aps-laniga-criterion-context-proposal/1",
        original_case_sha256=digest(case),
        proposed_case_sha256=digest(projected),
        original_paid_scope_sha256=digest(scope),
        bundle_sha256=digest(bundle),
        source_ranges=ranges,
        candidate_fields_changed=False,
        definition_applied_to_ambient_candidate=False,
        applicability_resolved=False,
        original_verdict_reusable=False,
        dispatch_authorized=False,
        scientific_acceptance=False,
        published=False,
    )
    return projected, proof


def validate_history(parent, originals, sheet, source, inventory):
    require(
        parent["doi"] == DOI
        and len(originals) == 2
        and not originals[1]["records"]
        and {c["result_id"] for c in originals[0]["records"]} == {"r1", "r2"},
        "two_original_windows_required",
    )
    require(
        sheet["batch_id"] == source["batch_id"] == inventory["batch_id"] == parent["batch_id"]
        and digest(sheet) == source["sheet_sha256"] == inventory["sheet_sha256"]
        and digest(source) == inventory["source_input_sha256"]
        and sheet["review_context_policy"] == "aps-source-review-context/4",
        "historical_identity",
    )
    rows = [r for r in sheet["rows"] if r["row_id"] == ROW]
    cases = [c for c in source["cases"] if c["row_id"] == ROW]
    parts = [p for p in inventory["chunks"] if ROW in p["row_ids"]]
    require(len(rows) == len(cases) == len(parts) == 1, "historical_row_required")
    row, case, part = rows[0], cases[0], parts[0]
    candidate = next(c for c in originals[0]["records"] if c["result_id"] == "r1")
    require(
        row["doi"] == DOI
        and row["result_id"] == "r1"
        and row["window"] == 0
        and row["candidate_sha256"] == digest(candidate)
        and row["packet_sha256"] == digest(parent)
        and row["capture_id"] == parent["capture_id"]
        and row["bundle_sha256"] == parent["bundle_sha256"]
        and row["member_sha256"] == parent["member"]["sha256"]
        and row["source_result_sha256"] == candidate["source_result_sha256"],
        "candidate_history_changed",
    )
    require(
        part["state"] == "retired"
        and not part.get("verified_records")
        and part.get("retirement_sha256")
        and part.get("binding_failures")
        and len(part["row_ids"]) == len(part["unaccepted_original_records"]) == 2,
        "whole_retirement_required",
    )
    require(
        {v["row_id"] for v in part["unaccepted_original_records"]} == set(part["row_ids"])
        and any(f["row_id"] != ROW and f["unknown_evidence_ids"] for f in part["binding_failures"]),
        "foreign_failure_must_remain",
    )
    return dict(
        row=deepcopy(row),
        case=deepcopy(case),
        original_part=deepcopy(part),
        prior_verified_verdict=None,
        prior_verdict_reusable=False,
    )


def overlay_compilations(originals, proof):
    require(len(originals) == 2 and not originals[1]["records"], "no_target_window_required")
    copies = deepcopy(originals)
    matches = [c for c in copies[0]["records"] if c["result_id"] == "r1"]
    require(
        len(matches) == 1 and not any(FIELD in c for w in originals for c in w["records"]),
        "plain_candidate_required",
    )
    matches[0][FIELD] = deepcopy(proof)
    stripped = deepcopy(copies)
    for w in stripped:
        for c in w["records"]:
            c.pop(FIELD, None)
    require(stripped == originals, "original_compilations_changed")
    return copies


def derive(root, workdir, parent_path, basis):
    from . import aps_candidate_repair as repair, aps_ner, aps_review as review
    from .aps_ner_source import build_bundle
    from .aps_transfer import read_local_manifest

    root, workdir, parent_path = Path(root).resolve(strict=True), Path(workdir), Path(parent_path)
    require(
        workdir == root / "ner/campaign"
        and parent_path.resolve(strict=True) == parent_path
        and parent_path.is_relative_to(workdir / "papers"),
        "campaign_path",
    )
    parent = read_object(parent_path)
    require(
        parent_path.name == "packet-" + digest(parent) + ".json"
        and parent["total_windows"] == len(parent["attempts"]) == 2
        and parent["doi"] == DOI
        and parent["synthetic_only"] is False
        and parent["state"] == "awaiting_source_review"
        and not parent.get("offline_repair")
        and not parent.get("offline_addition"),
        "plain_two_window_parent_required",
    )
    entries = [
        e
        for e in read_local_manifest(root, parent["batch_id"])["entries"]
        if e["doi"] == DOI and e["capture_id"] == parent["capture_id"]
    ]
    require(
        len(entries) == 1
        and entries[0]["sha256"] == parent["bag_sha256"]
        and parent["member"] in entries[0]["members"],
        "original_capture_changed",
    )
    bundle = build_bundle(root, entries[0], parent["member"])
    require(
        digest(bundle.model_dump()) == parent["bundle_sha256"]
        and read_object(workdir / "bundles" / (parent["bundle_sha256"] + ".json"))
        == bundle.model_dump(),
        "original_bundle_changed",
    )
    originals, outputs, scopes = [], [], []
    for attempt in parent["attempts"]:
        original, output, scope = repair._sources(workdir, attempt, parent["bundle_sha256"])
        require(
            aps_ner.compile_candidates(canonical(output), bundle, scope) == original,
            "original_compilation_changed",
        )
        originals.append(original)
        outputs.append(output)
        scopes.append(scope)
    review._verify_window_coverage(bundle, parent, scopes)
    report, sheet, source, inventory = historical_source(root, basis)
    history = validate_history(parent, originals, sheet, source, inventory)
    projected, view_proof = extend(history["case"], bundle.model_dump(), scopes[0])
    preview = read_object(
        root / "reports" / ("aps-laniga-retired-review-preview-" + PREVIEW + ".json")
    )
    require(
        digest(preview) == PREVIEW
        and preview["proposed_case"] == projected
        and preview["context_proof"] == view_proof,
        "source_proposal_changed",
    )
    index = next(i for i, c in enumerate(originals[0]["records"]) if c["result_id"] == "r1")
    candidate, fact = originals[0]["records"][index], outputs[0]["results"][index]
    require(digest(fact) == candidate["source_result_sha256"], "provider_fact_changed")
    proof = dict(
        schema=PROOF,
        parent_packet_sha256=digest(parent),
        parent_candidate_sha256=digest(candidate),
        original_fact_sha256=digest(fact),
        source_inventory_sha256=report["source_inventory_sha256"],
        historical_basis=deepcopy(basis),
        history=history,
        view_proof=view_proof,
        context_blocks=deepcopy(projected["original_context"][-3:]),
        source_scope_question=QUESTION,
        new_source_review_required=True,
        historical_verdict_reused_as_new=False,
        scientific_acceptance=False,
    )
    return parent, overlay_compilations(originals, proof), proof


def attach_row(candidate, record, packet, context_version):
    proof = candidate[FIELD]
    original = {k: v for k, v in candidate.items() if k != FIELD}
    require(
        packet.get("offline_repair")
        and context_version == 4
        and proof["schema"] == PROOF
        and proof["parent_candidate_sha256"] == digest(original)
        and proof["original_fact_sha256"] == candidate["source_result_sha256"]
        and record["candidate_sha256"] == digest(candidate)
        and record["core"] == proof["history"]["row"]["core"]
        and record["evidence"] == proof["history"]["row"]["evidence"]
        and proof["new_source_review_required"] is True
        and proof["historical_verdict_reused_as_new"] is False
        and proof["scientific_acceptance"] is False,
        "unverified_review_projection",
    )
    record[FIELD] = deepcopy(proof)


def attach_context(case, row, blocks, policy):
    proof = row[FIELD]
    prior = {**deepcopy(case), "row_id": ROW}
    require(
        policy == "aps-source-review-context/4"
        and proof["schema"] == PROOF
        and case["row_id"] == row["row_id"]
        and case["row_id"] != ROW
        and prior == proof["history"]["case"]
        and digest(prior) == proof["view_proof"]["original_case_sha256"]
        and proof["source_scope_question"] == QUESTION
        and proof["history"]["prior_verified_verdict"] is None
        and proof["history"]["prior_verdict_reusable"] is False,
        "original_case_projection_changed",
    )
    available = {b["id"]: b for b in blocks}
    extra = proof["context_blocks"]
    require(
        [b["id"] for b in extra] == list(BLOCKS)
        and all(available[b["id"]] == b for b in extra)
        and not set(BLOCKS).intersection(b["id"] for b in case["original_context"]),
        "replayed_context_changed",
    )
    result = deepcopy(case)
    result["original_context"] += deepcopy(extra)
    result["source_scope_question"] = QUESTION
    require(
        digest({**result, "row_id": ROW}) == proof["view_proof"]["proposed_case_sha256"],
        "projected_case_changed",
    )
    return result


def capsule_for(root, path, parent, compilations, proof, basis):
    return dict(
        schema=SCHEMA,
        parent_packet_path=str(path.relative_to(root)),
        parent_packet_sha256=digest(parent),
        historical_audit_basis=deepcopy(basis),
        proof=proof,
        windows={str(i): digest(c) for i, c in enumerate(compilations)},
        compiler=compiler_identity(),
        new_source_review_required=True,
        scientific_acceptance=False,
        published=False,
    )


def packet_for(parent, pin, compilations):
    require(
        len(compilations) == parent["total_windows"] == len(parent["attempts"]) == 2,
        "packet_window_coverage_changed",
    )
    result = deepcopy(parent)
    result["offline_repair"] = pin
    for i, c in enumerate(compilations):
        result["attempts"][i]["candidates_sha256"] = digest(c)
    return result


def build_packet(root, workdir, parent_path, *, historical_basis):
    root, workdir, parent_path = Path(root), Path(workdir), Path(parent_path)
    parent, compilations, proof = derive(root, workdir, parent_path, historical_basis)
    capsule = capsule_for(root, parent_path, parent, compilations, proof, historical_basis)
    pin = digest(capsule)
    folder = workdir / "repairs" / pin
    capacity_write(root, folder / "repair.json", canonical(capsule).encode())
    for i, c in enumerate(compilations):
        capacity_write(root, folder / f"candidates-{i}.json", canonical(c).encode())
    packet = packet_for(parent, pin, compilations)
    path = parent_path.parent / ("packet-" + digest(packet) + ".json")
    capacity_write(root, path, canonical(packet).encode())
    verify_packet(root, workdir, path, packet)
    return path


def verify_packet(root, workdir, path, packet):
    root, workdir, path = Path(root), Path(workdir), Path(path)
    require(
        workdir == root / "ner/campaign"
        and path.resolve(strict=True) == path
        and path.is_relative_to(workdir / "papers"),
        "packet_path",
    )
    pin = packet.get("offline_repair")
    require(
        isinstance(pin, str) and len(pin) == 64 and all(c in "0123456789abcdef" for c in pin),
        "capsule_pin",
    )
    folder = workdir / "repairs" / pin
    capsule = read_object(checked(root, str((folder / "repair.json").relative_to(root))))
    require(
        digest(capsule) == pin
        and capsule.get("schema") == SCHEMA
        and capsule.get("compiler") == compiler_identity(),
        "capsule_changed",
    )
    parent_path = checked(root, capsule["parent_packet_path"])
    require(parent_path != path and parent_path.parent == path.parent, "parent_scope")
    parent, compilations, proof = derive(
        root, workdir, parent_path, capsule["historical_audit_basis"]
    )
    require(
        capsule
        == capsule_for(
            root, parent_path, parent, compilations, proof, capsule["historical_audit_basis"]
        ),
        "capsule_semantics_changed",
    )
    result = {}
    for i, c in enumerate(compilations):
        candidate_path = checked(root, str((folder / f"candidates-{i}.json").relative_to(root)))
        require(read_object(candidate_path) == c, "candidates_changed")
        result[i] = (candidate_path, c)
    require(
        packet == packet_for(parent, pin, compilations)
        and path.name == "packet-" + digest(packet) + ".json",
        "packet_changed",
    )
    return result
