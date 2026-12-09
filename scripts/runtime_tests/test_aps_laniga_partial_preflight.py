"""Partial history must not turn retired outputs or duplicate scopes into charges."""

from copy import deepcopy
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sqlite3

import pytest

from ingestion.materials_ner import aps_ner_audit as audit
from ingestion.materials_ner.contract import canonical

PATH = Path(__file__).resolve().parents[1] / "aps_ner_laniga_partial_preflight.py"
SPEC = importlib.util.spec_from_file_location("partial_preflight_test", PATH)
pre = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pre)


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


def fixture():
    cases = [
        dict(
            row_id=f"{i:064x}",
            doi=f"10.1103/fixture-{i}",
            anchors={f"{i + 50:064x}": {"quote": "Tc 2 K"}},
            core_to_verify={"temperature": 2},
            original_context=[dict(block_id=str(i), text="Original sample Tc is 2 K.")],
        )
        for i in range(15)
    ]
    source = dict(batch_id="fixture", cases=cases, sheet_sha256="sheet")
    entries = [dict(row_id=c["row_id"], case_sha256=pre.digest(c)) for c in cases]
    reused = [
        {**e, "aggregate_verdict": "correct" if i < 5 else "indeterminate"}
        for i, e in enumerate(entries[:6])
    ]
    plan = dict(
        batch_id="fixture",
        denominator=15,
        target_input_sha256=pre.digest(source),
        reused_verified_cases=reused,
        changed_cases=entries[6:11],
        never_attempted_cases=entries[11:],
        blocked_paid_cases=[],
    )
    return source, plan


def ledger_row(job="a" * 64):
    return dict(
        job_id=job, state="settled", assessed=12345, at="2026-12-07T00:00:00+00:00"
    )


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(canonical(value))


def prior(root, case, policy=audit.ENUM_POLICY, input_pin="old"):
    chunk = audit.payload([case])
    body = audit.request_body(chunk, policy=policy)
    job = "a" * 64
    path = root / "ner/campaign/attempts" / job
    save(
        path / "job.json",
        dict(
            job_id=job,
            kind=policy,
            input_sha256=input_pin,
            chunk_sha256=pre.digest(chunk),
        ),
    )
    save(path / "request.json", body)
    save(
        path / "dispatch-intent.json",
        dict(job_id=job, request_body_sha256=pre.digest(body)),
    )
    return [ledger_row(job)], path


def test_exact_six_reused_cases_stay_out_of_all_paid_requests():
    source, plan = fixture()
    before = deepcopy((source, plan))
    fresh = pre.fresh_input(source, plan)
    requests = pre.request_plan(fresh, funds())
    requested = [c["row_id"] for r in requests for c in r["chunk"]["cases"]]
    assert requested == [c["row_id"] for c in source["cases"][6:]]
    assert len(requests) == 2
    assert (source, plan) == before
    for request in requests:
        assert (
            request["max_input_tokens_bound"]
            == len(canonical(request["request"]).encode()) + 1024
        )
        assert (
            request["worst_nanodollars"]
            == request["max_input_tokens_bound"] * 250 + 6000000
        )
        schema = request["request"]["text"]["format"]["schema"]["properties"]["records"]
        for case in request["chunk"]["cases"]:
            assert schema["properties"][case["row_id"]]["properties"][
                "checked_evidence_ids"
            ]["items"]["enum"] == sorted(case["anchors"])


@pytest.mark.parametrize(
    "fault",
    [
        "drop_indeterminate",
        "promote_indeterminate",
        "reuse_changed",
        "omit_fresh",
        "duplicate",
        "case",
        "blocked",
        "figure",
    ],
)
def test_partial_scope_cannot_shrink_rebill_or_accept_retired(fault):
    source, plan = fixture()
    if fault == "drop_indeterminate":
        plan["reused_verified_cases"].pop()
    elif fault == "promote_indeterminate":
        plan["reused_verified_cases"][-1]["aggregate_verdict"] = "correct"
    elif fault == "reuse_changed":
        plan["reused_verified_cases"][0] = {
            **plan["changed_cases"][0],
            "aggregate_verdict": "correct",
        }
    elif fault == "omit_fresh":
        source["cases"].pop()
        plan["target_input_sha256"] = pre.digest(source)
    elif fault == "duplicate":
        plan["never_attempted_cases"][0] = deepcopy(plan["changed_cases"][0])
    elif fault == "case":
        source["cases"][-1]["core_to_verify"]["temperature"] = 3
        plan["target_input_sha256"] = pre.digest(source)
    elif fault == "blocked":
        plan["blocked_paid_cases"] = [dict(state="retired")]
    else:
        source["cases"][-1]["core_to_verify"]["figure_scope_qualification"] = True
        plan["never_attempted_cases"][-1]["case_sha256"] = pre.digest(
            source["cases"][-1]
        )
        plan["target_input_sha256"] = pre.digest(source)
    with pytest.raises(ValueError, match="aps_laniga_partial_preflight_"):
        pre.fresh_input(source, plan)


