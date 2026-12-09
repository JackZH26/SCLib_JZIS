"""Partial-history transaction boundaries, including a paid-first/failed-second case."""

from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "partial_transaction_test",
    Path(__file__).resolve().parents[1] / "aps_ner_partial_transaction_prepare.py",
)
tx = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tx)


def baseline():
    status = dict(
        state="awaiting_incomplete_source_resolution",
        phase_papers=500,
        source_review_complete=False,
        published=False,
        complete_pipeline_papers_per_hour=None,
    )
    rows = [dict(job_id=str(i), state="settled", assessed=0) for i in range(3518)]
    rows[-1]["assessed"] = 5_136_959_800
    return status, rows


def test_baseline_readonly():
    args = baseline()
    before = deepcopy(args)
    tx.initial_gate(*args)
    assert args == before


@pytest.mark.parametrize(
    "fault",
    [
        "state",
        "phase",
        "complete",
        "published",
        "speed",
        "count",
        "duplicate",
        "amount",
        "unknown",
        "bool",
        "negative",
        "already_paid",
    ],
)
def test_baseline_drift_rejected(fault):
    status, rows = baseline()
    changes = {
        "state": ("state", "held"),
        "phase": ("phase_papers", 600),
        "complete": ("source_review_complete", True),
        "published": ("published", True),
        "speed": ("complete_pipeline_papers_per_hour", 58.5),
    }
    if fault in changes:
        k, v = changes[fault]
        status[k] = v
    elif fault == "count":
        rows.pop()
    elif fault == "duplicate":
        rows[0]["job_id"] = rows[1]["job_id"]
    elif fault == "amount":
        rows[-1]["assessed"] += 1
    elif fault == "unknown":
        rows[0]["state"] = "unknown"
    elif fault == "bool":
        rows[0]["assessed"] = False
    elif fault == "negative":
        rows[0]["assessed"] = -1
        rows[-1]["assessed"] += 1
    else:
        rows[0]["job_id"] = next(iter(tx.JOBS))
    with pytest.raises(ValueError):
        tx.initial_gate(status, rows)


def new_rows():
    return [
        dict(
            job_id=job,
            doi="source-audit:" + tx.BATCH,
            state="settled",
            assessed=100,
            reserved=values[3],
        )
        for job, values in tx.JOBS.items()
    ]


@pytest.mark.parametrize("count", [1, 2])
def test_paid_prefix_requires_old_rows_unchanged(count):
    old = baseline()[1]
    assert (
        tx.check_growth(old, old + new_rows()[:count], list(tx.JOBS)[:count])
        == 100 * count
    )


@pytest.mark.parametrize(
    "fault",
    [
        "old_edit",
        "old_missing",
        "duplicate",
        "extra",
        "missing",
        "unknown",
        "negative",
        "over",
        "wrong_batch",
        "reserve",
        "wrong_order",
        "bool",
    ],
)
def test_paid_scope_and_cost_fail_closed(fault):
    old = baseline()[1]
    after = deepcopy(old) + new_rows()
    jobs = list(tx.JOBS)
    if fault == "old_edit":
        after[0]["assessed"] += 1
    elif fault == "old_missing":
        after.pop(0)
    elif fault == "duplicate":
        after.append(after[-1])
    elif fault == "extra":
        after.append(dict(after[-1], job_id="unexpected"))
    elif fault == "missing":
        after.pop()
    elif fault == "unknown":
        after[-1]["state"] = "unknown"
    elif fault == "negative":
        after[-1]["assessed"] = -1
    elif fault == "over":
        after[-1]["assessed"] = after[-1]["reserved"] + 1
    elif fault == "wrong_batch":
        after[-1]["doi"] = "source-audit:other"
    elif fault == "reserve":
        after[-1]["reserved"] += 1
    elif fault == "wrong_order":
        jobs.reverse()
    else:
        after[-1]["assessed"] = True
    with pytest.raises(ValueError):
        tx.check_growth(old, after, jobs)


def queue_fixture():
    before = [
        dict(
            ordinal=i,
            doi=str(i),
            batch_id="other",
            state="pending",
            packet_path="old",
            details=None,
        )
        for i in range(28307)
    ]
    replacements = {doi: "new-" + doi for doi in tx.ORDINALS}
    for doi, n in tx.ORDINALS.items():
        before[n].update(doi=doi, batch_id=tx.BATCH, state="awaiting_source_review")
    after = deepcopy(before)
    for doi, n in tx.ORDINALS.items():
        after[n]["packet_path"] = replacements[doi]
    return before, after, replacements


