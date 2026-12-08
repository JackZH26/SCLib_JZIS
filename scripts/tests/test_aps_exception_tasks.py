"""Synthetic isolation boundaries; no production data or paid requests."""

from copy import deepcopy
from hashlib import sha256
import json
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("exception_task_subject", Path(__file__).parents[2] /
    "ingestion/ingestion/materials_ner/aps_exception_tasks.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


JOB = "a" * 64


def reason():
    return {"code": "scientific_indeterminate", "scope": "candidate",
            "source_identity_verified": True, "source_integrity_verified": True,
            "global_control_verified": True, "paid_job_ids": [JOB]}


def ledger():
    return {"schema": m.LEDGER_SCHEMA, "full_scan_verified": True,
            "ledger_sha256": "b" * 64, "campaign_hold": None,
            "state_counts": {"settled": 1}, "settled_costs_known": True,
            "orphan_count": 0, "relevant_job_states": {JOB: "settled"}}


def test_known_local_issue_defers_without_scientific_or_retry_acceptance():
    why, money = reason(), ledger()
    before = deepcopy((why, money))
    result = m.classify_failure(why, money, {"state": "held"})
    assert result["action"] == "defer_paper"
    assert result["mainline_blocking"] is False
    assert result["automatic_paid_repeat"] is result["scientific_acceptance"] is False
    assert result["next_dispatch_requires_fresh_admission"] is True
    assert (why, money) == before


@pytest.mark.parametrize("field,value", [
    ("campaign_hold", {"reason": "budget_limit"}),
    ("full_scan_verified", False), ("full_scan_verified", 1),
    ("settled_costs_known", False), ("orphan_count", 1), ("orphan_count", False),
    ("ledger_sha256", "unknown"), ("relevant_job_states", {}),
    ("relevant_job_states", {JOB: "provider_hold"}),
    ("state_counts", {"settled": True}),
    ("state_counts", {"settled": 1, "unknown": 1}),
    ("state_counts", {"settled": 1, "provider_hold": 1}),
    ("state_counts", {"settled": 1, "reserved": 1}),
    ("state_counts", {"settled": 1, "unrecognized": 1}),
])
def test_financial_or_incomplete_summary_stops_global(field, value):
    money = ledger()
    money[field] = value
    assert m.classify_failure(reason(), money)["action"] == "stop_global"


@pytest.mark.parametrize("field,value", [
    ("code", "TimeoutError"), ("code", "source_manifest_hash_mismatch"),
    ("code", "invalid_api_key"), ("scope", "global"),
    ("source_identity_verified", False), ("source_integrity_verified", False),
    ("global_control_verified", False), ("paid_job_ids", []),
    ("paid_job_ids", [JOB, JOB]),
])
def test_unknown_untrusted_or_global_issue_is_not_a_paper_skip(field, value):
    why = reason()
    why[field] = value
    assert m.classify_failure(why, ledger())["action"] == "stop_global"


@pytest.mark.parametrize("packet", [
    {"state": "provider_failed"}, {"state": "held", "global_hold": True},
    {"state": "held", "reason_code": "different"}, "error",
])
def test_conflicting_packet_stops_global(packet):
    assert m.classify_failure(reason(), ledger(), packet)["action"] == "stop_global"


def arguments(root):
    source = root / "original.json"
    source.write_bytes(b'{"verdict":"incorrect","rationale":"retained negative"}\n')
    return dict(campaign_id="synthetic-campaign", doi="10.1103/example-test",
                ordinal=500, stage="source-review", reason=reason(),
                evidence_refs=[{"path": source.name, "sha256": sha256(source.read_bytes()).hexdigest()}],
                paid_job_ids=[JOB], origin={"original_job_id": JOB, "window_index": 0,
                                           "result_id": "r1", "source_result_sha256": "c" * 64})


def test_archive_is_idempotent_and_preserves_original_negative(tmp_path):
    args = arguments(tmp_path)
    original = (tmp_path / "original.json").read_bytes()
    first = m.archive_task(tmp_path, **args)
    index = tmp_path / "state/campaign/exception-tasks/index.json"
    before = index.read_bytes()
    second = m.archive_task(tmp_path, **args)
    assert first == second
    assert index.read_bytes() == before
    assert (tmp_path / "original.json").read_bytes() == original
    receipt = json.loads((tmp_path / first["receipt_path"]).read_bytes())
    assert receipt["retry_policy"]["automatic_paid_repeat"] is False
    assert receipt["published"] is receipt["queue_or_ledger_modified"] is False
    assert receipt["source_and_negative_evidence_retained"] is True
    assert len(json.loads(before)["tasks"]) == 1


def test_changed_same_origin_refuses_overwrite(tmp_path):
    args = arguments(tmp_path)
    first = m.archive_task(tmp_path, **args)
    path = tmp_path / first["receipt_path"]
    before = path.read_bytes()
    args["reason"]["rationale"] = "new interpretation must have explicit successor"
    with pytest.raises(ValueError, match="immutable_conflict"):
        m.archive_task(tmp_path, **args)
    assert path.read_bytes() == before


def test_index_recovery_after_receipt_commit_is_idempotent(tmp_path):
    args = arguments(tmp_path)
    first = m.archive_task(tmp_path, **args)
    (tmp_path / "state/campaign/exception-tasks/index.json").unlink()
    assert m.archive_task(tmp_path, **args) == first


def test_changed_retained_source_and_index_receipt_are_rejected(tmp_path):
    args = arguments(tmp_path)
    first = m.archive_task(tmp_path, **args)
    path = tmp_path / first["receipt_path"]
    before = path.read_bytes()
    path.write_bytes(before + b" ")
    with pytest.raises(ValueError, match="index_receipt_changed"):
        m.archive_task(tmp_path, **args)


@pytest.mark.parametrize("failure", ["changed", "outside", "alias", "duplicate"])
def test_source_pin_and_path_constraints(tmp_path, failure):
    args = arguments(tmp_path)
    if failure == "changed":
        (tmp_path / "original.json").write_bytes(b"changed")
    elif failure == "outside":
        args["evidence_refs"][0]["path"] = "../original.json"
    elif failure == "alias":
        (tmp_path / "alias.json").symlink_to(tmp_path / "original.json")
        args["evidence_refs"][0]["path"] = "alias.json"
    else:
        args["evidence_refs"] *= 2
    with pytest.raises(ValueError, match="aps_exception_"):
        m.archive_task(tmp_path, **args)


@pytest.mark.parametrize("code,status", [
    ("retained_scientific_quarantine", "closed_retained_quarantine"),
    ("no_target_diagnostic", "closed_no_target_diagnostic"),
    ("protected_source_no_retry", "blocked_no_automatic_retry"),
    ("supplement_access_denied", "blocked_external_access"),
])
def test_terminal_diagnostics_and_protected_cases_do_not_become_retry_tasks(tmp_path, code, status):
    args = arguments(tmp_path)
    args["reason"]["code"] = code
    result = m.archive_task(tmp_path, **args)
    assert result["status"] == status
    assert result["published"] is False


def chain_subject():
    spec = importlib.util.spec_from_file_location("exception_import_chain_subject",
                                                 Path(__file__).parents[1] /
                                                 "aps_ner_archive_existing_exceptions.py")
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def chain_records(subject):
    followup = {"schema": "aps-coverage-followup-inventory/1", "source_sha256": subject.SOURCE,
                "completed_execution_sha256": subject.EXECUTION,
                "entire_source_coverage_complete": False, "total_cases": 300}
    execution = {"schema": "aps-coverage-remaining-successor/1", "source_sha256": subject.SOURCE,
                 "state": "untouched_partition_completed", "entire_source_coverage_complete": False,
                 "total_source_cases": 300, "complete_diagnostic_cases": 296,
                 "incomplete_cases": [{}, {}], "deferred_cases": [{}, {}],
                 "verified_parts": [{} for _ in range(363)],
                 "retained_paid_requests": 184, "new_provider_requests": 179}
    return followup, execution, {"schema": "aps-coverage-calibration-input/2"}


def test_report_chain_accepts_only_partition_completion_with_remaining_obligations():
    subject = chain_subject()
    records = chain_records(subject)
    before = deepcopy(records)
    subject.validate_report_chain(*records)
    assert records == before


@pytest.mark.parametrize("record,key,value", [
    (0, "completed_execution_sha256", "a" * 64),
    (0, "source_sha256", "a" * 64),
    (1, "state", "complete"),
    (1, "schema", "aps-unrelated-completion/1"),
    (1, "entire_source_coverage_complete", True),
    (1, "incomplete_cases", []),
    (1, "deferred_cases", []),
    (1, "new_provider_requests", 180),
    (2, "schema", "aps-coverage-calibration-input/1"),
])
def test_report_chain_rejects_wrong_successor_or_dropped_obligations(record, key, value):
    subject = chain_subject()
    records = chain_records(subject)
    records[record][key] = value
    with pytest.raises(ValueError, match="aps_exception_import_"):
        subject.validate_report_chain(*records)
