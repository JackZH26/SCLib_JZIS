"""Synthetic source partition and policy-independent duplicate guards."""

from copy import deepcopy

import pytest

from ingestion.materials_ner import aps_tc_transition_review_stage as m


def payload(cases):
    contexts = {}
    compact = []
    for c in cases:
        ids = []
        for b in c["original_context"]:
            key = m.digest(b)
            contexts[key] = b
            ids.append(key)
        compact.append(
            {
                **{k: v for k, v in c.items() if k != "original_context"},
                "context_ids": ids,
            }
        )
    return dict(cases=compact, contexts=contexts)


def fixture():
    block = dict(id="synthetic", locator="synthetic", text="ABCDEFGHI")
    c = dict(
        row_id="1" * 64,
        doi="synthetic",
        core_to_verify=dict(value=7.0),
        anchors={"2" * 64: dict(quote="ABC")},
        original_context=[block],
    )
    parts = []
    for i, (start, end) in enumerate([(0, 4), (4, 9)]):
        fragment = dict(
            original_block_sha256=m.digest(block),
            original_block={k: v for k, v in block.items() if k != "text"},
            start_char=start,
            end_char=end,
            text=block["text"][start:end],
        )
        parts.append(
            {
                **deepcopy(c),
                "context_part": dict(index=i + 1, count=2),
                "original_context": [fragment],
            }
        )
    return dict(cases=[c]), parts


def test_complete_split_context_and_unsplit_context_roundtrip():
    source, parts = fixture()
    before = deepcopy((source, parts))
    m.verify_parts(source, [payload([part]) for part in parts])
    m.verify_parts(source, [payload(source["cases"])])
    assert (source, parts) == before


@pytest.mark.parametrize(
    "change",
    [
        "gap",
        "overlap",
        "text",
        "block",
        "core",
        "anchor",
        "foreign_row",
        "missing_part",
        "part_order",
        "duplicate_part",
        "missing_case",
    ],
)
def test_partition_corruption_never_claims_complete_context(change):
    source, parts = fixture()
    if change == "gap":
        parts[1]["original_context"][0]["start_char"] += 1
    elif change == "overlap":
        parts[1]["original_context"][0]["start_char"] -= 1
    elif change == "text":
        parts[1]["original_context"][0]["text"] = "XXXXX"
    elif change == "block":
        parts[1]["original_context"][0]["original_block"]["id"] = "foreign"
    elif change == "core":
        parts[1]["core_to_verify"]["value"] = 8.0
    elif change == "anchor":
        parts[1]["anchors"] = {}
    elif change == "foreign_row":
        parts[1]["row_id"] = "3" * 64
    elif change == "missing_part":
        parts.pop()
    elif change == "part_order":
        parts.reverse()
    elif change == "duplicate_part":
        parts.append(deepcopy(parts[1]))
    else:
        parts.clear()
    with pytest.raises(ValueError):
        m.verify_parts(source, [payload([p]) for p in parts])


def test_new_ids_policies_anchors_or_context_do_not_hide_same_core():
    source, _ = fixture()
    original = source["cases"][0]
    changed = deepcopy(original)
    changed.update(row_id="4" * 64, policy="different", anchors={}, original_context=[])
    assert m.scientific_key(changed) == m.scientific_key(original)
    changed["core_to_verify"]["value"] = 8.0
    assert m.scientific_key(changed) != m.scientific_key(original)


def test_unknown_lineage_cannot_build_review_input():
    with pytest.raises(ValueError, match="fixed_lineage"):
        m.prepare_input(None, {}, {}, {}, None)