def test_only_two_packet_paths_change():
    tx.queue_after(*queue_fixture())


@pytest.mark.parametrize(
    "fault",
    [
        "other",
        "target_state",
        "details",
        "ordinal",
        "missing_target",
        "third_target",
        "count",
    ],
)
def test_queue_compare_and_swap_scope(fault):
    before, after, replacements = queue_fixture()
    if fault == "other":
        after[12]["packet_path"] = "new"
    elif fault == "target_state":
        after[468]["state"] = "accepted"
    elif fault == "details":
        after[469]["details"] = "changed"
    elif fault == "ordinal":
        before[468]["ordinal"] = 470
    elif fault == "missing_target":
        before[468]["doi"] = "missing"
    elif fault == "third_target":
        replacements["other"] = "new"
    else:
        after.pop()
    with pytest.raises(ValueError):
        tx.queue_after(before, after, replacements)


class Backend:
    def __init__(self, fault=None, interrupt=False):
        self.fault, self.interrupt = fault, interrupt
        self.calls, self.events, self.paid = [], [], []

    def step(self, name):
        self.calls.append(name)
        if name == self.fault:
            raise KeyboardInterrupt() if self.interrupt else RuntimeError("injected")

    def started(self):
        return bool(self.events)

    def event(self, name, value):
        self.events.append(name)

    def validate(self, plan):
        self.step("validate")

    def activate(self, plan):
        self.step("activate")

    def install(self, plan):
        self.step("install")

    def dispatch(self, plan, job):
        self.step("dispatch-" + job)
        self.paid.append(job)
        return dict(job_id=job)

    def verify_paid_prefix(self, plan, parts):
        self.step("prefix-" + str(len(parts)))

    def compose(self, plan, parts):
        self.step("compose")
        return {"real_parts": parts}

    def verify_response(self, plan, response):
        self.step("verify_response")

    def register_resolution(self, plan, response):
        self.step("resolution")

    def evaluate(self, plan, response):
        self.step("evaluate")
        return {"science": False}

    def finish(self, plan, report):
        self.step("finish")
        return report

    def fail(self, plan, error):
        self.events.append("held")


@pytest.mark.parametrize(
    "fault",
    [
        "activate",
        "install",
        "dispatch-" + list(tx.JOBS)[0],
        "prefix-1",
        "dispatch-" + list(tx.JOBS)[1],
        "prefix-2",
        "compose",
        "verify_response",
        "resolution",
        "evaluate",
        "finish",
    ],
)
@pytest.mark.parametrize("interrupt", [False, True])
def test_any_interruption_is_held_and_cannot_retry(fault, interrupt):
    backend = Backend(fault, interrupt)
    with pytest.raises(BaseException):
        tx.once(backend, {})
    assert backend.events[-1] == "held"
    calls = list(backend.calls)
    paid = list(backend.paid)
    with pytest.raises(ValueError, match="already_started"):
        tx.once(backend, {})
    assert backend.calls == calls and backend.paid == paid
    if fault in {"activate", "install", "dispatch-" + list(tx.JOBS)[0], "prefix-1"}:
        assert "dispatch-" + list(tx.JOBS)[1] not in calls
    if fault in {"compose", "verify_response"}:
        assert "resolution" not in calls


def test_admission_failure_has_no_intent_or_effect():
    backend = Backend("validate")
    with pytest.raises(RuntimeError):
        tx.once(backend, {})
    assert not backend.events and not backend.paid and backend.calls == ["validate"]


def test_all_real_parts_verified_before_resolution_and_no_preset_acceptance():
    backend = Backend()
    assert tx.once(backend, {}) == {"science": False}
    assert backend.paid == list(tx.JOBS)
    assert (
        backend.calls.index("verify_response")
        < backend.calls.index("resolution")
        < backend.calls.index("evaluate")
    )
    assert backend.events[-1] == "complete"


