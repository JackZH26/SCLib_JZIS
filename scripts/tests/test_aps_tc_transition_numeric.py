"""Numeric proof admission rejects altered values, sources, scopes and proofs."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from ingestion.materials_ner import aps_tc_transition_numeric as m
from ingestion.materials_ner.contract import Quantity
from ingestion.materials_ner.sources import Bundle, Document, make_blocks, sha


def fixture():
    text = "Synthetic observation: Tconset≈7 K in specimen A."
    block = make_blocks("main", [("synthetic", text)])[0]
    doc = Document(
        id="main",
        source_uri="urn:synthetic",
        source_sha256=sha(text.encode()),
        source_kind="original_text",
        role="main",
        publication_version="synthetic",
        version_status="verified",
        processing_permission="allowed",
        redistribution_permission="allowed",
        coverage="complete_document",
        parser="synthetic",
    )
    bundle = Bundle(
        version="materials-source-bundle/1",
        work_id="synthetic",
        title="Synthetic",
        family=None,
        source_status="current",
        supplement_status="not_applicable",
        documents=[doc],
        blocks=[block],
        acquisition_notes=[],
    )
    q = Quantity(
        status="reported",
        relation="exact",
        raw="Tconset≈7 K",
        value=7.0,
        unit="K",
        approximate=True,
    )
    e = SimpleNamespace(
        field="/quantity",
        block_id=block.id,
        start_char=0,
        end_char=len(text),
        quote=text,
    )
    scope = dict(passages=[dict(block_id=block.id, start_char=0, end_char=len(text))])
    proof = m.label.bind(q, [vars(e)], ["numeric_raw_requires_review"])
    return q, [e], bundle, scope, proof


def test_finite_source_resolution_keeps_original_and_original_rejection():
    q, evidence, bundle, scope, proof = fixture()
    before = deepcopy(
        (q.model_dump(), [vars(e) for e in evidence], bundle.model_dump(), scope, proof)
    )
    resolved = m.source_bound_quantity(q, evidence, bundle, scope, proof)
    assert resolved["original_source_issue"] == ["numeric_raw_requires_review"]
    assert resolved["retained_proof"] == proof
    assert resolved["original_quantity"] == q.model_dump()
    assert m.quantities_v2.quantity_source_issues("tc", q, evidence, "/quantity") == [
        "numeric_raw_requires_review"
    ]
    assert (
        q.model_dump(),
        [vars(e) for e in evidence],
        bundle.model_dump(),
        scope,
        proof,
    ) == before


@pytest.mark.parametrize(
    "change",
    [
        dict(value=8.0),
        dict(unit="mK"),
        dict(approximate=False),
        dict(raw="Tcoffset≈7 K"),
        dict(raw="Tconset≈7 K ± 1 K"),
    ],
)
def test_quantity_changes_cannot_borrow_old_proof(change):
    q, e, bundle, scope, proof = fixture()
    with pytest.raises(ValueError):
        m.source_bound_quantity(q.model_copy(update=change), e, bundle, scope, proof)


@pytest.mark.parametrize(
    "mutation", ["scope", "quote", "offset", "wrong_field", "source", "foreign_block"]
)
def test_only_actual_quantity_field_within_paid_source_is_admitted(mutation):
    q, e, bundle, scope, proof = fixture()
    if mutation == "scope":
        scope["passages"][0]["end_char"] -= 1
    elif mutation == "quote":
        e[0].quote = "Unretained Tconset≈7 K"
    elif mutation == "offset":
        e[0].start_char += 1
    elif mutation == "wrong_field":
        e[0].field = "/definition/criterion_raw"
    elif mutation == "source":
        bundle.blocks[0].text = "Changed source"
    else:
        e[0].block_id = "foreign"
    with pytest.raises(ValueError):
        m.source_bound_quantity(q, e, bundle, scope, proof)


@pytest.mark.parametrize(
    "mutation",
    ["policy", "expression", "literal", "position", "omit_witness", "extra_witness"],
)
def test_retained_proof_must_be_reproduced_exactly(mutation):
    q, e, bundle, scope, proof = fixture()
    if mutation == "policy":
        proof["policy"] = "new-policy"
    elif mutation == "expression":
        proof["numeric_expression"] = "≈ 8 K"
    elif mutation == "literal":
        proof["witnesses"][0]["source_literal"] = "Tconset≈8 K"
    elif mutation == "position":
        proof["witnesses"][0]["start_char"] += 1
    elif mutation == "omit_witness":
        proof["witnesses"] = []
    else:
        proof["witnesses"].append(deepcopy(proof["witnesses"][0]))
    with pytest.raises(ValueError):
        m.source_bound_quantity(q, e, bundle, scope, proof)


@pytest.mark.parametrize("policy", [m.POLICY, "unknown"])
def test_unknown_graph_lineage_or_policy_cannot_enter(policy):
    with pytest.raises(ValueError):
        m.project({}, {}, None, policy=policy)