@pytest.mark.parametrize(
    "fault",
    [
        "same_case",
        "renamed_row",
        "changed_context_only",
        "same_input",
        "same_bytes",
        "unknown",
        "orphan",
        "missing",
        "hold",
        "serializer",
        "intent",
        "symlink",
    ],
)
def test_all_paid_history_is_checked_without_policy_or_identity_loopholes(
    tmp_path, fault
):
    source, plan = fixture()
    fresh = pre.fresh_input(source, plan)
    requests = pre.request_plan(fresh, funds())
    old = deepcopy(source["cases"][0])
    if fault in {"same_case", "renamed_row", "changed_context_only"}:
        old = deepcopy(fresh["cases"][0])
        if fault == "renamed_row":
            old["row_id"] = "f" * 64
        if fault == "changed_context_only":
            old["original_context"][0]["text"] = "An older context fragment."
    rows, directory = prior(
        tmp_path, old, input_pin=pre.digest(fresh) if fault == "same_input" else "old"
    )
    if fault == "same_bytes":
        save(directory / "request.json", requests[0]["request"])
    elif fault == "unknown":
        rows[0]["state"] = "unknown"
    elif fault == "orphan":
        (directory.parent / ("b" * 64)).mkdir()
    elif fault == "missing":
        rows.append(ledger_row("b" * 64))
    elif fault == "hold":
        rows[0]["state"] = "provider_hold"
    elif fault == "serializer":
        body = audit.request_body(audit.payload([old]), policy=audit.ENUM_POLICY)
        body["reasoning"]["effort"] = "low"
        save(directory / "request.json", body)
    elif fault == "intent":
        save(
            directory / "dispatch-intent.json",
            {"job_id": directory.name, "request_body_sha256": "wrong"},
        )
    elif fault == "symlink":
        original = directory / "request.json"
        original.rename(directory / "saved.json")
        original.symlink_to(directory / "saved.json")
    with pytest.raises(ValueError, match="aps_laniga_partial_preflight_"):
        pre.historical_attempts(tmp_path, rows, fresh, requests)


