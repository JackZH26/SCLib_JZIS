"""Synthetic checks only; the parent runs these under the APS resource guard."""
import importlib.util
import json
from pathlib import Path
import threading

import pytest

pytest.importorskip("ingestion.materials_ner.aps_ner_budget", reason="private retained APS runtime integration")

SPEC = importlib.util.spec_from_file_location(
    "continuation_dispatch_under_test",
    Path(__file__).resolve().parents[1] / "aps_ner_continuation_dispatch.py",
)
dispatch = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(dispatch)


class FakeDB:
    def close(self):
        pass


class FakeSession:
    instances = []

    def __init__(self, root, policy, account):
        self.failed = threading.Event()
        self.lock = threading.RLock()
        self.releases = 0
        self.account = account
        self.instances.append(self)

    def stop(self):
        self.failed.set()

    def release_all_settled(self):
        with self.lock:
            self.releases += 1

    def save(self):
        pass


@pytest.fixture
def fake(monkeypatch):
    FakeSession.instances = []
    monkeypatch.setattr(dispatch, "ContinuationSession", FakeSession)
    monkeypatch.setattr(dispatch.budget, "open_ledger", lambda root: FakeDB())
    monkeypatch.setattr(dispatch.budget, "campaign_admission", lambda db, funds: None)
    monkeypatch.setattr(dispatch, "verify_inventory", lambda root, db: None)
    return dict(throughput={"rates_per_hour": [240, 400, 600]}, account_ref="synthetic-account")


def test_receipts_keep_input_order_and_three_in_flight_bound(tmp_path, fake):
    barrier = threading.Barrier(3)
    lock = threading.Lock()
    active = maximum = 0

    def work(index):
        nonlocal active, maximum
        assert dispatch.budget.dispatch_session.get().account == "synthetic-account"
        with lock:
            active += 1
            maximum = max(active, maximum)
        if index < 3:
            barrier.wait(timeout=5)
        with lock:
            active -= 1
        return {"index": index, "state": "candidates_for_source_review"}

    result = dispatch.ordered_map(tmp_path, fake, work, range(9))
    assert [r["index"] for r in result] == list(range(9))
    assert maximum == 3
    assert result.returned_indices == result.called_indices == tuple(range(9))
    assert result.not_called_indices == result.stop_receipt_indices == ()
    assert json.loads(json.dumps(result)) == list(result)
    assert dispatch.budget.dispatch_session.get() is None


def test_scientific_stop_drains_and_returns_bad_receipt_without_retry(tmp_path, fake):
    barrier = threading.Barrier(3)
    invocations = []

    def work(index):
        invocations.append(index)
        barrier.wait(timeout=5)
        session = dispatch.budget.dispatch_session.get()
        if index:
            assert session.failed.wait(timeout=5)
        return {"index": index, "state": "invalid_scientific_output" if index == 0
                else "candidates_for_source_review"}

    result = dispatch.ordered_map(
        tmp_path, fake, work, range(8),
        stop_if=lambda r: r["state"] != "candidates_for_source_review",
    )
    assert sorted(invocations) == [0, 1, 2]
    assert [r["index"] for r in result] == [0, 1, 2]
    assert result.not_called_indices == (3, 4, 5, 6, 7)
    assert result.stop_receipt_indices == (0,)
    assert not all(r["state"] == "candidates_for_source_review" for r in result)
    assert result.diagnostic()["retry_authorized"] is False
    assert FakeSession.instances[-1].releases == 3


@pytest.mark.parametrize("message", ["provider_unknown", "aps_dispatch_session_stopped"])
def test_every_function_exception_propagates_and_drains(tmp_path, fake, message):
    barrier = threading.Barrier(3)
    completed = []

    def work(index):
        barrier.wait(timeout=5)
        if index == 0:
            raise ValueError(message)
        assert dispatch.budget.dispatch_session.get().failed.wait(timeout=5)
        completed.append(index)
        return {"index": index, "state": "candidates_for_source_review"}

    with pytest.raises(ValueError, match=message) as caught:
        dispatch.ordered_map(tmp_path, fake, work, range(7))
    assert sorted(completed) == [1, 2]
    partial = caught.value.aps_continuation_results
    assert partial.called_indices == (0, 1, 2)
    assert partial.returned_indices == (1, 2)
    assert partial.not_called_indices == (3, 4, 5, 6)
    assert FakeSession.instances[-1].releases == 3


