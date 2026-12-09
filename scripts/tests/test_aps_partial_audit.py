"""Incomplete source evidence must never become completed or accurate evidence."""

from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "partial_under_test",
    Path(__file__).resolve().parents[2]
    / "ingestion/ingestion/materials_ner/aps_partial_audit.py",
)
partial = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(partial)


def fixture(verdicts):
    cases = [{"row_id": str(i)} for i in range(len(verdicts))]
    pieces = [{"cases": [case]} for case in cases]
    observations = []
    for case, verdict in zip(cases, verdicts):
        observations.append(
            dict(state="unattempted")
            if verdict is None
            else dict(
                state="verified",
                verified_records=[
                    dict(
                        **case,
                        verdict=verdict,
                        disposition="accepted"
                        if verdict == "correct"
                        else "quarantined",
                        source_checked=True,
                        rationale="Original retained rationale.",
                    )
                ],
            )
        )
    return {"cases": cases}, pieces, observations


def test_real_shape_has_unreachable_threshold_without_counting_malformed_negative():
    src, pieces, obs = fixture(
        ["correct"] * 6 + ["incorrect"] * 2 + ["indeterminate"] + [None] * 6
    )
    obs[9] = dict(
        state="malformed_held", unaccepted_original_records=[{"verdict": "incorrect"}]
    )
    before = deepcopy((src, pieces, obs))
    result = partial._summary(src, pieces, obs)
    assert result["fully_reviewed_counts"] == dict(
        correct=6, incorrect=2, indeterminate=1
    )
    assert result["fully_reviewed_rows"] == 9
    assert result["maximum_possible_correct"] == 12
    assert result["optimistic_accuracy_upper_bound"] == 0.8
    assert result["threshold_unreachable"] is True
    assert result["all_selected_sources_checked"] is False
    assert (src, pieces, obs) == before


def test_threshold_equality_is_not_early_quarantine():
    args = fixture(["incorrect"] + [None] * 9)
    result = partial._summary(*args)
    assert result["optimistic_accuracy_upper_bound"] == 0.9
    assert result["threshold_unreachable"] is False


@pytest.mark.parametrize("state", ["unattempted", "malformed_held", "retired"])
def test_one_missing_part_does_not_promote_a_whole_row(state):
    src, pieces, obs = fixture(["correct"])
    pieces.append(deepcopy(pieces[0]))
    obs.append(dict(state=state))
    result = partial._summary(src, pieces, obs)
    assert result["fully_reviewed_rows"] == 0
    assert result["rows"][0]["verified_aggregate_verdict"] is None
    assert result["threshold_unreachable"] is False
    assert result["maximum_possible_correct"] == 1


def test_negative_part_counts_once_and_remains_even_when_other_part_missing():
    src, pieces, obs = fixture(["incorrect"])
    pieces.extend([deepcopy(pieces[0]), deepcopy(pieces[0])])
    obs.extend([deepcopy(obs[0]), dict(state="unattempted")])
    result = partial._summary(src, pieces, obs)
    assert result["maximum_possible_correct"] == 0
    assert result["fully_reviewed_rows"] == 0
    assert len(result["rows"][0]["retained_verified_negative_records"]) == 2


@pytest.mark.parametrize(
    "fault",
    [
        "no_source",
        "duplicate_source",
        "missing_piece",
        "missing_row",
        "duplicate_piece_row",
        "unexpected_row",
        "fabricated_verified",
        "unchecked",
    ],
)
def test_incomplete_or_ambiguous_composition_rejected(fault):
    src, pieces, obs = fixture(["incorrect", "correct"])
    if fault == "no_source":
        src["cases"] = []
    elif fault == "duplicate_source":
        src["cases"].append(deepcopy(src["cases"][0]))
    elif fault == "missing_piece":
        obs.pop()
    elif fault == "missing_row":
        pieces.pop()
        obs.pop()
    elif fault == "duplicate_piece_row":
        pieces[0]["cases"].append(deepcopy(pieces[0]["cases"][0]))
    elif fault == "unexpected_row":
        pieces[0]["cases"] = [{"row_id": "extra"}]
    elif fault == "fabricated_verified":
        obs[0]["state"] = "retired"
    else:
        obs[0]["verified_records"][0]["source_checked"] = False
    with pytest.raises(ValueError, match="aps_partial_audit_"):
        partial._summary(src, pieces, obs)
