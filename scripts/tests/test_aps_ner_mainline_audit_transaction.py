"""Finance and immutable-history checks use disposable synthetic state only."""

from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
spec = importlib.util.spec_from_file_location(
    "mainline_transaction_subject",
    Path(__file__).parents[1] / "aps_ner_mainline_audit_transaction.py",
)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def row(job="old", state="settled", assessed=5):
    return dict(
        job_id=job,
        state=state,
        assessed=assessed,
        at="2026-12-08T00:00:00+00:00",
        receipt_json='{"negative":true}',
    )


def funds():
    return dict(
        period_start="2026-12-01T00:00:00+00:00",
        period_end="2027-01-01T00:00:00+00:00",
        full_cap_usd="400",
        phase_cap_usd="25",
        daily_cap_usd="40",
        daily_timezone="Asia/Singapore",
        model="gpt-6-luna",
        automatic_key_switch=False,
        account_balance_verified=False,
        input_usd_per_million="0.10",
        output_usd_per_million="0.50",
        cached_input_usd_per_million="0.01",
        cache_write_30m_usd_per_million="0.125",
        cache_write_12h_usd_per_million="0.25",
        price_version="openai-standard-gpt-6-luna-20261204",
    )


def test_all_prior_ledger_fields_protected_and_no_new_job_forgery():
    before = [row()]
    assert m.check_delta(
        before, before + [row("a")], ["a", "b"], allow_partial=True
    ) == [row("a")]
    for after in [
        [{**row(), "receipt_json": "replaced"}, row("a")],
        before + [row("foreign")],
        before + [row("b")],
        before,
    ]:
        with pytest.raises(ValueError):
            m.check_delta(before, after, ["a", "b"], allow_partial=True)


@pytest.mark.parametrize(
    "state,assessed",
    [("provider_hold", 5), ("unknown", None), ("reserved", None), ("settled", None)],
)
def test_provider_holds_and_unknown_fees_never_count_as_finished(state, assessed):
    with pytest.raises(ValueError):
        m.check_delta(
            [row()], [row(), row("a", state, assessed)], ["a"], allow_partial=False
        )


def test_full_success_cannot_omit_a_paid_request():
    with pytest.raises(ValueError, match="missing_attempts"):
        m.check_delta([row()], [row(), row("a")], ["a", "b"], allow_partial=False)


def test_different_checked_timestamp_does_not_create_new_transaction_identity():
    admission = dict(
        scope={"original": "paper"},
        sheet_sha256="sheet",
        source_sha256="source",
        checked_at="old",
    )
    assert m.transaction_key(admission) == m.transaction_key(
        {**admission, "checked_at": "new"}
    )


def test_budget_counts_all_old_rows_and_preserves_freshness_and_period():
    current = datetime(2026, 12, 8, 1, tzinfo=timezone.utc)
    assert (
        m.budget_preview([row()], funds(), 10, current, current)["settled_nanodollars"]
        == 5
    )
    for checked in [current - timedelta(seconds=901), current + timedelta(seconds=1)]:
        with pytest.raises(ValueError, match="freshness"):
            m.budget_preview([row()], funds(), 10, checked, current)
    with pytest.raises(ValueError, match="budget_cap"):
        m.budget_preview([row(assessed=25 * 10**9 - 10)], funds(), 10, current, current)
    with pytest.raises(ValueError, match="budget_contract"):
        m.budget_preview(
            [row()], {**funds(), "daily_cap_usd": "400"}, 10, current, current
        )


