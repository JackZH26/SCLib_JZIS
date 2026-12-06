"""Opt-in runtime interface tests; require a private immutable candidate release."""

from copy import deepcopy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

import pytest

RELEASE = Path(os.environ["APS_ROW_TEST_RELEASE"])
PARENT = (
    RELEASE.parent / "ce799db48b3c3964458bb3bbd60ca1f04d469d953b6cd4b1b2711ab664ec0545"
)
sys.path[:0] = [str(RELEASE / "site/ingestion"), str(RELEASE / "site/scripts")]
audit = importlib.import_module("ingestion.materials_ner.aps_ner_audit")
budget = importlib.import_module("ingestion.materials_ner.aps_ner_budget")
canonical = importlib.import_module("ingestion.materials_ner.contract").canonical
digest = importlib.import_module("ingestion.materials_ner.contract").digest

SPEC = importlib.util.spec_from_file_location(
    "ingestion.materials_ner.audit_unchanged_parent",
    PARENT / "site/ingestion/ingestion/materials_ner/aps_ner_audit.py",
)
parent = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(parent)


def source():
    return {
        "batch_id": "bounded-fixture",
        "cases": [
            {
                "row_id": f"{i:064x}",
                "doi": f"10.0000/{i}",
                "anchors": {f"{i + 10:064x}": {"quote": "own source"}},
                "core_to_verify": {"pressure": "unknown"},
                "original_context": [{"block_id": f"b{i}", "text": "own source " * 20}],
            }
            for i in range(2)
        ],
    }


def rows(piece):
    return [
        {
            "row_id": c["row_id"],
            "verdict": "indeterminate",
            "disposition": "quarantined",
            "source_checked": True,
            "checked_evidence_ids": list(c["anchors"]),
            "rationale": "Pressure and source ownership remain unresolved.",
        }
        for c in piece["cases"]
    ]


def raw(records):
    return {
        "id": "resp_fixture",
        "model": "gpt-6-luna",
        "status": "completed",
        "service_tier": "default",
        "output": [
            {
                "type": "message",
                "content": [{"type": "output_text", "text": canonical(records)}],
            }
        ],
    }


@pytest.mark.parametrize(
    "policy", [parent.LEGACY_POLICY, parent.POLICY, parent.ENUM_POLICY]
)
def test_old_requests_identities_and_negative_verdicts_are_byte_identical(policy):
    src = source()
    assert audit.chunks(src, policy) == parent.chunks(src, policy)
    for piece in audit.chunks(src, policy):
        assert canonical(audit.request_body(piece, policy=policy)) == canonical(
            parent.request_body(piece, policy=policy)
        )
        assert audit.job_id(src, piece, policy=policy) == parent.job_id(
            src, piece, policy=policy
        )
        response = raw({"records": rows(piece)})
        assert audit.parsed_output(
            response, piece, policy=policy
        ) == parent.parsed_output(response, piece, policy=policy)


def test_new_policy_changes_request_identity_and_preserves_uncertain_rows():
    src = source()
    piece = audit.chunks(src, audit.ROW_POLICY)[0]
    assert audit.job_id(src, piece, policy=audit.ROW_POLICY) != parent.job_id(
        src, piece, policy=parent.ENUM_POLICY
    )
    records = rows(piece)
    response = raw({"records": {r["row_id"]: r for r in records}})
    assert audit.parsed_output(response, piece, policy=audit.ROW_POLICY) == records
    with pytest.raises((ValueError, TypeError, AttributeError)):
        audit.parsed_output(response, piece, policy=audit.ENUM_POLICY)
    with pytest.raises(ValueError):
        audit.parsed_output(raw({"records": records}), piece, policy=audit.ROW_POLICY)


