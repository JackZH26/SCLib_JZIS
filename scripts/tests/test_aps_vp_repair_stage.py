"""Changed source cases cannot be billed as repeats or labelled as old passes."""

from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "vp_stage", Path(__file__).resolve().parents[1] / "aps_ner_vp_repair_stage.py"
)
stage = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(stage)


def partition():
    return dict(
        reused_cases=[
            dict(
                row_id=f"old{i}",
                source_verdict=dict(verdict="correct", source_checked=True),
            )
            for i in range(6)
        ],
        fresh_row_ids=["new0", "new1", "new2"],
    )


def test_exact_six_prior_cases_and_three_changed_cases_are_distinct():
    plan = partition()
    before = deepcopy(plan)
    stage.check_partition(plan, ["new0", "new1", "new2"])
    assert plan == before


@pytest.mark.parametrize(
    "fault",
    [
        "missing_old",
        "duplicate_old",
        "missing_fresh",
        "duplicate_fresh",
        "unexpected_fresh",
        "overlap",
        "old_negative",
        "old_unchecked",
    ],
)
def test_incomplete_or_falsely_reused_partition_is_rejected(fault):
    plan = partition()
    if fault == "missing_old":
        plan["reused_cases"].pop()
    elif fault == "duplicate_old":
        plan["reused_cases"][-1] = plan["reused_cases"][0]
    elif fault == "missing_fresh":
        plan["fresh_row_ids"].pop()
    elif fault == "duplicate_fresh":
        plan["fresh_row_ids"][-1] = "new0"
    elif fault == "unexpected_fresh":
        plan["fresh_row_ids"][-1] = "foreign"
    elif fault == "overlap":
        plan["reused_cases"][-1]["row_id"] = "new0"
    elif fault == "old_negative":
        plan["reused_cases"][0]["source_verdict"]["verdict"] = "incorrect"
    else:
        plan["reused_cases"][0]["source_verdict"]["source_checked"] = False
    with pytest.raises(ValueError):
        stage.check_partition(plan, ["new0", "new1", "new2"])


def test_old_paid_source_scope_does_not_block_a_genuinely_changed_unattempted_scope():
    stage.check_unattempted(
        [dict(job_id="old-job", state="settled", assessed=100)],
        {"old-input"},
        "changed-input",
        {"future-job"},
    )


@pytest.mark.parametrize(
    "state,assessed",
    [("provider_hold", 100), ("reserved", None), ("unknown", None), ("settled", None)],
)
def test_unsettled_or_unknown_accounting_blocks_planned_calls(state, assessed):
    with pytest.raises(ValueError, match="unsettled_ledger"):
        stage.check_unattempted(
            [dict(job_id="old-job", state=state, assessed=assessed)],
            {"old-input"},
            "changed-input",
            {"future-job"},
        )


def test_same_request_job_cannot_be_dispatched_again():
    with pytest.raises(ValueError, match="already_attempted"):
        stage.check_unattempted(
            [dict(job_id="future-job", state="settled", assessed=100)],
            {"old-input"},
            "changed-input",
            {"future-job"},
        )


def test_same_fresh_input_under_another_policy_cannot_be_billed_again():
    with pytest.raises(ValueError, match="same_fresh_scope_already_attempted"):
        stage.check_unattempted(
            [dict(job_id="old-policy-job", state="settled", assessed=100)],
            {"changed-input"},
            "changed-input",
            {"new-policy-job"},
        )
