"""Real flock regression and synthetic native eviction-plan selection."""

from contextlib import contextmanager
import fcntl
import importlib.util
import json
from pathlib import Path
import sqlite3

import pytest

spec = importlib.util.spec_from_file_location(
    "eviction_guard_subject",
    Path(__file__).parents[1] / "aps_ner_cache_eviction_guard.py",
)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


@pytest.fixture
def native(tmp_path, monkeypatch):
    cache = pytest.importorskip("ingestion.materials_ner.aps_local_cache")
    transfer = pytest.importorskip("ingestion.materials_ner.aps_transfer")
    root = tmp_path.resolve()
    (root / "state/campaign").mkdir(parents=True)
    state = dict(restores=0, completed=[], selected=[])
    dependency = dict(
        doi="10.1103/evicted",
        object_path="objects/bagit/sha256/ee/" + "e" * 64 + ".zip",
        sha256="e" * 64,
        bytes=10,
    )
    rows = [
        (0, "10.1103/dependent"),
        (1, "10.1103/normal-one"),
        (2, "10.1103/normal-two"),
    ]
    catalog = {}
    with sqlite3.connect(root / "state/campaign/queue.sqlite3") as db:
        db.execute(
            "CREATE TABLE papers(ordinal INTEGER,doi TEXT,state TEXT,packet_path TEXT)"
        )
        for ordinal, doi in rows:
            relative = "objects/" + str(ordinal) + ".zip"
            path = root / relative
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"retained")
            catalog[doi] = [
                (
                    "b" * 64,
                    dict(
                        doi=doi, object_path=relative, sha256=str(ordinal) * 64, bytes=8
                    ),
                )
            ]
            db.execute(
                "INSERT INTO papers VALUES(?,?,?,?)",
                (ordinal, doi, "awaiting_source_review", "packet-" + str(ordinal)),
            )
    journal = (
        root
        / cache.FOLDER
        / "deletions"
        / ("a" * 64)
        / (dependency["sha256"] + ".json")
    )
    journal.parent.mkdir(parents=True)
    journal.write_text(
        json.dumps(
            dict(paper=dependency, local_file_absent=True, vps_original_retained=True)
        )
    )
    monkeypatch.setattr(cache, "policy", lambda _: dict(max_local_papers=200))
    monkeypatch.setattr(cache, "settled", lambda _: None)
    monkeypatch.setattr(cache, "inventory", lambda _: (catalog, set(catalog)))
    monkeypatch.setattr(cache, "protected_snapshot", lambda _: dict(sha256="protected"))
    monkeypatch.setattr(
        transfer, "read_local_manifest", lambda *_: dict(entries=[dependency])
    )

    def remote_verify(papers):
        state["selected"] = [p["doi"] for p in papers]
        return dict(at="synthetic", objects=papers, vps_deletions=0)

    monkeypatch.setattr(cache, "remote_verify", remote_verify)

    def record(_, category, value):
        state[category] = value
        return dict(path=category, sha256="f" * 64)

    monkeypatch.setattr(cache, "record", record)

    def restore(*_):
        state["restores"] += 1
        with (root / "state/transfer.lock").open("a") as inner:
            fcntl.flock(inner, fcntl.LOCK_EX | fcntl.LOCK_NB)

    monkeypatch.setattr(cache, "restore_batch", restore)

    def completed(_, row, entries):
        if row["doi"] == "10.1103/dependent":
            cache.restore_batch(root, "b" * 64, dict(entries=[dependency]))
        state["completed"].append(row["doi"])
        return dict(
            doi=row["doi"],
            object_path=entries[0][1]["object_path"],
            full_window_replay_verified=True,
        )

    monkeypatch.setattr(cache, "completed", completed)
    return root, cache, state, journal, dependency


@contextmanager
def outer_lock(root):
    with (root / "state/transfer.lock").open("a") as outer:
        fcntl.flock(outer, fcntl.LOCK_EX)
        yield


def test_original_nested_restore_would_block_on_its_own_real_lock(native):
    root, cache, state, _, _ = native
    with outer_lock(root), pytest.raises(BlockingIOError):
        cache.prepare(root, target=1)
    assert state["restores"] == 1


def test_guard_retains_dependency_candidate_and_selects_only_full_native_replays(
    native,
):
    root, cache, state, _, _ = native
    original = cache.prepare, cache.restore_batch
    before = {p: p.read_bytes() for p in (root / "objects").glob("*.zip")}
    with outer_lock(root), m.installed(root) as skipped:
        cache.prepare(root, target=1)
    assert (cache.prepare, cache.restore_batch) == original
    assert state["restores"] == 0
    assert state["selected"] == ["10.1103/normal-one", "10.1103/normal-two"]
    assert state["completed"] == state["selected"]
    assert len(skipped) == 1 and skipped[0]["deletion_eligible"] is False
    assert skipped[0]["selected_local_copy_retained"] is True
    assert state["plans"]["before_papers"] == 3 and state["plans"]["target_papers"] == 1
    assert before == {p: p.read_bytes() for p in (root / "objects").glob("*.zip")}


@pytest.mark.parametrize(
    "mutation", ["missing", "hash", "size", "retention", "manifest"]
)
def test_unexplained_loss_or_changed_proof_is_global_instead_of_skipped(
    native, mutation, monkeypatch
):
    root, cache, _, journal, dependency = native
    if mutation == "missing":
        journal.unlink()
    elif mutation == "manifest":
        transfer = pytest.importorskip("ingestion.materials_ner.aps_transfer")
        monkeypatch.setattr(
            transfer, "read_local_manifest", lambda *_: dict(entries=[])
        )
    else:
        value = json.loads(journal.read_text())
        if mutation == "hash":
            value["paper"]["sha256"] = "f" * 64
        elif mutation == "size":
            value["paper"]["bytes"] = 11
        else:
            value["vps_original_retained"] = False
        journal.write_text(json.dumps(value))
    original = cache.prepare, cache.restore_batch
    with outer_lock(root), m.installed(root), pytest.raises(ValueError):
        cache.prepare(root, target=1)
    assert (cache.prepare, cache.restore_batch) == original


