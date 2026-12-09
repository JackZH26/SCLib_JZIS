"""Check actual retained WN context, explicit withdrawal and no-verdict boundaries."""

from copy import deepcopy
import importlib.util
import os
from pathlib import Path

import pytest

ROOT = os.environ.get("APS_WN_SCOPE_TEST_ROOT")
if not ROOT:
    pytest.skip("requires supervised retained APS sources", allow_module_level=True)

PATH = Path(__file__).resolve().parents[1] / "aps_ner_wn_review_scope.py"
SPEC = importlib.util.spec_from_file_location("wn_review_scope_test", PATH)
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)


@pytest.fixture(scope="module")
def values():
    return m.inputs(Path(ROOT))


def test_geometry_context_is_explicitly_source_bound_and_pressure_is_retained(values):
    saved = deepcopy(values)
    result = m.proposal(*values)
    assert values == saved
    before = values[1]["graph"]
    after = result["graph"]
    assert after["protocols"][0]["details_raw"] == m.CONTEXT
    assert after["protocols"][0]["evidence"][:-1] == before["protocols"][0]["evidence"]
    for group in (
        "samples",
        "states",
        "results",
        "processed_block_ids",
        "unread_block_ids",
        "outcome",
    ):
        assert after[group] == before[group]
    assert result["context_witness"]["start_char"] == 1520
    assert result["context_witness"]["end_char"] == 1618
    assert result["context_witness"]["paid_window"] == 0
    assert result["core"]["sample_form"] == "unresolved"
    assert result["core"]["pressure"]["basis_raw"] == "at 81 GPa"
    assert result["validation"]["valid"] is False
    assert result["validation"]["issues"] == [
        {"code": "incomplete_extraction", "path": "/"}
    ]


def test_current_or_proposed_core_never_directly_inherits_peer_correct(values):
    result = m.proposal(*values)
    assert result["current_exact_case_reuse"] is False
    assert result["exact_case_reuse_after_projection"] is False
    assert result["current_context_difference_is_ignored"] is False
    assert result["automatic_verdict_reuse_authorized"] is False
    assert result["new_source_verdict"] is None
    assert result["source_identity_merged"] is False
    assert result["dispatch_authorized"] is False
    assert result["denominator"] == 15
    assert result["remaining_peer_core_difference"] == dict(
        field="sample_form",
        peer="bulk",
        proposal="unresolved",
        operation="withdraw_unsupported_category_without_new_positive_claim",
    )


@pytest.mark.parametrize("index", range(4))
def test_changed_inspection_graph_source_or_paid_review_cannot_supply_authority(
    values, index
):
    changed = deepcopy(values)
    changed[index]["untrusted_change"] = True
    with pytest.raises(ValueError, match="fixed_source_inputs_changed"):
        m.proposal(*changed)


@pytest.mark.parametrize(
    "field",
    [
        "literal",
        "window",
        "sample",
        "pressure",
        "condition",
        "paid_verdict",
        "new_verdict",
        "allow_reuse",
        "denominator",
        "coverage",
    ],
)
def test_projection_tampering_is_rejected_by_independent_reconstruction(values, field):
    result = m.proposal(*values)
    if field == "literal":
        result["graph"]["protocols"][0]["details_raw"] = "in a magnetic field"
    elif field == "window":
        result["context_witness"]["paid_window"] = 1
    elif field == "sample":
        result["graph"]["samples"][0]["target_kind"] = "bulk"
    elif field == "pressure":
        result["core"]["pressure"]["basis_raw"] = "ambient"
    elif field == "condition":
        result["core"]["conditions"] = []
    elif field == "paid_verdict":
        result["paid_review"]["peer_verdict"]["row_id"] = m.TARGET
    elif field == "new_verdict":
        result["new_source_verdict"] = "correct"
    elif field == "allow_reuse":
        result["automatic_verdict_reuse_authorized"] = True
    elif field == "denominator":
        result["denominator"] = 14
    else:
        result["graph"]["unread_block_ids"] = []
    with pytest.raises(ValueError, match="proposal_changed"):
        m.verify(values, result)


def test_unknown_policy_is_not_a_new_paid_or_reuse_identity(values):
    with pytest.raises(ValueError, match="unknown_policy"):
        m.proposal(*values, policy="new-policy")
