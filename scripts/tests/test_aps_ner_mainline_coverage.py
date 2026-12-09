"""Synthetic original windows and the retained native source packing policy."""

from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "mainline_coverage_subject",
    Path(__file__).parents[1] / "aps_ner_mainline_coverage.py",
)
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)


@pytest.fixture
def original():
    texts = [
        "温度 Tc = 13 K",
        "No transition was reported in this synthetic paragraph.",
    ]
    blocks = [
        dict(id=f"b{i}", text=t, sha256=m.pin(t), locator=f"main:p{i}")
        for i, t in enumerate(texts)
    ]
    bundle = dict(title="标题", blocks=blocks)
    fact = dict(origin="cited", tc_raw="13 K", sample="comparison specimen")
    attempts = [
        dict(
            job_id=str(i) * 64,
            response_id=f"response-{i}",
            response_sha256=chr(99 + i) * 64,
            state="candidates_for_source_review",
        )
        for i in range(2)
    ]
    packet = dict(
        state="awaiting_source_review",
        synthetic_only=False,
        doi="10.1103/synthetic",
        attempts=attempts,
        total_windows=2,
        bundle_sha256=m.pin(bundle),
        parsed_block_chars=sum(map(len, texts)),
        window_source_chars=[len(bundle["title"]) + len(t) for t in texts],
        input_window_policy=dict(max_source_chars=25000),
    )
    windows = [
        {
            **a,
            "output": dict(results=[deepcopy(fact)] if i == 0 else []),
            "scope": dict(
                passages=[dict(block_id=f"b{i}", start_char=0, end_char=len(t))]
            ),
        }
        for i, (a, t) in enumerate(zip(attempts, texts, strict=True))
    ]
    sheet = dict(
        rows=[
            dict(
                doi=packet["doi"],
                packet_sha256=m.pin(packet),
                window=0,
                status="held",
                row_id="a" * 64,
                result_id="r1",
                source_result_sha256=m.pin(fact),
                holds=["origin_not_primary_measured"],
            )
        ]
    )
    return packet, sheet, bundle, windows


def derive(original):
    packet, sheet, bundle, windows = original
    return m.diagnostic_cases(packet, m.pin(packet), sheet, bundle, windows)


def test_cited_held_fact_and_empty_window_both_remain_explicit_obligations(original):
    before = deepcopy(original)
    cases, windows, ids = derive(original)
    assert [c["core_to_verify"]["review_kind"] for c in cases] == [
        "held_candidate",
        "no_target_window",
    ]
    assert cases[0]["core_to_verify"]["raw_candidate"]["origin"] == "cited"
    assert len(windows) == 2 and ids == ["response-0", "response-1"]
    assert all("verdict" not in c for c in cases)
    assert original == before


def test_empty_claim_uses_window_not_entire_paper(original):
    cases, _, _ = derive(original)
    assert cases[1]["core_to_verify"]["claim"].endswith("in this text window.")
    assert cases[1]["extraction_job_id"] == "1" * 64


def test_gap_is_rejected_even_if_packet_pin_and_character_count_are_updated(original):
    packet, sheet, _, windows = original
    windows[0]["scope"]["passages"][0]["start_char"] = 1
    packet["window_source_chars"][0] -= 1
    sheet["rows"][0]["packet_sha256"] = m.pin(packet)
    with pytest.raises(ValueError, match="gap_or_overlap"):
        derive(original)


def test_trailing_window_cannot_be_removed_from_denominator(original):
    packet, sheet, _, windows = original
    packet["attempts"].pop()
    packet["total_windows"] = 1
    packet["window_source_chars"].pop()
    windows.pop()
    sheet["rows"][0]["packet_sha256"] = m.pin(packet)
    with pytest.raises(ValueError, match="trailing_source_missing"):
        derive(original)


def test_raw_fact_change_does_not_become_recovery_or_a_new_fact(original):
    original[3][0]["output"]["results"][0]["tc_raw"] = "14 K"
    with pytest.raises(ValueError, match="held_fact_changed"):
        derive(original)


@pytest.mark.parametrize(
    "field,value",
    [("job_id", "foreign"), ("response_id", "foreign"), ("response_sha256", "foreign")],
)
def test_window_must_bind_exact_retained_paid_return(original, field, value):
    original[3][0][field] = value
    with pytest.raises(ValueError, match="retained_window_identity"):
        derive(original)


def test_nonempty_eligible_window_retains_its_explicit_no_diagnostic_status(original):
    original[1]["rows"][0]["status"] = "eligible_for_source_audit"
    cases, obligations, _ = derive(original)
    assert len(cases) == 1
    assert obligations[0]["diagnostic_case_ids"] == []
    assert (
        obligations[0]["status"]
        == "no_diagnostic_case_from_existing_extractor_dispositions"
    )
    assert obligations[0]["full_paper_recall_measured"] is False


def native_pack(cases):
    audit = pytest.importorskip("ingestion.materials_ner.aps_ner_audit")
    source = dict(cases=cases, packing_policy=m.PACKING)

    def builder(chunk):
        return audit.request_body(chunk, policy=m.POLICY)

    pieces = audit.chunks(source, policy=m.POLICY)
    return source, pieces, builder