def test_native_source_or_budget_failure_is_never_misclassified_as_dependency(
    native, monkeypatch
):
    root, cache, _, _, _ = native

    def broken(*_):
        raise ValueError("synthetic source hash mismatch")

    monkeypatch.setattr(cache, "completed", broken)
    with m.installed(root), pytest.raises(ValueError, match="source hash mismatch"):
        cache.prepare(root, target=1)


def test_not_enough_fully_verified_papers_keeps_native_hold(native):
    root, cache, _, _, _ = native
    with (
        m.installed(root),
        pytest.raises(cache.WorkflowHold, match="Not enough completed"),
    ):
        cache.prepare(root, target=0)


def test_restore_outside_eviction_validation_keeps_original_behavior(native):
    root, cache, state, _, dep = native
    with m.installed(root):
        cache.restore_batch(root, "b" * 64, dict(entries=[dep]))
    assert state["restores"] == 1


@pytest.mark.parametrize("bad_receipt", [False, True])
def test_retained_transfer_recovery_never_collects_and_publishes_only_complete_scope(
    tmp_path, monkeypatch, bad_receipt
):
    from contextlib import nullcontext, closing
    import hashlib
    import sys

    sys.path.insert(0, str(Path(__file__).parents[1]))
    worker = pytest.importorskip("aps_ner_cache_recovery_worker")
    cache = pytest.importorskip("ingestion.materials_ner.aps_local_cache")
    transfer = pytest.importorskip("ingestion.materials_ner.aps_transfer")
    control = pytest.importorskip("ingestion.materials_ner.aps_control")
    budget = pytest.importorskip("ingestion.materials_ner.aps_ner_budget")
    resources = pytest.importorskip("ingestion.materials_ner.aps_resources")
    import aps_ner_cache_eviction_guard as guard

    root = tmp_path.resolve()
    for name in ["state/campaign", "control", "reports", "receipts/transfers"]:
        (root / name).mkdir(parents=True, exist_ok=True)
    (root / "control/SYNTHETIC_ONLY").touch()
    (root / "control/campaign.json").write_text(
        json.dumps(dict(manifest_sha256="a" * 64, phase_papers=500))
    )
    with sqlite3.connect(root / "state/campaign/queue.sqlite3") as db:
        db.execute(
            "CREATE TABLE papers(ordinal INTEGER,doi TEXT,state TEXT,batch_id TEXT,details TEXT)"
        )
        db.executemany(
            "INSERT INTO papers VALUES(?,?,?,?,?)",
            [
                (i, f"10.1103/synthetic-{i}", "pending", None, "preserve")
                for i in range(28307)
            ],
        )
    with closing(budget.open_ledger(root / "ner/campaign")):
        pass
    selected = [f"10.1103/synthetic-{i}" for i in range(600, 620)]
    harvest = dict(
        offset=600,
        pilot_sha256="a" * 64,
        selected_dois=selected,
        outcomes=[dict(doi=d, state="captured") for d in selected],
        batch_ids=["b" * 64],
    )
    path = root / "reports/retained-harvest.json"
    path.write_text(json.dumps(harvest))
    monkeypatch.setattr(control, "check_scope", lambda *_: None)
    monkeypatch.setattr(cache, "policy", lambda _: dict(max_local_papers=200))
    monkeypatch.setattr(cache, "inventory", lambda _: ({}, set(selected)))
    monkeypatch.setattr(guard, "installed", lambda _: nullcontext([]))
    monkeypatch.setattr(resources, "before_dispatch", lambda: None)
    pulls = []

    def retained_pull(destination, source, batch):
        assert destination == root and batch == "b" * 64
        pulls.append(batch)
        entries = [dict(doi=d) for d in selected]
        if bad_receipt:
            entries[-1]["doi"] = "10.1103/foreign"
        value = dict(entries=entries)
        (root / "receipts/transfers" / (batch + ".json")).write_text(json.dumps(value))
        return value

    monkeypatch.setattr(transfer, "pull_batch", retained_pull)
    import aps_ner_pilot as operator

    def no_collect(*args, **kwargs):
        raise AssertionError("Recovery must not call APS collection")

    monkeypatch.setattr(operator, "vps", no_collect)
    if bad_receipt:
        with pytest.raises(ValueError, match="received_scope_changed"):
            worker.recover(
                root, path, hashlib.sha256(path.read_bytes()).hexdigest(), 600, 620
            )
    else:
        result = worker.recover(
            root, path, hashlib.sha256(path.read_bytes()).hexdigest(), 600, 620
        )
        assert (
            result["received"] == 20
            and result["provider_calls"] == result["source_http_requests"] == 0
        )
        assert (
            result["original500_unchanged"] is True
            and result["ledger_unchanged"] is True
        )
    with sqlite3.connect(root / "state/campaign/queue.sqlite3") as db:
        assert db.execute(
            "SELECT COUNT(*) FROM papers WHERE state='captured'"
        ).fetchone()[0] == (0 if bad_receipt else 20)
        assert (
            db.execute(
                "SELECT COUNT(*) FROM papers WHERE details!='preserve'"
            ).fetchone()[0]
            == 0
        )
    assert pulls == ["b" * 64]
