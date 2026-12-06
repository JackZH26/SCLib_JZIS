"""Packing must preserve source ranges and keep full-request budget bounds."""

from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "aps_packing_under_test",
    Path(__file__).resolve().parents[2]
    / "ingestion/ingestion/materials_ner/aps_audit_packing.py",
)
packing = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(packing)


def payload(cases):
    contexts = {packing.digest(b): b for c in cases for b in c["original_context"]}
    return dict(
        contexts=contexts,
        cases=[
            {
                **{k: v for k, v in c.items() if k != "original_context"},
                "context_ids": [packing.digest(b) for b in c["original_context"]],
            }
            for c in cases
        ],
    )


def request(chunk):
    # Evidence enums are outside input text and must still consume the bound.
    return dict(
        input=packing.canonical(chunk),
        schema={"ids": [key for c in chunk["cases"] for key in c["anchors"]]},
    )


def case(rid="r1", texts=("x" * 23000,)):
    blocks = [
        dict(
            block_id=str(i),
            block_sha256="a" * 64,
            start_char=17,
            end_char=17 + len(t),
            locator=f"paragraph/{i}",
            text=t,
        )
        for i, t in enumerate(texts)
    ]
    anchors = [{k: b[k] for k in packing.FIELDS} for b in blocks]
    return dict(
        row_id=rid,
        doi="10.0000/fixture",
        anchors={packing.digest(a): a for a in anchors},
        core_to_verify={"review_kind": "no_target_window"},
        original_context=blocks,
    )


def assert_ranges(original, chunks):
    for source in original:
        fragments = [
            b
            for p in chunks
            for c in p["cases"]
            if c["row_id"] == source["row_id"]
            for b in (p["contexts"][key] for key in c["context_ids"])
        ]
        for block in source["original_context"]:
            selected = [b for b in fragments if b["block_id"] == block["block_id"]]
            cursor = block["start_char"]
            for part in selected:
                assert part["start_char"] == cursor
                cursor = part["end_char"]
            assert cursor == block["end_char"]
            assert "".join(b["text"] for b in selected) == block["text"]
    for piece in chunks:
        limits = packing.bounds(piece, request)
        assert limits["source_chars"] <= 25000
        assert limits["input_token_upper_bound"] <= 60000
        assert limits["cases"] <= 8
        assert len({c["row_id"] for c in piece["cases"]}) == len(piece["cases"])


def test_shared_context_is_sent_once_with_distinct_complete_cases():
    source = [case(str(i)) for i in range(3)]
    before = deepcopy(source)
    result = packing.pack(source, payload, request)
    assert (
        len(result) == 1
        and len(result[0]["contexts"]) == 1
        and len(result[0]["cases"]) == 3
    )
    assert source == before
    assert_ranges(source, result)


@pytest.mark.parametrize("text", ['α💎\\"\n' * 16000, "第二页" * 15000, "x" * 50001])
def test_long_unicode_and_escaping_keep_every_original_character(text):
    source = [case(texts=(text, "", "tail"))]
    result = packing.pack(source, payload, request)
    assert len(result) > 1
    assert_ranges(source, result)


def test_whole_strict_schema_counts_toward_input_bound():
    source = [case(texts=("x" * 19000,))]

    def large_schema(chunk):
        return {**request(chunk), "schema_extra": "s" * 40000}

    result = packing.pack(source, payload, large_schema)
    assert len(result) > 1
    assert all(
        packing.bounds(p, large_schema)["input_token_upper_bound"] <= 60000
        for p in result
    )
    assert_ranges(source, result)


def test_rows_and_holds_are_not_deduplicated_with_shared_context():
    source = [case(str(i), ("a" * 500,)) for i in range(10)]
    for i, c in enumerate(source):
        c["core_to_verify"] = {"raw_candidate": {"tc": i, "origin": "cited"}}
    result = packing.pack(source, payload, request)
    assert [c["row_id"] for p in result for c in p["cases"]] == list(
        map(str, range(10))
    )
    assert [c["core_to_verify"] for p in result for c in p["cases"]] == [
        c["core_to_verify"] for c in source
    ]
    assert_ranges(source, result)


@pytest.mark.parametrize("fault", ["anchor", "range", "duplicate", "core"])
def test_bad_sources_and_unbounded_core_hold_before_dispatch(fault):
    source = [case()]
    if fault == "anchor":
        source[0]["anchors"] = {}
    elif fault == "range":
        source[0]["original_context"][0]["end_char"] += 1
    elif fault == "duplicate":
        source.append(deepcopy(source[0]))
    else:
        source[0]["core_to_verify"]["oversized"] = "x" * 65000
    with pytest.raises(ValueError, match="aps_packing_"):
        packing.pack(source, payload, request)
