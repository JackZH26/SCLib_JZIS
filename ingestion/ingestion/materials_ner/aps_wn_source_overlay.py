"""Source-bound WN graph revision; original provider Facts and verdicts remain.

The revised candidate is only eligible for review. Paid review of this retained
observation is denied before reservation, including changed row/policy labels.
"""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from . import aps_wn_unresolved_sample as withdrawn
from .aps_capacity import capacity_write
from .aps_control import read_object
from .contract import canonical, digest

SCHEMA = "aps-wn-cross-window-source-overlay-capsule/1"
FIELD = "wn_cross_window_source_overlay"
PROJECTION_REPORT = "d3ded00da164d5e33b1603b04100ca88efe2ebec5db8852d45e89a80218941ef"
PROJECTION = "3be869a20ddd26821fc405b7a69842a094f2d47bda915130aa9f93ad886d6d2f"
MEMBER = "de618661180868b83329bf88c2e09f2b87a268f4f437ffce64ea9f369e967b51"
held = withdrawn.held
o = held.o


def require(ok, reason):
    if not ok:
        raise ValueError("aps_wn_overlay_" + reason)


def compiler_identity():
    folder = Path(__file__).parent
    names = (
        "aps_wn_source_overlay.py",
        "aps_wn_unresolved_sample.py",
        "aps_wn_packet_history_route.py",
        "aps_wn_paid_peer_guard.py",
        "aps_wn_field_evidence.py",
        "aps_wn_cross_window_graph.py",
        "aps_wn_cross_window_ownership.py",
        "aps_e59_history_route.py",
        "aps_candidate_repair.py",
        "aps_review.py",
        "aps_ner_audit.py",
        "aps_ner.py",
        "aps_ner_source.py",
        "core_tc.py",
        "contract.py",
        "validation.py",
    )
    return {n: sha256((folder / n).read_bytes()).hexdigest() for n in names}


def retained_projection(root):
    report, inspection = withdrawn.retained_inputs(root)
    saved = read_object(
        o.checked(root, "reports/aps-wn-unresolved-sample-" + PROJECTION_REPORT + ".json")
    )
    require(digest(saved) == PROJECTION_REPORT, "withdrawal_report_changed")
    projection = withdrawn.project(report, inspection)
    require(
        projection == saved["projection"] and digest(projection) == PROJECTION,
        "withdrawal_projection_changed",
    )
    return inspection, projection


def project(inspection, projection):
    """Apply only the previously proved target graph and its separate provenance."""
    require(
        digest(inspection) == o.INSPECTION and digest(projection) == PROJECTION,
        "fixed_sources_required",
    )
    o.validate_windows(inspection)
    original = inspection["all_paper_candidates"]["1:r2"]
    candidate = original["original_candidate"]
    require(
        candidate["status"] == "eligible_for_source_audit"
        and not candidate["holds"]
        and FIELD not in candidate,
        "plain_candidate_required",
    )
    require(
        candidate["source_result_sha256"] == digest(original["original_fact"]) == o.FACTS["1:r2"],
        "original_fact_changed",
    )
    compilations = [deepcopy(w["original_compilation"]) for w in inspection["windows"]]
    target = next(c for c in compilations[1]["records"] if c["result_id"] == "r2")
    proof = dict(
        schema=SCHEMA,
        original_packet_sha256=o.PACKET,
        original_candidate_sha256=digest(candidate),
        original_source_result_sha256=candidate["source_result_sha256"],
        original_provider_fact=deepcopy(original["original_fact"]),
        original_graph_sha256=digest(candidate["graph"]),
        original_validation=deepcopy(candidate["validation"]),
        projection_report_sha256=PROJECTION_REPORT,
        projection_sha256=PROJECTION,
        original_target_row_id=o.TARGET,
        original_paid_window=1,
        additional_source_window=0,
        original_paid_jobs=list(o.JOBS),
        original_paid_scope_sha256=list(o.SCOPES),
        paid_scope_expanded=False,
        provider_fact_rewritten=False,
        old_verdict_reused=False,
        payment_denial=deepcopy(projection["payment_denial"]),
        new_source_review_required=True,
        scientific_acceptance=False,
    )
    target.update(
        graph=deepcopy(projection["graph"]), validation=deepcopy(projection["validation"])
    )
    target[FIELD] = proof
    restored = deepcopy(compilations)
    row = next(c for c in restored[1]["records"] if c["result_id"] == "r2")
    del row[FIELD]
    row["graph"], row["validation"] = (
        deepcopy(candidate["graph"]),
        deepcopy(candidate["validation"]),
    )
    require(
        restored == [w["original_compilation"] for w in inspection["windows"]],
        "unselected_candidate_or_fact_changed",
    )
    require(sum(len(c["records"]) for c in compilations) == 11, "candidate_count_changed")
    return compilations, proof


