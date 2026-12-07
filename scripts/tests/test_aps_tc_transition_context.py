from copy import deepcopy
from hashlib import sha256

import pytest

from ingestion.materials_ner import aps_tc_transition_context as m

OLD_CONTEXT = "Synthetic measurement with field parallel to the c axis."
SOURCE_CONTEXT = OLD_CONTEXT[:-1] + m.SOURCE_SUFFIX
AMBIENT = "Synthetic Figure 1 context at ambient pressure."


@pytest.fixture(autouse=True)
def synthetic_source_pins(monkeypatch):
    monkeypatch.setattr(
        m, "OLD_CONTEXT_SHA256", sha256(OLD_CONTEXT.encode()).hexdigest()
    )
    monkeypatch.setattr(m, "AMBIENT_SHA256", sha256(AMBIENT.encode()).hexdigest())


def witness(text, block, passage, original=None):
    original = text if original is None else original
    return dict(
        block_id=block,
        passage_id=passage,
        start_char=10,
        end_char=10 + len(original),
        quote=original,
        reading_quote=text,
        quote_sha256=sha256(original.encode()).hexdigest(),
    )


def inputs():
    fact = dict(
        material_as_written="MgTi2O4",
        origin="measured",
        measurement_context_raw=OLD_CONTEXT,
        evidence=[dict(passage_id="p12", quote=OLD_CONTEXT)],
        pressure=None,
        pressure_regime="explicit_ambient",
        pressure_statement="at ambient pressure",
        tc=dict(raw="Tcoffset≈3 K", approximate=True, value=3, unit="K"),
        tc_criterion="unspecified",
        criterion_raw="intersection of two straight lines",
        sample_context="sample No. 2",
    )
    return (
        fact,
        witness(SOURCE_CONTEXT, "main:b00011", "p12"),
        witness(
            AMBIENT,
            "main:b00014",
            "p15",
            AMBIENT.replace("Figure 1", "Figure\u00a01"),
        ),
    )


def test_separate_revision_preserves_scientific_fields_and_provider_evidence():
    fact, context, ambient = inputs()
    before = deepcopy(fact)
    revised, proof = m.propose(fact, context, ambient)
    assert fact == before
    assert revised["measurement_context_raw"] == SOURCE_CONTEXT
    assert revised["evidence"][: len(fact["evidence"])] == fact["evidence"]
    for field in fact.keys() - {"measurement_context_raw", "evidence"}:
        assert revised[field] == fact[field]
    assert revised["pressure"] is None
    assert revised["tc_criterion"] == "unspecified"
    assert proof["source_witnesses"][1]["quote"] == ambient["quote"]
    assert proof["new_source_review_required"] and not proof["scientific_acceptance"]
    m.validate_revision(fact, revised, proof)


@pytest.mark.parametrize(
    "field,value",
    [
        ("sample_context", "sample No. 1"),
        ("pressure", {"value": 0, "unit": "GPa"}),
        ("tc", {"value": 5.6, "unit": "K"}),
        ("tc_criterion", "zero_resistance"),
        ("criterion_raw", "90% of normal resistance"),
        ("measurement_context_raw", "at zero field"),
    ],
)
def test_proposal_replay_rejects_scientific_or_context_changes(field, value):
    fact, context, ambient = inputs()
    revised, proof = m.propose(fact, context, ambient)
    revised[field] = value
    with pytest.raises(ValueError, match="unapproved_fields"):
        m.validate_revision(fact, revised, proof)


@pytest.mark.parametrize(
    "change",
    [
        dict(block_id="main:b00024"),
        dict(passage_id="p20"),
        dict(start_char=-1),
        dict(end_char=999),
        dict(quote_sha256="0" * 64),
        dict(reading_quote=OLD_CONTEXT),
        dict(quote="not " + SOURCE_CONTEXT),
    ],
)
def test_wrong_context_identity_or_incomplete_literal_rejected(change):
    fact, context, _ = inputs()
    with pytest.raises(ValueError, match="source_witness"):
        m.propose(fact, dict(context, **change))


def test_no_ambient_inference_from_an_unrelated_witness():
    fact, context, ambient = inputs()
    fact.update(pressure_regime="unknown", pressure_statement=None)
    with pytest.raises(ValueError, match="ambient_must_already"):
        m.propose(fact, context, ambient)
    revised, proof = m.propose(fact, context)
    assert revised["pressure_regime"] == "unknown"
    assert revised["pressure_statement"] is None
    assert len(proof["source_witnesses"]) == 1


def test_original_quote_cannot_be_removed_or_rewritten():
    fact, context, ambient = inputs()
    revised, proof = m.propose(fact, context, ambient)
    revised["evidence"].pop(0)
    with pytest.raises(ValueError, match="unapproved_fields"):
        m.validate_revision(fact, revised, proof)
    with pytest.raises(ValueError, match="retained_provider_quote"):
        m.propose(dict(fact, evidence=[]), context, ambient)


def test_no_generic_context_repair_or_acceptance_override():
    fact, context, ambient = inputs()
    with pytest.raises(ValueError, match="finite_original_context"):
        m.propose(dict(fact, measurement_context_raw="parallel to c"), context)
    revised, proof = m.propose(fact, context, ambient)
    proof["scientific_acceptance"] = True
    with pytest.raises(ValueError, match="unapproved_fields"):
        m.validate_revision(fact, revised, proof)
