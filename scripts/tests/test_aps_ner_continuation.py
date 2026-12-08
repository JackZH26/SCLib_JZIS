import copy
import fcntl
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("continuation_test_subject", Path(__file__).parents[1] / "aps_ner_continuation.py")
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)


@pytest.fixture
def scope():
    rows = [dict(ordinal=i, doi=f"10.1103/test-{i}", state="captured", batch_id="batch", packet_path=None)
            for i in range(28307)]
    plan = dict(schema=subject.SCHEMA, parent_release=subject.PARENT, start=500, end=520,
                automatic_paid_retry=False, published=False, key_slot="key-03",
                original500_sha256=subject.pin(rows[:500]),
                inventory_sha256=subject.pin([[r["ordinal"], r["doi"]] for r in rows]),
                selected=[[r["ordinal"], r["doi"], r["batch_id"]] for r in rows[500:520]])
    return plan, rows


def test_only_new_slice_progress_can_change(scope):
    plan, rows = scope
    rows[500]["state"] = "deferred_exception"
    rows[501]["state"] = "awaiting_source_review"
    assert len(subject.verify_scope(plan, rows)) == 20


@pytest.mark.parametrize("field,value", [("state", "accepted"), ("packet_path", "new"), ("batch_id", "changed")])
def test_original500_all_fields_protected(scope, field, value):
    plan, rows = scope
    rows[444][field] = value
    with pytest.raises(ValueError, match="original500"):
        subject.verify_scope(plan, rows)


def test_inventory_and_denominator_cannot_drop_exception(scope):
    plan, rows = scope
    rows.pop(499)
    with pytest.raises(ValueError, match="scope_invalid"):
        subject.verify_scope(plan, rows)


def test_cannot_substitute_next_paper(scope):
    plan, rows = scope
    rows[500]["doi"] = "10.1103/foreign"
    with pytest.raises(ValueError, match="inventory"):
        subject.verify_scope(plan, rows)


@pytest.mark.parametrize("field,value", [("start", 499), ("end", 521), ("published", True),
    ("automatic_paid_retry", True), ("key_slot", "key-02"), ("parent_release", "wrong")])
def test_no_implicit_scope_or_gate_bypass(scope, field, value):
    plan, rows = scope
    plan[field] = value
    with pytest.raises(ValueError):
        subject.verify_scope(plan, rows)


def test_source_batch_identity_is_protected(scope):
    plan, rows = scope
    rows[500]["batch_id"] = "other"
    with pytest.raises(ValueError, match="selected_identity"):
        subject.verify_scope(plan, rows)


def test_immutable_records_cannot_overwrite_paid_evidence(tmp_path):
    path = tmp_path / "task.json"
    original = dict(job="original", status="indeterminate")
    assert subject.once(path, original) == subject.once(path, copy.deepcopy(original))
    with pytest.raises(ValueError, match="immutable_changed"):
        subject.once(path, dict(job="replacement", status="correct"))
    assert subject.read(path) == original


@pytest.mark.parametrize("reason", ["aps_bag_bytes_changed", "aps_member_bytes_changed",
    "aps_jats_article_doi_mismatch", "aps_pdf_first_page_doi_unverified", "aps_invalid_source_character_limit"])
def test_integrity_or_policy_source_hold_is_never_paper_local(reason):
    assert not subject.local_source_failure(dict(state="source_held", reason="ValueError: " + reason))


def test_oversized_table_can_be_separately_reviewed_without_truncation():
    assert subject.local_source_failure(dict(state="source_held",
        reason="ValueError: aps_table_exceeds_source_character_limit: main:b001"))


def parent_fixture(root, monkeypatch):
    plan = {"synthetic": "parent-test"}
    monkeypatch.setenv("SCLIB_APS_RESOURCE_ROOT", str(root))
    monkeypatch.setattr(subject.os, "getppid", lambda: 1234)
    subject.once(root / "state/campaign/continuations" / subject.pin(plan) / "run-intent.json",
                 dict(pid=1234, plan_sha256=subject.pin(plan)))
    return plan


def test_worker_cannot_run_without_supervisor(tmp_path, monkeypatch):
    monkeypatch.delenv("SCLIB_APS_RESOURCE_ROOT", raising=False)
    with pytest.raises(ValueError, match="supervisor_required"):
        subject.require_parent(tmp_path, {})


def test_worker_cannot_run_without_parent_lock(tmp_path, monkeypatch):
    plan = parent_fixture(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="parent_lock_required"):
        subject.require_parent(tmp_path, plan)


def test_worker_rejects_foreign_parent(tmp_path, monkeypatch):
    plan = parent_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(subject.os, "getppid", lambda: 9999)
    with pytest.raises(ValueError, match="parent_identity_changed"):
        subject.require_parent(tmp_path, plan)


def test_worker_requires_exact_parent_intent_and_held_lock(tmp_path, monkeypatch):
    plan = parent_fixture(tmp_path, monkeypatch)
    with (tmp_path / "state/campaign/controller.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        subject.require_parent(tmp_path, plan)
