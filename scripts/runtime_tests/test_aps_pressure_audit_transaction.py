"""One exact changed request, protected prior work, and no automatic retry."""

from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "pressure_transaction_test",
    Path(__file__).resolve().parents[1] / "aps_ner_pressure_audit_transaction.py",
)
tx = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tx)


def baseline():
    status = dict(
        state="awaiting_incomplete_source_resolution",
        phase_papers=500,
        source_review_complete=False,
        published=False,
    )
    rows = [dict(job_id=str(i), state="settled", assessed=0) for i in range(3516)]
    rows[-1]["assessed"] = 5_133_596_075
    return status, rows


def test_current_baseline_is_read_only():
    args = baseline()
    before = deepcopy(args)
    tx.initial_gate(*args)
    assert args == before


@pytest.mark.parametrize(
    "fault",
    ["state", "phase", "review", "published", "count", "amount", "unknown", "job"],
)
def test_baseline_drift_blocks_before_any_effect(fault):
    status, rows = baseline()
    if fault == "state":
        status["state"] = "held"
    elif fault == "phase":
        status["phase_papers"] = 600
    elif fault == "review":
        status["source_review_complete"] = True
    elif fault == "published":
        status["published"] = True
    elif fault == "count":
        rows.pop()
    elif fault == "amount":
        rows[-1]["assessed"] += 1
    elif fault == "unknown":
        rows[0]["state"] = "unknown"
    else:
        rows[0]["job_id"] = tx.JOB
    with pytest.raises(ValueError):
        tx.initial_gate(status, rows)


def charged():
    return dict(
        job_id=tx.JOB,
        state="settled",
        assessed=200,
        reserved=tx.WORST,
        doi="source-audit:" + tx.BATCH,
    )


def test_exact_one_new_charge_and_no_historical_edit():
    rows = baseline()[1]
    assert tx.check_growth(tx.digest(rows), rows + [charged()]) == 200


@pytest.mark.parametrize(
    "fault",
    [
        "old_charge",
        "old_missing",
        "extra",
        "new_missing",
        "duplicate",
        "unknown",
        "negative",
        "expensive",
        "wrong_doi",
        "reserve",
    ],
)
def test_charge_or_scope_drift_rejected(fault):
    rows = baseline()[1]
    pin = tx.digest(rows)
    new = charged()
    after = rows + [new]
    if fault == "old_charge":
        after[0]["assessed"] += 1
    elif fault == "old_missing":
        after.pop(0)
    elif fault == "extra":
        after.append(dict(new, job_id="other"))
    elif fault == "new_missing":
        after.pop()
    elif fault == "duplicate":
        after.append(new)
    elif fault == "unknown":
        new["state"] = "unknown"
    elif fault == "negative":
        new["assessed"] = -1
    elif fault == "expensive":
        new["assessed"] = tx.WORST + 1
    elif fault == "wrong_doi":
        new["doi"] = "another batch"
    else:
        new["reserved"] += 1
    with pytest.raises(ValueError):
        tx.check_growth(pin, after)


@pytest.mark.parametrize("field", ["ordinal", "doi", "state", "batch_id", "details"])
def test_only_packet_path_may_change(field):
    before = dict(
        ordinal=415,
        doi="synthetic",
        state="awaiting_source_review",
        batch_id=tx.BATCH,
        details=None,
        packet_path="old",
    )
    after = dict(before, packet_path="new")
    tx.queue_after(before, after, "new")
    after[field] = "changed"
    with pytest.raises(ValueError):
        tx.queue_after(before, after, "new")


class Backend:
    def __init__(self, fault=None):
        self.events = []
        self.fault = fault
        self.calls = []

    def started(self):
        return bool(self.events)

    def event(self, name, value):
        self.events.append(name)

    def step(self, name):
        self.calls.append(name)
        if self.fault == name:
            raise RuntimeError("injected failure")

    def validate(self, plan):
        self.step("validate")

    def activate(self, plan):
        self.step("activate")

    def install(self, plan):
        self.step("install")

    def audit(self, plan):
        self.step("audit")

    def finish(self, plan):
        self.step("finish")
        return {"science": False}

    def fail(self, plan, error):
        self.events.append("held")


@pytest.mark.parametrize("fault", [None, "activate", "install", "audit", "finish"])
def test_success_or_partial_failure_never_reexecutes_intent(fault):
    backend = Backend(fault)
    plan = {"new_packet": "synthetic"}
    if fault is None:
        assert tx.once(backend, plan) == {"science": False}
    else:
        with pytest.raises(RuntimeError):
            tx.once(backend, plan)
        assert backend.events[-1] == "held"
    calls = list(backend.calls)
    with pytest.raises(ValueError, match="already_started"):
        tx.once(backend, plan)
    assert backend.calls == calls and backend.calls.count("audit") <= 1


def test_preflight_failure_has_no_mutation_or_request():
    backend = Backend("validate")
    with pytest.raises(RuntimeError):
        tx.once(backend, {})
    assert backend.events == [] and backend.calls == ["validate"]


@pytest.mark.parametrize(
    "fault", [None, "dispatch", "active", "http", "success", "ramp"]
)
def test_pacing_counters_are_real_single_call_progress(fault):
    before = dict(
        stage=0, stage_started=100, successes=2, dispatches=10, rate_headers={}
    )
    after = dict(
        before,
        successes=3,
        dispatches=11,
        active_requests=0,
        max_in_flight=3,
        last_http_status=200,
    )
    if fault == "dispatch":
        after["dispatches"] += 1
    elif fault == "active":
        after["active_requests"] = 1
    elif fault == "http":
        after["last_http_status"] = 429
    elif fault == "success":
        after["successes"] = 1
    elif fault == "ramp":
        after.update(stage=1, successes=1, stage_started=3000)
    if fault is None:
        tx.throughput_after(before, after)
    else:
        with pytest.raises(ValueError):
            tx.throughput_after(before, after)
