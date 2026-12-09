"""Candidate-local evidence bindings for a future, explicitly versioned audit.

This pure component neither changes existing Responses request identities nor
reconciles failed responses. Existing evidence and ledger holds stay intact.
Runtime adoption must use a new policy, new request hashes, and explicit scope.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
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
SOURCE_CHARS = 25000
INPUT_BOUND = 60000
INPUT_OVERHEAD = 1024


def _canonical(value):
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )


def _digest(value):
    return hashlib.sha256(_canonical(value).encode()).hexdigest()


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


def iter_chunks(cases, payload, request_body):
    """Keep complete candidate anchors while partitioning every context character.

    This opt-in partition has its own request policy. It never changes legacy
    chunking or reuses a response across changed source/request identities.
    """
    if len({c["row_id"] for c in cases}) != len(cases):
        raise ValueError("aps_row_audit_duplicate_case")

    def fits(items):
        if len(items) > 8:
            return False
        chunk = payload(items)
        return (
            sum(len(b["text"]) for b in chunk["contexts"].values()) <= SOURCE_CHARS
            and len(_canonical(request_body(chunk)).encode()) + INPUT_OVERHEAD <= INPUT_BOUND
        )

    def split(case):
        if fits([case]):
            return [case]
        base = {k: v for k, v in case.items() if k != "original_context"}
        placeholder = {"index": 10**20, "count": 10**20}

        def bounded(blocks):
            return fits([{**base, "context_part": placeholder, "original_context": blocks}])

        if not bounded([]):
            raise ValueError("aps_row_audit_core_and_anchors_exceed_budget")
        groups, pending = [], []
        for block in case["original_context"]:
            source = block["text"]
            metadata = {k: v for k, v in block.items() if k != "text"}
            block_pin = _digest(block)

            def fragment(start, end):
                return {
                    "original_block_sha256": block_pin,
                    "original_block": metadata,
                    "start_char": start,
                    "end_char": end,
                    "text": source[start:end],
                }

            start = 0
            while True:
                if bounded([*pending, fragment(start, len(source))]):
                    pending.append(fragment(start, len(source)))
                    break
                low, high = start, len(source)
                while low < high:
                    mid = (low + high + 1) // 2
                    if bounded([*pending, fragment(start, mid)]):
                        low = mid
                    else:
                        high = mid - 1
                if low == start and not pending:
                    raise ValueError("aps_row_audit_context_metadata_exceeds_budget")
                if low > start:
                    pending.append(fragment(start, low))
                    start = low
                groups.append(pending)
                pending = []
        if pending:
            groups.append(pending)
        return [
            {
                **base,
                "context_part": {"index": i + 1, "count": len(groups)},
                "original_context": blocks,
            }
            for i, blocks in enumerate(groups)
        ]

    pending = []
    for case in cases:
        for part in split(case):
            if pending and (
                part["row_id"] in {c["row_id"] for c in pending} or not fits([*pending, part])
            ):
                yield payload(pending)
                pending = []
            pending.append(part)
    if pending:
        yield payload(pending)
