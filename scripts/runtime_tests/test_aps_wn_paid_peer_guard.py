"""Actual retained peer payment checks; private fixture never enters Git."""

from copy import deepcopy
import os
from pathlib import Path

import pytest

if not os.environ.get("APS_WN_PRIVATE_TEST_ROOT"):
    pytest.skip("requires retained private APS sources", allow_module_level=True)

from ingestion.materials_ner import aps_wn_paid_peer_guard as mod


@pytest.fixture(scope="module")
def inputs():
    return mod.retained_inputs(Path(os.environ["APS_WN_PRIVATE_TEST_ROOT"]))


@pytest.fixture(scope="module")
def report(inputs):
    return mod.assess(*inputs)


def test_actual_paid_peer_is_bound_without_transferring_correct(inputs, report):
    before = deepcopy(inputs)
    assert mod.verify(inputs, report)
    assert inputs == before
    assert report["paid_peer"]["job_id"] == mod.PEER_JOB
    assert report["paid_peer"]["chunk_assessed_nano"] == 2248050
    assert report["paid_peer"]["charge_is_for_entire_chunk"]
    assert report["paid_peer"]["peer_verdict"]["verdict"] == "correct"
    assert report["original_target_verdict"]["verdict"] == "indeterminate"
    assert report["target_new_verdict"] is None
    assert report["denominator"] == 15 and report["rows_deleted"] == 0
    assert not report["old_correct_transferred"]
    assert not report["dispatch_guard_integrated"]
    assert not report["global_dedup_scan_completed"]
    assert not report["scientific_acceptance"]


def test_valid_unchanged_science_cannot_receive_new_payment(inputs):
    with pytest.raises(ValueError, match="same_scientific_input_already_paid"):
        mod.require_new_payment(inputs)


@pytest.mark.parametrize("wording", ["at 81 GPa", "new context", "", None])
def test_context_wording_cannot_escape_denial_key(inputs, wording):
    original = inputs[0]["projection"]["core"]
    new = deepcopy(original)
    new["measurement_context_raw"] = wording
    member = inputs[1]["original_packet"]["member"]["sha256"]
    assert mod.denial_key(mod.o.DOI, member, new) == mod.denial_key(
        mod.o.DOI, member, original
    )


@pytest.mark.parametrize(
    "field",
    [
        "tc",
        "pressure",
        "conditions",
        "sample",
        "sample_form",
        "method",
        "criterion",
        "protocol_parameters",
        "origin",
    ],
)
def test_real_scientific_changes_are_not_silently_collapsed(inputs, field):
    original = inputs[0]["projection"]["core"]
    new = deepcopy(original)
    new[field] = {"changed": True}
    member = inputs[1]["original_packet"]["member"]["sha256"]
    assert mod.denial_key(mod.o.DOI, member, new) != mod.denial_key(
        mod.o.DOI, member, original
    )
    # A different fingerprint is never a new-payment authorization.
    bad = deepcopy(inputs)
    bad[0]["projection"]["core"] = new
    with pytest.raises(ValueError):
        mod.require_new_payment(bad)


@pytest.mark.parametrize("name", list(mod.ARTIFACTS))
def test_request_intent_provider_http_or_job_tampering_rejected(inputs, name):
    bad = deepcopy(inputs)
    bad[5][name]["tampered"] = True
    with pytest.raises(ValueError, match="paid_artifact_changed"):
        mod.assess(*bad)


@pytest.mark.parametrize(
    "key,value",
    [("state", "unknown"), ("assessed", 0), ("reserved", 0), ("job_id", "0" * 64)],
)
def test_unpaid_or_mismatched_fee_rejected(inputs, key, value):
    bad = deepcopy(inputs)
    bad[6][key] = value
    with pytest.raises(ValueError, match="original_settled_charge"):
        mod.assess(*bad)


@pytest.mark.parametrize("index", range(5))
def test_projection_source_final_or_partial_manifest_cannot_change(inputs, index):
    bad = deepcopy(inputs)
    bad[index]["tampered"] = True
    with pytest.raises(ValueError):
        mod.assess(*bad)


@pytest.mark.parametrize(
    "key,value",
    [
        ("decision", "allow_payment"),
        ("denominator", 14),
        ("rows_deleted", 1),
        ("target_new_verdict", "correct"),
        ("old_correct_transferred", True),
        ("scientific_acceptance", True),
        ("dispatch_authorized", True),
        ("dispatch_guard_integrated", True),
        ("source_identity_merged", True),
        ("global_dedup_scan_completed", True),
        ("graph_obligations", []),
    ],
)
def test_report_cannot_be_turned_into_acceptance_or_payment(inputs, report, key, value):
    bad = deepcopy(report)
    bad[key] = value
    with pytest.raises(ValueError, match="denial_report_changed"):
        mod.verify(inputs, bad)


def test_unknown_policy_and_other_paper_have_no_allow_path(inputs):
    with pytest.raises(ValueError, match="unknown_policy"):
        mod.assess(*inputs, policy="other")
    with pytest.raises(ValueError, match="finite_paper"):
        mod.denial_key("10.1103/other", "0" * 64, inputs[0]["projection"]["core"])