def derive(root, workdir, parent_path):
    from . import aps_partial_case_audit as partial

    root, workdir, parent_path = Path(root).resolve(strict=True), Path(workdir), Path(parent_path)
    require(
        workdir == root / "ner/campaign" and parent_path.is_relative_to(workdir / "papers"),
        "parent_path",
    )
    parent = read_object(o.checked(root, parent_path))
    require(
        digest(parent) == o.PACKET and parent_path.name == "packet-" + o.PACKET + ".json",
        "original_packet_changed",
    )
    inspection, projection = retained_projection(root)
    require(parent == inspection["original_packet"], "original_packet_binding")
    inputs, graph_report, paid_report, resolution = held.retained_inputs(root)
    # New-runtime replay includes exact old extraction, audit request/HTTP/fee,
    # full final, and the separate original partial resolution.
    actual = held.paid.replay(root)
    require(actual["denial"] == paid_report["denial"], "actual_paid_peer_changed")
    require(
        partial.resolution_record(
            root, root / resolution["sheet_path"], root / resolution["response_path"]
        )
        == resolution,
        "actual_partial_history_changed",
    )
    proposal = o.propose(inspection, inputs[2], inputs[3])
    held.parent.verify_capsule(
        inspection, inputs[2], inputs[3], proposal, resolution, graph_report["capsule"]
    )
    envelope = read_object(
        o.checked(root, "reports/aps-wn-packet-history-" + withdrawn.PARENT_REPORT + ".json")
    )
    held.verify(inputs, graph_report, paid_report, resolution, envelope["envelope"])
    withdrawn.verify(envelope, inspection, projection)
    compilations, proof = project(inspection, projection)
    return parent, compilations, proof


def capsule_for(root, path, parent, compilations, proof):
    return dict(
        schema=SCHEMA,
        parent_packet_path=str(path.relative_to(root)),
        parent_packet_sha256=digest(parent),
        compiler=compiler_identity(),
        original_paid_scope_sha256=list(o.SCOPES),
        original_paid_jobs=list(o.JOBS),
        candidates_sha256=[digest(c) for c in compilations],
        projection=deepcopy(proof),
        new_source_review_required=True,
        same_observation_payment_denied=True,
        historical_verdict_reused=False,
        scientific_acceptance=False,
        published=False,
    )


def packet_for(parent, pin, compilations):
    packet = deepcopy(parent)
    packet["offline_repair"] = pin
    for attempt, compilation in zip(packet["attempts"], compilations, strict=True):
        attempt["candidates_sha256"] = digest(compilation)
    return packet


