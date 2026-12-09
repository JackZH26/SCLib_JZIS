"""Bind the retained WN context and scoped-review proof to a new candidate.

Old provider Facts, packets and decisions are immutable. Candidate construction
does not confer acceptance or permit another payment for the same observation.
"""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from . import aps_wn_source_overlay as base
from . import aps_wn_scoped_review_reuse as subset
from .aps_capacity import capacity_write
from .aps_control import read_object
from .contract import canonical, digest

SCHEMA = "aps-wn-reviewed-context-overlay-capsule/1"
FIELD = "wn_reviewed_context_overlay"
SCOPE_REPORT = "2f638f577337aa9c830b9c582c86396f6203ecf8f6e577c2066b086aae02d402"
SCOPE_MODULE = "90cd6fd699200dd826f2d1b4f8b02e5c96d7286888ee3efa023e1cd109e3edc1"
SUBSET_REPORT = "11427bf947b9bcefb6d8bbdbc03725315d3bf1fbb094abd2bb089252c2d61078"
SUBSET = "d77502b68bb8330dc8164e90f6ea14205b55a0afcb049e8b6d2a46254a12022e"
o = base.o


def require(ok, reason):
    if not ok:
        raise ValueError("aps_wn_reviewed_overlay_" + reason)


def compiler_identity():
    import aps_ner_wn_review_scope as scope

    folder = Path(__file__).parent
    names = (
        "aps_wn_reviewed_overlay.py",
        "aps_wn_scoped_review_reuse.py",
        "aps_wn_scoped_case_audit.py",
        "evidence_policy.py",
    )
    return {
        **base.compiler_identity(),
        **{n: sha256((folder / n).read_bytes()).hexdigest() for n in names},
        "scripts/aps_ner_wn_review_scope.py": sha256(Path(scope.__file__).read_bytes()).hexdigest(),
    }


def retained_context(root):
    import aps_ner_wn_review_scope as scope

    require(
        sha256(Path(scope.__file__).read_bytes()).hexdigest() == SCOPE_MODULE,
        "context_builder_changed",
    )
    scope_report = read_object(
        o.checked(root, "reports/aps-wn-review-scope-" + SCOPE_REPORT + ".json")
    )
    subset_report = read_object(
        o.checked(root, "reports/aps-wn-scoped-review-reuse-" + SUBSET_REPORT + ".json")
    )
    require(
        digest(scope_report) == SCOPE_REPORT and digest(subset_report) == SUBSET_REPORT,
        "retained_report_changed",
    )
    inspection, projection, source, paid = scope.inputs(root)
    proposal = scope.proposal(inspection, projection, source, paid)
    require(
        proposal == scope_report["proposal"] and digest(proposal) == subset.PROPOSAL,
        "source_context_changed",
    )
    values = inspection, source, paid, proposal
    proof = subset.prove(*values)
    subset.verify(values, proof)
    require(proof == subset_report["proof"] and digest(proof) == SUBSET, "retained_subset_changed")
    return inspection, proposal, proof


def project(inspection, projection, proposal, proof):
    require(
        digest(proposal) == subset.PROPOSAL and digest(proof) == SUBSET,
        "fixed_reviewed_context_required",
    )
    compilations, old_proof = base.project(inspection, projection)
    target = next(c for c in compilations[1]["records"] if c["result_id"] == "r2")
    del target[base.FIELD]
    metadata = dict(
        schema=SCHEMA,
        parent_source_overlay=old_proof,
        source_context_proposal_sha256=subset.PROPOSAL,
        source_context_graph_sha256=proposal["graph_sha256"],
        reviewed_subset_proof_sha256=SUBSET,
        original_source_result_sha256=o.FACTS["1:r2"],
        original_target_row_id=o.TARGET,
        original_paid_peer_row_id=o.PEER,
        original_paid_window=1,
        additional_source_window=0,
        original_paid_jobs=list(o.JOBS),
        original_paid_scope_sha256=list(o.SCOPES),
        provider_fact_rewritten=False,
        paid_scope_expanded=False,
        old_verdict_reused=False,
        new_payment_authorized=False,
        source_identity_merged=False,
        scientific_acceptance=False,
    )
    target.update(graph=deepcopy(proposal["graph"]), validation=deepcopy(proposal["validation"]))
    target[FIELD] = metadata
    require(base.held.parent.core(target["graph"]) == proposal["core"], "core_changed")
    return compilations, metadata


