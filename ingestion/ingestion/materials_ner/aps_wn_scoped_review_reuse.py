"""Finite proof of a reviewed WN claim subset, never a new provider verdict.

Only the retained, source-backed context proposal is admitted. This proof keeps
both source rows and the old decision, and cannot authorize payment or acceptance.
It must accompany a future, separately verified candidate and review identity.
"""

from copy import deepcopy
from hashlib import sha256

from . import evidence_policy
from . import aps_wn_source_overlay as overlay
from .contract import digest, parse_extraction

POLICY = "aps-wn-finite-reviewed-claim-subset/1"
PROPOSAL = "8fdd6e2e239a6dbd10016257cbbd1dc4fa4215dfc839c28a077845c813691fda"
SOURCE = "2203c68dd6127745dab7d768e6b14629e5201f2de60b127cd2b1ff1a83dc31aa"
PAID = "38ec40c4a4cafee4028420b49438e1e9fd3809f517bd1258634d77228f85584e"
STAGED_TARGET = "9d5a74e6f16ed129cec055c4dbce614a551aff03740ce2dfebd3dfbfdd898541"
CHECKED = {
    "15ccd2ebbffd298f92266137a8da6f41d401d11f4f83eda105e95fc8d70ae850": ("main:b00019", 1437, 1619),
    "4a47c329a6de9bed50b181f3d86d4d2ac7b52f4b42300d7606ab540088fa8e8f": ("main:b00056", 704, 900),
    "82d9183c764c76f12fbc6c48d7ed91bbf15c29f58704f10355e36137acc18131": ("main:b00056", 215, 444),
}
# Exact source spans already examined in the paid peer review. These witnesses
# establish the shared reported observation, not independent specimen identity.
WITNESSES = {
    "powder_sample": ("samples", "/label", "main:b00056", 365, 444),
    "transport_method": ("protocols", "/method", "main:b00056", 241, 291),
    "method_class": ("protocols", "/method_class", "main:b00056", 241, 291),
    "measurement_context": ("protocols", "/details_raw", "main:b00019", 1520, 1618),
    "measurement_pressure": ("states", "/conditions/0", "main:b00056", 774, 849),
    "pressure_basis": ("states", "/pressure/basis_raw", "main:b00056", 774, 849),
    "tc": ("results", "/quantity", "main:b00056", 774, 849),
    "criterion": ("results", "/definition/criterion", "main:b00056", 774, 849),
    "criterion_raw": ("results", "/definition/criterion_raw", "main:b00056", 774, 849),
    "sample_ownership": ("results", "/sample_id", "main:b00056", 365, 444),
}
o = overlay.o


def require(ok, reason):
    if not ok:
        raise ValueError("aps_wn_scoped_reuse_" + reason)


def shared_core(target, peer):
    """Exact typed-value equality, with one explicitly named withdrawal only."""
    require(isinstance(target, dict) and isinstance(peer, dict), "core_shape")
    require(set(target) == set(peer) and "sample_form" in target, "core_fields_changed")
    require(
        target["sample_form"] == "unresolved" and peer["sample_form"] == "bulk",
        "category_withdrawal_changed",
    )
    names = sorted(set(target) - {"sample_form"})
    require(all(digest(target[k]) == digest(peer[k]) for k in names), "shared_claim_changed")
    return {k: deepcopy(target[k]) for k in names}


def checked_witnesses(inspection, graph, paid):
    blocks = {b["id"]: b for b in inspection["source_bundle"]["blocks"]}
    case, verdict = paid["paid_case"], paid["peer_verdict"]
    require(
        verdict["row_id"] == case["row_id"] == o.PEER
        and verdict["verdict"] == "correct"
        and verdict["source_checked"] is True
        and len(verdict["checked_evidence_ids"]) == len(CHECKED)
        and set(verdict["checked_evidence_ids"]) == set(CHECKED),
        "checked_review_changed",
    )
    for key, (bid, start, end) in CHECKED.items():
        anchor = case["anchors"][key]
        block = blocks[bid]
        require(
            (anchor["block_id"], anchor["start_char"], anchor["end_char"]) == (bid, start, end)
            and anchor["block_sha256"]
            == block["sha256"]
            == sha256(block["text"].encode()).hexdigest()
            and anchor["quote"] == block["text"][start:end]
            and inspection["paid_window_membership"][bid] == [0],
            "checked_anchor_changed",
        )
    witnesses = {}
    for name, (group, field, bid, start, end) in WITNESSES.items():
        matches = [
            q
            for q in graph[group][0]["evidence"]
            if (q["field"], q["block_id"], q["start_char"], q["end_char"])
            == (field, bid, start, end)
        ]
        parents = [key for key, (b, s, e) in CHECKED.items() if b == bid and s <= start < end <= e]
        require(len(matches) == len(parents) == 1, "shared_source_witness_missing")
        require(matches[0]["quote"] == blocks[bid]["text"][start:end], "witness_literal_changed")
        witnesses[name] = dict(
            graph_path=f"/{group}/0{field}",
            evidence=deepcopy(matches[0]),
            block_sha256=blocks[bid]["sha256"],
            checked_peer_anchor_id=parents[0],
            original_paid_window=0,
            original_paid_job=o.JOBS[0],
            original_paid_scope=o.SCOPES[0],
        )
    return witnesses


