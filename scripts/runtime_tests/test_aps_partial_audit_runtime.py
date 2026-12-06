"""Read-only partial receipt composition against the immutable runtime."""

from copy import deepcopy
import hashlib
import importlib
import json
import os
from pathlib import Path
import sys

import pytest

RELEASE = Path(os.environ["APS_ROW_TEST_RELEASE"])
sys.path[:0] = [str(RELEASE / "site/ingestion"), str(RELEASE / "site/scripts")]
from ingestion.materials_ner import aps_audit_recovery as recovery  # noqa: E402
from ingestion.materials_ner import aps_ner_audit as audit  # noqa: E402
from ingestion.materials_ner import aps_ner_budget as budget  # noqa: E402
from ingestion.materials_ner import aps_review as review  # noqa: E402
from ingestion.materials_ner.contract import canonical, digest  # noqa: E402

partial = importlib.import_module("ingestion.materials_ner.aps_partial_audit")


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(canonical(data))


def setup(root, monkeypatch, malformed=False):
    cases = [
        dict(
            row_id=f"{i:064x}",
            doi=f"10.0000/{i}",
            anchors={f"{i + 20:064x}": {}},
            core_to_verify={},
            original_context=[
                dict(block_id=str(i), text="x" * (100 if malformed else 15000))
            ],
        )
        for i in range(2)
    ]
    sheet = dict(
        batch_id="batch",
        rows=[dict(row_id=c["row_id"], packet_path="packet.json") for c in cases],
        sample_row_ids=[c["row_id"] for c in cases],
    )
    pin = digest(sheet)
    src = dict(batch_id="batch", cases=cases)
    folder = root / "reviews/batch" / pin
    save(folder / "sheet.json", sheet)
    save(folder / "source-audit-input.json", src)
    save(root / "packet.json", {"attempts": [{"response_id": "extraction"}]})
    ref = dict(
        sheet_path=str(folder / "sheet.json"),
        sheet_sha256=pin,
        audit_input_path=str(folder / "source-audit-input.json"),
        audit_input_sha256=digest(src),
        audit_request_policy=audit.ENUM_POLICY,
    )
    save(root / "review.json", ref)
    monkeypatch.setattr(review, "_audit_input", lambda *args: deepcopy(src))
    pieces = audit.chunks(src, audit.ENUM_POLICY)
    assert len(pieces) == (1 if malformed else 2)
    piece = pieces[0]
    job_id = audit.job_id(src, piece, policy=audit.ENUM_POLICY)
    directory = root / "ner/campaign/attempts" / job_id
    body = audit.request_body(piece, policy=audit.ENUM_POLICY)
    records = [
        dict(
            row_id=c["row_id"],
            verdict="incorrect",
            disposition="quarantined",
            source_checked=True,
            checked_evidence_ids=list(c["anchors"]),
            rationale="Retain 5% error bars.",
        )
        for c in piece["cases"]
    ]
    if malformed:
        records[0]["checked_evidence_ids"].extend(records[1]["checked_evidence_ids"])
    raw = dict(
        id="resp_audit",
        model="gpt-6-luna",
        status="completed",
        service_tier="default",
        output=[
            dict(
                type="message",
                content=[
                    dict(type="output_text", text=canonical({"records": records}))
                ],
            )
        ],
        usage=dict(input_tokens=50, output_tokens=10),
    )
    save(directory / "provider-response.json", raw)
    http = dict(
        http_status=200,
        response_sha256=hashlib.sha256(
            (directory / "provider-response.json").read_bytes()
        ).hexdigest(),
        request_body_sha256=digest(body),
    )
    save(directory / "http-receipt.json", http)
    save(directory / "request.json", body)
    save(
        directory / "job.json",
        dict(
            kind=audit.ENUM_POLICY,
            job_id=job_id,
            input_sha256=digest(src),
            chunk_sha256=digest(piece),
        ),
    )
    save(
        directory / "dispatch-intent.json",
        dict(job_id=job_id, request_body_sha256=digest(body)),
    )
    receipt = dict(
        state="provider_failed" if malformed else "audit_completed",
        response_id=raw["id"],
        response_sha256=http["response_sha256"],
        http=http,
        job_id=job_id,
    )
    config = dict(
        input_usd_per_million=".1", output_usd_per_million=".5", price_version="fixture"
    )
    with budget.open_ledger(root / "ner/campaign") as db:
        db.execute(
            "INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?)",
            (
                job_id,
                "fixture",
                "2026-12-06T00:00:00Z",
                "provider_hold" if malformed else "settled",
                20000,
                budget.usage_cost(config, raw["usage"]),
                canonical(config),
                canonical(receipt),
            ),
        )
    return src, pieces, job_id, directory


