"""Synthetic decisions and disposable native ledgers; no provider requests."""

from copy import deepcopy
from contextlib import closing
from contextlib import nullcontext
import fcntl
import importlib.util
import json
from pathlib import Path
import threading

import pytest

SPEC = importlib.util.spec_from_file_location(
    "mainline_audit_subject", Path(__file__).parents[1] / "aps_ner_mainline_audit.py"
)
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)


def raw():
    return dict(
        id="synthetic-response",
        model="gpt-6-luna",
        service_tier="default",
        status="completed",
        usage=dict(input_tokens=100, output_tokens=50),
    )


def http():
    return dict(http_status=200, response_sha256="a" * 64, request_body_sha256="b" * 64)


def reject(_):
    raise ValueError("synthetic source binding failure")


def test_valid_return_uses_original_parser_records_without_mutating_inputs():
    data, info = raw(), http()
    original = deepcopy((data, info))
    records = [{"verdict": "indeterminate", "rationale": "original unresolved claim"}]
    result = m.classify_return(
        data, info, requested_model="gpt-6-luna", parse=lambda _: records
    )
    assert result == dict(action="continue", state="audit_completed", records=records)
    assert (data, info) == original


def test_strict_parser_rejection_is_known_cost_paper_failure_not_acceptance():
    result = m.classify_return(
        raw(), http(), requested_model="gpt-6-luna", parse=reject
    )
    assert (
        result["action"] == "defer_paper"
        and result["state"] == "invalid_scientific_output"
    )
    assert "records" not in result


@pytest.mark.parametrize(
    "field,value",
    [
        ("id", None),
        ("id", ""),
        ("model", "other-model"),
        ("service_tier", "flex"),
        ("model", None),
    ],
)
def test_unknown_identity_cannot_be_isolated_as_scientific(field, value):
    data = raw()
    data[field] = value
    assert (
        m.classify_return(data, http(), requested_model="gpt-6-luna", parse=reject)[
            "action"
        ]
        == "unknown"
    )


@pytest.mark.parametrize("status", [401, 429, 500])
def test_http_failure_is_always_global_even_if_usage_is_present(status):
    info = {**http(), "http_status": status}
    result = m.classify_return(raw(), info, requested_model="gpt-6-luna", parse=reject)
    assert result["action"] == "stop_global" and result["state"] == "provider_failed"


@pytest.mark.parametrize(
    "data,info", [([], http()), (raw(), []), (raw(), {**http(), "http_status": True})]
)
def test_malformed_return_is_unknown(data, info):
    assert (
        m.classify_return(data, info, requested_model="gpt-6-luna", parse=reject)[
            "action"
        ]
        == "unknown"
    )


def test_unexpected_parser_programming_error_remains_global():
    def broken(_):
        raise RuntimeError("synthetic internal failure")

    with pytest.raises(RuntimeError, match="internal failure"):
        m.classify_return(raw(), http(), requested_model="gpt-6-luna", parse=broken)


@pytest.fixture
def native(tmp_path):
    budget = pytest.importorskip("ingestion.materials_ner.aps_ner_budget")
    config = dict(
        schema="aps-ner-campaign-budget/1",
        price_version="synthetic-standard",
        input_usd_per_million="0.10",
        output_usd_per_million="0.50",
    )
    folder = tmp_path / "ledger"
    with closing(budget.open_ledger(folder)) as db:
        db.execute(
            "INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?)",
            (
                "original",
                "10.1103/original",
                "2026-12-01T00:00:00+00:00",
                "settled",
                100,
                25,
                json.dumps(config),
                '{"negative":true}',
            ),
        )
        original = dict(
            db.execute("SELECT * FROM attempts WHERE job_id='original'").fetchone()
        )
        db.execute(
            "INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?)",
            (
                "new",
                "source-audit:synthetic",
                "2026-12-08T00:00:00+00:00",
                "reserved",
                1000000,
                None,
                json.dumps(config),
                None,
            ),
        )
        yield budget, db, original
        assert (
            dict(
                db.execute("SELECT * FROM attempts WHERE job_id='original'").fetchone()
            )
            == original
        )


def test_known_cost_bad_science_uses_native_settlement_and_retains_negative(native):
    budget, db, original = native
    data, info = raw(), http()
    outcome = m.classify_return(data, info, requested_model="gpt-6-luna", parse=reject)
    with pytest.raises(m.PaperScientificHold):
        m.settle_return(db, "new", data, info, outcome, budget)
    row = dict(db.execute("SELECT * FROM attempts WHERE job_id='new'").fetchone())
    receipt = json.loads(row["receipt_json"])
    assert row["state"] == "settled" and row["assessed"] == budget.usage_cost(
        json.loads(row["config_json"]), data["usage"]
    )
    assert (
        receipt["state"] == "invalid_scientific_output"
        and receipt["scientific_output_failure"]["action"] == "defer_paper"
    )
    assert not db.execute("SELECT * FROM campaign_hold").fetchall()
    budget.check_unsettled(db)


