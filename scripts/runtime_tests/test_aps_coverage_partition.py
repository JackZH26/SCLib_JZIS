"""Actual receipts, deferred denominators and stale ramp counters fail closed."""
from copy import deepcopy
import hashlib
import json
import sqlite3
import threading
import time

import pytest

import aps_ner_coverage_partition as c
import aps_ner_coverage_dispatch as dispatch
from ingestion.materials_ner import aps_ner_audit as audit
from ingestion.materials_ner.contract import canonical, digest


def test_request_array_preserves_exact_identity(tmp_path):
    value = [dict(index=0, row_ids=["a"])]
    path = tmp_path / "requests.json"
    path.write_text(canonical(value))
    assert c.read_requests(tmp_path, path, digest(value)) == value
    with pytest.raises(ValueError, match="request_artifact_identity"):
        c.read_requests(tmp_path, path, digest([]))
    path.write_text(canonical(dict(requests=value)))
    with pytest.raises(ValueError, match="request_artifact_identity"):
        c.read_requests(tmp_path, path, digest(dict(requests=value)))


def test_actual_fixed_preflight_loads_without_mutation():
    import os
    from pathlib import Path

    if "APS_ACCEPTANCE_MATRIX_ROOT" not in os.environ:
        pytest.skip("private retained preflight is available only under the guarded local helper")
    root = Path(os.environ["APS_ACCEPTANCE_MATRIX_ROOT"])
    _, source, requests, pieces = c.load_fixed(root)
    assert digest(source) == c.SOURCE
    assert len(requests) == len(pieces) == 369
    assert sum(r["protected_source_hold"] is None for r in requests) == 365


def record(row, verdict="correct"):
    return dict(row_id=row, verdict=verdict,
                disposition="accepted" if verdict == "correct" else "quarantined",
                source_checked=True, checked_evidence_ids=["anchor"], rationale="Synthetic test evidence.")


def test_full_denominator_keeps_deferred_without_a_model_vote():
    source = dict(cases=[dict(row_id="a"), dict(row_id="wn")])
    requests = [dict(index=0, row_ids=["a"], protected_source_hold=None),
                dict(index=1, row_ids=["a"], protected_source_hold=None),
                dict(index=2, row_ids=["wn"], protected_source_hold="protected")]
    out = c.partition_records(source, requests,
                              {0: dict(records=[record("a")]), 1: dict(records=[record("a", "indeterminate")])},
                              audit.aggregate)
    assert out["total_source_cases"] == 2 and out["complete_diagnostic_cases"] == 1
    assert out["diagnostic_records"][0]["verdict"] == "indeterminate"
    assert out["deferred_cases"][0]["row_id"] == "wn"
    assert out["deferred_cases"][0]["verdict"] is None
    assert out["entire_source_coverage_complete"] is False


def test_partial_context_never_aggregates_as_complete():
    source = dict(cases=[dict(row_id="a")])
    requests = [dict(index=i, row_ids=["a"], protected_source_hold=None) for i in range(2)]
    out = c.partition_records(source, requests, {0: dict(records=[record("a")])},
                              lambda *_: pytest.fail("partial case was aggregated"))
    assert out["diagnostic_records"] == []
    assert out["incomplete_cases"][0]["missing_chunk_indices"] == [1]
    assert out["incomplete_cases"][0]["verdict"] is None


@pytest.mark.parametrize("kind", ["foreign_part", "foreign_row", "protected_paid", "unpartitioned"])
def test_unknown_or_protected_results_are_rejected(kind):
    source = dict(cases=[dict(row_id="a")])
    requests = [dict(index=0, row_ids=["a"], protected_source_hold=None)]
    verified = {0: dict(records=[record("a")])}
    if kind == "foreign_part":
        verified[1] = verified.pop(0)
    elif kind == "foreign_row":
        verified[0]["records"][0]["row_id"] = "foreign"
    elif kind == "protected_paid":
        requests[0]["protected_source_hold"] = "protected"
    else:
        source["cases"].append(dict(row_id="missing"))
    with pytest.raises(ValueError):
        c.partition_records(source, requests, verified, audit.aggregate)


@pytest.mark.parametrize("change", ["old_changed", "old_missing", "unplanned", "unknown", "provider_hold",
                                  "reserved_final", "overcharge", "changed_reservation"])
