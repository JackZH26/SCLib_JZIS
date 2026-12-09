"""An untouched successor cannot absorb paid, stopped or protected requests."""
from copy import deepcopy
import hashlib
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

import aps_ner_coverage_unattempted as successor


def scope():
    requests = [dict(index=i, job_id=f"job-{i}", protected_source_hold="WN" if i == 3 else None)
                for i in range(4)]
    proof = dict(verified_parts=[dict(index=0, part=dict(job_id="job-0"))],
                 pre_dispatch_stopped=[dict(index=1, job_id="job-1")],
                 untouched_request_indices=[2], protected_request_indices=[3])
    return requests, proof


@pytest.mark.parametrize("change", ["paid", "stopped", "protected", "omission", "foreign", "old_identity"])
def test_no_paid_retry_or_denominator_change(change):
    requests, proof = scope()
    if change in {"paid", "stopped", "protected"}:
        proof["untouched_request_indices"].append({"paid":0, "stopped":1, "protected":3}[change])
    elif change == "omission":
        proof["untouched_request_indices"] = []
    elif change == "foreign":
        proof["untouched_request_indices"] = [4]
    else:
        proof["verified_parts"][0]["part"]["job_id"] = "foreign"
    with pytest.raises(ValueError):
        successor.select_requests(requests, proof)


def test_untouched_requests_keep_original_identity():
    requests, proof = scope()
    out = successor.select_requests(requests, proof)
    assert len(out) == 1 and out[0] is requests[2]


@pytest.mark.parametrize("change", ["original_progress", "queue", "cache", "release", "hold"])
def test_successor_does_not_clear_old_hold_or_change_production(change):
    before = dict(files={"state/campaign/coverage-partition-progress.json":"held"}, cache="cache", queue="queue",
                  fingerprint=dict(files={}, active_release="release", status="awaiting", rows=dict(campaign_holds=[])))
    now = deepcopy(before)
    if change == "original_progress":
        now["files"]["state/campaign/coverage-partition-progress.json"] = "running"
    elif change in {"queue", "cache"}:
        now[change] = "changed"
    elif change == "release":
        now["fingerprint"]["active_release"] = "new"
    else:
        now["fingerprint"]["rows"]["campaign_holds"] = ["hold"]
    with pytest.raises(ValueError):
        successor.unchanged_snapshot(before, now)


@pytest.mark.parametrize("change", ["old_bytes", "stopped_dispatch", "unexpected_attempt"])
def test_final_readback_catches_historical_attempt_mutation(tmp_path, change):
    runtime = successor.Runtime.__new__(successor.Runtime)
    runtime.root = tmp_path
    runtime.allowed = {"new":{}}
    runtime.retained_directories = {"old", "stopped"}
    runtime.proof = dict(pre_dispatch_stopped=[dict(job_id="stopped")])
    attempts = tmp_path / "ner/campaign/attempts"
    runtime.retained_files = {}
    for job, names in {"old":["request.json", "job.json"], "stopped":["request.json", "lock"], "new":[]}.items():
        directory = attempts / job
        directory.mkdir(parents=True)
        for name in names:
            path = directory / name
            path.write_bytes(b"retained")
            runtime.retained_files[str(path.relative_to(tmp_path))] = hashlib.sha256(b"retained").hexdigest()
    runtime.retained_final()
    if change == "old_bytes":
        (attempts / "old/request.json").write_bytes(b"changed")
    elif change == "stopped_dispatch":
        (attempts / "stopped/dispatch-intent.json").write_bytes(b"forbidden")
    else:
        (attempts / "unplanned").mkdir()
    with pytest.raises(ValueError):
        runtime.retained_final()


def test_real_retained_3642_ledger_and_122_returns_are_read_only():
    if "APS_ACCEPTANCE_MATRIX_ROOT" not in os.environ:
        pytest.skip("private retained source is only available under its guarded helper")
    from ingestion.materials_ner.aps_throughput import load_policy

    root = Path(os.environ["APS_ACCEPTANCE_MATRIX_ROOT"])
    runtime = successor.Runtime(root)
    runtime.funds = successor.read(root, "control/campaign-budget.json")
    runtime.funds["throughput"] = load_policy(root)
    runtime.api = SimpleNamespace(credential_instance=runtime.parent_plan["account_ref"])
    history = runtime.retained_requests()
    assert len(runtime.selected) == 241 and len(runtime.verified) == 122
    assert history["fresh_original_request_bytes"] == 93389832
    assert runtime.preserved() == {}
    assert not runtime.folder.exists()
