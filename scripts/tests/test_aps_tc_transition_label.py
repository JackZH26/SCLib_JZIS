"""Finite syntax binding must not repair quantities, criteria or source text."""

from copy import deepcopy
from hashlib import sha256

import pytest

from ingestion.materials_ner import aps_tc_transition_label as binding
from ingestion.materials_ner.contract import Quantity


def quantity(raw="Tconset≈5.6 K", value=5.6, unit="K"):
    return Quantity(
        status="reported",
        raw=raw,
        relation="exact",
        value=value,
        unit=unit,
        approximate=True,
        lower=None,
        upper=None,
        uncertainty=None,
    )


def witness(quote, start=20):
    return dict(
        block_id="original", quote=quote, start_char=start, end_char=start + len(quote)
    )


@pytest.mark.parametrize(
    "raw,value",
    [("Tconset≈5.6 K", 5.6), ("Tcoffset≈3 K", 3), ("Tconset increases to ∼6.3 K", 6.3)],
)
def test_complete_literal_binding_preserves_original_quantity(raw, value):
    q = quantity(raw, value)
    before = q.model_dump()
    proof = binding.bind(
        q,
        [witness("Measured " + raw + " in the sample.")],
        ["numeric_raw_requires_review"],
    )
    assert proof["numeric_expression"] == f"≈ {value:g} K"
    assert proof["witnesses"][0]["source_literal"] == raw
    assert proof["witnesses"][0]["quote_sha256"] == sha256(raw.encode()).hexdigest()
    assert proof["witnesses"][0]["start_char"] == 29
    assert q.model_dump() == before and proof["criterion_inferred"] is False
    assert proof["sample_attribution_inferred"] is False


@pytest.mark.parametrize(
    "raw",
    [
        "Tc≈5.6 K",
        "Tconset=5.6 K",
        "Tcoffset>5.6 K",
        "Tconset≈5.6–6 K",
        "Hc2≈5.6 K",
        "Tconset≈5.6 K at ambient pressure",
        "Tconset≈5.6 K ± 0.1 K",
        "Tconset decreases to ∼5.6 K",
        "Tconset≈nan K",
    ],
)
def test_other_labels_shapes_and_extra_semantics_stay_unbound(raw):
    assert (
        binding.bind(quantity(raw), [witness(raw)], ["numeric_raw_requires_review"])
        is None
    )


@pytest.mark.parametrize(
    "change",
    [
        dict(value=5.7),
        dict(unit="mK"),
        dict(approximate=False),
        dict(lower=5.6),
        dict(upper=5.6),
        dict(status="conflicted"),
        dict(relation="gt"),
    ],
)
def test_disagreement_is_not_repaired(change):
    q = quantity().model_copy(update=change)
    assert binding.bind(q, [witness(q.raw)], ["numeric_raw_requires_review"]) is None


@pytest.mark.parametrize(
    "quote",
    [
        "5.6 K",
        "Tconset≈5.6 Kx",
        "prefixTconset≈5.6 K",
        "not Tconset≈5.6 K",
        "Tconset≈5.6 K to 8 K",
        "Tconset≈5.6 K and above",
    ],
)
def test_partial_negative_and_qualified_witnesses_are_rejected(quote):
    assert (
        binding.bind(quantity(), [witness(quote)], ["numeric_raw_requires_review"])
        is None
    )


def test_whitespace_duplicate_and_distinct_occurrences_keep_original_positions():
    q = quantity()
    a = witness("Tconset≈5.6\u00a0K")
    b = witness("Tconset≈5.6 K", 80)
    before = deepcopy([a, a, b])
    proof = binding.bind(q, [a, a, b], ["numeric_raw_requires_review"])
    assert (
        len(proof["witnesses"]) == 2
        and proof["witnesses"][0]["source_literal"] == a["quote"]
    )
    assert [a, a, b] == before
    assert binding.bind(q, [a], ["quantity_raw_not_in_field_evidence"]) is None
    assert (
        binding.bind(q, [dict(a, end_char=99)], ["numeric_raw_requires_review"]) is None
    )
