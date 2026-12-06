"""Candidate-local evidence bindings for a future, explicitly versioned audit.

This pure component neither changes existing Responses request identities nor
reconciles failed responses. Existing evidence and ledger holds stay intact.
Runtime adoption must use a new policy, new request hashes, and explicit scope.
"""

from __future__ import annotations

from copy import deepcopy
import re

POLICY = "aps-row-bound-audit-output/1"
FIELDS = frozenset(
    {
        "row_id",
        "verdict",
        "disposition",
        "source_checked",
        "checked_evidence_ids",
        "rationale",
    }
)


def _cases(chunk):
    cases = chunk.get("cases")
    if not isinstance(cases, list) or not 1 <= len(cases) <= 8:
        raise ValueError("aps_row_audit_case_limit")
    seen = set()
    for case in cases:
        identity = case.get("row_id")
        anchors = case.get("anchors")
        if (
            not isinstance(identity, str)
            or not re.fullmatch(r"[0-9a-f]{64}", identity)
            or identity in seen
            or not isinstance(anchors, dict)
            or not anchors
            or any(
                not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key)
                for key in anchors
            )
        ):
            raise ValueError("aps_row_audit_case_identity")
        seen.add(identity)
    return cases


def output_schema(chunk):
    """Require one object per row, with evidence enums scoped to that row."""
    rows = {}
    for case in _cases(chunk):
        identity = case["row_id"]
        props = {
            "row_id": {"type": "string", "enum": [identity]},
            "verdict": {
                "type": "string",
                "enum": ["correct", "incorrect", "indeterminate"],
            },
            "disposition": {
                "type": "string",
                "enum": ["accepted", "quarantined"],
            },
            "source_checked": {"type": "boolean"},
            "checked_evidence_ids": {
                "type": "array",
                "items": {"type": "string", "enum": sorted(case["anchors"])},
            },
            "rationale": {"type": "string"},
        }
        rows[identity] = {
            "type": "object",
            "properties": props,
            "required": list(props),
            "additionalProperties": False,
        }
    return {
        "type": "object",
        "properties": {
            "records": {
                "type": "object",
                "properties": rows,
                "required": list(rows),
                "additionalProperties": False,
            }
        },
        "required": ["records"],
        "additionalProperties": False,
    }


def parse_records(output, chunk):
    """Fail closed; preserve every verdict and rationale without repairing IDs."""
    cases = _cases(chunk)
    expected = {case["row_id"] for case in cases}
    if (
        not isinstance(output, dict)
        or set(output) != {"records"}
        or not isinstance(output["records"], dict)
        or set(output["records"]) != expected
    ):
        raise ValueError("aps_row_audit_missing_or_extra_verdict")
    result = []
    for case in cases:
        row = output["records"][case["row_id"]]
        if not isinstance(row, dict) or set(row) != FIELDS:
            raise ValueError("aps_row_audit_verdict_shape")
        evidence = row["checked_evidence_ids"]
        if (
            row["row_id"] != case["row_id"]
            or row["verdict"] not in ("correct", "incorrect", "indeterminate")
            or row["disposition"] not in ("accepted", "quarantined")
            or (row["verdict"] != "correct" and row["disposition"] == "accepted")
            or row["source_checked"] is not True
            or not isinstance(evidence, list)
            or not evidence
            or any(not isinstance(key, str) or key not in case["anchors"] for key in evidence)
            or not isinstance(row["rationale"], str)
            or not row["rationale"].strip()
        ):
            raise ValueError("aps_row_audit_verdict_not_source_bound")
        result.append(deepcopy(row))
    return result
