"""Retained-source checks for an explicit unknown category, never acceptance."""

from copy import deepcopy
import os
from pathlib import Path

import pytest

ROOT = os.environ.get("APS_WN_PRIVATE_TEST_ROOT")
if not ROOT:
    pytest.skip(
        "requires guarded private APS retained sources", allow_module_level=True
    )

from ingestion.materials_ner import aps_wn_unresolved_sample as m  # noqa: E402


@pytest.fixture(scope="module")
def inputs():
    return m.retained_inputs(Path(ROOT))


@pytest.fixture(scope="module")
def projection(inputs):
    return m.project(*inputs)


def test_unknown_withdraws_only_unsupported_category(inputs, projection):
    before = deepcopy(inputs)
    old = inputs[0]["envelope"]["proposed_target"]["graph"]
    new = projection["graph"]
    assert new["samples"][0]["target_kind"] == "unresolved"
    assert old["samples"][0]["target_kind"] == "bulk"
    assert new["samples"][0]["form_raw"] is None
    assert new["processed_block_ids"] == old["processed_block_ids"]
    assert new["unread_block_ids"] == old["unread_block_ids"]
    assert new["outcome"] == old["outcome"] == "incomplete"
    assert len(new["unread_block_ids"]) == 56
    assert new["limitations"] == old["limitations"] + [m.LIMITATION]
    assert projection["core"] == {
        **inputs[0]["envelope"]["proposed_target"]["core"],
        "sample_form": "unresolved",
    }
    assert inputs == before
    assert m.verify(*inputs, projection)


def test_native_validator_keeps_coverage_failure(projection):
    assert projection["original_validation"]["issues"] == m.held.fields.REMAINING
    assert projection["validation"]["issues"] == [
        {"code": "incomplete_extraction", "path": "/"}
    ]
    assert projection["validation"]["valid"] is False
    assert (
        projection["validation"]["resolved_evidence"]
        == projection["original_validation"]["resolved_evidence"]
    )
    assert projection["withdrawn_claim"]["source_claim_added"] is False
    assert (
        projection["withdrawn_claim"][
            "source_absence_outside_retained_witnesses_asserted"
        ]
        is False
    )


def test_metadata_retraction_is_not_new_measurement_or_payment(
    inputs, projection, monkeypatch
):
    def forbidden(*_args, **_kwargs):
        pytest.fail("category retraction reached provider")

    monkeypatch.setattr(m.held.paid.audit, "paid_chunk", forbidden)
    assert projection["payment_denial"]["core_fingerprint_unchanged"] is False
    assert projection["payment_denial"]["changed_fields"] == ["sample_form"]
    assert projection["payment_denial"]["newly_asserted_measurement"] is False
    with pytest.raises(ValueError, match="retraction_does_not_authorize_new_payment"):
        m.require_new_payment(*inputs, projection)


def test_original_candidates_and_all_fifteen_verdicts_retained(inputs, projection):
    envelope = inputs[0]["envelope"]
    assert len(projection["retained_candidate_pins"]) == 11
    assert (
        projection["denominator"]
        == len(envelope["history"]["final_decision"]["records"])
        == 15
    )
    assert projection["new_source_verdict"] is None
    assert projection["rows_removed"] == 0
    original = next(
        x
        for x in envelope["history"]["final_decision"]["records"]
        if x["row_id"] == m.held.o.TARGET
    )
    assert original["verdict"] == "indeterminate"


@pytest.mark.parametrize("index", [0, 1])
def test_changed_parent_or_source_rejected(inputs, index):
    args = deepcopy(inputs)
    args[index]["forged"] = True
    with pytest.raises(ValueError, match="retained_parent_changed"):
        m.project(*args)


@pytest.mark.parametrize(
    "field",
    [
        "target_kind",
        "pressure",
        "tc",
        "method",
        "criterion",
        "processed",
        "unread",
        "limitation",
        "evidence",
    ],
)
def test_changed_science_or_coverage_cannot_hide_in_retraction(
    inputs, projection, field
):
    changed = deepcopy(projection)
    g = changed["graph"]
    if field == "target_kind":
        g["samples"][0]["target_kind"] = "film"
    elif field == "pressure":
        g["states"][0]["pressure"]["regime"] = "explicit_ambient"
    elif field == "tc":
        g["results"][0]["quantity"]["value"] = 9.9
    elif field == "method":
        g["protocols"][0]["method_class"] = "magnetic"
    elif field == "criterion":
        g["results"][0]["definition"]["criterion"] = "zero_resistance"
    elif field == "processed":
        g["processed_block_ids"].append(g["unread_block_ids"][0])
    elif field == "unread":
        g["unread_block_ids"] = []
    elif field == "limitation":
        g["limitations"] = []
    else:
        g["samples"][0]["evidence"].append({"field": "/target_kind", "quote": "bulk"})
    with pytest.raises(ValueError, match="projection_changed"):
        m.require_new_payment(*inputs, changed)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("denominator", 14),
        ("new_source_verdict", "correct"),
        ("original_verdicts_changed", True),
        ("original_provider_fact_changed", True),
        ("coverage_changed", True),
        ("full_paper_recall_measured", True),
        ("installable", True),
        ("dispatch_authorized", True),
        ("native_intake_authorized", True),
        ("scientific_acceptance", True),
        ("published", True),
    ],
)
def test_retraction_does_not_grant_acceptance_or_dispatch(
    inputs, projection, key, value
):
    changed = deepcopy(projection)
    changed[key] = value
    with pytest.raises(ValueError, match="projection_changed"):
        m.verify(*inputs, changed)


def test_new_policy_identity_cannot_authorize_repayment(inputs):
    with pytest.raises(ValueError, match="unknown_policy"):
        m.project(*inputs, policy=m.POLICY + "-retry")