def build_packet(root, workdir, parent_path):
    root, workdir, parent_path = Path(root), Path(workdir), Path(parent_path)
    parent, compilations, proof = derive(root, workdir, parent_path)
    capsule = capsule_for(root, parent_path, parent, compilations, proof)
    folder = workdir / "repairs" / digest(capsule)
    capacity_write(root, folder / "repair.json", canonical(capsule).encode())
    for i, compilation in enumerate(compilations):
        capacity_write(root, folder / f"candidates-{i}.json", canonical(compilation).encode())
    packet = packet_for(parent, digest(capsule), compilations)
    path = parent_path.parent / ("packet-" + digest(packet) + ".json")
    capacity_write(root, path, canonical(packet).encode())
    return path


def verify_packet(root, workdir, path, packet):
    root, workdir, path = Path(root), Path(workdir), Path(path)
    require(
        workdir == root / "ner/campaign"
        and path.is_relative_to(workdir / "papers")
        and o.checked(root, path) == path,
        "packet_path",
    )
    pin = packet.get("offline_repair")
    require(
        isinstance(pin, str) and len(pin) == 64 and all(c in "0123456789abcdef" for c in pin),
        "capsule_pin",
    )
    folder = workdir / "repairs" / pin
    capsule = read_object(o.checked(root, folder / "repair.json"))
    require(
        digest(capsule) == pin
        and capsule.get("schema") == SCHEMA
        and capsule.get("compiler") == compiler_identity(),
        "capsule_identity_changed",
    )
    parent_path = o.checked(root, capsule["parent_packet_path"])
    require(parent_path != path and parent_path.parent == path.parent, "parent_scope")
    parent, compilations, proof = derive(root, workdir, parent_path)
    require(
        capsule == capsule_for(root, parent_path, parent, compilations, proof),
        "capsule_semantics_changed",
    )
    found = {}
    for i, compilation in enumerate(compilations):
        p = o.checked(root, folder / f"candidates-{i}.json")
        require(read_object(p) == compilation, "retained_compilation_changed")
        found[i] = (p, compilation)
    require(
        packet == packet_for(parent, pin, compilations)
        and read_object(path) == packet
        and path.name == "packet-" + digest(packet) + ".json",
        "packet_changed",
    )
    return found


def attach_row(candidate, record, packet, context_version):
    proof = candidate[FIELD]
    require(
        context_version == 4 and packet.get("offline_repair") and proof["schema"] == SCHEMA,
        "review_context_changed",
    )
    require(
        record["core"] == held.parent.core(candidate["graph"])
        and record["source_result_sha256"]
        == proof["original_source_result_sha256"]
        == o.FACTS["1:r2"],
        "original_fact_binding_changed",
    )
    require(
        proof["projection_sha256"] == PROJECTION
        and proof["old_verdict_reused"] is False
        and proof["paid_scope_expanded"] is False,
        "source_proof_changed",
    )
    record[FIELD] = deepcopy(proof)


def attach_case(case, row):
    proof = row[FIELD]
    require(
        case["row_id"] == row["row_id"]
        and case["core_to_verify"] == row["core"]
        and proof["schema"] == SCHEMA,
        "case_binding_changed",
    )
    case[FIELD] = dict(
        original_source_result_sha256=proof["original_source_result_sha256"],
        original_paid_window=1,
        additional_source_window=0,
        original_paid_jobs=list(o.JOBS),
        original_paid_scope_sha256=list(o.SCOPES),
        paid_scope_expanded=False,
        old_verdict_reused=False,
        new_source_review_required=True,
        new_payment_authorized=False,
    )


def deny_protected_dispatch(audit_input, chunk):
    """Finite source hold before any request file, budget reserve or provider.

    Changed/unknown cases on this source need separate scientific admission. Other
    papers retain the existing admission path; this is not a global dedup proof.
    """
    originals = {c.get("row_id"): c for c in audit_input.get("cases", [])}

    def protected(case):
        return case.get("doi") == o.DOI or case.get("member_sha256") == MEMBER or FIELD in case

    for case in chunk.get("cases", []):
        if protected(case) or protected(originals.get(case.get("row_id"), {})):
            raise ValueError("aps_wn_overlay_protected_source_new_payment_denied")