def test_ledger_cannot_hide_old_changes_or_unsettled_work(change):
    before = [dict(job_id="old", state="settled", assessed=5, reserved=10, receipt_json="retained")]
    current = deepcopy(before) + [dict(job_id="new", state="settled", assessed=4, reserved=20)]
    planned = {"new": dict(worst_nanodollars=20)}
    if change == "old_changed":
        current[0]["receipt_json"] = "changed"
    elif change == "old_missing":
        current.pop(0)
    elif change == "unplanned":
        current[-1]["job_id"] = "foreign"
    elif change in {"unknown", "provider_hold"}:
        current[-1]["state"] = change
    elif change == "reserved_final":
        current[-1].update(state="reserved", assessed=None)
    elif change == "overcharge":
        current[-1]["assessed"] = 21
    else:
        current[-1]["reserved"] = 21
    with pytest.raises(ValueError):
        c.ledger_growth(before, current, planned)


def test_only_planned_inflight_reservations_can_coexist():
    new = dict(job_id="n", state="reserved", assessed=None, reserved=20)
    assert c.ledger_growth([], [new], {"n": dict(worst_nanodollars=20)}, inflight=True) == {"n": new}
    with pytest.raises(ValueError):
        c.ledger_growth([], [{**new, "state": "unknown"}], {"n": dict(worst_nanodollars=20)}, inflight=True)


@pytest.fixture
def paid(tmp_path):
    anchor = dict(block_id="b", block_sha256="0" * 64, start_char=0, end_char=7)
    aid = digest(anchor)
    block = dict(**anchor, text="fixture", locator="test")
    case = dict(row_id="r", doi="10.1103/synthetic", extraction_job_id="synthetic",
                source_response_sha256="1" * 64, anchors={aid: anchor}, context_ids=[digest(block)],
                core_to_verify=dict(review_kind="no_target_window", claim="synthetic"))
    piece = dict(cases=[case], contexts={digest(block): block})
    body = audit.request_body(piece, policy=audit.COVERAGE_ENUM_POLICY)
    job = audit._job_id_from_source_pin(c.SOURCE, piece, policy=audit.COVERAGE_ENUM_POLICY)
    folder = tmp_path / "ner/campaign/attempts" / job
    folder.mkdir(parents=True)
    request = dict(index=0, job_id=job, worst_nanodollars=10000000, protected_source_hold=None,
                   row_ids=["r"], chunk_sha256=digest(piece))
    source = dict(batch_id="coverage:synthetic")
    funds = dict(input_usd_per_million="0.10", output_usd_per_million="0.50",
                 cached_input_usd_per_million="0.01", cache_write_30m_usd_per_million="0.125",
                 cache_write_12h_usd_per_million="0.25", model="gpt-6-luna", price_version="synthetic-test")
    output = {**record("r"), "checked_evidence_ids": [aid]}
    raw = dict(id="synthetic-response", model="gpt-6-luna-test", status="completed", service_tier="default",
               usage=dict(input_tokens=100, output_tokens=10),
               output=[dict(type="message", content=[dict(type="output_text", text=canonical(dict(records=[output])))])])
    raw_bytes = canonical(raw).encode()
    http = dict(http_status=200, request_body_sha256=digest(body), response_sha256=hashlib.sha256(raw_bytes).hexdigest())
    charge = audit.budget.usage_cost(funds, raw["usage"])
    receipt = dict(state="audit_completed", job_id=job, response_id=raw["id"],
                   response_sha256=http["response_sha256"], http=http,
                   budget=dict(currency="USD", unit="nanodollar", reserved=10000000, estimated_upper_cost=charge,
                               price_version=funds["price_version"], budget_configuration_sha256=digest(funds),
                               actual_invoice_reconciled=False))
    ledger = dict(job_id=job, doi="source-audit:" + source["batch_id"], state="settled", reserved=10000000,
                  assessed=charge, config_json=canonical(funds), receipt_json=canonical(receipt))
    values = {"request.json": body, "dispatch-intent.json": dict(job_id=job, request_body_sha256=digest(body)),
              "job.json": dict(kind=audit.COVERAGE_ENUM_POLICY, job_id=job, key_slot="key-03", account_ref="test",
                               input_sha256=c.SOURCE, chunk_sha256=digest(piece)),
              "http-receipt.json": http}
    for name, value in values.items():
        (folder / name).write_text(canonical(value))
    (folder / "provider-response.json").write_bytes(raw_bytes)
    return tmp_path, source, request, piece, funds, ledger, folder


