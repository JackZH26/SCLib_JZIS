"""A continuation checkpoint cannot discard prior diagnostic negatives."""

from copy import deepcopy
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import aps_ner_cohort_checkpoint as checkpoint


def fixture():
    cases = [
        dict(
            row_id="old",
            doi="10.0000/fixture",
            original_context=["bound source"],
            core_to_verify={"review_kind": "held_candidate"},
        ),
        dict(
            row_id="negative",
            doi="10.0000/fixture",
            original_context=["other source"],
            core_to_verify={"review_kind": "no_target_window"},
        ),
    ]
    judgments = [dict(row_id=c["row_id"], verdict="indeterminate") for c in cases]
    source = dict(cases=cases)
    diagnostic = dict(records=judgments, requires_followup=["old", "negative"])
    followup = dict(
        rows=[
            dict(
                row_id=c["row_id"],
                case_sha256=checkpoint.digest(c),
                original_context_sha256=checkpoint.digest(c["original_context"]),
                original_diagnostic=j,
                resolution="retained_uncertainty",
            )
            for c, j in zip(cases, judgments)
        ]
    )
    old = dict(
        doi="10.0000/fixture",
        window=0,
        result_id="r1",
        candidate_sha256="old",
        source_result_sha256="original-paid-fact",
    )
    current = dict(
        old, row_id="new", candidate_sha256="new", status="eligible_for_source_audit"
    )
    return [source, diagnostic, followup, {"old": old}, [current], {"new": "accepted"}]


def test_versioned_accepted_repair_and_unknown_window_remain_separate():
    args = fixture()
    before = deepcopy(args)
    rows = checkpoint.closure_rows(*args)
    assert args == before
    assert rows[0]["state"] == "repaired_and_source_accepted"
    assert rows[1]["state"] == "unresolved_no_target_window"
    assert rows[1]["disposition"] == "quarantined"


def test_unchanged_candidate_can_stay_quarantined():
    args = fixture()
    args[4][0]["candidate_sha256"] = "old"
    args[5]["new"] = "quarantined"
    assert checkpoint.closure_rows(*args)[0]["state"] == "retained_quarantine"


@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "duplicate",
        "source",
        "verdict",
        "fact",
        "unchanged",
        "held",
        "ambiguous",
    ],
)
def test_changed_or_unresolved_evidence_cannot_qualify_for_continuation(fault):
    args = fixture()
    if fault == "missing":
        args[2]["rows"].pop()
    elif fault == "duplicate":
        args[2]["rows"].append(deepcopy(args[2]["rows"][0]))
    elif fault == "source":
        args[0]["cases"][0]["original_context"] = ["changed source"]
    elif fault == "verdict":
        args[2]["rows"][0]["original_diagnostic"] = {
            "row_id": "old",
            "verdict": "correct",
        }
    elif fault == "fact":
        args[4][0]["source_result_sha256"] = "different-paid-fact"
    elif fault == "unchanged":
        args[4][0]["candidate_sha256"] = "old"
    elif fault == "held":
        args[4][0]["status"] = "held"
    else:
        args[4].append(deepcopy(args[4][0]))
    with pytest.raises(ValueError, match="aps_cohort_checkpoint_"):
        checkpoint.closure_rows(*args)


def replay():
    return dict(
        schema="aps-cohort-prior-batch-replay/1",
        batch_id="batch-a",
        snapshot_sha256="unchanged",
        full_original_source_replay_passed=True,
        scientific_verdicts_unchanged=True,
        provider_calls=0,
        new_cost_nanodollars=0,
        phase_expansion=False,
        scientific_acceptance=False,
        published=False,
    )


def test_exact_completed_replays_only_satisfy_their_original_scope():
    checkpoint.validate_replay_set("unchanged", ["batch-a"], [replay()])
    for batches, reports in [
        ([], [replay()]),
        (["batch-a"], []),
        (["batch-a", "batch-b"], [replay(), replay()]),
    ]:
        with pytest.raises(ValueError, match="replay_batch_scope"):
            checkpoint.validate_replay_set("unchanged", batches, reports)


@pytest.mark.parametrize(
    "change",
    [
        {"snapshot_sha256": "stale"},
        {"full_original_source_replay_passed": False},
        {"scientific_verdicts_unchanged": False},
        {"provider_calls": 1},
        {"new_cost_nanodollars": 1},
        {"phase_expansion": True},
        {"scientific_acceptance": True},
        {"published": True},
    ],
)
def test_replay_cannot_rebind_mutate_science_or_claim_activation(change):
    with pytest.raises(ValueError, match="replay_evidence_changed"):
        checkpoint.validate_replay_set(
            "unchanged", ["batch-a"], [{**replay(), **change}]
        )


@pytest.mark.parametrize(
    "change",
    [
        {"exit_code": -15},
        {"emergency_hold": "resource"},
        {"mean_cpu_cores": 0.61},
        {"mean_cpu_cores": float("nan")},
        {"peak_rss_bytes": 768 * 1024**2},
    ],
)
def test_failed_or_over_budget_worker_cannot_be_admission_evidence(change):
    receipt = dict(
        exit_code=0,
        emergency_hold=None,
        mean_cpu_cores=0.6,
        peak_rss_bytes=512 * 1024**2,
    )
    checkpoint.validate_resource(receipt)
    with pytest.raises(ValueError, match="replay_resource_failed"):
        checkpoint.validate_resource({**receipt, **change})
