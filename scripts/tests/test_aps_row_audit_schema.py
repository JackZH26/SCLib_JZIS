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
