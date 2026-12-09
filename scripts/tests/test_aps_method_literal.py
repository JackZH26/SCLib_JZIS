"""Exact method binding must not infer scientific quantities or ownership."""

from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "method_literal", Path(__file__).resolve().parents[1] / "aps_ner_method_literal.py"
)
method = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(method)


def fact():
    return dict(
        method_raw="resistance measurements",
        origin="measured",
        pressure={"value": 28, "approximate": False},
        tc_criterion="unspecified",
        evidence=[dict(passage_id="p1", quote="The sample has a transition.")],
    )


def test_exact_unique_literal_adds_only_the_original_quote():
    original = fact()
    views = [dict(passage_id="p2", text="We performed resistance measurements here.")]
    before = deepcopy((original, views))
    quote, span = method.unique_quote(original, views)
    assert views[0]["text"][slice(*span)] == original["method_raw"]
    assert quote == dict(passage_id="p2", quote=original["method_raw"])
    revised = deepcopy(original)
    revised["evidence"].append(quote)
    method.append_only(original, revised, quote)
    assert (original, views) == before


@pytest.mark.parametrize(
    "texts",
    [
        [],
        ["a paraphrased resistance study"],
        ["resistance measurements; resistance measurements"],
        ["resistance measurements", "resistance measurements"],
        ["magnetoresistance measurements"],
        ["resistance measurements_extra"],
    ],
)
def test_absent_ambiguous_paraphrased_and_subword_literals_are_not_bound(texts):
    with pytest.raises(ValueError, match="missing_or_ambiguous"):
        method.unique_quote(
            fact(), [dict(passage_id=str(i), text=text) for i, text in enumerate(texts)]
        )


@pytest.mark.parametrize(
    "field,value", [("method_raw", None), ("method_raw", ""), ("origin", "cited")]
)
def test_no_method_or_nonprimary_fact_cannot_gain_one(field, value):
    original = fact()
    original[field] = value
    with pytest.raises(ValueError):
        method.unique_quote(
            original, [dict(passage_id="p2", text="resistance measurements")]
        )


def test_existing_evidence_is_not_rewritten_as_a_new_repair():
    original = fact()
    original["evidence"].append(
        dict(passage_id="p2", quote="Our resistance measurements were repeated.")
    )
    with pytest.raises(ValueError, match="already_quoted"):
        method.unique_quote(original, [])


def test_duplicate_passage_ids_cannot_choose_another_source():
    with pytest.raises(ValueError, match="duplicate_passage"):
        method.unique_quote(
            fact(),
            [
                dict(passage_id="p", text="resistance measurements"),
                dict(passage_id="p", text="other"),
            ],
        )


@pytest.mark.parametrize(
    "fault",
    ["pressure", "method", "origin", "criterion", "old_evidence", "extra_field"],
)
def test_evidence_append_does_not_authorize_other_edits(fault):
    original = fact()
    quote = dict(passage_id="p2", quote=original["method_raw"])
    revised = deepcopy(original)
    revised["evidence"].append(quote)
    if fault == "pressure":
        revised["pressure"]["approximate"] = True
    elif fault == "method":
        revised["method_raw"] = "van der Pauw"
    elif fault == "origin":
        revised["origin"] = "cited"
    elif fault == "criterion":
        revised["tc_criterion"] = "onset"
    elif fault == "old_evidence":
        revised["evidence"].pop(0)
    else:
        revised["inferred"] = True
    with pytest.raises(ValueError):
        method.append_only(original, revised, quote)


def graphs():
    old_evidence = dict(
        block_id="original", start_char=0, end_char=4, quote="fact", field="/source"
    )
    witness = dict(block_id="method", start_char=5, end_char=9, quote="text")
    before = {
        name: [dict(id="1", evidence=[deepcopy(old_evidence)])]
        for name in ("samples", "states", "protocols", "results")
    }
    before["protocols"][0]["method"] = None
    before["results"][0]["quantity"] = {"value": 3, "approximate": False}
    after = deepcopy(before)
    after["protocols"][0]["method"] = witness["quote"]
    for group in after:
        after[group][0]["evidence"].append({**witness, "field": "/source"})
    return before, after, witness


def test_graph_allows_only_bound_method_and_unchanged_original_evidence():
    args = graphs()
    saved = deepcopy(args)
    method.graph_delta(*args)
    assert args == saved


