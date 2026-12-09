"""Private retained-source checks, run only under the APS resource guard."""

from copy import deepcopy
import os
from pathlib import Path

import pytest

ROOT = os.environ.get("APS_WN_PRIVATE_TEST_ROOT")
if not ROOT:
    pytest.skip(
        "requires guarded private APS retained sources", allow_module_level=True
    )

from ingestion.materials_ner import aps_wn_packet_history_route as m  # noqa: E402
from ingestion.materials_ner.contract import digest  # noqa: E402


@pytest.fixture(scope="module")
def args():
    return m.retained_inputs(Path(ROOT))


@pytest.fixture(scope="module")
def envelope(args):
    return m.build(*args)


def test_inspection_preserves_every_candidate_and_original_verdict(args, envelope):
    before = deepcopy(args)
    result = m.route(*args, envelope, action="inspect")
    assert args == before
    assert envelope["retained_candidates"] == args[0][1]["all_paper_candidates"]
    assert envelope["original_packet"] == args[0][1]["original_packet"]
    assert envelope["history"]["final_decision"] == args[0][3]
    assert envelope["history"]["partial_resolution"] == args[3]
    assert result["original_candidate_count"] == 11 and result["denominator"] == 15
    assert (
        envelope["proposed_target"]["native_validation"]["issues"] == m.fields.REMAINING
    )
    assert result["new_source_verdict"] is None
    assert result["payment"] == "denied_same_scientific_input_already_paid"
    assert digest(envelope["original_packet"]) == m.o.PACKET


@pytest.mark.parametrize(
    ("action", "reason"),
    [
        ("payment", "same_scientific_input_already_paid"),
        ("ordinary_audit", "held_envelope_not_ordinary_packet"),
        ("native_intake", "native_evidence_obligations_unresolved"),
        ("publish", "unknown_action"),
        ("reuse_peer_verdict", "unknown_action"),
    ],
)
def test_forbidden_routes_never_call_provider(
    args, envelope, monkeypatch, action, reason
):
    def forbidden(*_args, **_kwargs):
        pytest.fail("provider dispatch reached by a held packet")

    monkeypatch.setattr(m.paid.audit, "paid_chunk", forbidden)
    with pytest.raises(ValueError, match=reason):
        m.route(*args, envelope, action=action)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("state", "awaiting_source_review"),
        ("denominator", 14),
        ("rows_removed", 1),
        ("existing_verdicts_changed", True),
        ("provider_fact_rewritten", True),
        ("ordinary_packet", True),
        ("installable", True),
        ("dispatch_authorized", True),
        ("native_intake_authorized", True),
        ("scientific_acceptance", True),
        ("published", True),
        ("source_runtime_release", "0" * 64),
    ],
)
def test_mutated_envelope_cannot_enter_any_inspection(args, envelope, key, value):
    changed = deepcopy(envelope)
    changed[key] = value
    with pytest.raises(ValueError, match="envelope_changed"):
        m.route(*args, changed, action="inspect")


@pytest.mark.parametrize(
    "part",
    [
        "original",
        "candidate",
        "verdict",
        "resolution",
        "graph",
        "denial",
        "obligations",
    ],
)
def test_nested_history_or_science_changes_rejected(args, envelope, part):
    changed = deepcopy(envelope)
    if part == "original":
        changed["original_packet"]["attempts"].reverse()
    elif part == "candidate":
        changed["retained_candidates"].pop("1:r2")
    elif part == "verdict":
        target = next(
            x
            for x in changed["history"]["final_decision"]["records"]
            if x["row_id"] == m.o.TARGET
        )
        target["verdict"] = "correct"
    elif part == "resolution":
        changed["history"]["partial_resolution"]["forged"] = True
    elif part == "graph":
        changed["proposed_target"]["graph"]["samples"][0]["target_kind"] = (
            "single_crystal"
        )
    elif part == "denial":
        changed["payment_denial"]["target_new_verdict"] = "correct"
    else:
        changed["proposed_target"]["source_obligations"] = []
    with pytest.raises(ValueError, match="envelope_changed"):
        m.verify(*args, changed)


@pytest.mark.parametrize("index", [1, 2, 3])
def test_parent_proofs_are_exact_not_boolean_assertions(args, index):
    changed = deepcopy(args)
    changed[index]["forged"] = True
    with pytest.raises(ValueError, match="retained_reports_changed"):
        m.build(*changed)


def test_unknown_policy_cannot_create_a_new_payment_identity(args):
    with pytest.raises(ValueError, match="unknown_policy"):
        m.build(*args, policy=m.POLICY + "-retry")


def test_ordinary_reader_cannot_interpret_envelope_as_original_packet(envelope):
    from ingestion.materials_ner import aps_review

    with pytest.raises(KeyError, match="member"):
        aps_review._read_candidates(
            Path(ROOT), Path(ROOT) / "ner/campaign", {}, Path(ROOT), envelope
        )


def test_actual_loaded_history_is_original_frozen_release():
    proof = m.history_runtime(Path(ROOT))
    assert proof["release"] == m.parent.RELEASE
    assert proof["manifest_file_count"] == 269
    assert len(proof["loaded"]) == 4


@pytest.mark.parametrize(
    "name", ["aps_candidate_repair", "aps_review", "aps_partial_case_audit", "aps_ner"]
)
def test_other_compiler_cannot_be_relabelled_original(monkeypatch, name):
    import importlib

    module = importlib.import_module("ingestion.materials_ner." + name)
    monkeypatch.setattr(module, "__file__", m.__file__)
    with pytest.raises(ValueError, match="wrong_history_runtime"):
        m.history_runtime(Path(ROOT))