def test_genuinely_new_source_question_remains_distinct_and_history_unchanged(tmp_path):
    source, plan = fixture()
    fresh = pre.fresh_input(source, plan)
    old = deepcopy(fresh["cases"][0])
    fresh["cases"][0]["source_scope_question"] = (
        "Does the high-pressure criterion apply here?"
    )
    rows, _ = prior(tmp_path, old)
    before = {str(p): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    result = pre.historical_attempts(
        tmp_path, rows, fresh, pre.request_plan(fresh, funds())
    )
    assert result["attempts_checked"] == result["source_audit_attempts_checked"] == 1
    assert result["same_semantic_case_matches"] == 0
    assert before == {
        str(p): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()
    }


@pytest.mark.parametrize(
    "fault",
    [
        "expiry",
        "naive_clock",
        "unsettled",
        "phase_limit",
        "key_switch",
        "price",
        "daily_limit",
        "extension",
    ],
)
def test_budgets_and_frozen_prices_cannot_be_reset_or_extended(fault):
    values, rows = funds(), [ledger_row()]
    now = datetime(2026, 12, 7, 4, tzinfo=timezone.utc)
    if fault == "expiry":
        now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    elif fault == "naive_clock":
        now = now.replace(tzinfo=None)
    elif fault == "unsettled":
        rows[0]["state"] = "reserved"
    elif fault == "phase_limit":
        rows[0]["assessed"] = 25 * 10**9
    elif fault == "key_switch":
        values["automatic_key_switch"] = True
    elif fault == "price":
        values["cache_write_12h_usd_per_million"] = "0.01"
    elif fault == "daily_limit":
        values["daily_cap_usd"] = "41"
    else:
        values["period_end"] = "2027-02-01T00:00:00+00:00"
    with pytest.raises(ValueError, match="aps_laniga_partial_preflight_"):
        pre.funds_preflight(rows, values, 100, now)


def test_daily_boundary_is_utc_plus_eight_and_all_requests_are_priced():
    rows = [ledger_row(), {**ledger_row("b" * 64), "at": "2026-12-06T15:59:59+00:00"}]
    result = pre.funds_preflight(
        rows, funds(), 12300000, datetime(2026, 12, 7, 1, tzinfo=timezone.utc)
    )
    assert result["settled_nanodollars"] == 24690
    assert result["today_settled_nanodollars"] == 12345
    assert result["execution_requires_fresh_atomic_reserve"] is True
    assert result["balance_claimed"] is False


def baseline_fixture(tmp_path):
    root = tmp_path / "project/runtime/archive"
    root.mkdir(parents=True)
    config = funds()
    usage = dict(input_tokens=100, output_tokens=20)
    charge = audit.budget.usage_cost(config, usage)
    body = dict(input="Synthetic fixture extraction", model="gpt-6-luna")
    output = dict(id=pre.PILOT_RESPONSE, usage=usage)
    receipt = dict(
        response_id=pre.PILOT_RESPONSE,
        response_sha256=pre.digest(output),
        usage=usage,
        http=dict(
            http_status=200,
            response_sha256=pre.digest(output),
            request_body_sha256=pre.digest(body),
        ),
    )
    original = dict(
        job_id="pilot",
        doi="10.1103/pilot",
        at="2026-12-04T00:00:00+00:00",
        state="settled",
        reserved=charge,
        assessed=charge,
        config_json=canonical(config),
        receipt_json=canonical(receipt),
    )
    directory = root / "ner/pilot/attempts/pilot"
    save(directory / "request.json", body)
    save(directory / "provider-response.json", output)
    with sqlite3.connect(root / "ner/pilot/budget.sqlite3") as db:
        db.execute(
            "CREATE TABLE attempts(job_id,doi,at,state,reserved,assessed,config_json,receipt_json)"
        )
        db.execute(
            "INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?)", tuple(original.values())
        )
    rows = [{**original, "job_id": "baseline:" + pre.PILOT_RESPONSE}]
    probe_paths = []
    for slot, (instance, identity) in pre.CONNECTIVITY.items():
        folder = (
            root.parent.parent
            / "private/credentials/aps-ner/connection-tests"
            / slot
            / instance
        )
        path = folder / "ner-adapter-test.json"
        record = dict(
            state="adapter_verified",
            synthetic_input_only=True,
            full_corpus_dispatch_enabled=False,
            credential_instance=instance,
            response_id=identity,
            usage=usage,
            attempted_at=original["at"],
        )
        save(path, record)
        save(
            folder / "adapter-probe" / instance / "provider-response.json",
            dict(id=identity, usage=usage),
        )
        rows.append(
            dict(
                job_id="baseline:" + identity,
                doi="synthetic-connectivity:" + slot,
                at=original["at"],
                state="settled",
                reserved=charge,
                assessed=charge,
                config_json=canonical(config),
                receipt_json=canonical(
                    dict(
                        response_id=identity,
                        usage=usage,
                        key_slot=slot,
                        source_receipt=str(path),
                    )
                ),
            )
        )
        probe_paths.append(path)
    return root, rows, probe_paths, body


def test_three_imported_charges_are_bound_without_inventing_two_probe_requests(
    tmp_path,
):
    root, rows, _, _ = baseline_fixture(tmp_path)
    records = pre.baseline_history(root, rows, set())
    assert len(records) == 3
    assert [r["raw_request_available"] for r in records] == [True, False, False]
    assert all(r["source_audit_scope"] is False for r in records[1:])


@pytest.mark.parametrize(
    "fault",
    [
        "fake_baseline",
        "missing_baseline",
        "pilot_changed",
        "probe_not_synthetic",
        "probe_enabled",
        "charge",
        "probe_response",
        "paid_pilot_body",
    ],
)
def test_baseline_prefix_never_exempts_an_unknown_or_changed_charge(tmp_path, fault):
    root, rows, probes, body = baseline_fixture(tmp_path)
    seen = set()
    if fault == "fake_baseline":
        rows[-1]["job_id"] = "baseline:foreign"
    elif fault == "missing_baseline":
        rows.pop()
    elif fault == "pilot_changed":
        rows[0]["assessed"] += 1
    elif fault in {"probe_not_synthetic", "probe_enabled", "probe_response"}:
        record = json.loads(probes[0].read_text())
        key, value = {
            "probe_not_synthetic": ("synthetic_input_only", False),
            "probe_enabled": ("full_corpus_dispatch_enabled", True),
            "probe_response": ("response_id", "wrong"),
        }[fault]
        record[key] = value
        save(probes[0], record)
    elif fault == "charge":
        rows[1]["assessed"] += 1
    else:
        seen.add(pre.digest(body))
    with pytest.raises(ValueError, match="aps_laniga_partial_preflight_"):
        pre.baseline_history(root, rows, seen)
