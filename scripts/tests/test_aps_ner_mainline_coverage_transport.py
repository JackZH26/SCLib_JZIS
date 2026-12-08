"""Coverage transport uses native disposable accounting and a local fake provider."""

from contextlib import closing, nullcontext
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import fcntl
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
spec = importlib.util.spec_from_file_location(
    "coverage_transport_subject",
    Path(__file__).parents[1] / "aps_ner_mainline_coverage_transport.py",
)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


@pytest.mark.parametrize("age", [901, -1])
def test_source_expiry_never_becomes_another_paid_attempt(age):
    with pytest.raises(m.GlobalAuditHold):
        m.fresh_source(
            (datetime.now(timezone.utc) - timedelta(seconds=age)).isoformat()
        )


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    audit = pytest.importorskip("ingestion.materials_ner.aps_ner_audit")
    budget = pytest.importorskip("ingestion.materials_ner.aps_ner_budget")
    capacity = pytest.importorskip("ingestion.materials_ner.aps_capacity")
    resources = pytest.importorskip("ingestion.materials_ner.aps_resources")
    from aps_ner_mainline_audit_transaction import canonical, pin

    class VerifiedPeriodClock(datetime):
        @classmethod
        def now(cls, tz=None):
            stamp = datetime(2026, 12, 8, 3, tzinfo=timezone.utc)
            return stamp.astimezone(tz) if tz is not None else stamp.replace(tzinfo=None)

    # Disposable requests are assessed inside their frozen verified period;
    # later CI runs must not change the production authorization deadline.
    monkeypatch.setattr(m, "datetime", VerifiedPeriodClock)
    monkeypatch.setattr(budget, "datetime", VerifiedPeriodClock)
    root = tmp_path
    (root / "state/campaign").mkdir(parents=True)
    (root / "control").mkdir()
    funds = dict(
        schema="aps-ner-campaign-budget/1",
        verified=True,
        currency="USD",
        campaign_id="aps-full-20261204",
        authorization_basis="explicit_user_400_usd_start",
        account_ref="synthetic-account",
        account_balance_verified=False,
        available_usd=None,
        automatic_key_switch=False,
        model="gpt-6-luna",
        full_cap_usd="400",
        phase_cap_usd="25",
        daily_cap_usd="40",
        daily_timezone="Asia/Singapore",
        period_start="2026-12-01T00:00:00+00:00",
        period_end="2027-01-01T00:00:00+00:00",
        price_version="openai-standard-gpt-6-luna-20261204",
        input_usd_per_million="0.10",
        output_usd_per_million="0.50",
        cached_input_usd_per_million="0.01",
        cache_write_30m_usd_per_million="0.125",
        cache_write_12h_usd_per_million="0.25",
    )
    (root / "control/campaign-budget.json").write_bytes(canonical(funds))
    anchor = dict(block_id="b0", block_sha256="c" * 64, start_char=0, end_char=15)
    context = dict(**anchor, text="Synthetic text.", locator="main:p0")
    row = dict(
        row_id="a" * 64,
        doi="10.1103/synthetic",
        extraction_job_id="e" * 64,
        source_response_sha256="f" * 64,
        core_to_verify=dict(
            review_kind="no_target_window",
            claim="No primary measured numerical Tc in this window.",
        ),
        anchors={pin(anchor): anchor},
        context_ids=[pin(context)],
    )
    chunk = dict(cases=[row], contexts={pin(context): context})
    source = dict(
        schema="aps-coverage-calibration-input/2",
        packing_policy="aps-coverage-source-packing/1",
        batch_id="coverage:synthetic",
        cases=[row],
    )
    job = audit.job_id(source, chunk, policy=audit.COVERAGE_ENUM_POLICY)
    output = dict(
        records=[
            dict(
                row_id=row["row_id"],
                verdict="indeterminate",
                disposition="quarantined",
                source_checked=True,
                checked_evidence_ids=[pin(anchor)],
                rationale="Synthetic unresolved ownership remains uncertain.",
            )
        ]
    )
    state = dict(
        calls=0,
        output=output,
        usage=dict(input_tokens=100, output_tokens=50),
        http_status=200,
        model="gpt-6-luna",
    )

    class FakeProvider:
        def extract(self, text, schema, config, directory):
            state["calls"] += 1
            body = audit.request_body(chunk, policy=audit.COVERAGE_ENUM_POLICY)
            assert text == body["input"] and schema == body["text"]["format"]["schema"]
            raw = dict(
                id="synthetic-coverage-response",
                model=state["model"],
                status="completed",
                service_tier="default",
                usage=state["usage"],
                output=[
                    dict(
                        type="message",
                        content=[
                            dict(type="output_text", text=json.dumps(state["output"]))
                        ],
                    )
                ],
            )
            (directory / "provider-response.json").write_bytes(canonical(raw))
            (directory / "http-receipt.json").write_bytes(
                canonical(
                    dict(
                        http_status=state["http_status"],
                        request_body_sha256=pin(body),
                        response_sha256=pin(raw),
                    )
                )
            )

    runtime = SimpleNamespace(
        profile=dict(
            key_slot="key-03",
            automatic_attempts=1,
            store=False,
            service_tier="default",
            account_ref="synthetic-account",
            model="gpt-6-luna",
        ),
        credential_instance="synthetic-account",
        provider=lambda: FakeProvider(),
    )
    monkeypatch.setenv("SCLIB_APS_RESOURCE_ROOT", str(root))
    monkeypatch.setattr(resources, "before_dispatch", lambda: None)
    # Only synthetic capacity bookkeeping is bypassed; the outer real test
    # process still runs under the campaign's original resource guard.
    monkeypatch.setattr(capacity, "reserve_capacity", lambda *a, **k: nullcontext())
    with closing(budget.open_ledger(root / "ner/campaign")) as db:
        db.execute(
            "INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?)",
            (
                "old-negative",
                "10.1103/old",
                "2026-12-01T00:00:00+00:00",
                "settled",
                100,
                5,
                json.dumps(funds),
                '{"negative":true,"rationale":"retain"}',
            ),
        )
        old = dict(
            db.execute("SELECT * FROM attempts WHERE job_id='old-negative'").fetchone()
        )
    lock = (root / "state/campaign/controller.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX)
    yield SimpleNamespace(
        root=root,
        source=source,
        chunk=chunk,
        runtime=runtime,
        funds=funds,
        state=state,
        job=job,
        audit=audit,
        budget=budget,
        pin=pin,
    )
    lock.close()
    with closing(budget.open_ledger(root / "ner/campaign")) as db:
        assert (
            dict(
                db.execute(
                    "SELECT * FROM attempts WHERE job_id='old-negative'"
                ).fetchone()
            )
            == old
        )


def pay(s, **changes):
    args = dict(
        expected_input_sha256=s.pin(s.source),
        allowed_jobs={s.job},
        source_checked_at=m.datetime.now(timezone.utc).isoformat(),
    )
    args.update(changes)
    return m.paid_chunk(s.root, s.source, s.chunk, s.runtime, s.funds, **args)


def entry(s):
    with closing(s.budget.open_ledger(s.root / "ner/campaign")) as db:
        value = db.execute("SELECT * FROM attempts WHERE job_id=?", (s.job,)).fetchone()
        return dict(value) if value else None


def test_valid_native_coverage_keeps_uncertainty_native_job_body_and_cost(sandbox):
    s = sandbox
    before = deepcopy(s.state["output"])
    part, records = pay(s)
    assert part["job_id"] == s.job and records == before["records"]
    assert s.state["calls"] == 1 and entry(s)["state"] == "settled"
    assert entry(s)["assessed"] == 35000
    receipt = json.loads(entry(s)["receipt_json"])
    assert receipt["state"] == "audit_completed"
    assert s.state["output"] == before


def test_bad_ids_settle_known_cost_and_retain_raw_without_fallback(sandbox):
    s = sandbox
    s.state["output"]["records"][0]["row_id"] = "foreign"
    with pytest.raises(Exception) as exc:
        pay(s)
    assert type(exc.value).__name__ == "PaperScientificHold"
    row = entry(s)
    assert row["state"] == "settled" and row["assessed"] == 35000
    receipt = json.loads(row["receipt_json"])
    assert receipt["state"] == "invalid_scientific_output"
    assert (
        receipt["scientific_output_failure"]["reason"]
        == "original_coverage_parser_rejected_output"
    )
    assert (
        "foreign"
        in (
            s.root / "ner/campaign/attempts" / s.job / "provider-response.json"
        ).read_text()
    )


@pytest.mark.parametrize("failure", ["http", "usage", "identity"])
def test_global_provider_and_unknown_charge_holds_never_become_paper_tasks(
    sandbox, failure
):
    s = sandbox
    if failure == "http":
        s.state["http_status"] = 429
    elif failure == "usage":
        s.state["usage"] = {}
    else:
        s.state["model"] = "foreign-model"
    with pytest.raises(m.GlobalAuditHold):
        pay(s)
    assert entry(s)["state"] == ("provider_hold" if failure == "http" else "unknown")


def test_same_attempt_is_read_only_and_never_reenters_provider(sandbox):
    s = sandbox
    pay(s)
    folder = s.root / "ner/campaign/attempts" / s.job
    before = {p.name: p.read_bytes() for p in folder.glob("*.json")}
    with pytest.raises(m.GlobalAuditHold, match="no_reentry"):
        pay(s)
    assert s.state["calls"] == 1
    assert before == {p.name: p.read_bytes() for p in folder.glob("*.json")}


def test_request_only_directory_is_retained_without_becoming_a_new_attempt(sandbox):
    s = sandbox
    folder = s.root / "ner/campaign/attempts" / s.job
    folder.mkdir(parents=True)
    path = folder / "request.json"
    path.write_bytes(b'{"retained":"pre-dispatch request only"}')
    before = path.read_bytes()
    with pytest.raises(m.GlobalAuditHold, match="no_reentry"):
        pay(s)
    assert path.read_bytes() == before and s.state["calls"] == 0 and entry(s) is None


def test_source_expiring_after_reservation_keeps_global_hold_without_fake_return(
    sandbox, monkeypatch
):
    s = sandbox
    calls = []

    def fresh(_):
        calls.append(True)
        if len(calls) == 3:
            raise m.GlobalAuditHold("synthetic expiry after reservation")

    monkeypatch.setattr(m, "fresh_source", fresh)
    with pytest.raises(m.GlobalAuditHold, match="after reservation"):
        pay(s)
    assert s.state["calls"] == 0
    assert entry(s)["state"] == "reserved" and entry(s)["assessed"] is None
    folder = s.root / "ner/campaign/attempts" / s.job
    assert (folder / "dispatch-intent.json").exists()
    assert not (folder / "provider-response.json").exists()


@pytest.mark.parametrize(
    "mutation", ["allowlist", "input", "account", "source_age", "scope", "characters"]
)
def test_pre_dispatch_guards_leave_no_new_ledger_attempt(sandbox, mutation):
    s = sandbox
    changes = {}
    if mutation == "allowlist":
        changes["allowed_jobs"] = set()
    elif mutation == "input":
        changes["expected_input_sha256"] = "wrong"
    elif mutation == "account":
        s.runtime.credential_instance = "foreign"
    elif mutation == "source_age":
        changes["source_checked_at"] = (
            m.datetime.now(timezone.utc) - timedelta(seconds=901)
        ).isoformat()
    elif mutation == "scope":
        s.source["packing_policy"] = "changed"
    else:
        next(iter(s.chunk["contexts"].values()))["text"] = "x" * 25001
    with pytest.raises(m.GlobalAuditHold):
        pay(s, **changes)
    assert s.state["calls"] == 0 and entry(s) is None
