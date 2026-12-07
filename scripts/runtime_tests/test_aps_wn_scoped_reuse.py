"""Finite actual-source review reuse cannot become a raw target verdict copy."""

from copy import deepcopy
import importlib.util
import os
from pathlib import Path

import pytest

ROOT = os.environ.get("APS_WN_SCOPED_REUSE_TEST_ROOT")
if not ROOT:
    pytest.skip("requires supervised retained APS sources", allow_module_level=True)

PATH = Path(__file__).resolve().parents[1] / "aps_ner_wn_scoped_reuse.py"
SPEC = importlib.util.spec_from_file_location("wn_scoped_reuse_test", PATH)
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)


@pytest.fixture(scope="module")
def values():
    return m.inputs(Path(ROOT))


def test_real_paid_subset_preserves_inputs_and_has_no_target_verdict(values):
    before = deepcopy(values)
    proof = m.proofs.prove(*values)
    assert values == before
    assert proof["claim_subset_verified"] is True
    assert proof["target_verdict"] is None
    assert proof["provider_generated"] is False
    assert proof["target_packet_prepared"] is False
    assert proof["automatic_verdict_reuse_authorized"] is False
    assert proof["scientific_acceptance"] is False
    assert proof["source_identity_merged"] is False
    assert proof["independent_measurement_identity_asserted"] is False
    assert proof["denominator"] == 15
    assert len(proof["shared_core_fields"]) == 13
    assert proof["originating_review"] == values[2]
    assert proof["originating_review"]["peer_verdict"]["row_id"] == m.proofs.o.PEER
    assert len(proof["shared_source_witnesses"]) == 10
    assert all(
        w["original_paid_window"] == 0
        for w in proof["shared_source_witnesses"].values()
    )
    assert m.proofs.verify(values, proof)


@pytest.mark.parametrize(
    "field",
    [
        "conditions",
        "criterion",
        "criterion_classification_status",
        "material",
        "measurement_context_raw",
        "method",
        "method_class",
        "origin",
        "pressure",
        "protocol_parameters",
        "sample",
        "substrate_raw",
        "tc",
    ],
)
def test_every_other_core_field_is_exact_and_cannot_be_dropped(values, field):
    target = deepcopy(values[3]["core"])
    peer = values[2]["paid_case"]["core_to_verify"]
    target[field] = {"changed": True}
    with pytest.raises(ValueError, match="shared_claim_changed"):
        m.proofs.shared_core(target, peer)
    del target[field]
    with pytest.raises(ValueError, match="core_fields_changed"):
        m.proofs.shared_core(target, peer)


@pytest.mark.parametrize("category", [None, "bulk", "film", "unknown", "powder"])
def test_only_explicit_unresolved_withdrawal_is_admitted(values, category):
    target = {**values[3]["core"], "sample_form": category}
    with pytest.raises(ValueError, match="category_withdrawal_changed"):
        m.proofs.shared_core(target, values[2]["paid_case"]["core_to_verify"])


def test_equal_numeric_value_with_changed_encoding_is_not_exact(values):
    target = deepcopy(values[3]["core"])
    target["conditions"][0]["quantity"]["value"] = 81
    with pytest.raises(ValueError, match="shared_claim_changed"):
        m.proofs.shared_core(target, values[2]["paid_case"]["core_to_verify"])


@pytest.mark.parametrize(
    "mutation", ["checked_ids", "quote", "range", "window", "graph_witness"]
)
def test_prior_checked_anchors_must_cover_actual_new_witnesses(values, mutation):
    inspection, _, paid, proposal = deepcopy(values)
    key = next(iter(m.proofs.CHECKED))
    if mutation == "checked_ids":
        paid["peer_verdict"]["checked_evidence_ids"].remove(key)
    elif mutation == "quote":
        paid["paid_case"]["anchors"][key]["quote"] += " invented"
    elif mutation == "range":
        paid["paid_case"]["anchors"][key]["start_char"] += 1
    elif mutation == "window":
        inspection["paid_window_membership"]["main:b00019"] = [1]
    else:
        proposal["graph"]["protocols"][0]["evidence"][-1]["end_char"] -= 1
    with pytest.raises(ValueError):
        m.proofs.checked_witnesses(inspection, proposal["graph"], paid)


def test_matching_mutated_peer_and_target_do_not_authorize_another_observation(values):
    changed = deepcopy(values)
    changed[2]["paid_case"]["core_to_verify"]["substrate_raw"] = "invented substrate"
    changed[1]["cases"] = deepcopy(changed[1]["cases"])
    for case in changed[1]["cases"]:
        if case["row_id"] == m.proofs.o.PEER:
            case["core_to_verify"]["substrate_raw"] = "invented substrate"
    changed[3]["core"]["substrate_raw"] = "invented substrate"
    changed[3]["graph"]["samples"][0]["substrate_raw"] = "invented substrate"
    with pytest.raises(ValueError, match="finite_inputs_changed"):
        m.proofs.prove(*changed)


@pytest.mark.parametrize(
    "field,value",
    [
        ("target_verdict", "correct"),
        ("provider_generated", True),
        ("denominator", 14),
        ("automatic_verdict_reuse_authorized", True),
        ("scientific_acceptance", True),
        ("dispatch_authorized", True),
        ("target_packet_prepared", True),
        ("source_identity_merged", True),
    ],
)
def test_forged_acceptance_or_identity_flags_fail_independent_reconstruction(
    values, field, value
):
    proof = m.proofs.prove(*values)
    proof[field] = value
    with pytest.raises(ValueError, match="proof_or_source_changed"):
        m.proofs.verify(values, proof)


@pytest.mark.parametrize(
    "field", ["job_id", "raw_response_canonical_sha256", "ledger_row_sha256"]
)
def test_another_paid_request_response_or_charge_cannot_authorize_reuse(values, field):
    changed = deepcopy(values)
    changed[2][field] = "0" * 64
    with pytest.raises(ValueError, match="finite_inputs_changed"):
        m.proofs.prove(*changed)


def test_unknown_policy_cannot_expand_the_finite_contract(values):
    with pytest.raises(ValueError, match="unknown_policy"):
        m.proofs.prove(*values, policy="arbitrary-field-deletion")