def test_missing_usage_still_creates_unknown_charge_not_paper_exception(native):
    budget, db, _ = native
    data = {**raw(), "usage": {}}
    outcome = m.classify_return(
        data, http(), requested_model="gpt-6-luna", parse=reject
    )
    with pytest.raises(m.GlobalAuditHold):
        m.settle_return(db, "new", data, http(), outcome, budget)
    row = db.execute("SELECT * FROM attempts WHERE job_id='new'").fetchone()
    assert row["state"] == "unknown" and row["assessed"] is None
    with pytest.raises(ValueError, match="unsettled"):
        budget.check_unsettled(db)


def test_known_cost_http_error_remains_provider_hold(native):
    budget, db, _ = native
    info = {**http(), "http_status": 429}
    outcome = m.classify_return(raw(), info, requested_model="gpt-6-luna", parse=reject)
    with pytest.raises(m.GlobalAuditHold):
        m.settle_return(db, "new", raw(), info, outcome, budget)
    row = db.execute("SELECT * FROM attempts WHERE job_id='new'").fetchone()
    assert row["state"] == "provider_hold" and row["assessed"] is not None
    with pytest.raises(ValueError, match="unsettled"):
        budget.check_unsettled(db)


def test_bad_identity_is_unknown_even_with_known_usage(native):
    budget, db, _ = native
    data = {**raw(), "id": None}
    outcome = m.classify_return(
        data, http(), requested_model="gpt-6-luna", parse=reject
    )
    with pytest.raises(m.GlobalAuditHold):
        m.settle_return(db, "new", data, http(), outcome, budget)
    assert (
        db.execute("SELECT state FROM attempts WHERE job_id='new'").fetchone()[0]
        == "unknown"
    )


def test_valid_output_retains_original_native_receipt(native):
    budget, db, _ = native
    outcome = m.classify_return(
        raw(), http(), requested_model="gpt-6-luna", parse=lambda _: []
    )
    receipt = m.settle_return(db, "new", raw(), http(), outcome, budget)
    assert (
        receipt["state"] == "audit_completed"
        and "scientific_output_failure" not in receipt
    )
    assert (
        db.execute("SELECT state FROM attempts WHERE job_id='new'").fetchone()[0]
        == "settled"
    )


def test_transport_installation_restores_both_original_functions_after_error():
    audit = pytest.importorskip("ingestion.materials_ner.aps_ner_audit")
    throughput = pytest.importorskip("ingestion.materials_ner.aps_throughput")
    original = (audit.paid_chunk, throughput.ordered_map)
    with pytest.raises(RuntimeError):
        with m.installed(expected_input_sha256="a" * 64, allowed_jobs={"b" * 64}):
            assert throughput.ordered_map is m.serial_map
            raise RuntimeError("synthetic interrupted caller")
    assert (audit.paid_chunk, throughput.ordered_map) == original


def test_serial_map_never_starts_later_chunk_after_scientific_failure(
    tmp_path, monkeypatch
):
    budget = pytest.importorskip("ingestion.materials_ner.aps_ner_budget")
    throughput = pytest.importorskip("ingestion.materials_ner.aps_throughput")
    dispatch = pytest.importorskip("aps_ner_continuation_dispatch")

    class Session:
        def __init__(self, *args):
            self.lock = threading.RLock()

        def release_all_settled(self):
            pass

        def save(self):
            pass

        def stop(self):
            pass

    class DB:
        def close(self):
            pass

    monkeypatch.setattr(budget, "open_ledger", lambda _: DB())
    monkeypatch.setattr(budget, "campaign_admission", lambda *args: None)
    monkeypatch.setattr(throughput, "verify_inventory", lambda *args: None)
    monkeypatch.setattr(dispatch, "ContinuationSession", Session)
    called = []

    def work(index):
        called.append(index)
        if index == 1:
            raise m.PaperScientificHold("synthetic known-cost failure")
        return index

    with pytest.raises(m.PaperScientificHold):
        m.serial_map(
            tmp_path, dict(throughput={}, account_ref="synthetic"), work, range(4)
        )
    assert called == [0, 1] and budget.dispatch_session.get() is None


