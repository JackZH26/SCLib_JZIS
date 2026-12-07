"""Diagnose every row of a retained malformed return without accepting any row.

The original response is never filtered, repaired, or presented as a successful
Responses call. A local binding pass alone is not a new scientific review.
"""

from copy import deepcopy
import json
import re

from .contract import digest

POLICY = "aps-retired-row-binding-diagnostic/1"
FIELDS = {"row_id", "verdict", "disposition", "source_checked", "checked_evidence_ids", "rationale"}


def require(ok, reason):
    if not ok:
        raise ValueError("aps_retired_row_" + reason)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate_json_field")
        result[key] = value
    return result


def diagnose(raw, chunk, expected_failures):
    """Report row-local binding validity for a globally failed complete response."""
    require(
        raw.get("status") == "completed"
        and raw.get("service_tier") == "default"
        and isinstance(raw.get("id"), str)
        and raw["id"]
        and re.fullmatch(r"gpt-6-luna(?:-.+)?", raw.get("model", "")),
        "response_header",
    )
    parts = [
        c for m in raw.get("output", []) if m.get("type") == "message" for c in m.get("content", [])
    ]
    require(parts and not any(c.get("type") == "refusal" for c in parts), "response_refusal")
    output = json.loads(
        "".join(c["text"] for c in parts if c.get("type") == "output_text"),
        object_pairs_hook=_unique_object,
    )
    require(
        isinstance(output, dict)
        and set(output) == {"records"}
        and isinstance(output["records"], list),
        "complete_output_shape",
    )
    cases = chunk["cases"]
    require(1 <= len(cases) <= 8 and len({c["row_id"] for c in cases}) == len(cases), "case_scope")
    expected = {c["row_id"]: c for c in cases}
    for case in cases:
        require(
            re.fullmatch(r"[0-9a-f]{64}", case["row_id"])
            and case["anchors"]
            and all(re.fullmatch(r"[0-9a-f]{64}", key) for key in case["anchors"])
            and not case.get("context_part"),
            "whole_case_identity",
        )
        require(
            all(
                key in chunk["contexts"] and digest(chunk["contexts"][key]) == key
                for key in case["context_ids"]
            ),
            "context_identity",
        )
    records = output["records"]
    require(
        len(records) == len(cases)
        and all(isinstance(r, dict) for r in records)
        and {r.get("row_id") for r in records} == set(expected),
        "missing_extra_or_duplicate_row",
    )
    observations, failures = [], []
    for record in records:
        require(
            set(record) == FIELDS
            and record["verdict"] in {"correct", "incorrect", "indeterminate"}
            and record["disposition"] in {"accepted", "quarantined"}
            and not (record["disposition"] == "accepted" and record["verdict"] != "correct")
            and record["source_checked"] is True
            and isinstance(record["checked_evidence_ids"], list)
            and record["checked_evidence_ids"]
            and all(isinstance(x, str) for x in record["checked_evidence_ids"])
            and len(set(record["checked_evidence_ids"])) == len(record["checked_evidence_ids"])
            and isinstance(record["rationale"], str)
            and record["rationale"].strip(),
            "only_unknown_anchor_failure_allowed",
        )
        case = expected[record["row_id"]]
        unknown = sorted(set(record["checked_evidence_ids"]) - set(case["anchors"]))
        if unknown:
            failures.append(dict(row_id=record["row_id"], unknown_evidence_ids=unknown))
        observations.append(
            dict(
                row_id=record["row_id"],
                original_case_sha256=digest(case),
                retained_record=deepcopy(record),
                local_binding_valid=not unknown,
                unknown_evidence_ids=unknown,
                foreign_anchor_owners={
                    key: [c["row_id"] for c in cases if key in c["anchors"]] for key in unknown
                },
                scientific_verdict_accepted=False,
                prior_verdict_reusable=False,
            )
        )
    require(failures and failures == expected_failures, "retired_failure_set_changed")
    return dict(
        schema=POLICY,
        response_semantic_sha256=digest(raw),
        chunk_sha256=digest(chunk),
        original_records_sha256=digest(records),
        retained_records=deepcopy(records),
        binding_failures=failures,
        rows=observations,
        whole_response_valid=False,
        response_rewritten=False,
        scientific_verdict_accepted=False,
        provider_calls=0,
        dispatch_authorized=False,
        scientific_acceptance=False,
        published=False,
    )