def verdict_fixture():
    old = [
        dict(
            row_id="old-" + str(i),
            verdict="correct" if i < 5 else "indeterminate",
            disposition="accepted" if i < 5 else "quarantined",
            source_checked=True,
        )
        for i in range(6)
    ]
    fresh = [
        dict(
            row_id="new-" + str(i),
            verdict="incorrect",
            disposition="quarantined",
            source_checked=True,
        )
        for i in range(9)
    ]
    partition = dict(
        reused_verified_cases=[
            dict(row_id=r["row_id"], verified_parts=[r]) for r in old
        ],
        changed_cases=[{"row_id": r["row_id"]} for r in fresh[:5]],
        never_attempted_cases=[{"row_id": r["row_id"]} for r in fresh[5:]],
    )
    return {"partition": partition}, {"audit": {"records": deepcopy(old + fresh)}}


@pytest.mark.parametrize(
    "fault",
    [
        None,
        "old_correct",
        "drop_indeterminate",
        "new_missing",
        "duplicate",
        "unchecked",
        "bad_verdict",
    ],
)
def test_full_denominator_and_old_verdicts_preserved(fault):
    plan, response = verdict_fixture()
    records = response["audit"]["records"]
    if fault == "old_correct":
        records[0]["verdict"] = "incorrect"
    elif fault == "drop_indeterminate":
        records.pop(5)
    elif fault == "new_missing":
        records.pop()
    elif fault == "duplicate":
        records[-1] = deepcopy(records[-2])
    elif fault == "unchecked":
        records[-1]["source_checked"] = False
    elif fault == "bad_verdict":
        records[-1]["verdict"] = "accepted"
    if fault:
        with pytest.raises(ValueError):
            tx.check_verdicts(plan, response)
    else:
        tx.check_verdicts(plan, response)


def test_one_completed_partial_does_not_claim_cohort_acceptance_or_speed():
    old = dict(
        audit_reports=[{"batch_id": "old", "scientific_acceptance": False}],
        incomplete_audits=[{"batch_id": tx.BATCH}],
    )
    report = dict(
        batch_id=tx.BATCH,
        sheet_sha256=tx.SHEET,
        scientific_acceptance=True,
        published=False,
        database_committed=False,
    )
    resolution = dict(
        batch_id=tx.BATCH,
        sheet_sha256=tx.SHEET,
        source_review_complete=True,
        original_incomplete_record_retained=True,
    )
    before = deepcopy(old)
    out = tx.final_controller_state(old, report, resolution, "time")
    assert old == before and out["audit_reports"][0] == old["audit_reports"][0]
    assert out["partial_source_resolution_complete"]
    assert (
        not out["source_review_complete"]
        and not out["scientific_acceptance"]
        and not out["published"]
    )
    assert (
        out["complete_pipeline_papers_per_hour"] is None and out["phase_papers"] == 500
    )


@pytest.fixture
def requests(monkeypatch):
    jobs, requests = {}, []
    for n, old in enumerate(tx.JOBS):
        body = {"synthetic": n}
        chunk = {
            "cases": [{"row_id": str(i)} for i in (range(5) if n == 0 else range(5, 9))]
        }
        original = tx.JOBS[old]
        jobs[old] = (tx.digest(body), tx.digest(chunk), original[2], original[3])
        requests.append(
            dict(
                job_id=old,
                request=body,
                chunk=chunk,
                request_sha256=tx.digest(body),
                chunk_sha256=tx.digest(chunk),
                policy="responses_chunked_source_audit/4",
                utf8_bytes=original[2],
                max_input_tokens_bound=original[2] + 1024,
                max_output_tokens=12000,
                worst_nanodollars=original[3],
            )
        )
    monkeypatch.setattr(tx, "JOBS", jobs)
    return requests


@pytest.mark.parametrize(
    "fault",
    [
        None,
        "body",
        "chunk",
        "job",
        "order",
        "policy",
        "size",
        "bound",
        "output",
        "cost",
    ],
)
def test_request_identity_and_worst_cost(requests, fault):
    if fault == "body":
        requests[0]["request"]["changed"] = True
    elif fault == "chunk":
        requests[0]["chunk"]["cases"].pop()
    elif fault == "job":
        requests[0]["job_id"] = "other"
    elif fault == "order":
        requests.reverse()
    elif fault == "policy":
        requests[0]["policy"] = "other"
    elif fault == "size":
        requests[0]["utf8_bytes"] += 1
    elif fault == "bound":
        requests[0]["max_input_tokens_bound"] += 1
    elif fault == "output":
        requests[0]["max_output_tokens"] += 1
    elif fault == "cost":
        requests[0]["worst_nanodollars"] += 1
    if fault:
        with pytest.raises(ValueError):
            tx.validate_requests(requests)
    else:
        tx.validate_requests(requests)