def test_new_policy_rejects_cross_row_anchor_and_partial_or_refused_returns():
    piece = audit.chunks(source(), audit.ROW_POLICY)[0]
    records = rows(piece)
    records[0]["checked_evidence_ids"].extend(records[1]["checked_evidence_ids"])
    response = raw({"records": {r["row_id"]: r for r in records}})
    with pytest.raises(ValueError, match="not_source_bound"):
        audit.parsed_output(response, piece, policy=audit.ROW_POLICY)
    for field, value in [
        ("status", "incomplete"),
        ("model", "another-model"),
        ("service_tier", "flex"),
    ]:
        broken = {**response, field: value}
        with pytest.raises(ValueError):
            audit.parsed_output(broken, piece, policy=audit.ROW_POLICY)
    refused = deepcopy(response)
    refused["output"][0]["content"] = [{"type": "refusal", "refusal": "No"}]
    with pytest.raises(ValueError, match="refused"):
        audit.parsed_output(refused, piece, policy=audit.ROW_POLICY)


def test_new_policy_is_not_a_coverage_packing_alias():
    src = {**source(), "packing_policy": "aps-coverage-source-packing/1"}
    with pytest.raises(ValueError, match="coverage_packing_not_supported"):
        audit.chunks(src, audit.ROW_POLICY)


def test_provider_hold_still_blocks_new_policy_before_any_dispatch(tmp_path):
    db = budget.open_ledger(tmp_path)
    try:
        db.execute(
            "INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?)",
            (
                "held",
                "10.0000/held",
                "2026-12-06T00:00:00Z",
                "provider_hold",
                100,
                20,
                "{}",
                "{}",
            ),
        )
        before = list(db.execute("SELECT * FROM attempts"))
        with pytest.raises(ValueError, match="unsettled_attempt_must_be_reconciled"):
            budget.check_unsettled(db)
        assert [tuple(r) for r in db.execute("SELECT * FROM attempts")] == [
            tuple(r) for r in before
        ]
    finally:
        db.close()


@pytest.mark.parametrize("policy", ["matching", "mismatch", "unknown"])
def test_review_replays_new_policy_and_rejects_manifest_policy_bypass(
    tmp_path, monkeypatch, policy
):
    review = importlib.import_module("ingestion.materials_ner.aps_review")
    src = source()
    sheet = {"rows": [], "synthetic_only": True}
    pin = digest(sheet)
    output = {
        "sheet_sha256": pin,
        "input_sha256": digest(src),
        "records": [],
        "batch_disposition": "quarantined",
        "extra_quarantines": [],
    }
    response_policy = audit.ROW_POLICY if policy != "mismatch" else audit.ENUM_POLICY
    method = (
        audit.ROW_POLICY if policy != "unknown" else "responses_chunked_source_audit/99"
    )
    response = {
        "id": "fixture-audit",
        "model": "gpt-6-luna",
        "schema": response_policy,
        "audit": output,
    }
    folder = tmp_path / "review"
    (folder / "audit-runs").mkdir(parents=True)
    (folder / "source-audit-input.json").write_text(canonical(src))
    raw = canonical(response).encode()
    (folder / "audit-runs" / "response.json").write_bytes(raw)
    decision = {
        **output,
        "schema": "aps-source-review/2",
        "reviewer": "fixture",
        "reviewer_kind": "model_assisted",
        "reviewer_provenance": {
            "model": "gpt-6-luna",
            "version": "gpt-6-luna",
            "method": method,
            "run_id": "fixture-audit",
            "input_sha256": digest(src),
            "response_filename": "response.json",
            "response_sha256": hashlib.sha256(raw).hexdigest(),
        },
    }
    monkeypatch.setattr(review, "_audit_input", lambda *args: src)
    called = []

    def verify(*args):
        called.append(True)
        assert json.loads(raw) == args[-1]
        return output

    monkeypatch.setattr(audit, "verify_chunks", verify)
    if policy == "matching":
        review._reviewer(tmp_path, folder, sheet, decision)
        assert called == [True]
    else:
        with pytest.raises(ValueError, match="chunk audit policy mismatch"):
            review._reviewer(tmp_path, folder, sheet, decision)
        assert called == []
