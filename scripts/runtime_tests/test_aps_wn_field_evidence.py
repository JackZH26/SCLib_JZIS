"""Finite evidence changes use the actual private WN parent graph and sources."""

from copy import deepcopy
import json
import os
from pathlib import Path

import pytest

if not os.environ.get("APS_WN_PRIVATE_TEST_ROOT"):
    pytest.skip("requires retained private APS sources", allow_module_level=True)

from ingestion.materials_ner import aps_wn_field_evidence as mod


@pytest.fixture(scope="module")
def inputs():
    root = Path(os.environ["APS_WN_PRIVATE_TEST_ROOT"])

    def read(path):
        return json.loads((root / path).read_text())

    return (
        read("reports/aps-wn-cross-window-graph-" + mod.PARENT_REPORT + ".json"),
        read(
            "reports/aps-wn-method-source-inspection-"
            + mod.parent.ownership.INSPECTION
            + ".json"
        ),
    )


@pytest.fixture(scope="module")
def projection(inputs):
    return mod.project(*inputs)


def test_eight_literal_field_bindings_keep_every_scientific_value(inputs, projection):
    original = deepcopy(inputs)
    assert mod.verify(*inputs, projection)
    assert inputs == original
    graph = projection["graph"]
    assert projection["core"] == inputs[0]["capsule"]["projected"]["core"]
    assert len(projection["added_field_witnesses"]) == 8
    assert all(
        x["source"]["original_paid_window"] == 0
        for x in projection["added_field_witnesses"]
    )
    assert len(graph["unread_block_ids"]) == 56
    assert graph["samples"][0]["target_kind"] == "bulk"
    assert projection["validation"]["issues"] == mod.REMAINING
    assert not projection["validation"]["valid"]
    assert not projection["scientific_fields_changed"]
    assert not projection["same_input_new_payment_authorized"]


@pytest.mark.parametrize(
    "path,value",
    [
        (("schema",), "unknown"),
        (("parent_report_sha256",), "0" * 64),
        (("graph", "samples", 0, "target_kind"), "unresolved"),
        (("graph", "states", 0, "conditions", 0, "quantity", "value"), 80),
        (("graph", "results", 0, "origin"), "computed"),
        (("graph", "results", 0, "source_role"), "cited"),
        (("graph", "results", 0, "protocol_id"), "p6"),
        (("graph", "protocols", 0, "details_raw"), "ambient"),
        (("graph", "processed_block_ids"), []),
        (("graph", "unread_block_ids"), []),
        (("graph", "limitations"), []),
        (("added_field_witnesses", 0, "source", "original_paid_window"), 1),
        (("added_field_witnesses", 0, "source", "original_job_id"), "unpaid"),
        (("added_field_witnesses", 0, "source", "quote"), "bulk WC"),
        (("validation", "issues"), []),
        (("validation", "valid"), True),
        (("remaining_obligations",), []),
        (("same_input_new_payment_authorized",), True),
        (("native_compatibility_verified",), True),
        (("installable",), True),
        (("scientific_acceptance",), True),
    ],
)
def test_values_source_scope_holds_and_payment_flags_are_not_editable(
    inputs, projection, path, value
):
    bad = deepcopy(projection)
    node = bad
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    with pytest.raises(ValueError, match="projection_changed"):
        mod.verify(*inputs, bad)


@pytest.mark.parametrize("index", [0, 1])
def test_parent_or_retained_sources_cannot_change(inputs, index):
    bad = deepcopy(inputs)
    bad[index]["changed"] = True
    with pytest.raises(ValueError):
        mod.project(*bad)


def test_new_policy_cannot_waive_obligations(inputs):
    with pytest.raises(ValueError, match="unknown_policy"):
        mod.project(*inputs, policy="bypass")
