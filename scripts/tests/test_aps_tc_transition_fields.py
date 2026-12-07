"""Synthetic integrity checks; no private publisher text or runtime paths."""

from copy import deepcopy
from hashlib import sha256
from types import SimpleNamespace

import pytest

from ingestion.materials_ner import aps_tc_transition_fields as m


def fixture():
    text = "Synthetic sample A: onset near 7 K at 4 GPa."
    e = dict(
        field="/quantity",
        block_id="test:b0",
        start_char=0,
        end_char=len(text),
        quote=text,
    )
    graph = dict(
        outcome="incomplete",
        processed_block_ids=["test:b0"],
        unread_block_ids=[],
        samples=[dict(label="sample A", target_kind="film", evidence=[])],
        states=[dict(pressure=dict(regime="nonambient"), evidence=[])],
        protocols=[dict(method="resistance", evidence=[])],
        results=[
            dict(
                quantity=dict(raw="near 7 K", value=7.0),
                definition=dict(criterion="onset"),
                evidence=[e],
            )
        ],
    )
    bundle = SimpleNamespace(blocks=[SimpleNamespace(id="test:b0", text=text)])
    scope = dict(passages=[dict(block_id="test:b0", start_char=0, end_char=len(text))])
    return graph, bundle, scope, ("test:b0", 0, len(text))


def test_exact_paid_witness_and_append_preserve_original():
    graph, bundle, scope, loc = fixture()
    old = deepcopy(graph)
    w = m.original_witness(graph, bundle, scope, loc)
    proofs = []
    m.append_witness(graph, "results", "/origin", w, proofs)
    m.evidence_delta(old, graph)
    assert (
        proofs[0]["source"]["quote_sha256"] == sha256(w["quote"].encode()).hexdigest()
    )
    assert old["results"][0]["evidence"] == graph["results"][0]["evidence"][:1]


@pytest.mark.parametrize(
    "mutation",
    [
        "value",
        "criterion",
        "pressure",
        "sample",
        "complete",
        "drop_evidence",
        "rewrite_evidence",
    ],
)
def test_rejects_science_or_old_evidence_changes(mutation):
    graph, _, _, _ = fixture()
    new = deepcopy(graph)
    if mutation == "value":
        new["results"][0]["quantity"]["value"] = 8.0
    elif mutation == "criterion":
        new["results"][0]["definition"]["criterion"] = "zero"
    elif mutation == "pressure":
        new["states"][0]["pressure"]["regime"] = "explicit_ambient"
    elif mutation == "sample":
        new["samples"][0]["label"] = "sample B"
    elif mutation == "complete":
        new["outcome"] = "complete"
    elif mutation == "drop_evidence":
        new["results"][0]["evidence"] = []
    else:
        new["results"][0]["evidence"][0]["quote"] = "replaced source"
    with pytest.raises(ValueError):
        m.evidence_delta(graph, new)


@pytest.mark.parametrize(
    "mutation", ["scope", "source", "quote", "unprocessed", "foreign_range"]
)
def test_rejects_unpaid_or_changed_witnesses(mutation):
    graph, bundle, scope, loc = fixture()
    if mutation == "scope":
        scope["passages"][0]["end_char"] -= 1
    elif mutation == "source":
        bundle.blocks[0].text = "X" + bundle.blocks[0].text[1:]
    elif mutation == "quote":
        graph["results"][0]["evidence"][0]["quote"] = "fake"
    elif mutation == "unprocessed":
        graph["processed_block_ids"] = []
    else:
        loc = (loc[0], 1, loc[2])
    with pytest.raises(ValueError):
        m.original_witness(graph, bundle, scope, loc)


def test_duplicate_new_binding_rejected():
    graph, bundle, scope, loc = fixture()
    w = m.original_witness(graph, bundle, scope, loc)
    m.append_witness(graph, "results", "/origin", w, [])
    with pytest.raises(ValueError, match="duplicate_binding"):
        m.append_witness(graph, "results", "/origin", w, [])


@pytest.mark.parametrize("policy", [m.POLICY, "invented-policy"])
def test_unknown_capsules_or_policies_never_project(policy):
    with pytest.raises(ValueError):
        m.project({}, None, policy=policy)