def test_real_local_receipt_replay_is_not_just_a_part_hash(paid):
    root, source, request, piece, funds, ledger, _ = paid
    result = c.replay_paid(root, source, request, piece, funds, "test", ledger)
    assert result["part"]["response_id"] == "synthetic-response"
    assert result["assessed_nanodollars"] == ledger["assessed"]
    assert result["records"][0]["verdict"] == "correct"


@pytest.mark.parametrize("change", ["raw", "request", "intent", "account", "charge", "budget_receipt", "http"])
def test_real_local_receipt_tampering_is_rejected(paid, change):
    root, source, request, piece, funds, ledger, folder = paid
    if change == "raw":
        (folder / "provider-response.json").write_bytes(b"changed")
    elif change == "request":
        (folder / "request.json").write_text("{}")
    elif change == "intent":
        (folder / "dispatch-intent.json").write_text("{}")
    elif change == "account":
        v = json.loads((folder / "job.json").read_text())
        v["account_ref"] = "other"
        (folder / "job.json").write_text(canonical(v))
    elif change == "charge":
        ledger["assessed"] += 1
    elif change == "budget_receipt":
        v = json.loads(ledger["receipt_json"])
        v["budget"]["estimated_upper_cost"] += 1
        ledger["receipt_json"] = canonical(v)
    else:
        v = json.loads((folder / "http-receipt.json").read_text())
        v["http_status"] = 401
        (folder / "http-receipt.json").write_text(canonical(v))
    with pytest.raises((ValueError, json.JSONDecodeError)):
        c.replay_paid(root, source, request, piece, funds, "test", ledger)


def test_old_success_counter_cannot_buy_a_ramp():
    headers = {"x-ratelimit-limit-requests": "1000", "x-ratelimit-limit-tokens": "1000000"}
    state = dict(stage=0, stage_started=0, successes=999, rate_headers=headers)
    assert not dispatch.can_advance(state, [240, 400, 600], 4000, 95)
    assert not dispatch.can_advance(state, [240, 400, 600], 1799, 96)
    assert dispatch.can_advance(state, [240, 400, 600], 4000, 96)
    state.update(stage=1)
    assert not dispatch.can_advance(state, [240, 400, 600], 4000, 159)
    assert dispatch.can_advance(state, [240, 400, 600], 4000, 160)
    state["rate_headers"] = {"unrelated": "present"}
    assert not dispatch.can_advance(state, [240, 400, 600], 4000, 999)


@pytest.mark.parametrize("headers", [{}, {"x-ratelimit-limit-requests": "NaN"},
    {"x-ratelimit-limit-requests": "10", "x-ratelimit-limit-tokens": "0"},
    {"x-ratelimit-limit-requests": "10", "x-ratelimit-limit-tokens": "1000000",
     "x-ratelimit-limit-project-tokens": "invalid"}])
def test_unknown_quota_never_exceeds_legacy_rate(headers):
    rate, verified = dispatch.bounded_rate(headers, 600, 72000)
    assert rate <= 120 and verified is False


def test_token_limit_and_twenty_percent_margin_are_applied():
    rate, verified = dispatch.bounded_rate({"x-ratelimit-limit-requests": "10",
        "x-ratelimit-limit-tokens": "60000"}, 600, 72000)
    assert verified and rate == 40


def test_failed_pool_drains_three_and_never_dispatches_fourth(tmp_path, monkeypatch):
    barrier, stopped = threading.Barrier(3), threading.Event()
    live, done, mutex = [], [], threading.Lock()
    class FakeSession:
        def __init__(self, *_):
            self.failed, self.lock = stopped, threading.RLock()
        def stop(self):
            self.failed.set()
        def release_all_settled(self):
            pass
        def save(self):
            pass
    monkeypatch.setattr(dispatch, "ObservedSession", FakeSession)
    monkeypatch.setattr(dispatch.budget, "open_ledger", lambda *_: sqlite3.connect(":memory:"))
    monkeypatch.setattr(dispatch.budget, "campaign_admission", lambda *_: None)
    monkeypatch.setattr(dispatch, "verify_inventory", lambda *_: None)
    def call(i):
        with mutex:
            live.append(i)
        barrier.wait(timeout=5)
        if i == 0:
            raise ValueError("synthetic_failure")
        assert stopped.wait(5)
        time.sleep(.01)
        done.append(i)
        return i
    with pytest.raises(ValueError, match="synthetic_failure"):
        dispatch.ordered_map(tmp_path, dict(throughput={"bounded": True}, account_ref="test"), call, range(8))
    assert sorted(live) == [0, 1, 2] and sorted(done) == [1, 2]
