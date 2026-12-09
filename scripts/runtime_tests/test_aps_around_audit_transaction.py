"""One exact changed request, protected prior work, and no automatic retry."""

from copy import deepcopy
from datetime import datetime, timezone
import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "around_transaction_test",
    Path(__file__).resolve().parents[1] / "aps_ner_around_audit_transaction.py",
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
    rows = [dict(job_id=str(i), state="settled", assessed=0) for i in range(3517)]
    rows[-1]["assessed"] = 5_135_566_625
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
        ordinal=481,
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


def verdict_fixture(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from aps_ner_around_pressure_stage import INDETERMINATE

    old = [
        dict(row_id=str(i), verdict="correct", source_checked=True, rationale="kept")
        for i in range(14)
    ]
    old.append(
        dict(
            row_id=INDETERMINATE,
            verdict="indeterminate",
            source_checked=True,
            rationale="ownership unresolved",
            anchors=["original"],
        )
    )
    plan = dict(
        reused_cases=[
            dict(row_id=r["row_id"], source_verdict=deepcopy(r)) for r in old
        ],
        fresh_row_ids=[tx.NEW_ROW],
    )
    decision = dict(
        records=old + [dict(row_id=tx.NEW_ROW, verdict="correct", source_checked=True)]
    )
    return plan, decision


@pytest.mark.parametrize("verdict", ["correct", "incorrect", "indeterminate"])
def test_real_new_verdict_is_not_prejudged(monkeypatch, verdict):
    plan, decision = verdict_fixture(monkeypatch)
    decision["records"][-1]["verdict"] = verdict
    assert tx.check_verdicts(plan, decision) == verdict


@pytest.mark.parametrize(
    "fault",
    [
        "old_verdict",
        "old_rationale",
        "old_anchor",
        "missing",
        "extra",
        "duplicate",
        "fresh_unchecked",
        "fresh_unknown",
        "reuse_laundered",
    ],
)
def test_prior_indeterminate_and_full_partition_survive(monkeypatch, fault):
    plan, decision = verdict_fixture(monkeypatch)
    old = decision["records"][-2]
    if fault == "old_verdict":
        old["verdict"] = "correct"
    elif fault == "old_rationale":
        old["rationale"] = "changed"
    elif fault == "old_anchor":
        old["anchors"] = []
    elif fault == "missing":
        decision["records"].pop(0)
    elif fault == "extra":
        decision["records"].append(dict(row_id="extra"))
    elif fault == "duplicate":
        decision["records"].append(deepcopy(old))
    elif fault == "fresh_unchecked":
        decision["records"][-1]["source_checked"] = False
    elif fault == "fresh_unknown":
        decision["records"][-1]["verdict"] = "unknown"
    else:
        old["verdict"] = "correct"
        plan["reused_cases"][-1]["source_verdict"]["verdict"] = "correct"
    with pytest.raises(ValueError):
        tx.check_verdicts(plan, decision)


@pytest.mark.parametrize(
    "fault",
    [
        None,
        "expired",
        "early",
        "naive",
        "daily_raise",
        "phase_raise",
        "lifetime_raise",
        "timezone",
        "cap",
        "unknown",
    ],
)
def test_next_request_budget_and_period_do_not_reset(fault):
    rows = [
        dict(at="2026-12-04T01:00:00+00:00", state="settled", assessed=5_135_566_625)
    ]
    funds = dict(
        period_start="2026-12-04T00:00:00+00:00",
        period_end="2027-01-01T00:00:00+00:00",
        full_cap_usd="400",
        phase_cap_usd="25",
        daily_cap_usd="40",
        daily_timezone="Asia/Singapore",
    )
    now = datetime(2026, 12, 7, 6, 20, tzinfo=timezone.utc)
    if fault == "expired":
        now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    elif fault == "early":
        now = datetime(2026, 12, 3, tzinfo=timezone.utc)
    elif fault == "naive":
        now = now.replace(tzinfo=None)
    elif fault == "daily_raise":
        funds["daily_cap_usd"] = "41"
    elif fault == "phase_raise":
        funds["phase_cap_usd"] = "26"
    elif fault == "lifetime_raise":
        funds["full_cap_usd"] = "401"
    elif fault == "timezone":
        funds["daily_timezone"] = "UTC"
    elif fault == "cap":
        rows[0]["assessed"] = 25 * 10**9 - tx.WORST
    elif fault == "unknown":
        rows[0]["state"] = "unknown"
    if fault is None:
        tx.funds_preflight(rows, funds, now)
    else:
        with pytest.raises(ValueError):
            tx.funds_preflight(rows, funds, now)
