"""Frozen paid entry and real temporary ledger; only HTTP transport is synthetic."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import threading
from types import SimpleNamespace

import pytest

from aps_ner_coverage_response_gate import ResponseGate
from ingestion.materials_ner import aps_ner_audit as audit
from ingestion.materials_ner import aps_coverage_calibration as coverage
from ingestion.materials_ner.aps_throughput import Session
from ingestion.materials_ner.contract import canonical, digest


def test_frozen_paid_entry_preserves_parallel_http_and_atomic_local_reconciliation(tmp_path):
    gate = ResponseGate()
    now = datetime.now(timezone.utc)
    funds = dict(schema="aps-ner-campaign-budget/1", account_ref="synthetic-account", model="gpt-6-luna",
                 period_start=(now-timedelta(days=1)).isoformat(), period_end=(now+timedelta(days=1)).isoformat(),
                 full_cap_usd="400", phase_cap_usd="25", daily_cap_usd="40", daily_timezone="Asia/Singapore",
                 input_usd_per_million="0.10", output_usd_per_million="0.50", cached_input_usd_per_million="0.01",
                 cache_write_30m_usd_per_million="0.125", cache_write_12h_usd_per_million="0.25",
                 price_version="synthetic-transport-test", throughput=dict(rates_per_hour=[240, 400, 600]))
    class LocalSession(Session):
        def spacing(self, max_tokens):
            # Test transport has no service quota. Production pacing is unchanged.
            return 0
    session = LocalSession(tmp_path, funds["throughput"])
    pieces = []
    for i in range(4):
        anchor = dict(block_id=f"b{i}", block_sha256=str(i)*64, start_char=0, end_char=7)
        block = dict(**anchor, text="fixture", locator="synthetic test")
        case = dict(row_id=f"r{i}", doi=f"10.1103/synthetic{i}", extraction_job_id=f"fixture{i}",
                    source_response_sha256=str(i)*64, anchors={digest(anchor): anchor},
                    context_ids=[digest(block)], core_to_verify=dict(review_kind="no_target_window", claim="fixture"))
        pieces.append(dict(cases=[case], contexts={digest(block): block}))
    source = dict(batch_id="coverage:synthetic-gate-integration", cases=[p["cases"][0] for p in pieces])
    pin = digest(source)
    jobs = {audit._job_id_from_source_pin(pin, p, policy=audit.COVERAGE_ENUM_POLICY): i for i,p in enumerate(pieces)}
    initial_http = threading.Barrier(3)
    good_done = [threading.Event(), threading.Event()]
    held, allow_reconciliation, fourth_started, fourth_admitted = [threading.Event() for _ in range(4)]
    calls, active, peak = [], 0, 0
    counter_lock = threading.Lock()
    def extract(input_text, schema, options, folder):
        nonlocal active, peak
        job, index = folder.name, jobs[folder.name]
        body = audit.request_body(pieces[index], policy=audit.COVERAGE_ENUM_POLICY)
        assert input_text == body["input"] and schema == body["text"]["format"]["schema"]
        assert json.loads((folder/"request.json").read_text()) == body
        assert json.loads((folder/"dispatch-intent.json").read_text()) == dict(job_id=job, request_body_sha256=digest(body))
        assert options["max_output_tokens"] == 12000 and options["timeout_seconds"] == 900
        with counter_lock:
            calls.append(job)
            active += 1
            peak = max(peak, active)
        if index < 3:
            initial_http.wait(timeout=15)
        if index == 0:
            assert all(event.wait(timeout=15) for event in good_done)
        row = dict(row_id=f"r{index}", verdict="correct", disposition="accepted", source_checked=True,
                   checked_evidence_ids=["foreign-anchor"] if index == 0 else list(pieces[index]["cases"][0]["anchors"]),
                   rationale="Synthetic transport fixture; not scientific evidence.")
        raw = dict(id=f"synthetic-gate-response-{index}", model="gpt-6-luna-synthetic", status="completed",
                   service_tier="default", usage=dict(input_tokens=100,output_tokens=10),
                   output=[dict(type="message",content=[dict(type="output_text",text=canonical(dict(records=[row])))])])
        raw_bytes = canonical(raw).encode()
        http = dict(http_status=200, request_body_sha256=digest(body), response_sha256=hashlib.sha256(raw_bytes).hexdigest())
        audit.capacity_write(tmp_path, folder/"provider-response.json", raw_bytes)
        audit.capacity_write(tmp_path, folder/"http-receipt.json", canonical(http).encode())
        session.note_http(http)
        with counter_lock:
            active -= 1
    api = SimpleNamespace(profile=dict(key_slot="key-03"), credential_instance="synthetic-account",
                          provider=lambda: SimpleNamespace(extract=extract))
    def call(index):
        token = audit.budget.dispatch_session.set(session)
        try:
            if index == 3:
                fourth_started.set()
            with gate.request(api, stop_if=session.failed.is_set) as wrapped:
                if index == 3:
                    fourth_admitted.set()
                try:
                    part, _ = audit._paid_chunk_from_source_pin(tmp_path, source, pieces[index], wrapped,
                                                               funds, pin, policy=audit.COVERAGE_ENUM_POLICY)
                except ValueError as error:
                    assert index == 0 and str(error) == "aps_audit_return_requires_review"
                    held.set()
                    assert allow_reconciliation.wait(timeout=15)
                    part, _ = coverage.reconcile_diagnostic(tmp_path, source, pieces[index], policy=audit.COVERAGE_ENUM_POLICY)
                return part
        finally:
            session.release_all_settled()
            audit.budget.dispatch_session.reset(token)
            if index in (1, 2):
                good_done[index-1].set()
    with ThreadPoolExecutor(max_workers=3) as pool:
        first = [pool.submit(call, i) for i in range(3)]
        assert held.wait(timeout=20)
        with closing(audit.budget.open_ledger(tmp_path/"ner/campaign")) as db:
            with pytest.raises(ValueError, match="aps_unsettled_attempt_must_be_reconciled"):
                audit.budget.check_unsettled(db)
        fourth = pool.submit(call, 3)
        assert fourth_started.wait(timeout=10)
        try:
            assert not fourth_admitted.wait(timeout=.05)
        finally:
            allow_reconciliation.set()
        parts = [future.result(timeout=20) for future in first] + [fourth.result(timeout=20)]
    assert peak == 3 and active == 0 and len(calls) == len(set(calls)) == 4
    assert len({p["response_id"] for p in parts}) == 4
    with closing(audit.budget.open_ledger(tmp_path/"ner/campaign")) as db:
        rows = [dict(v) for v in db.execute("SELECT * FROM attempts")]
        audit.budget.check_unsettled(db)
        assert db.execute("SELECT COUNT(*) FROM campaign_hold").fetchone()[0] == 0
    assert len(rows) == 4 and all(v["state"] == "settled" for v in rows)
    for row in rows:
        index = jobs[row["job_id"]]
        body = audit.request_body(pieces[index], policy=audit.COVERAGE_ENUM_POLICY)
        raw, http = audit.retained_return(tmp_path/"ner/campaign/attempts"/row["job_id"], body)
        receipt = json.loads(row["receipt_json"])
        assert receipt["http"] == http and row["assessed"] == audit.budget.usage_cost(funds,raw["usage"])
        assert receipt["budget"]["budget_configuration_sha256"] == digest(funds)
        if index == 0:
            assert receipt["state"] == "audit_diagnostic_quarantined"
            assert receipt["scientific_verdict_accepted"] is False
            assert receipt["prior_validation_receipt"]["state"] == "provider_failed"
        else:
            assert receipt["state"] == "audit_completed"
