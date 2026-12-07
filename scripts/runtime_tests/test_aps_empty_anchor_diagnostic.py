"""Known-charge settlement must not manufacture evidence or scientific approval."""

from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from types import SimpleNamespace

import pytest

import aps_ner_empty_anchor_diagnostic as d
from ingestion.materials_ner.contract import canonical, digest


@pytest.fixture
def paid(tmp_path):
    now = datetime.now(timezone.utc)
    funds = dict(
        schema="aps-ner-campaign-budget/1",
        account_ref="synthetic",
        model="gpt-6-luna",
        period_start=(now - timedelta(days=1)).isoformat(),
        period_end=(now + timedelta(days=1)).isoformat(),
        full_cap_usd="400",
        phase_cap_usd="25",
        daily_cap_usd="40",
        daily_timezone="Asia/Singapore",
        input_usd_per_million="0.10",
        output_usd_per_million="0.50",
        cached_input_usd_per_million="0.01",
        cache_write_30m_usd_per_million="0.125",
        cache_write_12h_usd_per_million="0.25",
        price_version="synthetic",
    )
    cases, contexts = [], {}
    for i in range(2):
        anchor = dict(
            block_id=f"b{i}", block_sha256=str(i) * 64, start_char=0, end_char=7
        )
        block = dict(**anchor, text="fixture", locator="synthetic")
        contexts[digest(block)] = block
        cases.append(
            dict(
                row_id=f"r{i}",
                doi="10.1103/synthetic",
                extraction_job_id="fixture",
                source_response_sha256="0" * 64,
                anchors={digest(anchor): anchor},
                context_ids=[digest(block)],
                core_to_verify=dict(review_kind="no_target_window", claim="synthetic"),
            )
        )
    piece = dict(cases=cases, contexts=contexts)
    source = dict(batch_id="synthetic-empty-anchor", cases=cases)
    body = d.audit.request_body(piece, policy=d.audit.COVERAGE_ENUM_POLICY)
    job = d.audit.job_id(source, piece, policy=d.audit.COVERAGE_ENUM_POLICY)
    records = [
        dict(
            row_id=f"r{i}",
            verdict="indeterminate" if i == 0 else "correct",
            disposition="quarantined" if i == 0 else "accepted",
            source_checked=True,
            checked_evidence_ids=[] if i == 0 else list(cases[i]["anchors"]),
            rationale="Synthetic source diagnostic.",
        )
        for i in range(2)
    ]
    raw = dict(
        id="synthetic-response",
        model="gpt-6-luna-synthetic",
        service_tier="default",
        status="completed",
        usage=dict(input_tokens=100, output_tokens=10),
        output=[
            dict(
                type="message",
                content=[
                    dict(type="output_text", text=canonical(dict(records=records)))
                ],
            )
        ],
    )
    http = dict(
        http_status=200,
        request_body_sha256=digest(body),
        response_sha256=hashlib.sha256(canonical(raw).encode()).hexdigest(),
    )
    folder = tmp_path / "ner/campaign/attempts" / job
    folder.mkdir(parents=True)
    artifacts = {
        "request.json": body,
        "dispatch-intent.json": dict(job_id=job, request_body_sha256=digest(body)),
        "job.json": dict(
            kind=d.audit.COVERAGE_ENUM_POLICY,
            job_id=job,
            key_slot="key-03",
            account_ref="synthetic",
            input_sha256=digest(source),
            chunk_sha256=digest(piece),
        ),
        "http-receipt.json": http,
        "provider-response.json": raw,
    }
    for name, value in artifacts.items():
        (folder / name).write_text(canonical(value))
    with closing(d.audit.budget.open_ledger(tmp_path / "ner/campaign")) as db:
        d.audit.budget.reserve(
            db,
            job,
            "source-audit:" + source["batch_id"],
            funds,
            len(canonical(body).encode()) + 1024,
            12000,
        )
        d.audit.budget.settle(
            db,
            job,
            raw["usage"],
            dict(
                state="provider_failed",
                job_id=job,
                response_id=raw["id"],
                response_sha256=http["response_sha256"],
                http=http,
            ),
        )
        db.commit()
        row = dict(
            db.execute("SELECT * FROM attempts WHERE job_id=?", (job,)).fetchone()
        )
    return SimpleNamespace(
        root=tmp_path,
        source=source,
        piece=piece,
        raw=raw,
        row=row,
        folder=folder,
        records=records,
    )