def prove(inspection, source, paid, proposal, *, policy=POLICY):
    require(policy == POLICY, "unknown_policy")
    target = proposal["core"]
    peer = paid["paid_case"]["core_to_verify"]
    common = shared_core(target, peer)
    graph = proposal["graph"]
    require(parse_extraction(graph).model_dump() == graph, "graph_not_typed")
    require(overlay.held.parent.core(graph) == target, "graph_core_changed")
    sample = graph["samples"][0]
    require(sample["target_kind"] == "unresolved", "graph_withdrawal_changed")
    positive = {**sample, "target_kind": "bulk"}
    before = evidence_policy.required("sample", positive)
    after = evidence_policy.required("sample", sample)
    require(
        "/target_kind" in before
        and "/target_kind" not in after
        and [v for v in before if v != "/target_kind"] == after,
        "withdrawal_adds_positive_claim",
    )
    witnesses = checked_witnesses(inspection, graph, paid)
    old = [c for c in source["cases"] if c["row_id"] == STAGED_TARGET]
    peers = [c for c in source["cases"] if c["row_id"] == o.PEER]
    require(len(old) == len(peers) == 1 and len(source["cases"]) == 15, "case_partition_changed")
    require(
        old[0]["doi"] == peers[0]["doi"] == paid["paid_case"]["doi"] == o.DOI
        and old[0]["member_sha256"]
        == peers[0]["member_sha256"]
        == paid["paid_case"]["member_sha256"]
        == overlay.MEMBER
        and peers[0]["core_to_verify"] == peer
        and peers[0]["anchors"] == paid["paid_case"]["anchors"]
        and old[0]["extraction_field_contract"] == peers[0]["extraction_field_contract"],
        "shared_source_identity_changed",
    )
    # Fixed complete inputs are essential: neither the helper above nor a
    # general monotonicity argument admits another paper, field or core here.
    require(
        digest(inspection) == o.INSPECTION
        and digest(source) == SOURCE
        and digest(paid) == PAID
        and digest(proposal) == PROPOSAL,
        "finite_inputs_changed",
    )
    return dict(
        schema=POLICY,
        provider_generated=False,
        relation="reviewed_claim_subset_with_explicit_category_withdrawal",
        proposal_sha256=PROPOSAL,
        graph_sha256=digest(graph),
        target_core_sha256=digest(target),
        paid_peer_core_sha256=digest(peer),
        source=dict(doi=o.DOI, member_sha256=overlay.MEMBER, inspection_sha256=o.INSPECTION),
        original_target_row_id=o.TARGET,
        staged_parent_row_id=STAGED_TARGET,
        original_paid_peer_row_id=o.PEER,
        source_identity_merged=False,
        independent_measurement_identity_asserted=False,
        shared_core_fields=common,
        shared_core_field_sha256={k: digest(v) for k, v in common.items()},
        shared_source_witnesses=witnesses,
        withdrawal=dict(
            field="sample_form",
            graph_path="/samples/0/target_kind",
            prior_value="bulk",
            target_value="unresolved",
            positive_physical_assertion_added=False,
            target_kind_obligation_before=True,
            target_kind_obligation_after=False,
            evidence_policy_version=evidence_policy.VERSION,
        ),
        originating_review=deepcopy(paid),
        review_scope="Only the exact remaining core assertions checked in the original paid peer review. Unknown/null/empty values keep their existing meaning; no missing condition is inferred. The withdrawn bulk classification is not asserted or independently re-reviewed.",
        retained_limits=[
            "Derived reuse evidence, not a new provider response or independent expert review.",
            "Both candidate rows, all historical verdicts and the denominator of fifteen remain.",
            "No full-paper recall, image/SI audit or new measurement identity is established.",
            "The old staged packet does not contain this context proposal.",
            "A new candidate/review binding and a verifier-aware review route are still required.",
        ],
        claim_subset_verified=True,
        exact_case_reuse=False,
        target_packet_prepared=False,
        target_verdict=None,
        automatic_verdict_reuse_authorized=False,
        denominator=15,
        old_verdicts_changed=False,
        provider_calls=0,
        dispatch_authorized=False,
        scientific_acceptance=False,
        published=False,
    )


def verify(values, proof):
    require(proof == prove(*values), "proof_or_source_changed")
    return True
