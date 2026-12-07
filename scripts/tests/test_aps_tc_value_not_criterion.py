"""A Tc value sentence is not a measurement threshold or a different observable."""

from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

from ingestion.materials_ner.contract import Quantity

SPEC = importlib.util.spec_from_file_location(
    "ingestion.materials_ner._tc_value_not_criterion_test",
    Path(__file__).resolve().parents[2]
    / "ingestion/ingestion/materials_ner/aps_tc_value_not_criterion.py",
)
proposal = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(proposal)


def inputs(zero=False):
    literal = (
        "The critical temperature (Tc) of the superconducting transition at zero magnetic field is 7.6 K."
        if zero
        else "The Tc of this sample, named S1NbN, was 11.2 K [Fig. 3(b)]."
    )
    source = literal.replace(" K", "\u00a0K").replace("Fig. ", "Fig.\u00a0")
    fact = dict(
        origin="measured",
        tc_criterion="unspecified",
        criterion_raw=literal,
        tc=Quantity(
            status="reported",
            raw="7.6 K" if zero else "11.2 K",
            relation="exact",
            value=7.6 if zero else 11.2,
            unit="K",
        ).model_dump(),
        sample_context="D1Nb; Hall bar" if zero else "S1NbN; plain NbN film",
        method_raw="resistance measurement",
        pressure=None,
        pressure_regime="unknown",
        measurement_context_raw=source,
        evidence=[dict(passage_id="p1", quote=source)],
    )
    witnesses = [dict(block_id="b1", start_char=100, quote=source)]
    if zero:
        witnesses.append(
            dict(
                block_id="b1",
                start_char=0,
                quote="In this device (named D1Nb), resistance was measured.",
            )
        )
    return fact, witnesses


@pytest.mark.parametrize("zero", [False, True])
def test_only_false_criterion_literal_changes_and_tc_evidence_survives(zero):
    fact, witnesses = inputs(zero)
    before = deepcopy((fact, witnesses))
    revised, proof = proposal.propose(fact, witnesses)
    assert (fact, witnesses) == before
    assert revised == {**fact, "criterion_raw": None}
    assert proof["source_literal"] == witnesses[0]["quote"]
    assert proof["start_char"] == 100
    assert proof["end_char"] == 100 + len(witnesses[0]["quote"])
    assert proof["global_criterion_absence_asserted"] is False
    assert revised["tc_criterion"] == "unspecified"


@pytest.mark.parametrize(
    "literal",
    [
        "Tc = 11.2 K",
        "The Tc is defined at 50% resistance.",
        "The upper critical magnetic field (Hc2) is determined from the midpoint of the resistance (Rxx) drop.",
        "The Tc of this sample, named S1NbN, was 11.2 K using the midpoint criterion.",
        "The Tc of this sample, named S1NbN, was around 11.2 K [Fig. 3(b)].",
        "The Tc of this sample, named S1NbN, was 11.2 ± 0.1 K [Fig. 3(b)].",
        "The Tc of this sample, named S1NbN, was 11.2 to 12 K [Fig. 3(b)].",
        "The Tc of this sample, named S1NbN, was >11.2 K [Fig. 3(b)].",
        "The Tc of this sample, named S1NbN, was 11.2 K [Fig. 3(b)]. Additional criterion.",
        "The Tc of this sample, named S1NbN, was 11.2 T [Fig. 3(b)].",
        None,
    ],
)
def test_operational_criteria_other_quantities_and_qualified_values_are_rejected(
    literal,
):
    fact, witnesses = inputs()
    fact["criterion_raw"] = literal
    with pytest.raises(ValueError):
        proposal.propose(fact, witnesses)


@pytest.mark.parametrize(
    "field,value",
    [
        ("origin", "cited"),
        ("origin", "derived"),
        ("origin", "computed"),
        ("origin", "unknown"),
        ("tc_criterion", "midpoint"),
        ("tc_criterion", "onset"),
        ("tc_criterion", "zero_resistance"),
        ("sample_context", "S2NbN; another sample"),
        ("sample_context", "S1NbN2; different sample"),
        ("sample_context", None),
    ],
)
def test_ownership_and_criterion_classification_cannot_be_overwritten(field, value):
    fact, witnesses = inputs()
    fact[field] = value
    with pytest.raises(ValueError):
        proposal.propose(fact, witnesses)


@pytest.mark.parametrize(
    "field,value",
    [
        ("value", 12),
        ("unit", "mK"),
        ("raw", "11.20 K"),
        ("approximate", True),
        ("relation", "ge"),
        ("uncertainty", {"minus": 0.1, "plus": 0.1}),
    ],
)
def test_original_tc_operand_and_qualifications_are_not_inferred(field, value):
    fact, witnesses = inputs()
    fact["tc"][field] = value
    with pytest.raises(ValueError):
        proposal.propose(fact, witnesses)


@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "changed_value",
        "two_blocks",
        "two_positions",
        "negated",
        "wrong_sample_block",
    ],
)
def test_unique_real_source_binding_is_required(fault):
    fact, witnesses = inputs(fault == "wrong_sample_block")
    if fault == "missing":
        witnesses = []
    elif fault == "changed_value":
        witnesses[0]["quote"] = witnesses[0]["quote"].replace("11.2", "12.2")
    elif fault == "two_blocks":
        witnesses.append({**witnesses[0], "block_id": "b2"})
    elif fault == "two_positions":
        witnesses.append({**witnesses[0], "start_char": 500})
    elif fault == "negated":
        witnesses[0]["quote"] = "incorrectly " + witnesses[0]["quote"]
    else:
        witnesses[1]["block_id"] = "b2"
    with pytest.raises(ValueError):
        proposal.propose(fact, witnesses)


def test_overlapping_witnesses_preserve_one_original_location():
    fact, witnesses = inputs()
    witnesses.append(
        dict(block_id="b1", start_char=95, quote="Some " + witnesses[0]["quote"])
    )
    _, proof = proposal.propose(fact, witnesses)
    assert proof["start_char"] == 100
