"""Native prefetch integration without source-network or model requests."""

from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import aps_ner_cache_prefetch_worker as worker


@pytest.fixture
def native_prefetch(tmp_path, monkeypatch):
    native = pytest.importorskip("aps_ner_local_cache")
    import aps_ner_cache_eviction_guard as guard
    from ingestion.materials_ner import aps_ner_budget as budget

    root = tmp_path.resolve()
    for name in ("state/campaign", "control", "reports"):
        (root / name).mkdir(parents=True)
    (root / "control/SYNTHETIC_ONLY").touch()
    (root / "control/campaign.json").write_text(
        json.dumps(dict(manifest_sha256="a" * 64, phase_papers=500))
    )
    with sqlite3.connect(root / "state/campaign/queue.sqlite3") as db:
        db.execute(
            "CREATE TABLE papers(ordinal INTEGER,doi TEXT,state TEXT,"
            "batch_id TEXT,details TEXT)"
        )
        db.executemany(
            "INSERT INTO papers VALUES(?,?,?,?,?)",
            [
                (
                    i,
                    f"10.1103/synthetic-{i}",
                    "awaiting_source_review" if i < 620 else "pending",
                    None,
                    "preserve",
                )
                for i in range(28307)
            ],
        )
    with closing(budget.open_ledger(root / "ner/campaign")):
        pass
    state = dict(collects=0, pulls=0, installed=False)
    selected = [f"10.1103/synthetic-{i}" for i in range(620, 640)]
    harvest = dict(
        pilot_sha256="a" * 64,
        offset=620,
        selected_dois=selected,
        batch_ids=["b" * 64],
        outcomes=[dict(doi=d, state="captured") for d in selected],
    )

    @contextmanager
    def installed(destination):
        assert destination == root
        state["installed"] = True
        try:
            yield [dict(deletion_eligible=False, selected_local_copy_retained=True)]
        finally:
            state["installed"] = False

    def collect(action, **kwargs):
        assert state["installed"] and action == "collect"
        assert kwargs == dict(size=20, offset=620, count=20)
        state["collects"] += 1
        return harvest

    def pull(destination, source, batch):
        assert state["installed"] and destination == root and batch == "b" * 64
        state["pulls"] += 1
        return dict(entries=[dict(doi=d) for d in selected])

    monkeypatch.setattr(guard, "installed", installed)
    monkeypatch.setattr(native.cache, "policy", lambda _: dict(prefetch_papers=20))
    monkeypatch.setattr(native.cache, "inventory", lambda _: ({}, set(selected)))
    monkeypatch.setattr(native.control, "check_scope", lambda *_: None)
    monkeypatch.setattr(native.resources, "before_dispatch", lambda: None)
    monkeypatch.setattr(native, "vps", collect)
    monkeypatch.setattr(native, "pull_batch", pull)
    return root, native, state, harvest


def test_native_first_capture_wrapped_and_original_queue_and_fees_preserved(
    native_prefetch,
):
    root, _, state, _ = native_prefetch
    from aps_ner_continuation import rows, ledger

    before, fees = rows(root), ledger(root)
    result = worker.prefetch(root, 620, 640)
    assert state == dict(collects=1, pulls=1, installed=False)
    assert result["received"] == 20 and result["original500_unchanged"]
    assert result["ledger_unchanged"] and result["provider_calls"] == 0
    assert len(result["eviction_candidates_retained"]) == 1
    assert ledger(root) == fees
    after = rows(root)
    assert before[:620] == after[:620] and before[640:] == after[640:]
    assert all(
        r["state"] == "captured" and r["details"] == "preserve" for r in after[620:640]
    )
    with pytest.raises(ValueError, match="pending_scope_changed"):
        worker.prefetch(root, 620, 640)
    assert state["collects"] == 1


def test_prior_vps_harvest_requires_retained_transfer_not_recollection(native_prefetch):
    root, _, state, harvest = native_prefetch
    (root / "reports/cache-prefetch-harvest-retained.json").write_text(
        json.dumps(harvest)
    )
    with pytest.raises(ValueError, match="retained_harvest_requires_transfer_recovery"):
        worker.prefetch(root, 620, 640)
    assert state["collects"] == state["pulls"] == 0


def test_wrong_frozen_vps_slice_remains_native_global_hold(native_prefetch):
    root, native, state, harvest = native_prefetch
    harvest["selected_dois"][-1] = "10.1103/foreign"
    with pytest.raises(native.control.WorkflowHold, match="frozen DOI slice mismatch"):
        worker.prefetch(root, 620, 640)
    assert state["collects"] == 1 and state["pulls"] == 0
    assert state["installed"] is False


def test_live_captured_buffer_prevents_second_prefetch(native_prefetch):
    root, _, state, _ = native_prefetch
    with sqlite3.connect(root / "state/campaign/queue.sqlite3") as db:
        db.execute("UPDATE papers SET state='captured' WHERE ordinal=619")
    with pytest.raises(ValueError, match="pending_scope_changed"):
        worker.prefetch(root, 620, 640)
    assert state["collects"] == state["pulls"] == 0


def test_unexpected_fee_change_cannot_be_reported_as_success(
    native_prefetch, monkeypatch
):
    root, _, state, _ = native_prefetch
    import aps_ner_continuation as controller

    original = controller.ledger
    count = 0

    def changed(destination):
        nonlocal count
        value, body = original(destination)
        count += 1
        return (
            ({**value, "unexpected_change": True}, body) if count > 1 else (value, body)
        )

    monkeypatch.setattr(controller, "ledger", changed)
    with pytest.raises(ValueError, match="financial_state_changed"):
        worker.prefetch(root, 620, 640)
    assert state["collects"] == state["pulls"] == 1
