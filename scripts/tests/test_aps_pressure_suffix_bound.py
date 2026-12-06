"""A pressure suffix cannot silently become a point, a strict bound or a range."""

from copy import deepcopy
import importlib.util
from pathlib import Path
import sys

import pytest

SITE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SITE / "ingestion"))
from ingestion.materials_ner.contract import Quantity  # noqa:E402

SPEC = importlib.util.spec_from_file_location(
    "ingestion.materials_ner._pressure_suffix_under_test",
    SITE / "ingestion/ingestion/materials_ner/aps_pressure_suffix_bound.py",
)
suffix = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(suffix)


def inputs():
    fact = dict(
        origin="measured",
        pressure=Quantity(
            status="reported", raw="17.1 GPa", relation="exact", value=17.1, unit="GPa"
        ).model_dump(),
        pressure_statement="At 17.1\u00a0GPa and above",
        tc=dict(value=9.4, unit="K"),
        sample_context="C structure",
        method_raw="unchanged method",
        evidence=[
            dict(
                passage_id="p1",
                quote="At 17.1 GPa and above, Tc jumps to 9.4 K in the C structure.",
            )
        ],
    )
    return fact, [
        dict(
            block_id="b1",
            start_char=100,
            quote="At 17.1\u00a0GPa and above, Tc jumps to 9.4 K in the C structure.",
        )
    ]


def test_complete_literal_changes_only_pressure_shape_and_retains_operand():
    fact, witnesses = inputs()
    before = deepcopy((fact, witnesses))
    revised, proof = suffix.propose(fact, witnesses)
    assert (fact, witnesses) == before
    assert {k: v for k, v in revised.items() if k != "pressure"} == {
        k: v for k, v in fact.items() if k != "pressure"
    }
    expected = {
        **fact["pressure"],
        "raw": fact["pressure_statement"],
        "relation": "ge",
        "value": None,
        "lower": 17.1,
    }
    assert revised["pressure"] == expected
    assert proof["source_literal"] == fact["pressure_statement"]
    assert proof["numeric_expression"] == "≥ 17.1 GPa"
    assert proof["start_char"] == 100
    assert proof["end_char"] == 100 + len(proof["source_literal"])


@pytest.mark.parametrize(
    "literal",
    [
        "17.1 GPa",
        "above 17.1 GPa",
        "At 17.1 GPa",
        "At about 17.1 GPa and above",
        "At 17.1 GPa and below",
        "At 17.1 GPa or above",
        "not at 17.1 GPa and above",
        "At 17.1 to 32 GPa and above",
        "At 17.1 GPa and above 32 GPa",
        "At 17.1 K and above",
        "At -17.1 GPa and above",
    ],
)
def test_incomplete_ambiguous_approximate_or_different_phrase_is_rejected(literal):
    fact, witnesses = inputs()
    fact["pressure_statement"] = literal
    with pytest.raises(ValueError):
        suffix.propose(fact, witnesses)


@pytest.mark.parametrize(
    "fault", ["ownership", "operand", "unit", "raw", "approximate", "uncertainty"]
)
def test_no_other_fact_or_quantity_is_coerced(fault):
    fact, witnesses = inputs()
    if fault == "ownership":
        fact["origin"] = "cited"
    elif fault == "operand":
        fact["pressure"]["value"] = 17.2
    elif fault == "unit":
        fact["pressure"]["unit"] = "MPa"
    elif fault == "raw":
        fact["pressure"]["raw"] = "17.1"
    elif fault == "approximate":
        fact["pressure"]["approximate"] = True
    else:
        # Invalid or unrecognized uncertainty must fail validation, not disappear.
        fact["pressure"]["uncertainty"] = {"value": 0.5}
    with pytest.raises(ValueError):
        suffix.propose(fact, witnesses)


@pytest.mark.parametrize(
    "fault", ["missing", "point_only", "other_block", "duplicate_phrase", "subword"]
)
def test_complete_unique_original_phrase_is_required(fault):
    fact, witnesses = inputs()
    if fault == "missing":
        witnesses = []
    elif fault == "point_only":
        witnesses[0]["quote"] = "At 17.1 GPa, the transition is broad."
    elif fault == "other_block":
        witnesses.append({**witnesses[0], "block_id": "b2"})
    elif fault == "duplicate_phrase":
        witnesses[0]["quote"] *= 2
    else:
        witnesses[0]["quote"] = "NotAt 17.1 GPa and aboveboard"
    with pytest.raises(ValueError):
        suffix.propose(fact, witnesses)


@pytest.mark.parametrize(
    "fault",
    ["strict", "point", "wrong_lower", "wrong_unit", "approximate", "other_issue"],
)
def test_binding_never_suppresses_other_parser_issues(fault):
    fact, witnesses = inputs()
    revised, _ = suffix.propose(fact, witnesses)
    quantity = Quantity.model_validate(revised["pressure"])
    issues = ["numeric_raw_requires_review"]
    if fault == "strict":
        quantity = quantity.model_copy(update={"relation": "gt"})
    elif fault == "point":
        quantity = quantity.model_copy(
            update={"relation": "exact", "value": 17.1, "lower": None}
        )
    elif fault == "wrong_lower":
        quantity = quantity.model_copy(update={"lower": 32.0})
    elif fault == "wrong_unit":
        quantity = quantity.model_copy(update={"unit": "MPa"})
    elif fault == "approximate":
        quantity = quantity.model_copy(update={"approximate": True})
    else:
        issues.append("numeric_source_unit_mismatch")
    assert suffix.bind(quantity, witnesses, issues) is None


def test_duplicate_reference_to_same_original_range_is_not_ambiguity():
    fact, witnesses = inputs()
    a = suffix.propose(fact, witnesses)
    b = suffix.propose(fact, witnesses * 2)
    assert a == b
