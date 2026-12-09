"""Private source-backed boundary tests; no publisher text is copied to Git.

The guarded local runner supplies the retained inspection and its final audit.
CI without that explicit private fixture skips these tests, rather than claiming
that a synthetic substitute establishes the real paper's scientific ownership.
"""

from copy import deepcopy
import importlib.util
import json
import os
from pathlib import Path

import pytest

if not os.environ.get("APS_WN_PRIVATE_TEST_ROOT"):
    pytest.skip(
        "requires explicit retained private APS source fixture", allow_module_level=True
    )

SPEC = importlib.util.spec_from_file_location(
    "ingestion.materials_ner._wn_ownership_test",
    Path(__file__).resolve().parents[2]
    / "ingestion/ingestion/materials_ner/aps_wn_cross_window_ownership.py",
)
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


@pytest.fixture(scope="module")
def original_inputs():
    configured = os.environ.get("APS_WN_PRIVATE_TEST_ROOT")
    if not configured:
        pytest.skip("requires explicit retained private APS source fixture")
    root = Path(configured)
    source = json.loads(
        (
            root
            / "reports"
            / ("aps-wn-method-source-inspection-" + mod.INSPECTION + ".json")
        ).read_text()
    )
    folder = root / "reviews" / mod.BATCH / mod.SHEET
    audit = json.loads((folder / "source-audit-input.json").read_text())
    decision = json.loads((folder / ("decision-" + mod.DECISION + ".json")).read_text())
    assert mod.digest(source) == mod.INSPECTION
    return source, audit, decision


@pytest.fixture
def inputs(original_inputs):
    return deepcopy(original_inputs)


def test_actual_pair_proposes_five_core_fields_without_mutating_history(inputs):
    before = deepcopy(inputs)
    proposal = mod.propose(*inputs)
    assert inputs == before
    assert mod.verify_proposal(*inputs, proposal)
    assert proposal["changed_core_fields"] == sorted(mod.CHANGED_CORE_FIELDS)
    assert proposal["denominator"] == 15 and len(proposal["unchanged_case_pins"]) == 14
    assert len(proposal["all_original_candidate_pins"]) == 11
    assert proposal["prior_target_verdict"]["verdict"] == "indeterminate"
    assert proposal["prior_peer_verdict"]["verdict"] == "correct"
    assert proposal["original_rows_removed"] == 0
    assert (
        proposal["historical_limitations"]["original_fact_limitations"]
        == inputs[0]["all_paper_candidates"]["1:r2"]["original_fact"]["limitations"]
    )
    assert proposal["historical_limitations"][
        "graph_representation_of_resolved_scope_required"
    ]
    assert not proposal["installable"] and not proposal["dispatch_authorized"]
    assert (
        not proposal["scientific_acceptance"]
        and not proposal["original_scope_expanded"]
    )


@pytest.mark.parametrize(
    "fault",
    [
        "doi",
        "packet",
        "xml",
        "bundle",
        "missing_window",
        "third_window",
        "order",
        "wrong_job",
    ],
)
def test_different_paper_or_unbounded_pair_rejected(inputs, fault):
    inspection = inputs[0]
    if fault == "doi":
        inspection["doi"] = "10.1103/different"
    elif fault == "packet":
        inspection["original_packet"]["capture_id"] = "0" * 64
    elif fault == "xml":
        inspection["source_bundle"]["documents"][0]["source_sha256"] = "0" * 64
    elif fault == "bundle":
        inspection["source_bundle"]["work_id"] = "aps:other"
    elif fault == "missing_window":
        inspection["windows"].pop()
    elif fault == "third_window":
        inspection["windows"].append(deepcopy(inspection["windows"][0]))
    elif fault == "order":
        inspection["windows"].reverse()
    else:
        inspection["windows"][1]["job_id"] = mod.JOBS[0]
    with pytest.raises(ValueError):
        mod.propose(*inputs)


@pytest.mark.parametrize("window", [0, 1])
@pytest.mark.parametrize(
    "fault",
    [
        "unpaid",
        "unknown",
        "charge",
        "scope",
        "request",
        "provider",
        "missing_intent",
        "compilation",
    ],
)
def test_each_original_paid_window_and_complete_artifacts_required(
    inputs, window, fault
):
    w = inputs[0]["windows"][window]
    if fault == "unpaid":
        w["original_ledger_row"]["assessed"] = 0
    elif fault == "unknown":
        w["original_ledger_row"]["state"] = "unknown"
    elif fault == "charge":
        w["original_ledger_row"]["reserved"] += 1
    elif fault == "scope":
        w["paid_scope"]["passages"][0]["end_char"] -= 1
    elif fault == "request":
        w["original_request"]["max_output_tokens"] += 1
    elif fault == "provider":
        w["artifact_byte_sha256"]["provider-response.json"] = "0" * 64
    elif fault == "missing_intent":
        del w["artifact_byte_sha256"]["dispatch-intent.json"]
    else:
        w["original_compilation"]["records"].pop()
    with pytest.raises(ValueError):
        mod.propose(*inputs)


