"""Graph-specific checks against private retained sources, not synthetic science."""

from copy import deepcopy
import json
import os
from pathlib import Path

import pytest

if not os.environ.get("APS_WN_PRIVATE_TEST_ROOT"):
    pytest.skip(
        "requires explicit retained private APS source fixture", allow_module_level=True
    )

from ingestion.materials_ner import aps_wn_cross_window_graph as mod


@pytest.fixture(scope="module")
def original_inputs():
    root = Path(os.environ["APS_WN_PRIVATE_TEST_ROOT"])

    def read(path):
        return json.loads((root / path).read_text())

    o = mod.ownership
    inspection = read(
        "reports/aps-wn-method-source-inspection-" + o.INSPECTION + ".json"
    )
    source = read("reviews/" + o.BATCH + "/" + o.SHEET + "/source-audit-input.json")
    decision = read(
        "reviews/" + o.BATCH + "/" + o.SHEET + "/decision-" + o.DECISION + ".json"
    )
    proposal = read(
        "reports/aps-wn-cross-window-ownership-proposal-"
        + mod.PROPOSAL_REPORT
        + ".json"
    )["proposal"]
    resolution = read(
        "state/campaign/incomplete-audit-resolutions/"
        + o.BATCH
        + "/"
        + mod.RESOLUTION
        + ".json"
    )
    return inspection, source, decision, proposal, resolution


@pytest.fixture(scope="module")
def capsule(original_inputs):
    return mod.build_capsule(*original_inputs)


def test_source_graph_preserves_originals_and_five_core_delta(original_inputs, capsule):
    before = deepcopy(original_inputs)
    assert mod.verify_capsule(*original_inputs, capsule)
    assert original_inputs == before
    p = capsule["projected"]
    assert p["core"] == original_inputs[3]["proposed_core"]
    assert p["core"]["tc"]["value"] == 3.83
    assert p["core"]["conditions"][0]["quantity"]["value"] == 81
    assert p["core"]["sample_form"] == "bulk"
    assert p["core"]["measurement_context_raw"] == "at 81 GPa"
    assert p["core"]["criterion"] == {
        "criterion": "onset",
        "criterion_raw": "Tconset",
        "parameters": [],
    }
    assert len(capsule["unchanged_candidate_pins"]) == 10
    assert len(capsule["unchanged_case_pins"]) == 14
    assert capsule["denominator"] == 15 and capsule["original_rows_removed"] == 0


def test_new_processed_scope_is_not_relabelled_as_original_paid_window(capsule):
    p = capsule["projected"]
    scope, graph = p["processing_scope"], p["graph"]
    assert scope["original_paid_window"] == 1
    assert len(scope["original_processed_blocks"]) == 9
    assert len(graph["processed_block_ids"]) == 11
    assert len(scope["original_unread_blocks"]) == 58
    assert len(graph["unread_block_ids"]) == 56
    assert set(scope["additional_processed_blocks"]) == {"main:b00019", "main:b00056"}
    assert all(
        w["binding"]["original_paid_window"] == 0 for w in p["new_field_witnesses"]
    )
    assert not scope["original_paid_scopes_changed"]
    assert not scope["full_paper_recall_measured"]
    assert graph["outcome"] == "incomplete"


def test_old_limitation_is_preserved_and_explicitly_scoped(capsule):
    p = capsule["projected"]
    original = capsule["original_target_fact"]["limitations"][0]
    assert original in capsule["original_target_candidate"]["graph"]["limitations"]
    assert original not in p["graph"]["limitations"]
    scoped = p["historical_limitation"]["projected_graph_limitation"]
    assert original in scoped
    assert "original paid window 1" in scoped and "Window 0" in scoped
    assert "not received a fresh source verdict" in scoped
    assert scoped in p["graph"]["limitations"]


def test_no_old_verdict_transferred_or_full_native_acceptance_claimed(capsule):
    verdicts = {
        x["row_id"]: x["verdict"] for x in capsule["original_final_decision"]["records"]
    }
    assert verdicts[mod.ownership.TARGET] == "indeterminate"
    assert verdicts[mod.ownership.PEER] == "correct"
    assert list(verdicts.values()).count("indeterminate") == 2
    assert capsule["original_partial_resolution"]["source_review_complete"]
    assert not capsule["original_partial_resolution"]["scientific_acceptance"]
    assert not capsule["projected"]["validation"]["valid"]
    assert {x["code"] for x in capsule["projected"]["validation"]["issues"]} >= {
        "incomplete_extraction"
    }
    for key in (
        "installable",
        "runtime_integrated",
        "native_compatibility_verified",
        "dispatch_authorized",
        "scientific_acceptance",
        "published",
        "prior_verdict_reusable",
    ):
        assert capsule[key] is False


@pytest.mark.parametrize(
    "path,value",
    [
        (("schema",), "unknown"),
        (("source_runtime_release",), "other"),
        (("proposal_sha256",), "0" * 64),
        (("denominator",), 14),
        (("original_rows_removed",), 1),
        (("installable",), True),
        (("dispatch_authorized",), True),
        (("scientific_acceptance",), True),
        (("prior_verdict_reusable",), True),
        (("projected", "graph", "results", 0, "quantity", "value"), 3.84),
        (("projected", "graph", "results", 0, "sample_id"), "s6"),
        (
            ("projected", "graph", "results", 0, "definition", "criterion"),
            "zero_resistance",
        ),
        (
            ("projected", "graph", "results", 0, "definition", "parameters"),
            [{"invented": True}],
        ),
        (("projected", "graph", "samples", 0, "label"), "single crystal"),
        (("projected", "graph", "samples", 0, "target_kind"), "film"),
        (("projected", "graph", "protocols", 0, "details_raw"), "Van der Pauw"),
        (
            ("projected", "graph", "protocols", 0, "evidence", 0, "block_id"),
            "main:b00066",
        ),
        (("projected", "graph", "processed_block_ids"), ["main:b00056"]),
        (("projected", "graph", "unread_block_ids"), []),
        (("projected", "graph", "limitations"), []),
        (("projected", "processing_scope", "original_paid_scopes_changed"), True),
        (("projected", "new_field_witnesses", 0, "binding", "original_paid_window"), 1),
        (
            ("projected", "new_field_witnesses", 0, "binding", "original_job_id"),
            "unpaid",
        ),
        (("projected", "validation", "valid"), True),
        (("original_target_fact", "limitations"), []),
        (("original_target_candidate", "graph", "limitations"), []),
        (("original_paid_windows", 1, "scope_sha256"), "0" * 64),
        (("unchanged_candidate_pins", "0:r7"), "0" * 64),
        (("unchanged_case_pins",), {}),
        (("original_final_decision", "records"), []),
        (("original_partial_resolution", "original_incomplete_record_retained"), False),
    ],
)
def test_capsule_tampering_cannot_be_accepted(original_inputs, capsule, path, value):
    bad = deepcopy(capsule)
    node = bad
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    with pytest.raises(ValueError, match="capsule_changed"):
        mod.verify_capsule(*original_inputs, bad)


@pytest.mark.parametrize("input_index", range(5))
def test_any_underlying_source_or_history_change_rejected(original_inputs, input_index):
    values = deepcopy(original_inputs)
    values[input_index]["unexpected_change"] = True
    with pytest.raises(ValueError):
        mod.build_capsule(*values)


def test_unknown_policy_is_not_a_compatibility_escape(original_inputs):
    with pytest.raises(ValueError, match="unknown_policy"):
        mod.project(
            *original_inputs[:4], policy="aps-wn-cross-paid-window-graph-capsule/2"
        )
