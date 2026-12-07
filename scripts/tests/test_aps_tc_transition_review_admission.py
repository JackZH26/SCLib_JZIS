"""Synthetic budget, source-scope and retained-receipt rejection cases."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json

import pytest

from ingestion.materials_ner import aps_tc_transition_review_admission as m


def funds():
    return dict(
        schema="aps-ner-campaign-budget/1",
        model="gpt-6-luna",
        full_cap_usd="400",
        phase_cap_usd="25",
        daily_cap_usd="40",
        daily_timezone="Asia/Singapore",
        input_usd_per_million="0.10",
        output_usd_per_million="0.50",
        cached_input_usd_per_million="0.01",
        cache_write_30m_usd_per_million="0.125",
        cache_write_12h_usd_per_million="0.25",
        price_version="openai-standard-gpt-6-luna-20261204",
        automatic_key_switch=False,
        account_balance_verified=False,
        period_start="2026-12-04T00:00:00+00:00",
        period_end="2027-01-01T00:00:00+00:00",
    )


def test_budget_includes_next_worst_without_claiming_balance_or_reserving():
    now = datetime(2026, 12, 8, tzinfo=timezone.utc)
    rows = [
        dict(
            job_id="synthetic", state="settled", assessed=24 * 10**9, at=now.isoformat()
        )
    ]
    before = deepcopy(rows)
    value = m.funds_preflight(rows, funds(), 10**9, now, now)
    assert value["settled_nanodollars"] == 24 * 10**9
    assert value["balance_claimed"] is False
    assert value["execution_requires_fresh_atomic_reserve"] is True
    assert rows == before


@pytest.mark.parametrize(
    "change",
    [
        "cap",
        "pending",
        "bool_charge",
        "future_ledger",
        "naive_ledger",
        "expired",
        "stale",
        "future_proof",
        "midnight",
        "price",
        "switch",
        "cap_raise",
        "bool_worst",
        "duplicate",
    ],
)
def test_financial_and_freshness_guards_fail_closed(change):
    now = datetime(2026, 12, 8, tzinfo=timezone.utc)
    checked, cfg, worst = now, funds(), 1
    rows = [dict(job_id="synthetic", state="settled", assessed=0, at=now.isoformat())]
    if change == "cap":
        rows[0]["assessed"] = 25 * 10**9
    elif change == "pending":
        rows[0]["state"] = "reserved"
    elif change == "bool_charge":
        rows[0]["assessed"] = True
    elif change == "future_ledger":
        rows[0]["at"] = (now + timedelta(seconds=1)).isoformat()
    elif change == "naive_ledger":
        rows[0]["at"] = now.replace(tzinfo=None).isoformat()
    elif change == "expired":
        checked = now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    elif change == "stale":
        checked -= timedelta(seconds=901)
    elif change == "future_proof":
        checked += timedelta(seconds=1)
    elif change == "midnight":
        now = datetime(2026, 12, 8, 16, tzinfo=timezone.utc)
        checked = now - timedelta(seconds=1)
    elif change == "price":
        cfg["input_usd_per_million"] = "0.01"
    elif change == "switch":
        cfg["automatic_key_switch"] = True
    elif change == "cap_raise":
        cfg["phase_cap_usd"] = "400"
    elif change == "bool_worst":
        worst = True
    elif change == "duplicate":
        rows.append(deepcopy(rows[0]))
    with pytest.raises(ValueError):
        m.funds_preflight(rows, cfg, worst, checked, now)


def fixture():
    rows = [
        dict(
            result_id=f"r{i}",
            row_id=f"{i:064x}",
            status="held" if i <= 4 else "eligible_for_source_audit",
            holds=["sample_unresolved"] if i <= 4 else [],
        )
        for i in range(1, 12)
    ]
    cases = [
        dict(
            row_id=r["row_id"],
            doi="synthetic",
            anchors={f"{i + 100:064x}": {}},
            context_ids=[],
        )
        for i, r in enumerate(rows[4:])
    ]
    piece = dict(cases=cases, contexts={})
    body = dict(model="gpt-6-luna", input="SYNTHETIC ONLY")
    source = dict(batch_id="synthetic", cases=cases)
    item = dict(
        job_id="a" * 64, request=body, request_sha256=m.digest(body), chunk=piece
    )
    stage = dict(
        denominator=11,
        pending_source_rows=7,
        retained_sample_holds=4,
        sheet=dict(
            denominator=11, rows=rows, sample_row_ids=[r["row_id"] for r in rows[4:]]
        ),
        source=source,
        source_sha256=m.digest(source),
        requests=[item],
        request_policy=m.AUDIT,
        original_native_issues_retained=14,
        residual_coverage_obligations=7,
        history=dict(same_scientific_core_matches=[], exact_request_matches=0),
    )
    stage.update(
        {
            k: False
            for k in (
                "ordinary_packet",
                "ordinary_review_sheet",
                "installable",
                "dispatch_authorized",
                "execution_ready",
                "native_intake_authorized",
                "scientific_acceptance",
                "published",
            )
        }
    )
    records = {
        c["row_id"]: dict(
            row_id=c["row_id"],
            verdict="correct",
            disposition="accepted",
            source_checked=True,
            checked_evidence_ids=list(c["anchors"]),
            rationale="Synthetic fixture only",
        )
        for c in cases
    }
    records[cases[0]["row_id"]].update(verdict="incorrect", disposition="quarantined")
    records[cases[1]["row_id"]].update(
        verdict="indeterminate", disposition="quarantined"
    )
    raw = dict(
        id="resp_synthetic",
        model="gpt-6-luna",
        status="completed",
        service_tier="default",
        output=[
            dict(
                type="message",
                content=[
                    dict(type="output_text", text=json.dumps(dict(records=records)))
                ],
            )
        ],
    )
    data = m.canonical(raw).encode()
    http = dict(
        http_status=200,
        response_sha256=sha256(data).hexdigest(),
        request_body_sha256=m.digest(body),
    )
    cfg = funds()
    receipt = dict(
        state="audit_completed",
        response_id=raw["id"],
        response_sha256=http["response_sha256"],
        http=http,
        job_id=item["job_id"],
        budget=dict(
            currency="USD",
            unit="nanodollar",
            reserved=100,
            estimated_upper_cost=10,
            price_version=cfg["price_version"],
            budget_configuration_sha256=m.digest(cfg),
            actual_invoice_reconciled=False,
        ),
    )
    ledger = dict(
        state="settled",
        job_id=item["job_id"],
        doi="source-audit:synthetic",
        reserved=100,
        assessed=10,
        config_json=m.canonical(cfg),
        receipt_json=m.canonical(receipt),
    )
    files = dict(
        request=body,
        intent=dict(job_id=item["job_id"], request_body_sha256=m.digest(body)),
        job=dict(
            kind=m.AUDIT,
            job_id=item["job_id"],
            key_slot="key-03",
            account_ref="synthetic",
            input_sha256=stage["source_sha256"],
            chunk_sha256=m.digest(piece),
        ),
        raw_bytes=data,
        http=http,
    )
    return stage, cfg, files, ledger


def test_negative_and_indeterminate_are_retained_without_global_admission():
    stage, cfg, files, ledger = fixture()
    before = deepcopy((stage, cfg, files, ledger))
    result = m.bind_receipt(stage, cfg, "synthetic", files, ledger, set(), 10, 100)
    assert [r["verdict"] for r in result["records"][:2]] == [
        "incorrect",
        "indeterminate",
    ]
    assert result["denominator"] == 11 and len(result["retained_held_rows"]) == 4
    assert result["residual_coverage_obligations"] == 7
    assert (
        result["scientific_acceptance"]
        is result["native_intake_authorized"]
        is result["published"]
        is False
    )
    assert before == (stage, cfg, files, ledger)


@pytest.mark.parametrize(
    "change",
    [
        "request",
        "intent",
        "account",
        "policy",
        "raw_hash",
        "http",
        "prior_id",
        "model",
        "refusal",
        "missing_row",
        "foreign_anchor",
        "empty_anchor",
        "wrong_charge",
        "reserve",
        "held_ledger",
        "receipt",
        "promoted_hold",
        "denominator",
        "repeated_core",
        "coverage_cleared",
        "publication",
    ],
)
def test_receipt_or_scope_corruption_is_rejected(change):
    stage, cfg, files, ledger = fixture()
    prior = set()
    if change == "request":
        files["request"] = {}
    elif change == "intent":
        files["intent"]["job_id"] = "foreign"
    elif change == "account":
        files["job"]["account_ref"] = "foreign"
    elif change == "policy":
        files["job"]["kind"] = "coverage"
    elif change == "raw_hash":
        files["raw_bytes"] += b" "
    elif change == "http":
        files["http"]["http_status"] = 401
    elif change == "prior_id":
        prior.add("resp_synthetic")
    elif change in {
        "model",
        "refusal",
        "missing_row",
        "foreign_anchor",
        "empty_anchor",
    }:
        raw = json.loads(files["raw_bytes"])
        if change == "model":
            raw["model"] = "foreign"
        elif change == "refusal":
            raw["output"][0]["content"].append(dict(type="refusal"))
        else:
            out = json.loads(raw["output"][0]["content"][0]["text"])
            rid = next(iter(out["records"]))
            if change == "missing_row":
                out["records"].pop(rid)
            elif change == "foreign_anchor":
                out["records"][rid]["checked_evidence_ids"] = ["f" * 64]
            else:
                out["records"][rid]["checked_evidence_ids"] = []
            raw["output"][0]["content"][0]["text"] = json.dumps(out)
        files["raw_bytes"] = m.canonical(raw).encode()
        files["http"]["response_sha256"] = sha256(files["raw_bytes"]).hexdigest()
    elif change == "wrong_charge":
        ledger["assessed"] += 1
    elif change == "reserve":
        ledger["reserved"] += 1
    elif change == "held_ledger":
        ledger["state"] = "provider_hold"
    elif change == "receipt":
        ledger["receipt_json"] = "{}"
    elif change == "promoted_hold":
        stage["sheet"]["rows"][0]["status"] = "eligible_for_source_audit"
    elif change == "denominator":
        stage["denominator"] = 7
    elif change == "repeated_core":
        stage["history"]["same_scientific_core_matches"].append({})
    elif change == "coverage_cleared":
        stage["residual_coverage_obligations"] = 0
    else:
        stage["published"] = True
    with pytest.raises(ValueError):
        m.bind_receipt(stage, cfg, "synthetic", files, ledger, prior, 10, 100)
