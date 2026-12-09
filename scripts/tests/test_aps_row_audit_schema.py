"""Regression: a valid global anchor must not bind another paper's row."""

from copy import deepcopy
import importlib.util
from pathlib import Path

import jsonschema
import pytest

SPEC = importlib.util.spec_from_file_location(
    "aps_row_audit_under_test",
    Path(__file__).resolve().parents[2]
    / "ingestion/ingestion/materials_ner/aps_row_audit_schema.py",
)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def fixture():
    chunk = {
        "cases": [
            {"row_id": "1" * 64, "doi": "10.0000/a", "anchors": {"a" * 64: {}}},
            {"row_id": "2" * 64, "doi": "10.0000/b", "anchors": {"b" * 64: {}}},
        ]
    }
    output = {
        "records": {
            case["row_id"]: {
                "row_id": case["row_id"],
                "verdict": "incorrect" if i == 0 else "indeterminate",
                "disposition": "quarantined",
                "source_checked": True,
                "checked_evidence_ids": list(case["anchors"]),
                "rationale": "Uncertainty is missing."
                if i == 0
                else "Ownership is unresolved.",
            }
            for i, case in enumerate(chunk["cases"])
        }
    }
    return chunk, output


def test_cross_paper_anchor_is_rejected_by_schema_and_local_parser():
    chunk, output = fixture()
    output["records"]["1" * 64]["checked_evidence_ids"].append("b" * 64)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(output, audit.output_schema(chunk))
    with pytest.raises(ValueError, match="not_source_bound"):
        audit.parse_records(output, chunk)


def test_negative_and_uncertain_rows_survive_unchanged_in_source_order():
    chunk, output = fixture()
    before = deepcopy(output)
    output["records"] = dict(reversed(list(output["records"].items())))
    jsonschema.validate(output, audit.output_schema(chunk))
    result = audit.parse_records(output, chunk)
    assert result == list(before["records"].values())
    result[0]["checked_evidence_ids"].clear()
    assert output == before


@pytest.mark.parametrize("fault", ["missing", "extra", "wrong_row_id", "unknown_field"])
def test_schema_rejects_incomplete_or_ambiguous_identity(fault):
    chunk, output = fixture()
    if fault == "missing":
        del output["records"]["1" * 64]
    elif fault == "extra":
        output["records"]["3" * 64] = deepcopy(output["records"]["1" * 64])
    elif fault == "wrong_row_id":
        output["records"]["1" * 64]["row_id"] = "2" * 64
    else:
        output["records"]["1" * 64]["normalized_verdict"] = "correct"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(output, audit.output_schema(chunk))
    with pytest.raises(ValueError):
        audit.parse_records(output, chunk)


@pytest.mark.parametrize(
    "field,value",
    [
        ("disposition", "accepted"),
        ("source_checked", False),
        ("source_checked", 1),
        ("checked_evidence_ids", []),
        ("checked_evidence_ids", ["f" * 64]),
        ("rationale", "  "),
    ],
)
def test_local_validation_keeps_scientific_and_source_gates(field, value):
    chunk, output = fixture()
    output["records"]["1" * 64][field] = value
    with pytest.raises(ValueError, match="not_source_bound"):
        audit.parse_records(output, chunk)


@pytest.mark.parametrize("fault", ["duplicate", "empty_anchors", "oversize"])
def test_ambiguous_or_unbounded_requests_fail_before_schema_construction(fault):
    chunk, _ = fixture()
    if fault == "duplicate":
        chunk["cases"].append(deepcopy(chunk["cases"][0]))
    elif fault == "empty_anchors":
        chunk["cases"][0]["anchors"] = {}
    else:
        chunk["cases"] *= 5
    with pytest.raises(ValueError):
        audit.output_schema(chunk)


def payload(cases):
    contexts = {audit._digest(b): b for c in cases for b in c["original_context"]}
    return {
        "cases": [
            {
                **{k: v for k, v in c.items() if k != "original_context"},
                "context_ids": [audit._digest(b) for b in c["original_context"]],
            }
            for c in cases
        ],
        "contexts": contexts,
    }


def request(chunk):
    return {"input": audit._canonical(chunk), "schema": audit.output_schema(chunk)}


@pytest.mark.parametrize("text", ["x" * 55000, '中文💎\\"\n' * 9000])
def test_long_source_retains_every_character_and_complete_original_anchors(text):
    chunk, _ = fixture()
    case = {
        **chunk["cases"][0],
        "core_to_verify": {"pressure": "unknown"},
        "original_context": [{"block_id": "b1", "locator": "body/p[1]", "text": text}],
    }
    before = deepcopy(case)
    pieces = list(audit.iter_chunks([case], payload, request))
    assert len(pieces) > 1
    fragments = []
    for piece in pieces:
        assert sum(len(b["text"]) for b in piece["contexts"].values()) <= 25000
        assert len(audit._canonical(request(piece)).encode()) + 1024 <= 60000
        row = piece["cases"][0]
        assert row["anchors"] == case["anchors"]
        assert row["core_to_verify"] == case["core_to_verify"]
        fragments.extend(piece["contexts"][key] for key in row["context_ids"])
    cursor = 0
    for block in fragments:
        assert block["start_char"] == cursor
        cursor = block["end_char"]
        assert block["original_block_sha256"] == audit._digest(
            case["original_context"][0]
        )
    assert cursor == len(text)
    assert "".join(b["text"] for b in fragments) == text
    assert case == before


def test_shared_context_preserves_all_rows_and_caps_each_request_at_eight():
    base = fixture()[0]["cases"][0]
    source = [
        {
            **base,
            "row_id": f"{i:064x}",
            "original_context": [{"block_id": "b1", "text": "original source"}],
        }
        for i in range(10)
    ]
    pieces = list(audit.iter_chunks(source, payload, request))
    assert [len(p["cases"]) for p in pieces] == [8, 2]
    assert [c["row_id"] for p in pieces for c in p["cases"]] == [
        c["row_id"] for c in source
    ]
    assert all(len(p["contexts"]) == 1 for p in pieces)


def test_complete_request_budget_counts_schema_and_unbounded_anchors_fail():
    case = {**fixture()[0]["cases"][0], "original_context": [{"text": "x" * 20000}]}

    def large_request(chunk):
        return {**request(chunk), "schema_metadata": "z" * 43000}

    pieces = list(audit.iter_chunks([case], payload, large_request))
    assert len(pieces) > 1
    assert all(
        len(audit._canonical(large_request(p)).encode()) + 1024 <= 60000 for p in pieces
    )
    case["anchors"]["a" * 64] = {"quote": "z" * 61000}
    with pytest.raises(ValueError, match="core_and_anchors_exceed_budget"):
        list(audit.iter_chunks([case], payload, request))