@pytest.fixture
def transport(tmp_path, monkeypatch):
    audit = pytest.importorskip("ingestion.materials_ner.aps_ner_audit")
    budget = pytest.importorskip("ingestion.materials_ner.aps_ner_budget")
    capacity = pytest.importorskip("ingestion.materials_ner.aps_capacity")
    overlay = pytest.importorskip("ingestion.materials_ner.aps_wn_source_overlay")
    contract = pytest.importorskip("ingestion.materials_ner.contract")
    (tmp_path / "state/campaign").mkdir(parents=True)
    monkeypatch.setenv("SCLIB_APS_RESOURCE_ROOT", str(tmp_path))
    monkeypatch.setattr(overlay, "deny_protected_dispatch", lambda *args: None)
    monkeypatch.setattr(capacity, "reserve_capacity", lambda *args: nullcontext())

    def write(root, path, raw_bytes):
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            assert path.read_bytes() == raw_bytes
        else:
            path.write_bytes(raw_bytes)

    monkeypatch.setattr(capacity, "capacity_write", write)
    config = dict(
        schema="aps-ner-campaign-budget/1",
        price_version="synthetic-standard",
        input_usd_per_million="0.10",
        output_usd_per_million="0.50",
        account_ref="synthetic-account",
    )

    def reserve(db, job, doi, funds, maximum_inputs, maximum_outputs, guard):
        db.execute(
            "INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?)",
            (
                job,
                doi,
                "2026-12-08T00:00:00+00:00",
                "reserved",
                1000000,
                None,
                json.dumps(config),
                None,
            ),
        )
        return None

    monkeypatch.setattr(budget, "reserve_with_wait", reserve)
    chunk = dict(
        cases=[dict(row_id="a" * 64, anchors={"b" * 64: {}})],
        contexts={},
    )
    source = dict(batch_id="c" * 64, cases=[])
    calls = []

    class Runtime:
        profile = dict(
            key_slot="key-03", automatic_attempts=1, store=False, service_tier="default"
        )
        credential_instance = "synthetic-account"
        http_status = 200
        omit_return = False

        def provider(self):
            return self

        def extract(self, text, schema, options, directory):
            calls.append(directory.name)
            assert options["timeout_seconds"] == 900
            if self.omit_return:
                return
            data = {
                **raw(),
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": "{}"}],
                    }
                ],
            }
            raw_bytes = contract.canonical(data).encode()
            request = json.loads((directory / "request.json").read_bytes())
            write(tmp_path, directory / "provider-response.json", raw_bytes)
            info = dict(
                http_status=self.http_status,
                response_sha256=__import__("hashlib").sha256(raw_bytes).hexdigest(),
                request_body_sha256=contract.digest(request),
            )
            write(
                tmp_path,
                directory / "http-receipt.json",
                contract.canonical(info).encode(),
            )

    runtime = Runtime()
    job = audit.job_id(source, chunk, policy=audit.ROW_POLICY)
    with (tmp_path / "state/campaign/controller.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield (
            tmp_path,
            source,
            chunk,
            runtime,
            config,
            audit,
            budget,
            contract,
            job,
            calls,
        )


def call_transport(parts):
    root, source, chunk, runtime, funds, audit, budget, contract, job, calls = parts
    return m.paid_chunk(
        root,
        source,
        chunk,
        runtime,
        funds,
        expected_input_sha256=contract.digest(source),
        allowed_jobs={job},
        policy=audit.ROW_POLICY,
    )


def test_transport_uses_real_strict_parser_settles_bad_science_once_and_rejects_reentry(
    transport,
):
    root, _, _, _, _, _, budget, _, job, calls = transport
    with pytest.raises(m.PaperScientificHold):
        call_transport(transport)
    with closing(budget.open_ledger(root / "ner/campaign")) as db:
        before = dict(
            db.execute("SELECT * FROM attempts WHERE job_id=?", (job,)).fetchone()
        )
        assert before["state"] == "settled" and before["assessed"] is not None
        assert (
            json.loads(before["receipt_json"])["state"] == "invalid_scientific_output"
        )
    with pytest.raises(m.GlobalAuditHold, match="existing_attempt"):
        call_transport(transport)
    assert calls == [job]
    with closing(budget.open_ledger(root / "ner/campaign")) as db:
        assert (
            dict(db.execute("SELECT * FROM attempts WHERE job_id=?", (job,)).fetchone())
            == before
        )


def test_transport_known_cost_http_error_is_never_silently_skipped(transport):
    root, _, _, runtime, _, _, budget, _, job, calls = transport
    runtime.http_status = 429
    with pytest.raises(m.GlobalAuditHold):
        call_transport(transport)
    with closing(budget.open_ledger(root / "ner/campaign")) as db:
        assert (
            db.execute("SELECT state FROM attempts WHERE job_id=?", (job,)).fetchone()[
                0
            ]
            == "provider_hold"
        )
    assert calls == [job]


def test_transport_missing_retained_http_return_keeps_unknown_reservation(transport):
    root, _, _, runtime, _, _, budget, _, job, calls = transport
    runtime.omit_return = True
    with pytest.raises(m.GlobalAuditHold, match="retained_return_unverified"):
        call_transport(transport)
    with closing(budget.open_ledger(root / "ner/campaign")) as db:
        row = db.execute("SELECT * FROM attempts WHERE job_id=?", (job,)).fetchone()
        assert row["state"] == "unknown" and row["assessed"] is None
    assert calls == [job]