def case(text, index=0, large_core=False):
    anchor = dict(
        block_id="b0", block_sha256=m.pin(text), start_char=0, end_char=len(text)
    )
    return dict(
        row_id=f"{index:064x}",
        doi="10.1103/synthetic",
        extraction_job_id="e" * 64,
        source_response_sha256="f" * 64,
        core_to_verify=dict(
            review_kind="held_candidate",
            raw_candidate={"raw": str(index) + ("x" * 15000 if large_core else "")},
        ),
        anchors={m.pin(anchor): anchor},
        original_context=[{**anchor, "locator": "main:p0", "text": text}],
    )


def test_real_packer_deduplicates_context_without_dropping_eight_distinct_claims():
    source, pieces, builder = native_pack(
        [case("Synthetic source. " * 50, i) for i in range(8)]
    )
    proof = m.verify_packing(source, pieces, builder)
    assert proof["cases"] == 8 and proof["chunks"] == 1
    assert proof["every_original_case_range_reconstructed"] is True
    assert proof["diagnostic_verdicts_produced"] is False


def test_unicode_and_full_utf8_request_bound_are_separate_and_all_parts_survive():
    source, pieces, builder = native_pack([case("αβ" * 11000, large_core=True)])
    proof = m.verify_packing(source, pieces, builder)
    assert len(pieces) > 1 and proof["parts"] == len(pieces)
    assert all(len(m.encoded(builder(c))) + 1024 <= 60000 for c in pieces)
    assert all(
        sum(len(v["text"]) for v in c["contexts"].values()) <= 25000 for c in pieces
    )


@pytest.mark.parametrize(
    "mutation",
    ["missing_part", "part_denominator", "claim", "foreign_case", "source_gap"],
)
def test_packing_replay_rejects_rebound_metadata_omission_and_changed_science(mutation):
    source, pieces, builder = native_pack([case("αβ" * 11000, large_core=True)])
    pieces = deepcopy(pieces)
    if mutation == "missing_part":
        pieces.pop()
    elif mutation == "part_denominator":
        pieces[0]["cases"][0]["context_part"]["count"] += 1
    elif mutation == "claim":
        pieces[0]["cases"][0]["core_to_verify"]["raw_candidate"]["raw"] = "changed"
    elif mutation == "foreign_case":
        pieces[0]["cases"][0]["row_id"] = "d" * 64
    else:
        chunk = pieces[0]
        oldkey = chunk["cases"][0]["context_ids"][0]
        block = chunk["contexts"].pop(oldkey)
        block["start_char"] += 1
        block["text"] = block["text"][1:]
        key = m.pin(block)
        chunk["contexts"][key] = block
        chunk["cases"][0]["context_ids"] = [key]
        anchor = {k: block[k] for k in m.FIELDS}
        chunk["cases"][0]["anchors"] = {m.pin(anchor): anchor}
    with pytest.raises(ValueError):
        m.verify_packing(source, pieces, builder)


def test_candidate_too_large_is_retained_as_preparation_hold_without_truncation():
    pytest.importorskip("ingestion.materials_ner.aps_ner_audit")
    candidate = case("Original source.")
    candidate["core_to_verify"]["raw_candidate"]["raw"] = "x" * 70000
    source = dict(cases=[candidate], packing_policy=m.PACKING)
    original = deepcopy(source)
    pieces, proof = m.packed(source)
    assert pieces == [] and proof["preparation_held"] is True
    assert proof["unprepared_case_ids"] == [candidate["row_id"]]
    assert proof["every_original_case_range_reconstructed"] is False
    assert source == original


def test_unknown_packing_failure_stays_global_instead_of_becoming_paper_hold(
    monkeypatch,
):
    audit = pytest.importorskip("ingestion.materials_ner.aps_ner_audit")

    def bad(*args, **kwargs):
        raise ValueError("aps_packing_source_range_changed")

    monkeypatch.setattr(audit, "chunks", bad)
    with pytest.raises(ValueError, match="source_range_changed"):
        m.packed(dict(cases=[], packing_policy=m.PACKING))


@pytest.mark.parametrize("status", ["eligible_for_source_audit", "held"])
def test_fast_view_never_hides_eligible_candidates_or_promotes_held_records(status):
    record = dict(
        status=status,
        result_id="r1",
        source_result_sha256="d" * 64,
        holds=["original negative"],
    )
    compilation = dict(records=[record])
    packet = dict(
        doi="10.1103/synthetic",
        capture_id="capture",
        member={"sha256": "b" * 64},
        attempts=[dict(candidates_sha256=m.pin(compilation))],
    )
    before = deepcopy((packet, compilation))
    rows = m.native_held_rows(packet, [compilation])
    if status == "eligible_for_source_audit":
        assert rows is None
    else:
        assert rows[0]["status"] == "held" and rows[0]["holds"] == ["original negative"]
        assert rows[0]["row_id"] == m.pin(["capture", "b" * 64, 0, "r1", m.pin(record)])
    assert (packet, compilation) == before


def test_fast_view_checks_compilation_bytes_and_window_denominator():
    packet = dict(attempts=[dict(candidates_sha256="a" * 64)])
    with pytest.raises(ValueError, match="window_inventory"):
        m.native_held_rows(packet, [])
    with pytest.raises(ValueError, match="compilation_changed"):
        m.native_held_rows(packet, [dict(records=[])])