def test_replay_is_idempotent_read_only_and_never_accepts(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch)

    def snapshot():
        return {
            str(p.relative_to(tmp_path)): p.read_bytes()
            for p in tmp_path.rglob("*")
            if p.is_file()
        }

    before = snapshot()
    first = partial.inspect_partial(tmp_path, tmp_path / "review.json")
    assert first == partial.inspect_partial(tmp_path, tmp_path / "review.json")
    assert snapshot() == before
    assert first["summary"]["fully_reviewed_counts"] == dict(
        correct=0, incorrect=1, indeterminate=0
    )
    assert first["conservative_quarantine_candidate"] is True
    assert first["scientific_acceptance"] is first["dispatch_authorized"] is False
    assert first["review_evaluation_written"] is False


@pytest.mark.parametrize(
    "fault",
    [
        "request",
        "job",
        "intent",
        "http",
        "charge",
        "source",
        "orphan",
        "response_reused",
        "receipt",
    ],
)
def test_identity_charge_or_orphan_changes_fail_closed(tmp_path, monkeypatch, fault):
    src, pieces, job_id, directory = setup(tmp_path, monkeypatch)
    if fault in {"request", "job", "intent", "http"}:
        name = {
            "request": "request.json",
            "job": "job.json",
            "intent": "dispatch-intent.json",
            "http": "http-receipt.json",
        }[fault]
        data = json.loads((directory / name).read_text())
        key = {
            "request": "model",
            "job": "chunk_sha256",
            "intent": "request_body_sha256",
            "http": "response_sha256",
        }[fault]
        data[key] = "changed"
        save(directory / name, data)
    elif fault in {"charge", "receipt"}:
        with budget.open_ledger(tmp_path / "ner/campaign") as db:
            if fault == "charge":
                db.execute("UPDATE attempts SET assessed=1 WHERE job_id=?", (job_id,))
            else:
                data = json.loads(
                    db.execute("SELECT receipt_json FROM attempts").fetchone()[0]
                )
                data["state"] = "audit_return_quarantined"
                db.execute("UPDATE attempts SET receipt_json=?", (canonical(data),))
    elif fault == "source":
        monkeypatch.setattr(review, "_audit_input", lambda *args: {})
    elif fault == "orphan":
        next_job = audit.job_id(src, pieces[1], policy=audit.ENUM_POLICY)
        (tmp_path / "ner/campaign/attempts" / next_job).mkdir()
    else:
        save(tmp_path / "packet.json", {"attempts": [{"response_id": "resp_audit"}]})
    with pytest.raises(ValueError):
        partial.inspect_partial(tmp_path, tmp_path / "review.json")


def test_malformed_and_retired_scopes_retain_unaccepted_negative(tmp_path, monkeypatch):
    src, pieces, _, _ = setup(tmp_path, monkeypatch, malformed=True)
    held = partial.inspect_partial(tmp_path, tmp_path / "review.json")
    assert held["chunks"][0]["state"] == "malformed_held"
    assert held["summary"]["fully_reviewed_rows"] == 0
    assert held["summary"]["maximum_possible_correct"] == 2
    proof = recovery.quarantine_completed_anchor_error(
        tmp_path, src, pieces[0], audit.ENUM_POLICY
    )
    retired = partial.inspect_partial(tmp_path, tmp_path / "review.json")
    assert retired["chunks"][0]["state"] == "retired"
    assert retired["chunks"][0]["retirement_sha256"] == digest(proof)
    assert retired["summary"] == held["summary"] | {
        "rows": [
            {**r, "unresolved_part_states": ["retired"]}
            for r in held["summary"]["rows"]
        ]
    }
    assert (
        retired["chunks"][0]["unaccepted_original_records"]
        == held["chunks"][0]["unaccepted_original_records"]
    )
    assert (
        retired["chunks"][0]["unaccepted_original_records"][0]["rationale"]
        == "Retain 5% error bars."
    )


def test_retirement_proof_tampering_rejected(tmp_path, monkeypatch):
    src, pieces, job_id, _ = setup(tmp_path, monkeypatch, malformed=True)
    recovery.quarantine_completed_anchor_error(
        tmp_path, src, pieces[0], audit.ENUM_POLICY
    )
    with budget.open_ledger(tmp_path / "ner/campaign") as db:
        receipt = json.loads(
            db.execute(
                "SELECT receipt_json FROM attempts WHERE job_id=?", (job_id,)
            ).fetchone()[0]
        )
    path = Path(receipt["local_reconciliation"]["path"])
    proof = json.loads(path.read_text())
    proof["quarantined_rows"][0]["source_checked"] = True
    save(path, proof)
    with pytest.raises(ValueError, match="retirement_proof"):
        partial.inspect_partial(tmp_path, tmp_path / "review.json")