@pytest.mark.parametrize(
    "fault",
    [
        "wrong_window",
        "both_windows",
        "wrong_block",
        "bad_offset",
        "negated_source",
        "boolean_window",
    ],
)
def test_bound_quote_cannot_be_relabelled_or_invented(inputs, fault):
    inspection = inputs[0]
    bundle, windows = inspection["source_bundle"], inspection["windows"]
    identity, start, end, window = "main:b00056", 241, 291, 0
    if fault == "wrong_window":
        window = 1
    elif fault == "boolean_window":
        window = False
    elif fault == "both_windows":
        windows[1]["paid_scope"]["passages"].append(
            dict(block_id=identity, start_char=0, end_char=1565)
        )
    elif fault == "wrong_block":
        identity = "supplement:b00056"
    elif fault == "bad_offset":
        start = -1
    else:
        block = next(b for b in bundle["blocks"] if b["id"] == identity)
        block["text"] = "not " + block["text"]
    with pytest.raises(ValueError):
        mod.source_binding(bundle, windows, identity, start, end, window=window)


@pytest.mark.parametrize(
    "fault",
    [
        "target_fact",
        "peer_fact",
        "missing_candidate",
        "prior_correct",
        "denominator",
        "source_case",
        "unknown_policy",
        "held_sibling",
        "sibling_fact",
        "original_output",
    ],
)
def test_original_facts_verdicts_and_denominator_cannot_be_changed(inputs, fault):
    inspection, source, decision = inputs
    if fault == "target_fact":
        inspection["all_paper_candidates"]["1:r2"]["original_fact"][
            "sample_context"
        ] = "different sample"
    elif fault == "peer_fact":
        inspection["all_paper_candidates"]["0:r6"]["original_fact"]["tc"]["value"] = 4
    elif fault == "missing_candidate":
        del inspection["all_paper_candidates"]["0:r7"]
    elif fault == "prior_correct":
        next(v for v in decision["records"] if v["row_id"] == mod.TARGET)["verdict"] = (
            "correct"
        )
    elif fault == "denominator":
        source["cases"].pop()
    elif fault == "source_case":
        source["cases"][0]["core_to_verify"]["method"] = "changed"
    elif fault == "held_sibling":
        inspection["all_paper_candidates"]["0:r7"]["original_candidate"]["status"] = (
            "eligible_for_source_audit"
        )
    elif fault == "sibling_fact":
        inspection["all_paper_candidates"]["0:r8"]["original_fact"][
            "sample_context"
        ] = "another sample"
    elif fault == "original_output":
        inspection["windows"][0]["original_output"]["results"][0]["origin"] = "cited"
    with pytest.raises(ValueError):
        mod.propose(
            *inputs, policy="unknown" if fault == "unknown_policy" else mod.POLICY
        )


@pytest.mark.parametrize(
    "fault",
    [
        "tc",
        "pressure",
        "context",
        "sample_form",
        "criterion",
        "method_only",
        "extra_field",
    ],
)
def test_delta_protects_scientific_quantities_context_and_complete_ownership(
    inputs, fault
):
    result = mod.propose(*inputs)
    before, after = result["original_core"], result["proposed_core"]
    if fault == "tc":
        after["tc"]["value"] += 0.1
    elif fault == "pressure":
        after["conditions"][0]["quantity"]["value"] = 80
    elif fault == "context":
        after["measurement_context_raw"] = "unreported zero field"
    elif fault == "sample_form":
        after["sample_form"] = "film"
    elif fault == "criterion":
        after["criterion"]["criterion"] = "zero_resistance"
    elif fault == "method_only":
        after["sample"] = before["sample"]
    else:
        after["extra"] = "unbound"
    with pytest.raises(ValueError):
        mod.validate_delta(before, after)


@pytest.mark.parametrize(
    "fault",
    [
        "accept",
        "dispatch",
        "install",
        "discard_limitation",
        "reuse_correct",
        "remove_case",
        "remove_original",
        "wrong_owner",
    ],
)
def test_proposal_verifier_rejects_scientific_or_history_promotion(inputs, fault):
    result = mod.propose(*inputs)
    if fault == "accept":
        result["scientific_acceptance"] = True
    elif fault == "dispatch":
        result["dispatch_authorized"] = True
    elif fault == "install":
        result["installable"] = True
    elif fault == "discard_limitation":
        result["historical_limitations"]["original_fact_limitations"] = []
    elif fault == "reuse_correct":
        result["prior_target_verdict"] = result["prior_peer_verdict"]
    elif fault == "remove_case":
        result["denominator"] = 14
    elif fault == "remove_original":
        result["all_original_candidate_pins"].pop("1:r2")
    else:
        result["bindings"]["sample"]["original_paid_window"] = 1
    with pytest.raises(ValueError, match="proposal_changed"):
        mod.verify_proposal(*inputs, result)


def test_disk_inputs_must_be_real_confined_regular_files(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    real = root / "real.json"
    real.write_text("{}")
    assert mod.checked(root, "real.json") == real
    outside = tmp_path / "outside.json"
    outside.write_text("{}")
    link = root / "link.json"
    link.symlink_to(real)
    for invalid in (outside, link):
        with pytest.raises(ValueError, match="artifact_path"):
            mod.checked(root, invalid)
