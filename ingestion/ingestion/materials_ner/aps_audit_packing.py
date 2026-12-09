"""Opt-in coverage packing with independent source and request-size bounds.

Old audit inputs keep their historical serialized-character partition. This
policy budgets actual unique source characters and the entire strict-schema
request independently, including its enumerated evidence IDs.
"""

from __future__ import annotations

import hashlib
import json

POLICY = "aps-coverage-source-packing/1"
SOURCE_CHARS = 25000
INPUT_BOUND = 60000
INPUT_OVERHEAD = 1024
MAX_CASES = 8
FIELDS = ("block_id", "block_sha256", "start_char", "end_char")


def canonical(value):
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def bounds(chunk, request_body):
    return dict(
        source_chars=sum(len(b["text"]) for b in chunk["contexts"].values()),
        input_token_upper_bound=len(canonical(request_body(chunk)).encode()) + INPUT_OVERHEAD,
        cases=len(chunk["cases"]),
    )


def iter_pack(cases, payload, request_body):
    """Preserve every case/range; co-pack cases sharing the same source contexts.

    The callbacks are the existing, frozen payload and strict-schema builders.
    No tokenizer estimate, source deletion or alteration of a verdict is used.
    """
    if len({c["row_id"] for c in cases}) != len(cases):
        raise ValueError("aps_packing_duplicate_case")

    def fits(items):
        limits = bounds(payload(items), request_body)
        return (
            limits["source_chars"] <= SOURCE_CHARS
            and limits["input_token_upper_bound"] <= INPUT_BOUND
            and limits["cases"] <= MAX_CASES
        )

    def fragments(case):
        # Check original anchors even when the case fits without splitting.
        for block in case["original_context"]:
            anchor = {k: block[k] for k in FIELDS}
            if (
                case["anchors"].get(digest(anchor)) != anchor
                or len(block["text"]) != anchor["end_char"] - anchor["start_char"]
            ):
                raise ValueError("aps_packing_source_range_changed")
        if fits([case]):
            return [case]
        base = {k: v for k, v in case.items() if k not in {"original_context", "anchors"}}
        placeholder = dict(index=10**20, count=10**20)

        def piece(blocks):
            anchors = [dict((k, b[k]) for k in FIELDS) for b in blocks]
            return dict(
                **base,
                original_context=blocks,
                anchors={digest(a): a for a in anchors},
                context_part=placeholder,
            )

        if not fits([piece([])]):
            raise ValueError("aps_packing_candidate_core_needs_review")
        groups, pending = [], []
        for block in case["original_context"]:
            text = block["text"]
            start = 0

            def fragment(end):
                return {
                    **block,
                    "start_char": block["start_char"] + start,
                    "end_char": block["start_char"] + end,
                    "text": text[start:end],
                }

            while True:
                if fits([piece([*pending, fragment(len(text))])]):
                    pending.append(fragment(len(text)))
                    break
                low, high = start, len(text)
                while low < high:
                    mid = (low + high + 1) // 2
                    if fits([piece([*pending, fragment(mid)])]):
                        low = mid
                    else:
                        high = mid - 1
                if low == start and not pending:
                    raise ValueError("aps_packing_context_metadata_needs_review")
                if low > start:
                    pending.append(fragment(low))
                    start = low
                groups.append(pending)
                pending = []
        if pending:
            groups.append(pending)
        return [
            {**piece(group), "context_part": dict(index=i + 1, count=len(groups))}
            for i, group in enumerate(groups)
        ]

    pending = []
    for case in cases:
        for part in fragments(case):
            # Parts of the same row cannot share a strict-schema response slot.
            if pending and (
                part["row_id"] in {c["row_id"] for c in pending} or not fits([*pending, part])
            ):
                yield payload(pending)
                pending = []
            pending.append(part)
    if pending:
        yield payload(pending)


def pack(cases, payload, request_body):
    return list(iter_pack(cases, payload, request_body))
