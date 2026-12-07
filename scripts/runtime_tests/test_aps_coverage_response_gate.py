"""Real local ledger guard and concurrent fake HTTP exercise the race boundary."""
from concurrent.futures import ThreadPoolExecutor
import sqlite3
import threading
from types import SimpleNamespace

import pytest

from aps_ner_coverage_response_gate import ResponseGate
from ingestion.materials_ner import aps_ner_budget as budget


def runtime(function):
    return SimpleNamespace(profile={"key_slot": "key-03"}, credential_instance="synthetic-account",
                           provider=lambda: SimpleNamespace(extract=function))


def test_provider_arguments_and_return_are_unchanged_and_not_retried():
    gate = ResponseGate()
    payload, schema, result, calls = {}, {}, object(), []
    def extract(*args, **kwargs):
        calls.append((args, kwargs))
        return result
    original = runtime(extract)
    with gate.request(original, stop_if=lambda: False) as api:
        assert api.profile is original.profile
        assert api.credential_instance == original.credential_instance
        assert api.provider().extract(payload, schema, timeout=900) is result
        with pytest.raises(ValueError, match="provider_retry_denied"):
            api.provider().extract(payload, schema)
    assert len(calls) == 1 and calls[0][0][0] is payload and calls[0][0][1] is schema
    assert calls[0][1] == {"timeout": 900}
    with pytest.raises(ValueError, match="inactive_or_foreign_scope"):
        api.provider()


def test_real_network_slots_can_overlap():
    gate, barrier = ResponseGate(), threading.Barrier(3)
    counters, lock = {"active": 0, "peak": 0}, threading.Lock()
    def extract():
        with lock:
            counters["active"] += 1
            counters["peak"] = max(counters["peak"], counters["active"])
        barrier.wait(timeout=5)
        with lock:
            counters["active"] -= 1
        return "retained"
    def call():
        with gate.request(runtime(extract), stop_if=lambda: False) as api:
            return api.provider().extract()
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(call) for _ in range(3)]
        assert [f.result(timeout=8) for f in futures] == ["retained"] * 3
    assert counters == {"active": 0, "peak": 3}


def test_original_unsettled_guard_cannot_observe_in_scope_reconciliation(tmp_path):
    path = tmp_path / "owned-synthetic.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE attempts(job_id TEXT,state TEXT)")
        db.execute("INSERT INTO attempts VALUES('synthetic-paid','provider_hold')")
    gate = ResponseGate()
    held, release, attempting, entered = [threading.Event() for _ in range(4)]
    def original_guard():
        with sqlite3.connect(path) as db:
            db.row_factory = sqlite3.Row
            budget.check_unsettled(db)
        return False
    def reconcile():
        with gate.request(runtime(lambda: "http-200"), stop_if=lambda: False) as api:
            assert api.provider().extract() == "http-200"
            held.set()
            assert release.wait(timeout=5)
            with sqlite3.connect(path) as db:
                db.execute("UPDATE attempts SET state='settled'")
    def next_request():
        attempting.set()
        with gate.request(runtime(lambda: "next"), stop_if=original_guard) as api:
            entered.set()
            return api.provider().extract()
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(reconcile)
        assert held.wait(timeout=5)
        # This is the frozen guard that stopped the actual pipeline.
        with pytest.raises(ValueError, match="aps_unsettled_attempt_must_be_reconciled"):
            original_guard()
        second = pool.submit(next_request)
        assert attempting.wait(timeout=5)
        try:
            assert not entered.wait(timeout=.05)
        finally:
            release.set()
        first.result(timeout=5)
        assert second.result(timeout=5) == "next"


@pytest.mark.parametrize("state", ["unknown", "provider_hold", "reserved"])
def test_unresolved_or_unowned_ledger_still_blocks(state, tmp_path):
    path = tmp_path / "owned-synthetic.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE attempts(job_id TEXT,state TEXT)")
        db.execute("INSERT INTO attempts VALUES('synthetic',?)", (state,))
    calls = []
    def guard():
        with sqlite3.connect(path) as db:
            db.row_factory = sqlite3.Row
            budget.check_unsettled(db)
        return False
    with pytest.raises(ValueError, match="aps_unsettled_attempt_must_be_reconciled"):
        with ResponseGate().request(runtime(lambda: calls.append(True)), stop_if=guard) as api:
            api.provider().extract()
    assert not calls


def test_original_exception_returns_gate_before_local_settlement():
    gate, error = ResponseGate(), RuntimeError("synthetic-provider-failure")
    def fail():
        raise error
    with gate.request(runtime(fail), stop_if=lambda: False) as api:
        with pytest.raises(RuntimeError) as raised:
            api.provider().extract()
        assert raised.value is error
        gate.check(api._token)
    with gate.request(runtime(lambda: 1), stop_if=lambda: False) as api:
        assert api.provider().extract() == 1


def test_stop_nested_and_foreign_scopes_are_rejected():
    gate = ResponseGate()
    with pytest.raises(ValueError, match="dispatch_stopped"):
        with gate.request(runtime(lambda: None), stop_if=lambda: True):
            pytest.fail("stopped dispatch entered")
    with gate.request(runtime(lambda: None), stop_if=lambda: False) as api:
        with pytest.raises(ValueError, match="nested_scope"):
            with gate.request(runtime(lambda: None), stop_if=lambda: False):
                pytest.fail("nested scope entered")
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(api.provider)
            with pytest.raises(ValueError, match="inactive_or_foreign_scope"):
                future.result(timeout=5)