def test_original_rejection_and_exact_charge_settlement_keep_the_indeterminate(paid):
    p = paid
    with pytest.raises(ValueError, match="aps_audit_verdict_not_source_bound"):
        d.audit.parsed_output(p.raw, p.piece, policy=d.audit.COVERAGE_ENUM_POLICY)
    before = {f.name: f.read_bytes() for f in p.folder.iterdir()}
    result = d.reconcile(
        p.root, p.source, p.piece, "synthetic", p.row, expected_ledger=[p.row]
    )
    with closing(d.audit.budget.open_ledger(p.root / "ner/campaign")) as db:
        row = dict(
            db.execute(
                "SELECT * FROM attempts WHERE job_id=?", (p.row["job_id"],)
            ).fetchone()
        )
        d.audit.budget.check_unsettled(db)
    replay = d.replay(p.root, p.source, p.piece, "synthetic", row)
    assert (
        replay["part"] == result["part"]
        and replay["assessed_nanodollars"] == p.row["assessed"]
    )
    assert replay["records"][0] == dict(p.records[0], source_checked=False)
    assert replay["records"][1] == p.records[1]
    assert {f.name: f.read_bytes() for f in p.folder.iterdir()} == before
    proof = json.loads(__import__("pathlib").Path(result["proof_path"]).read_text())
    assert (
        proof["new_provider_requests"] == 0
        and proof["scientific_verdict_accepted"] is False
    )
    assert (
        proof["entire_source_coverage_complete"] is False
        and proof["published"] is False
    )
    assert proof["original_ledger_row"] == p.row
    with pytest.raises(ValueError, match="ledger_compare_and_set"):
        d.reconcile(
            p.root, p.source, p.piece, "synthetic", p.row, expected_ledger=[p.row]
        )


@pytest.mark.parametrize(
    "change",
    [
        "correct_empty",
        "incorrect_empty",
        "accepted_empty",
        "false_type",
        "blank_rationale",
        "missing_row",
        "refusal",
        "wrong_model",
        "foreign_peer",
        "absent_context",
    ],
)
def test_other_response_failures_do_not_gain_a_fallback(paid, change):
    p = paid
    raw = deepcopy(p.raw)
    piece = deepcopy(p.piece)
    rows = deepcopy(p.records)
    if change == "correct_empty":
        rows[0]["verdict"] = "correct"
    elif change == "incorrect_empty":
        rows[0]["verdict"] = "incorrect"
    elif change == "accepted_empty":
        rows[0]["disposition"] = "accepted"
    elif change == "false_type":
        rows[0]["source_checked"] = "true"
    elif change == "blank_rationale":
        rows[0]["rationale"] = " "
    elif change == "missing_row":
        rows.pop()
    elif change == "wrong_model":
        raw["model"] = "other"
    elif change == "foreign_peer":
        rows[1]["checked_evidence_ids"] = ["foreign"]
    elif change == "absent_context":
        piece["contexts"].pop(piece["cases"][0]["context_ids"][0])
    raw["output"][0]["content"][0]["text"] = canonical(dict(records=rows))
    if change == "refusal":
        raw["output"][0]["content"].append(dict(type="refusal", refusal="synthetic"))
    with pytest.raises(ValueError):
        d.diagnostic_rows(raw, piece)


@pytest.mark.parametrize(
    "change", ["charge", "receipt", "request", "intent", "identity", "http"]
)
def test_tampered_known_charge_cannot_clear_the_hold(paid, change):
    p = paid
    row = deepcopy(p.row)
    if change == "charge":
        row["assessed"] += 1
    elif change == "receipt":
        value = json.loads(row["receipt_json"])
        value["response_id"] = "other"
        row["receipt_json"] = canonical(value)
    elif change in {"request", "intent", "identity", "http"}:
        name = {
            "request": "request.json",
            "intent": "dispatch-intent.json",
            "identity": "job.json",
            "http": "http-receipt.json",
        }[change]
        value = json.loads((p.folder / name).read_text())
        value["changed"] = True
        if change == "http":
            value["http_status"] = 500
        (p.folder / name).write_text(canonical(value))
    if change in {"charge", "receipt"}:
        with closing(d.audit.budget.open_ledger(p.root / "ner/campaign")) as db:
            db.execute(
                "UPDATE attempts SET assessed=?,receipt_json=? WHERE job_id=?",
                (row["assessed"], row["receipt_json"], row["job_id"]),
            )
            db.commit()
    with pytest.raises(ValueError):
        d.reconcile(p.root, p.source, p.piece, "synthetic", row, expected_ledger=[row])
    with closing(d.audit.budget.open_ledger(p.root / "ner/campaign")) as db:
        actual = dict(
            db.execute(
                "SELECT * FROM attempts WHERE job_id=?", (row["job_id"],)
            ).fetchone()
        )
    assert actual == row


def test_unrelated_ledger_growth_also_blocks_reconciliation(paid):
    p = paid
    with closing(d.audit.budget.open_ledger(p.root / "ner/campaign")) as db:
        values = dict(p.row, job_id="unplanned")
        columns = list(values)
        db.execute(
            "INSERT INTO attempts ("
            + ",".join(columns)
            + ") VALUES ("
            + ",".join("?" for _ in columns)
            + ")",
            [values[k] for k in columns],
        )
        db.commit()
    with pytest.raises(ValueError, match="full_ledger_compare_and_set"):
        d.reconcile(
            p.root, p.source, p.piece, "synthetic", p.row, expected_ledger=[p.row]
        )
    with closing(d.audit.budget.open_ledger(p.root / "ner/campaign")) as db:
        assert (
            dict(
                db.execute(
                    "SELECT * FROM attempts WHERE job_id=?", (p.row["job_id"],)
                ).fetchone()
            )
            == p.row
        )
