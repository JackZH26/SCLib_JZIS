"""Bound one pending source audit; never dispatch, settle or grant intake."""

from datetime import datetime, timezone
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re
import sqlite3
import sys
from zoneinfo import ZoneInfo

from . import aps_row_audit_schema as row_schema
from .contract import canonical, digest

STAGE = "29c9d46d37883884e148d751196aef0b2a329bff38ad8de8f2655808544b72ff"
STAGE_CODE = "9cc05cd76eeb6a88902d0b33c3c1cdade9a5085912ef2ce2a34a530c3bee1bae"
POLICY = "aps-transition-source-admission/1"
AUDIT = "responses_chunked_source_audit/4"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_transition_admission_" + reason)


def fixed_stage(root):
    folder = root / "reports/transition-review-stage-code" / STAGE_CODE
    raw = (folder / "manifest.json").read_bytes()
    require(sha256(raw).hexdigest() == STAGE_CODE, "stage_code_manifest")
    code = json.loads(raw)
    require(
        set(code["files"])
        == {"aps_tc_transition_review_stage.py", "aps_ner_transition_review_stage_worker.py"},
        "stage_code_inventory",
    )
    for name, pin in code["files"].items():
        path = folder / name
        require(
            path.resolve(strict=True) == path and sha256(path.read_bytes()).hexdigest() == pin,
            "stage_code_changed",
        )
    name = "ingestion.materials_ner.aps_tc_transition_review_stage"
    spec = importlib.util.spec_from_file_location(
        name, folder / "aps_tc_transition_review_stage.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def scope(stage):
    """Do not discard the four held rows when selecting seven pending rows."""
    sheet, source = stage["sheet"], stage["source"]
    require(
        stage["denominator"] == sheet["denominator"] == 11
        and stage["pending_source_rows"] == 7
        and stage["retained_sample_holds"] == 4,
        "denominator",
    )
    rows = sheet["rows"]
    require(
        len(rows) == 11
        and [r["result_id"] for r in rows] == [f"r{i}" for i in range(1, 12)]
        and len({r["row_id"] for r in rows}) == 11,
        "row_inventory",
    )
    require(
        all(r["status"] == "held" and r["holds"] for r in rows[:4])
        and all(r["status"] == "eligible_for_source_audit" and r["holds"] == [] for r in rows[4:]),
        "held_or_pending_changed",
    )
    pending = [r["row_id"] for r in rows[4:]]
    require(
        sheet["sample_row_ids"] == pending and [c["row_id"] for c in source["cases"]] == pending,
        "selected_rows",
    )
    require(
        len(stage["requests"]) == 1 and stage["request_policy"] == AUDIT, "single_request_policy"
    )
    item = stage["requests"][0]
    require(
        [c["row_id"] for c in item["chunk"]["cases"]] == pending
        and all("context_part" not in c for c in item["chunk"]["cases"]),
        "single_complete_part",
    )
    require(
        stage["original_native_issues_retained"] == 14
        and stage["residual_coverage_obligations"] == 7,
        "retained_obligations",
    )
    for key in (
        "ordinary_packet",
        "ordinary_review_sheet",
        "installable",
        "dispatch_authorized",
        "execution_ready",
        "native_intake_authorized",
        "scientific_acceptance",
        "published",
    ):
        require(stage[key] is False, "premature_admission")
    require(
        stage["history"]["same_scientific_core_matches"] == []
        and stage["history"]["exact_request_matches"] == 0,
        "repeated_paid_input",
    )
    return dict(
        denominator=11,
        pending_row_ids=pending,
        retained_held_rows=rows[:4],
        residual_coverage_obligations=7,
        original_native_issues_retained=14,
    )


def funds_preflight(rows, funds, worst, checked_at, now):
    require(
        checked_at.tzinfo is not None
        and now.tzinfo is not None
        and 0 <= (now - checked_at).total_seconds() <= 900,
        "freshness",
    )
    require(
        datetime.fromisoformat(funds["period_start"])
        <= checked_at
        <= now
        < datetime.fromisoformat(funds["period_end"]),
        "budget_period",
    )
    expected = dict(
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
        period_end="2027-01-01T00:00:00+00:00",
    )
    require(
        all(type(funds.get(k)) is type(v) and funds[k] == v for k, v in expected.items())
        and type(worst) is int
        and worst > 0,
        "budget_contract",
    )
    require(
        len({r["job_id"] for r in rows}) == len(rows)
        and all(
            r["state"] == "settled" and type(r["assessed"]) is int and r["assessed"] >= 0
            for r in rows
        ),
        "unsettled_or_invalid_ledger",
    )
    zone = ZoneInfo("Asia/Singapore")
    start = now.astimezone(zone).replace(hour=0, minute=0, second=0, microsecond=0)
    require(checked_at.astimezone(zone).date() == now.astimezone(zone).date(), "day_changed")
    stamps = [datetime.fromisoformat(r["at"]) for r in rows]
    require(all(t.tzinfo is not None and t <= now for t in stamps), "ledger_clock")
    total = sum(r["assessed"] for r in rows)
    daily = sum(r["assessed"] for r, t in zip(rows, stamps, strict=True) if t >= start)
    require(
        total + worst <= 25 * 10**9
        and total + worst <= 400 * 10**9
        and daily + worst <= 40 * 10**9,
        "budget_cap",
    )
    return dict(
        checked_at=checked_at.isoformat(),
        settled_nanodollars=total,
        today_settled_nanodollars=daily,
        proposed_worst_nanodollars=worst,
        outstanding_reserves=0,
        budget_config_sha256=digest(funds),
        balance_claimed=False,
        execution_requires_fresh_atomic_reserve=True,
    )


def bind_receipt(stage, funds, account, files, ledger_row, prior_response_ids, assessed, worst):
    """Validate retained bytes and local row evidence; never repair a verdict."""
    boundary = scope(stage)
    item = stage["requests"][0]
    job, body, piece = item["job_id"], item["request"], item["chunk"]
    require(
        files["request"] == body
        and digest(body) == item["request_sha256"]
        and files["intent"] == dict(job_id=job, request_body_sha256=digest(body))
        and files["job"]
        == dict(
            kind=AUDIT,
            job_id=job,
            key_slot="key-03",
            account_ref=account,
            input_sha256=stage["source_sha256"],
            chunk_sha256=digest(piece),
        ),
        "retained_request_identity",
    )
    raw, http = json.loads(files["raw_bytes"]), files["http"]
    require(
        http["response_sha256"] == sha256(files["raw_bytes"]).hexdigest()
        and http["request_body_sha256"] == digest(body)
        and http["http_status"] == 200,
        "http_identity",
    )
    require(
        raw.get("status") == "completed"
        and raw.get("service_tier") == "default"
        and isinstance(raw.get("id"), str)
        and raw["id"]
        and raw["id"] not in prior_response_ids
        and re.fullmatch(r"gpt-6-luna(?:-.+)?", raw.get("model", "")),
        "response_identity",
    )
    parts = [
        c for m in raw.get("output", []) if m.get("type") == "message" for c in m.get("content", [])
    ]
    require(not any(c.get("type") == "refusal" for c in parts), "refusal")
    output = json.loads("".join(c["text"] for c in parts if c.get("type") == "output_text"))
    records = row_schema.parse_records(output, piece)
    require(
        type(assessed) is int
        and type(worst) is int
        and 0 <= assessed <= worst
        and ledger_row["state"] == "settled"
        and ledger_row["job_id"] == job
        and ledger_row["doi"] == "source-audit:" + stage["source"]["batch_id"]
        and json.loads(ledger_row["config_json"]) == funds
        and ledger_row["reserved"] == worst
        and ledger_row["assessed"] == assessed,
        "settled_charge",
    )
    receipt = json.loads(ledger_row["receipt_json"])
    require(
        receipt
        == dict(
            state="audit_completed",
            response_id=raw["id"],
            response_sha256=http["response_sha256"],
            http=http,
            job_id=job,
            budget=dict(
                currency="USD",
                unit="nanodollar",
                reserved=worst,
                estimated_upper_cost=assessed,
                price_version=funds["price_version"],
                budget_configuration_sha256=digest(funds),
                actual_invoice_reconciled=False,
            ),
        ),
        "settled_receipt",
    )
    return dict(
        schema="aps-transition-source-receipt/1",
        stage_sha256=digest(stage),
        **boundary,
        records=records,
        response_sha256=http["response_sha256"],
        response_id=raw["id"],
        job_id=job,
        assessed_nanodollars=assessed,
        ledger_row_sha256=digest(ledger_row),
        source_review_complete=False,
        scientific_acceptance=False,
        native_intake_authorized=False,
        published=False,
    )


def replay(root, stage, funds, account):
    """Read-only replay after a future separately admitted one-shot execution."""
    from . import aps_ner_audit as audit

    require(digest(stage) == STAGE and funds["account_ref"] == account, "fixed_replay_scope")
    item = stage["requests"][0]
    folder = root / "ner/campaign/attempts" / item["job_id"]
    require(
        len(canonical(item["request"]).encode()) == item["request_bytes"]
        and item["request_bytes"] + 1024 <= 60000,
        "retained_request_budget",
    )

    def read(name):
        p = folder / name
        require(p.resolve(strict=True) == p and p.stat().st_size <= 4 * 1024**2, "receipt_file")
        return p.read_bytes()

    files = {
        k: json.loads(read(n))
        for k, n in {
            "request": "request.json",
            "intent": "dispatch-intent.json",
            "job": "job.json",
            "http": "http-receipt.json",
        }.items()
    }
    files["raw_bytes"] = read("provider-response.json")
    raw = json.loads(files["raw_bytes"])
    with sqlite3.connect(
        (root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        rows = [dict(r) for r in db.execute("SELECT * FROM attempts ORDER BY job_id")]
        require(not db.execute("SELECT * FROM campaign_hold").fetchall(), "campaign_hold")
    require(all(r["state"] == "settled" for r in rows), "unsettled_replay")
    target = [r for r in rows if r["job_id"] == item["job_id"]]
    require(len(target) == 1, "receipt_ledger_identity")
    previous = [r for r in rows if r["job_id"] != item["job_id"]]
    require(
        len(previous) == stage["history"]["ledger_rows"]
        and digest(previous) == stage["history"]["ledger_sha256"],
        "prior_ledger_changed",
    )
    prior_ids = {
        json.loads(r["receipt_json"]).get("response_id")
        for r in rows
        if r["job_id"] != item["job_id"]
    }
    records = audit.parsed_output(raw, item["chunk"], policy=AUDIT)
    assessed = audit.budget.usage_cost(funds, raw["usage"])
    worst = audit.budget.maximum_cost(funds, item["request_bytes"] + 1024, 12000)
    value = bind_receipt(stage, funds, account, files, target[0], prior_ids, assessed, worst)
    require(value["records"] == records, "original_parser_disagreement")
    return value


def derive(root, checked_at=None):
    from . import aps_ner_audit as audit
    from .api_runtime import _private_json
    from .aps_control import read_object

    root = Path(root).resolve(strict=True)
    module = fixed_stage(root)
    saved = module.parent.checked(
        root, f"reports/transition-review-stage-projections/{STAGE}.json", STAGE
    )
    # New admission requires current source and history, without invoking the old
    # prepare/verify commands or changing their immutable saved receipts.
    require(module.derive(root) == saved, "current_source_or_history_changed")
    boundary = scope(saved)
    cfg = read_object(root / "control/campaign.json")
    profile = _private_json(Path(cfg["profile_path"]))  # Metadata only, no credential file.
    require(cfg["key_slot"] == profile["key_slot"] == "key-03", "selected_key_changed")
    funds = audit.budget.validate_budget(root / "control/campaign-budget.json", profile)
    item = saved["requests"][0]
    require(
        audit.request_body(item["chunk"], policy=AUDIT) == item["request"]
        and audit.job_id(saved["source"], item["chunk"], policy=AUDIT) == item["job_id"],
        "request_serializer_changed",
    )
    require(
        not (root / "ner/campaign/attempts" / item["job_id"]).exists(), "attempt_already_exists"
    )
    with sqlite3.connect(
        (root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        rows = [dict(r) for r in db.execute("SELECT * FROM attempts ORDER BY job_id")]
        require(not db.execute("SELECT * FROM campaign_hold").fetchall(), "campaign_hold")
    require(digest(rows) == saved["history"]["ledger_sha256"], "ledger_changed")
    worst = audit.budget.maximum_cost(funds, item["request_bytes"] + 1024, 12000)
    now = datetime.now(timezone.utc)
    moment = datetime.fromisoformat(checked_at) if checked_at else now
    money = funds_preflight(rows, funds, worst, moment, now)
    return dict(
        schema=POLICY,
        stage_sha256=STAGE,
        stage_code_sha256=STAGE_CODE,
        **boundary,
        source_sha256=saved["source_sha256"],
        sheet_sha256=saved["sheet_sha256"],
        job_id=item["job_id"],
        request_sha256=item["request_sha256"],
        chunk_sha256=item["chunk_sha256"],
        request_bytes=item["request_bytes"],
        max_input_tokens_bound=item["request_bytes"] + 1024,
        max_output_tokens=12000,
        unique_source_chars=item["unique_source_chars"],
        account_ref=profile["account_ref"],
        key_slot="key-03",
        budget=money,
        funds=funds,
        ledger_sha256=digest(rows),
        retained_request_files_checked=3883,
        original_parser_sha256=sha256(Path(audit.__file__).read_bytes()).hexdigest(),
        module_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        current_source_verified=True,
        execution_ready=False,
        dispatch_authorized=False,
        execution_requires_fresh_resources_credentials_capacity_and_atomic_budget=True,
        native_intake_authorized=False,
        scientific_acceptance=False,
        published=False,
        new_api_requests=0,
    )
