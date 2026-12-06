"""A new policy must not turn an old paid failure into another paid request."""

from copy import deepcopy
import importlib.util
import json
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "recovery_under_test",
    Path(__file__).resolve().parents[1] / "aps_ner_cohort500_recovery.py",
)
recovery = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(recovery)


def incident():
    return (
        dict(state="held", reason=recovery.HELD_REASON, error_type="ValueError"),
        [
            dict(
                job_id=recovery.FAILED_JOB,
                state="provider_hold",
                assessed=2476300,
                receipt_json=json.dumps(
                    dict(
                        state="provider_failed",
                        response_sha256=recovery.FAILED_RESPONSE,
                    )
                ),
            )
        ],
        [],
    )


def test_only_the_exact_retained_incident_is_plan_eligible():
    args = incident()
    before = deepcopy(args)
    recovery.incident_gate(*args)
    assert args == before


@pytest.mark.parametrize(
    "fault",
    [
        "reason",
        "not_held",
        "job",
        "fee",
        "response",
        "unknown",
        "another_hold",
        "campaign_hold",
    ],
)
def test_changed_or_additional_failure_rejected(fault):
    status, rows, holds = incident()
    if fault == "reason":
        status["reason"] = "source_audit_failed:another-attempt"
    elif fault == "not_held":
        status["state"] = "awaiting_source_review"
    elif fault == "job":
        rows[0]["job_id"] = "another-job"
    elif fault == "fee":
        rows[0]["assessed"] += 1
    elif fault == "response":
        rows[0]["receipt_json"] = json.dumps(
            dict(state="provider_failed", response_sha256="changed")
        )
    elif fault == "unknown":
        rows[0]["assessed"] = None
    elif fault == "another_hold":
        rows.append(dict(job_id="other", state="unknown", assessed=None))
    else:
        holds.append(dict(reason="separate budget hold"))
    with pytest.raises(ValueError):
        recovery.incident_gate(status, rows, holds)


def test_empty_scope_is_read_only(tmp_path):
    recovery.require_unattempted(tmp_path, {"batch_id": "fresh"}, [], ["future-job"])
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("state", ["settled", "provider_hold", "unknown", "reserved"])
def test_any_existing_batch_attempt_blocks_policy_switch(tmp_path, state):
    rows = [dict(job_id="old-policy-job", doi="source-audit:fresh", state=state)]
    with pytest.raises(ValueError, match="batch_already_dispatched"):
        recovery.require_unattempted(
            tmp_path, {"batch_id": "fresh"}, rows, ["new-v4-job"]
        )


def test_existing_request_identity_cannot_be_relabelled_as_another_batch(tmp_path):
    rows = [dict(job_id="same-job", doi="another-scope")]
    with pytest.raises(ValueError, match="request_already_reserved"):
        recovery.require_unattempted(
            tmp_path, {"batch_id": "fresh"}, rows, ["same-job"]
        )


@pytest.mark.parametrize(
    "artifact", [None, "request.json", "dispatch-intent.json", "provider-response.json"]
)
def test_untracked_attempt_including_only_staged_or_empty_directory_blocks(
    tmp_path, artifact
):
    folder = tmp_path / "ner/campaign/attempts/orphan"
    folder.mkdir(parents=True)
    if artifact:
        (folder / artifact).write_text("{}")
    with pytest.raises(ValueError, match="orphan_attempt_directory"):
        recovery.require_unattempted(tmp_path, {"batch_id": "fresh"}, [], [])


def test_attempt_symlink_rejected_even_for_known_job(tmp_path):
    folder = tmp_path / "ner/campaign/attempts"
    folder.mkdir(parents=True)
    (folder / "known").symlink_to(tmp_path / "absent")
    with pytest.raises(ValueError, match="unexpected_attempt_path"):
        recovery.require_unattempted(
            tmp_path, {"batch_id": "fresh"}, [dict(job_id="known", doi="other")], []
        )