@pytest.mark.parametrize(
    "fault",
    [
        "quantity",
        "ownership",
        "pressure",
        "old_quote",
        "new_quote",
        "new_anchor",
        "field",
        "method",
        "missing_added_evidence",
    ],
)
def test_unrelated_graph_or_evidence_changes_are_rejected(fault):
    before, after, witness = graphs()
    if fault == "quantity":
        after["results"][0]["quantity"]["approximate"] = True
    elif fault == "ownership":
        after["samples"][0]["id"] = "different"
    elif fault == "pressure":
        after["states"][0]["pressure"] = "ambient"
    elif fault == "old_quote":
        after["results"][0]["evidence"][0]["quote"] = "rewritten"
    elif fault == "new_quote":
        after["results"][0]["evidence"][-1]["quote"] = "invented"
    elif fault == "new_anchor":
        after["results"][0]["evidence"][-1]["block_id"] = "foreign"
    elif fault == "field":
        after["results"][0]["evidence"][-1]["field"] = "/another"
    elif fault == "method":
        after["protocols"][0]["method"] = "inferred"
    else:
        after["results"][0]["evidence"].pop()
    with pytest.raises(ValueError):
        method.graph_delta(before, after, witness)


def protocol_view():
    text = (
        "XRD. "
        + " ".join(
            [method.VP_START, *method.VP_QUALIFIERS, method.VP_METHOD, method.VP_END]
        )
        + " High-pressure PL spectra used silicone oil."
    )
    return dict(passage_id="p11", block_id="main:b00011", text=text)


def test_protocol_span_preserves_resistance_conditions_and_excludes_separate_pl_setup():
    view = protocol_view()
    _, quote, (start, end) = method.vp_protocol_quote([view])
    assert view["text"][start:end] == quote["quote"]
    assert all(s in quote["quote"] for s in method.VP_QUALIFIERS)
    assert method.VP_METHOD in quote["quote"]
    assert "silicone oil" not in quote["quote"]
    assert "High-pressure PL" not in quote["quote"]


@pytest.mark.parametrize(
    "fault",
    [
        "no_medium_removed",
        "c_axis_removed",
        "wrong_block",
        "pl_inside",
        "missing_end",
        "ambiguous",
    ],
)
def test_incomplete_or_wrong_protocol_scope_is_not_used(fault):
    view = protocol_view()
    if fault == "no_medium_removed":
        view["text"] = view["text"].replace(method.VP_QUALIFIERS[0], "different")
    elif fault == "c_axis_removed":
        view["text"] = view["text"].replace(method.VP_QUALIFIERS[1], "different")
    elif fault == "wrong_block":
        view["block_id"] = "another"
    elif fault == "pl_inside":
        view["text"] = view["text"].replace(
            method.VP_END, "silicone oil " + method.VP_END
        )
    elif fault == "missing_end":
        view["text"] = view["text"].replace(method.VP_END, "different")
    views = [view, deepcopy(view)] if fault == "ambiguous" else [view]
    with pytest.raises(ValueError, match="finite_resistance_protocol_required"):
        method.vp_protocol_quote(views)


def protocol_facts():
    original = fact()
    original["measurement_context_raw"] = (
        "four-probe configuration on the ab plane of the sample"
    )
    _, quote, _ = method.vp_protocol_quote([protocol_view()])
    revised = deepcopy(original)
    revised.update(method_raw=method.VP_METHOD, measurement_context_raw=quote["quote"])
    revised["evidence"].append(quote)
    return original, revised, quote


def test_protocol_expansion_keeps_original_geometry_and_all_other_fact_fields():
    args = protocol_facts()
    before = deepcopy(args)
    method.expand_protocol(*args)
    assert args == before


@pytest.mark.parametrize(
    "fault",
    ["pressure", "criterion", "origin", "old_context", "old_evidence", "method"],
)
def test_protocol_expansion_cannot_change_scientific_values_or_drop_source(fault):
    original, revised, quote = protocol_facts()
    if fault == "pressure":
        revised["pressure"]["value"] = 30
    elif fault == "criterion":
        revised["tc_criterion"] = "onset"
    elif fault == "origin":
        revised["origin"] = "cited"
    elif fault == "old_context":
        original["measurement_context_raw"] = "geometry absent from the new quote"
    elif fault == "old_evidence":
        revised["evidence"].pop(0)
    else:
        revised["method_raw"] = "unsubstantiated method"
    with pytest.raises(ValueError):
        method.expand_protocol(original, revised, quote)