def derive(root, workdir, parent_path):
    parent, _, _ = base.derive(root, workdir, parent_path)
    inspection, projection = base.retained_projection(root)
    actual, proposal, proof = retained_context(root)
    require(actual == inspection, "different_original_source")
    compilations, metadata = project(inspection, projection, proposal, proof)
    return parent, compilations, metadata


def capsule_for(root, path, parent, compilations, metadata):
    return dict(
        schema=SCHEMA,
        parent_packet_path=str(path.relative_to(root)),
        parent_packet_sha256=digest(parent),
        compiler=compiler_identity(),
        original_paid_jobs=list(o.JOBS),
        original_paid_scope_sha256=list(o.SCOPES),
        candidates_sha256=[digest(c) for c in compilations],
        projection=deepcopy(metadata),
        new_source_review_required=True,
        same_observation_payment_denied=True,
        historical_verdict_reused=False,
        scientific_acceptance=False,
        published=False,
    )


def build_packet(root, workdir, parent_path):
    root, workdir, parent_path = Path(root), Path(workdir), Path(parent_path)
    parent, compilations, metadata = derive(root, workdir, parent_path)
    capsule = capsule_for(root, parent_path, parent, compilations, metadata)
    folder = workdir / "repairs" / digest(capsule)
    capacity_write(root, folder / "repair.json", canonical(capsule).encode())
    for i, compilation in enumerate(compilations):
        capacity_write(root, folder / f"candidates-{i}.json", canonical(compilation).encode())
    packet = base.packet_for(parent, digest(capsule), compilations)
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
    parent, compilations, metadata = derive(root, workdir, parent_path)
    require(
        capsule == capsule_for(root, parent_path, parent, compilations, metadata),
        "capsule_semantics_changed",
    )
    found = {}
    for i, compilation in enumerate(compilations):
        p = o.checked(root, folder / f"candidates-{i}.json")
        require(read_object(p) == compilation, "retained_compilation_changed")
        found[i] = (p, compilation)
    require(
        packet == base.packet_for(parent, pin, compilations)
        and read_object(path) == packet
        and path.name == "packet-" + digest(packet) + ".json",
        "packet_changed",
    )
    return found


def attach_row(candidate, record, packet, context_version):
    metadata = candidate[FIELD]
    require(
        context_version == 4
        and packet.get("offline_repair")
        and metadata["schema"] == SCHEMA
        and metadata["reviewed_subset_proof_sha256"] == SUBSET
        and metadata["source_context_proposal_sha256"] == subset.PROPOSAL,
        "review_contract_changed",
    )
    require(
        record["core"] == base.held.parent.core(candidate["graph"])
        and digest(candidate["graph"]) == metadata["source_context_graph_sha256"]
        and record["source_result_sha256"]
        == metadata["original_source_result_sha256"]
        == o.FACTS["1:r2"],
        "candidate_binding_changed",
    )
    record[FIELD] = deepcopy(metadata)


def case_contract(metadata):
    require(
        metadata["schema"] == SCHEMA
        and metadata["reviewed_subset_proof_sha256"] == SUBSET
        and metadata["source_context_proposal_sha256"] == subset.PROPOSAL,
        "case_proof_changed",
    )
    return dict(
        schema=SCHEMA,
        proposal_sha256=subset.PROPOSAL,
        subset_proof_sha256=SUBSET,
        original_source_result_sha256=o.FACTS["1:r2"],
        original_paid_window=1,
        additional_source_window=0,
        original_paid_jobs=list(o.JOBS),
        original_paid_scope_sha256=list(o.SCOPES),
        paid_scope_expanded=False,
        old_verdict_reused=False,
        source_identity_merged=False,
        new_payment_authorized=False,
        review_scope="Explicitly derived subset of a retained model-assisted source review; no new provider response, independent vote, or independent measurement identity.",
    )


def attach_case(case, row):
    require(
        case["row_id"] == row["row_id"] and case["core_to_verify"] == row["core"],
        "case_binding_changed",
    )
    case[FIELD] = case_contract(row[FIELD])