def test_local_precall_gate_never_invokes_function(tmp_path, fake, monkeypatch):
    class StoppedSession(FakeSession):
        def __init__(self, *args):
            super().__init__(*args)
            self.stop()

    monkeypatch.setattr(dispatch, "ContinuationSession", StoppedSession)
    called = []
    with pytest.raises(ValueError, match="stopped_without_classified_result") as caught:
        dispatch.ordered_map(tmp_path, fake, lambda x: called.append(x), range(3))
    assert called == []
    assert caught.value.aps_continuation_results.not_called_indices == (0, 1, 2)


@pytest.mark.parametrize("gate", ["campaign_admission", "verify_inventory"])
def test_global_financial_or_orphan_gate_runs_before_session(tmp_path, fake, monkeypatch, gate):
    def reject(*args):
        raise ValueError("synthetic_global_hold")
    monkeypatch.setattr(dispatch.budget if gate == "campaign_admission" else dispatch, gate, reject)
    with pytest.raises(ValueError, match="synthetic_global_hold"):
        dispatch.ordered_map(tmp_path, fake, lambda x: x, [1])
    assert FakeSession.instances == []


def write_state(root, state):
    path = root / "state/campaign/throughput.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state))


def state(**updates):
    return dict(schema="aps-throughput-state/1", stage=2, stage_started=1,
                successes=10000, rate_headers={"x-ratelimit-limit-requests": "100",
                "x-ratelimit-limit-tokens": "1000000"}, last_http_status=200,
                dispatches=3883, **updates)


@pytest.mark.parametrize("binding", [{}, {dispatch.ACCOUNT_FIELD: "other-account",
                                         "ramp_evidence_policy": dispatch.RAMP_POLICY}])
def test_unobserved_or_foreign_ramp_resets_scheduling_only(tmp_path, monkeypatch, binding):
    prior = state(**binding)
    write_state(tmp_path, prior)
    ledger = tmp_path / "synthetic-ledger"
    ledger.write_bytes(b"immutable financial fixture")
    monkeypatch.setattr(dispatch.time, "time", lambda: 9000)
    session = dispatch.ContinuationSession(tmp_path, {"rates_per_hour": [240, 400, 600]}, "account")
    saved = json.loads(session.path.read_text())
    assert saved["stage"] == 0 and saved["stage_started"] == 9000
    assert saved["successes"] == 0 and saved["rate_headers"] == {}
    assert saved["dispatches"] == 3883
    assert saved[dispatch.ACCOUNT_FIELD] == "account"
    assert saved["continuation_ramp_reset"]["prior_state_sha256"] == dispatch.digest(prior)
    assert saved["continuation_ramp_reset"]["financial_ledger_changed"] is False
    assert ledger.read_bytes() == b"immutable financial fixture"


def test_proven_same_account_ramp_is_preserved(tmp_path):
    prior = state(**{dispatch.ACCOUNT_FIELD: "account", "ramp_evidence_policy": dispatch.RAMP_POLICY})
    write_state(tmp_path, prior)
    session = dispatch.ContinuationSession(tmp_path, {"rates_per_hour": [240, 400, 600]}, "account")
    assert all(session.state[k] == value for k, value in prior.items())
    assert "continuation_ramp_reset" not in session.state


def test_ramp_uses_actual_recent_successes(tmp_path, monkeypatch):
    import aps_ner_coverage_dispatch as observed
    prior = state(**{dispatch.ACCOUNT_FIELD: "account", "ramp_evidence_policy": dispatch.RAMP_POLICY})
    prior.update(stage=0, stage_started=1, successes=10000)
    write_state(tmp_path, prior)
    monkeypatch.setattr(observed.time, "time", lambda: 4000)
    count = [95]
    monkeypatch.setattr(observed, "recent_successes", lambda *args: count[0])
    session = dispatch.ContinuationSession(tmp_path, {"rates_per_hour": [240, 400, 600]}, "account")
    session.spacing(100)
    assert session.state["stage"] == 0
    count[0] = 96
    session.spacing(100)
    assert session.state["stage"] == 1


def test_bind_is_explicit_and_process_local(monkeypatch):
    from ingestion.materials_ner import aps_throughput
    old = aps_throughput.ordered_map
    monkeypatch.setattr(aps_throughput, "ordered_map", old)
    assert dispatch.bind() is dispatch.ordered_map
    assert aps_throughput.ordered_map is dispatch.ordered_map
