"""A source approximation is not an interval, error bar or another result."""

from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

from ingestion.materials_ner.contract import Quantity

SITE = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "ingestion.materials_ner._pressure_around_under_test",
    SITE / "ingestion/ingestion/materials_ner/aps_pressure_approximation.py",
)
around = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(around)


def inputs():
    return (
        dict(
            origin="measured",
            pressure=Quantity(
                status="reported",
                raw="28.0 GPa",
                relation="exact",
                value=28,
                unit="GPa",
            ).model_dump(),
            pressure_statement="around 28.0 GPa",
            tc=dict(value=5.1, approximate=True),
            sample_context="First superconducting dome",
            method_raw="electrical transport measurements",
            criterion_raw="intersection of two straight lines",
            evidence=[dict(passage_id="p1", quote="unchanged")],
        ),
        [
            dict(
                block_id="b1",
                start_char=822,
                quote="The maximum is ∼5.1K around 28.0 GPa, followed by ∼3.5K around 34.4 GPa.",
            )
        ],
    )


def test_only_original_pressure_raw_and_approximation_change():
    fact, witnesses = inputs()
    saved = deepcopy((fact, witnesses))
    revised, binding = around.propose(fact, witnesses)
    assert (fact, witnesses) == saved
    expected = deepcopy(fact)
    expected["pressure"].update(raw="around 28.0 GPa", approximate=True)
    assert revised == expected
    assert binding["source_literal"] == "around 28.0 GPa"
    assert binding["start_char"] == 822 + witnesses[0]["quote"].index("around 28.0")
    assert binding["end_char"] - binding["start_char"] == len(binding["source_literal"])
    assert (
        revised["pressure"]["lower"]
        is revised["pressure"]["upper"]
        is revised["pressure"]["uncertainty"]
        is None
    )


@pytest.mark.parametrize(
    "literal",
    [
        "28.0 GPa",
        "about 28.0 GPa",
        "not around 28.0 GPa",
        "around 34.4 GPa",
        "around 28.0 MPa",
        "around 28.0 K",
        "around 28.0 to 34.4 GPa",
        "around 28.0 GPa and above",
        "around 28.0 ± 1 GPa",
        "around -28.0 GPa",
        "around nan GPa",
    ],
)
def test_only_the_complete_matching_around_operand_is_supported(literal):
    fact, witnesses = inputs()
    fact["pressure_statement"] = literal
    with pytest.raises(ValueError):
        around.propose(fact, witnesses)


@pytest.mark.parametrize(
    "field,value",
    [
        ("approximate", True),
        ("value", 34.4),
        ("unit", "MPa"),
        ("raw", "28 GPa"),
        ("uncertainty", {"minus": 1, "plus": 1}),
        ("relation", "ge"),
    ],
)
def test_existing_quantity_semantics_are_not_overwritten(field, value):
    fact, witnesses = inputs()
    fact["pressure"][field] = value
    with pytest.raises(ValueError):
        around.propose(fact, witnesses)


@pytest.mark.parametrize("origin", ["cited", "derived", "computed", "unknown"])
def test_nonprimary_ownership_is_not_promoted(origin):
    fact, witnesses = inputs()
    fact["origin"] = origin
    with pytest.raises(ValueError):
        around.propose(fact, witnesses)


@pytest.mark.parametrize(
    "quote",
    [
        "28.0 GPa",
        "around 34.4 GPa",
        "not around 28.0 GPa",
        "never around 28.0 GPa",
        "around 28.0 GPa and above",
        "around 28.0 GPa ± 1 GPa",
        "around 28.0 GPa to 34.4 GPa",
        "backgroundaround 28.0 GPa",
        "around 28.0 GPabc",
        "around 28.0 GPa; around 28.0 GPa",
    ],
)
def test_endpoint_only_ambiguous_or_qualified_witness_is_rejected(quote):
    fact, witnesses = inputs()
    witnesses[0]["quote"] = quote
    with pytest.raises(ValueError):
        around.propose(fact, witnesses)


def test_duplicate_reference_is_deduplicated_but_two_source_locations_are_not():
    fact, witnesses = inputs()
    assert around.propose(fact, witnesses) == around.propose(fact, witnesses * 2)
    with pytest.raises(ValueError):
        around.propose(fact, witnesses + [{**witnesses[0], "block_id": "b2"}])


def test_source_unicode_whitespace_is_retained():
    fact, witnesses = inputs()
    witnesses[0]["quote"] = witnesses[0]["quote"].replace("28.0 GPa", "28.0\u00a0GPa")
    revised, binding = around.propose(fact, witnesses)
    assert (
        revised["pressure"]["raw"]
        == binding["source_literal"]
        == "around 28.0\u00a0GPa"
    )
