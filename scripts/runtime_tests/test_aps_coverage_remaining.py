"""New paid-path composition, explicit provenance, and the real fixed remainder."""

from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

import aps_ner_coverage_remaining as remaining
from ingestion.materials_ner import aps_ner_audit as audit
from ingestion.materials_ner.aps_throughput import Session, load_policy
from ingestion.materials_ner.contract import canonical, digest


@pytest.mark.parametrize(
    "kind", ["indeterminate_empty", "unknown_anchor", "correct_empty"]
)
def test_actual_paid_entry_dispatches_once_and_routes_only_known_diagnostics(
    tmp_path, monkeypatch, kind
):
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
        price_version="synthetic-fixed-remainder",
        throughput=dict(rates_per_hour=[240, 400, 600]),
    )
    anchor = dict(block_id="b", block_sha256="0" * 64, start_char=0, end_char=7)
    block = dict(**anchor, text="fixture", locator="synthetic")
    case = dict(
        row_id="row",
        doi="10.1103/synthetic",
        extraction_job_id="fixture",
        source_response_sha256="1" * 64,
        anchors={digest(anchor): anchor},
        context_ids=[digest(block)],
        core_to_verify=dict(review_kind="no_target_window", claim="synthetic"),
    )
    piece = dict(cases=[case], contexts={digest(block): block})
    source = dict(batch_id="coverage:synthetic-remainder", cases=[case])
    # Only the private helper's fixed input pin is replaced for this synthetic
    # fixture; the original paid, parser, budget and reconcilers run unchanged.
    monkeypatch.setattr(remaining.original, "SOURCE", digest(source))
    body = audit.request_body(piece, policy=audit.COVERAGE_ENUM_POLICY)
    calls = []
    session = Session(tmp_path, funds["throughput"])

    def extract(input_text, schema, options, folder):
        calls.append(folder.name)
        assert (
            input_text == body["input"] and schema == body["text"]["format"]["schema"]
        )
        assert options["max_output_tokens"] == 12000
        row = dict(
            row_id="row",
            verdict="indeterminate" if kind == "indeterminate_empty" else "correct",
            disposition="quarantined" if kind == "indeterminate_empty" else "accepted",
            source_checked=True,
            checked_evidence_ids=["foreign-anchor"] if kind == "unknown_anchor" else [],
            rationale="Synthetic fixture; scientific qualification is not inferred.",
        )
        raw = dict(
            id="synthetic-response",
            model="gpt-6-luna-synthetic",
            status="completed",
            service_tier="default",
            usage=dict(input_tokens=100, output_tokens=10),
            output=[
                dict(
                    type="message",
                    content=[
                        dict(type="output_text", text=canonical(dict(records=[row])))
                    ],
                )
            ],
        )
        raw_bytes = canonical(raw).encode()
        http = dict(
            http_status=200,
            request_body_sha256=digest(body),
            response_sha256=hashlib.sha256(raw_bytes).hexdigest(),
        )
        audit.capacity_write(tmp_path, folder / "provider-response.json", raw_bytes)
        audit.capacity_write(
            tmp_path, folder / "http-receipt.json", canonical(http).encode()
        )
        session.note_http(http)

    api = SimpleNamespace(
        profile=dict(key_slot="key-03"),
        credential_instance="synthetic",
        provider=lambda: SimpleNamespace(extract=extract),
    )
    token = audit.budget.dispatch_session.set(session)
    try:
        with remaining.coordination.ResponseGate().request(
            api, stop_if=lambda: False
        ) as wrapped:
            if kind == "correct_empty":
                with pytest.raises(ValueError, match="not_explicit_indeterminate"):
                    remaining._paid_from_fixed_source(
                        tmp_path, source, piece, wrapped, funds
                    )
            else:
                part, _ = remaining._paid_from_fixed_source(
                    tmp_path, source, piece, wrapped, funds
                )
    finally:
        session.release_all_settled()
        audit.budget.dispatch_session.reset(token)
    assert len(calls) == 1
    with closing(audit.budget.open_ledger(tmp_path / "ner/campaign")) as db:
        rows = [dict(v) for v in db.execute("SELECT * FROM attempts")]
        assert len(rows) == 1
        row = rows[0]
        if kind == "correct_empty":
            assert row["state"] == "provider_hold"
            with pytest.raises(
                ValueError, match="aps_unsettled_attempt_must_be_reconciled"
            ):
                audit.budget.check_unsettled(db)
            return
        audit.budget.check_unsettled(db)
    request = dict(
        job_id=row["job_id"],
        worst_nanodollars=row["reserved"],
        chunk_sha256=digest(piece),
        protected_source_hold=None,
    )
    replay = remaining.replay_paid(
        tmp_path, source, request, piece, funds, "synthetic", row
    )
    assert replay["part"] == part
    assert replay["records"][0]["verdict"] == "indeterminate"
    assert replay["records"][0]["source_checked"] is False
    receipt = json.loads(row["receipt_json"])
    assert receipt["prior_validation_receipt"]["state"] == "provider_failed"
    assert receipt["scientific_verdict_accepted"] is False
    if kind == "indeterminate_empty":
        assert replay["response_validation_policy"] == remaining.empty_anchor.POLICY
    else:
        assert "response_validation_policy" not in replay


def test_unknown_response_provenance_cannot_fall_back(tmp_path):
    with pytest.raises(ValueError, match="unknown_response_validation_policy"):
        remaining.replay_paid(
            tmp_path,
            {},
            {},
            {},
            {},
            "synthetic",
            dict(receipt_json=canonical(dict(response_validation_policy="unknown"))),
        )


@pytest.mark.parametrize(
    "name", ["coverage-partition-progress.json", "coverage-untouched-progress.json"]
)
def test_both_stopped_progress_files_remain_immutable(name):
    key = "state/campaign/" + name
    before = dict(
        files={key: "held"},
        cache="cache",
        queue="queue",
        fingerprint=dict(
            files={},
            active_release="release",
            status="awaiting",
            rows=dict(campaign_holds=[]),
        ),
    )
    now = deepcopy(before)
    now["files"][key] = "running"
    with pytest.raises(ValueError, match="protected_files_changed"):
        remaining.unchanged_snapshot(before, now)


def test_real_179_remainder_replays_all_184_without_dispatch_or_reentry():
    if "APS_ACCEPTANCE_MATRIX_ROOT" not in os.environ:
        pytest.skip(
            "private retained source is only available under its guarded helper"
        )
    root = Path(os.environ["APS_ACCEPTANCE_MATRIX_ROOT"])
    runtime = remaining.Runtime(root)
    runtime.funds = remaining.read(root, "control/campaign-budget.json")
    runtime.funds["throughput"] = load_policy(root)
    runtime.api = SimpleNamespace(
        credential_instance=runtime.parent_plan["account_ref"]
    )
    manifest = runtime.retained_requests()
    assert (
        manifest["all_ledger_rows"] == 3704
        and manifest["fresh_original_request_bytes"] == 93389832
    )
    assert len(runtime.selected) == 179 and len(runtime.verified) == 184
    assert (
        runtime.verified[183]["response_validation_policy"]
        == remaining.empty_anchor.POLICY
    )
    assert not {120, 123} & {v["index"] for v in runtime.selected}
    assert runtime.preserved() == {} and not runtime.folder.exists()