@pytest.fixture
def paid(tmp_path):
    audit = pytest.importorskip("ingestion.materials_ner.aps_ner_audit")
    budget = pytest.importorskip("ingestion.materials_ner.aps_ner_budget")
    continuation = pytest.importorskip("aps_ner_continuation")
    transport = pytest.importorskip("aps_ner_mainline_audit")
    rid, anchor = "a" * 64, "b" * 64
    case = dict(row_id=rid, doi="10.1103/synthetic", anchors={anchor: {}})
    chunk = dict(cases=[case], contexts={})
    source = dict(batch_id="c" * 64, cases=[case])
    request = audit.request_body(chunk, policy=audit.ROW_POLICY)
    job = audit.job_id(source, chunk, policy=audit.ROW_POLICY)
    config = {
        **funds(),
        "schema": "aps-ner-campaign-budget/1",
        "account_ref": "synthetic-account",
    }
    size = len(m.canonical(request))
    worst = budget.maximum_cost(config, size + 1024, 12000)
    (tmp_path / "state/campaign").mkdir(parents=True)
    with sqlite3.connect(tmp_path / "state/campaign/queue.sqlite3") as db:
        db.execute("CREATE TABLE papers(ordinal INTEGER,doi TEXT,state TEXT)")
        db.execute(
            "INSERT INTO papers VALUES(500,'10.1103/synthetic','awaiting_source_review')"
        )
    with closing(budget.open_ledger(tmp_path / "ner/campaign")) as db:
        db.execute(
            "INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?)",
            (
                "original",
                "10.1103/original",
                "2026-12-08T00:00:00+00:00",
                "settled",
                100,
                5,
                json.dumps(config),
                '{"response_id":"original-response","negative":true}',
            ),
        )
        before = [
            dict(
                db.execute("SELECT * FROM attempts WHERE job_id='original'").fetchone()
            )
        ]
        db.execute(
            "INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?)",
            (
                job,
                "source-audit:" + source["batch_id"],
                "2026-12-08T00:01:00+00:00",
                "reserved",
                worst,
                None,
                json.dumps(config),
                None,
            ),
        )
        directory = tmp_path / "ner/campaign/attempts" / job
        directory.mkdir(parents=True)
        verdict = dict(
            row_id=rid,
            verdict="indeterminate",
            disposition="quarantined",
            source_checked=True,
            checked_evidence_ids=[anchor],
            rationale="Synthetic unresolved ownership; preserve this rationale",
        )
        raw = dict(
            id="new-synthetic-response",
            model="gpt-6-luna",
            service_tier="default",
            status="completed",
            usage=dict(input_tokens=100, output_tokens=50),
            output=[
                dict(
                    type="message",
                    content=[
                        dict(
                            type="output_text",
                            text=json.dumps(dict(records={rid: verdict})),
                        )
                    ],
                )
            ],
        )
        raw_bytes = m.canonical(raw)
        http = dict(
            http_status=200,
            response_sha256=hashlib.sha256(raw_bytes).hexdigest(),
            request_body_sha256=m.pin(request),
        )
        context = dict(
            kind=audit.ROW_POLICY,
            job_id=job,
            key_slot="key-03",
            account_ref=config["account_ref"],
            input_sha256=m.pin(source),
            chunk_sha256=m.pin(chunk),
        )
        for name, value in [
            ("request.json", request),
            ("job.json", context),
            (
                "dispatch-intent.json",
                dict(job_id=job, request_body_sha256=m.pin(request)),
            ),
            ("provider-response.json", raw),
            ("http-receipt.json", http),
        ]:
            (directory / name).write_bytes(m.canonical(value))
        classification = transport.classify_return(
            raw,
            http,
            requested_model="gpt-6-luna",
            parse=lambda data: audit.parsed_output(
                data, chunk, policy=audit.ROW_POLICY
            ),
        )
        transport.settle_return(db, job, raw, http, classification, budget)
    admission = dict(
        source_sha256=m.pin(source),
        account_ref=config["account_ref"],
        funds=config,
        ledger_before=before,
        queue_sha256=m.pin(continuation.rows(tmp_path)),
        requests=[
            dict(
                job_id=job,
                request=request,
                chunk=chunk,
                chunk_sha256=m.pin(chunk),
                worst_nanodollars=worst,
            )
        ],
    )
    return tmp_path, admission, directory, job, budget, verdict


def test_new_connection_replay_preserves_exact_source_verdict_and_native_cost(paid):
    root, admission, directory, job, budget, verdict = paid
    before = deepcopy(admission)
    output = m.replay_new(root, admission, allow_partial=False)
    assert output[0]["classification"]["action"] == "continue"
    assert output[0]["assessed_nanodollars"] == 35000
    assert admission == before
    with closing(budget.open_ledger(root / "ner/campaign")) as db:
        assert (
            json.loads(
                db.execute(
                    "SELECT receipt_json FROM attempts WHERE job_id=?", (job,)
                ).fetchone()[0]
            )["state"]
            == "audit_completed"
        )


@pytest.mark.parametrize(
    "mutation",
    ["request", "context", "http", "raw", "fee", "old_row", "response_reuse", "queue"],
)
def test_replay_rejects_each_changed_binding_and_never_repairs_it(paid, mutation):
    root, admission, directory, job, budget, verdict = paid
    if mutation == "request":
        data = json.loads((directory / "request.json").read_text())
        data["store"] = True
        (directory / "request.json").write_bytes(m.canonical(data))
    elif mutation == "context":
        data = json.loads((directory / "job.json").read_text())
        data["account_ref"] = "foreign"
        (directory / "job.json").write_bytes(m.canonical(data))
    elif mutation == "http":
        data = json.loads((directory / "http-receipt.json").read_text())
        data["http_status"] = 429
        (directory / "http-receipt.json").write_bytes(m.canonical(data))
    elif mutation == "raw":
        data = json.loads((directory / "provider-response.json").read_text())
        data["model"] = "foreign"
        (directory / "provider-response.json").write_bytes(m.canonical(data))
    elif mutation in {"fee", "old_row", "response_reuse"}:
        with closing(budget.open_ledger(root / "ner/campaign")) as db:
            if mutation == "fee":
                db.execute(
                    "UPDATE attempts SET assessed=assessed+1 WHERE job_id=?", (job,)
                )
            elif mutation == "old_row":
                db.execute("UPDATE attempts SET doi='changed' WHERE job_id='original'")
            else:
                admission["ledger_before"][0]["receipt_json"] = json.dumps(
                    dict(response_id="new-synthetic-response", negative=True)
                )
                db.execute(
                    "UPDATE attempts SET receipt_json=? WHERE job_id='original'",
                    (admission["ledger_before"][0]["receipt_json"],),
                )
    else:
        with sqlite3.connect(root / "state/campaign/queue.sqlite3") as db:
            db.execute("UPDATE papers SET state='published'")
    with pytest.raises(ValueError):
        m.replay_new(root, admission, allow_partial=False)
