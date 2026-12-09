"""Exercise the production adapter against isolated SQLite and real file writes."""

from copy import deepcopy
import importlib.util
from pathlib import Path
import sqlite3

import pytest

SPEC = importlib.util.spec_from_file_location(
    "partial_executor_test",
    Path(__file__).resolve().parents[1] / "aps_ner_partial_transaction.py",
)
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)
tx = mod.tx


@pytest.fixture
def database(tmp_path):
    root = tmp_path / "runtime" / "archive"
    folder = root / "state/campaign"
    folder.mkdir(parents=True)
    before = [
        dict(
            ordinal=i,
            doi="synthetic-" + str(i),
            state="pending",
            batch_id="other",
            packet_path="old",
            details=None,
        )
        for i in range(28307)
    ]
    changes = []
    for doi, ordinal in tx.ORDINALS.items():
        before[ordinal].update(
            doi=doi, state="awaiting_source_review", batch_id=tx.BATCH
        )
        packet = root / (str(ordinal) + ".json")
        packet.write_text("{}")
        changes.append(
            dict(
                before=deepcopy(before[ordinal]),
                after={**before[ordinal], "packet_path": str(packet)},
            )
        )
    with sqlite3.connect(folder / "queue.sqlite3") as db:
        db.execute(
            "CREATE TABLE papers(ordinal INTEGER PRIMARY KEY,doi TEXT,state TEXT,batch_id TEXT,packet_path TEXT,details TEXT)"
        )
        db.executemany(
            "INSERT INTO papers VALUES(:ordinal,:doi,:state,:batch_id,:packet_path,:details)",
            before,
        )
        db.commit()
    return root, before, changes


def queue(root):
    return tx.rows(root, "state/campaign/queue.sqlite3", "papers", "ordinal")


def test_real_sqlite_transaction_and_independent_readback(database):
    root, before, changes = database
    mod.install_queue(root, before, changes)
    after = queue(root)
    assert [i for i, (a, b) in enumerate(zip(before, after)) if a != b] == [468, 469]
    assert after[468] == changes[0]["after"] and after[469] == changes[1]["after"]


def test_second_update_failure_rolls_back_first_update(database):
    root, before, changes = database
    with sqlite3.connect(root / "state/campaign/queue.sqlite3") as db:
        db.execute(
            "CREATE TRIGGER fail_second BEFORE UPDATE ON papers WHEN NEW.ordinal=469 BEGIN SELECT RAISE(ABORT,'injected second update failure'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        mod.install_queue(root, before, changes)
    assert queue(root) == before


@pytest.mark.parametrize("ordinal", [1, 468, 469])
def test_concurrent_queue_change_blocks_both_updates(database, ordinal):
    root, before, changes = database
    with sqlite3.connect(root / "state/campaign/queue.sqlite3") as db:
        db.execute(
            "UPDATE papers SET details='concurrent-change' WHERE ordinal=?", (ordinal,)
        )
        db.commit()
    current = queue(root)
    with pytest.raises(ValueError, match="compare_and_swap"):
        mod.install_queue(root, before, changes)
    assert queue(root) == current


@pytest.mark.parametrize("fault", ["symlink", "outside", "extra", "identity", "state"])
def test_invalid_packet_or_replacement_never_writes(database, tmp_path, fault):
    root, before, changes = database
    if fault == "symlink":
        link = root / "linked.json"
        link.symlink_to(Path(changes[0]["after"]["packet_path"]))
        changes[0]["after"]["packet_path"] = str(link)
    elif fault == "outside":
        other = tmp_path / "outside.json"
        other.write_text("{}")
        changes[0]["after"]["packet_path"] = str(other)
    elif fault == "extra":
        changes.append(deepcopy(changes[0]))
    elif fault == "identity":
        changes[0]["before"]["details"] = "changed"
    else:
        changes[0]["after"]["state"] = "accepted"
    with pytest.raises(ValueError):
        mod.install_queue(root, before, changes)
    assert queue(root) == before


@pytest.fixture
def activation(tmp_path):
    root = tmp_path / "runtime" / "archive"
    root.mkdir(parents=True)
    software = root.parent / "materials-aps-ner-software"
    for version in (tx.ACTIVE, tx.CANDIDATE, "unexpected"):
        (software / "releases" / version).mkdir(parents=True)
    (software / "current").symlink_to(software / "releases" / tx.ACTIVE)
    return root, software


def test_actual_symlink_activation_preserves_old_release(activation):
    root, software = activation
    mod.activate(root)
    assert (software / "current").resolve() == software / "releases" / tx.CANDIDATE
    assert (software / "releases" / tx.ACTIVE).is_dir()
    with pytest.raises(ValueError):
        mod.activate(root)


def test_failed_atomic_replace_retains_active_and_candidate(activation, monkeypatch):
    root, software = activation
    monkeypatch.setattr(
        mod.os, "replace", lambda *args: (_ for _ in ()).throw(OSError("injected"))
    )
    with pytest.raises(OSError):
        mod.activate(root)
    assert (software / "current").resolve() == software / "releases" / tx.ACTIVE
    assert (software / (".partial-activation-" + tx.STAGE)).is_symlink()


def bare(root):
    from ingestion.materials_ner import aps_control, aps_resources, aps_capacity

    rt = object.__new__(mod.Runtime)
    rt.root = root
    rt.folder = root / "state/campaign/partial-audit-transactions" / tx.STAGE
    rt.before = {"files": {}}
    rt.mutable, rt.created = {}, {}
    rt.control, rt.resources, rt.capacity = aps_control, aps_resources, aps_capacity
    return rt


def test_real_intent_journal_cannot_be_reopened(tmp_path):
    rt = bare(tmp_path)
    rt.event("intent", {"actual_test": True})
    assert rt.started()
    rt.event("activated", {"release": tx.CANDIDATE})
    with pytest.raises(ValueError, match="intent_already_exists"):
        rt.event("intent", {"actual_test": True})
    with pytest.raises(ValueError, match="event_name"):
        rt.event("../../escape", {})
    assert (rt.folder / "intent.json").is_file()


def test_real_failure_retains_paid_artifacts_and_records_held(tmp_path):
    rt = bare(tmp_path)
    plan = {"test": "failure"}
    rt.event("intent", plan)
    retained = (
        tmp_path / "ner/campaign/attempts" / list(tx.JOBS)[0] / "provider-response.json"
    )
    retained.parent.mkdir(parents=True)
    retained.write_text('{"synthetic_paid_test":true}')
    rt.fail(plan, KeyboardInterrupt())
    assert retained.read_text() == '{"synthetic_paid_test":true}'
    assert rt.read("state/campaign/status.json")["state"] == "held"
    assert rt.read("state/campaign/status.json")["automatic_retry"] is False
    assert rt.read(str(rt.folder / "failed.json"))["error_type"] == "KeyboardInterrupt"


def test_mutable_writer_refuses_incomplete_pointer(tmp_path):
    rt = bare(tmp_path)
    with pytest.raises(ValueError, match="mutable_write_scope"):
        rt.write_state(f"state/campaign/incomplete-audit-current/{tx.BATCH}.json", {})
    assert not list(tmp_path.rglob("*.json"))


def test_append_retains_different_old_artifact(tmp_path):
    rt = bare(tmp_path)
    path = tmp_path / "reports" / "test.json"
    rt.append(path, {"old": True})
    original = path.read_bytes()
    with pytest.raises(ValueError):
        rt.append(path, {"old": False})
    assert path.read_bytes() == original


@pytest.mark.parametrize(
    "field",
    [
        "dispatches",
        "active_requests",
        "max_in_flight",
        "last_http_status",
        "successes",
        "stage_started",
    ],
)
def test_real_dispatch_counter_scope(field):
    before = dict(dispatches=10, stage=0, stage_started=1, successes=3, rate_headers={})
    after = dict(
        before,
        dispatches=11,
        successes=4,
        active_requests=0,
        max_in_flight=3,
        last_http_status=200,
    )
    mod.pacing_step(before, after)
    after[field] += 1
    with pytest.raises(ValueError):
        mod.pacing_step(before, after)


@pytest.mark.parametrize("fault", ["successes", "headers", "time", "stage"])
def test_promotion_requires_earned_stage(fault):
    before = dict(
        dispatches=10,
        stage=0,
        stage_started=1,
        successes=96,
        rate_headers={"actual": "header"},
    )
    after = dict(
        before,
        stage=1,
        stage_started=1801,
        dispatches=11,
        successes=1,
        active_requests=0,
        max_in_flight=3,
        last_http_status=200,
    )
    mod.pacing_step(before, after)
    if fault == "successes":
        before["successes"] = 95
    elif fault == "headers":
        before["rate_headers"] = {}
    elif fault == "time":
        after["stage_started"] = 1800
    else:
        after["stage"] = 2
    with pytest.raises(ValueError):
        mod.pacing_step(before, after)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "header\ninvalid",
        "header\nx 1 1 1 1 /data",
        "header\nx 1 1 999999999 1 /data\nextra",
    ],
)
def test_vps_capacity_rejects_missing_low_or_ambiguous(text):
    with pytest.raises(ValueError):
        mod.parse_disk(text)


def test_vps_capacity_uses_kib_available_not_total():
    assert (
        mod.parse_disk(
            "Filesystem 1024-blocks Used Available Capacity Mounted\nx 999999999 111 67108864 1% /data"
        )
        == 64 * 1024**3
    )


def test_dispatch_uses_only_one_scoped_paid_chunk_in_session(tmp_path, monkeypatch):
    from ingestion.materials_ner import (
        aps_case_audit_v2 as v2,
        aps_ner_audit as audit,
        aps_throughput as throughput,
    )

    rt = bare(tmp_path)
    rt.parts = []
    rt.fresh = {"synthetic": True}
    rt.requests = [{"chunk": {"synthetic_piece": 0}}]
    rt.api, rt.funds = object(), {"synthetic_funds": True}
    rt.preserved = lambda: None
    baseline = [{"job_id": "old"}]
    rt.old_ledger = baseline
    rt.ledger = lambda: baseline
    admissions = []
    rt.live_gate = lambda amount: admissions.append(amount)
    rt.read = lambda path: {"synthetic_pacing": True}
    calls = []
    job = next(iter(tx.JOBS))
    monkeypatch.setattr(
        v2, "require_dispatch_context", lambda root: calls.append("guard")
    )
    monkeypatch.setattr(audit, "job_id", lambda *args, **kwargs: job)

    def paid(root, fresh, chunk, runtime, funds, *, policy):
        assert (
            root == tmp_path and fresh == rt.fresh and chunk == rt.requests[0]["chunk"]
        )
        assert runtime is rt.api and funds is rt.funds and policy == audit.ROW_POLICY
        calls.append("paid")
        return {"job_id": job}, []

    def session(root, funds, function, pieces):
        assert len(pieces) == 1
        calls.append("session")
        return [function(pieces[0])]

    monkeypatch.setattr(audit, "paid_chunk", paid)
    monkeypatch.setattr(throughput, "ordered_map", session)
    assert rt.dispatch({}, job) == {"job_id": job}
    assert calls == ["guard", "session", "paid"] and admissions == [tx.WORST]
    with pytest.raises(ValueError, match="dispatch_prefix"):
        rt.dispatch({}, list(tx.JOBS)[1])


def test_partial_verifier_failure_cannot_save_manifest_or_resolution(
    tmp_path, monkeypatch
):
    from ingestion.materials_ner import aps_partial_case_audit as partial

    rt = bare(tmp_path)
    rt.sheet = {}
    rt.reuse = {}
    rt.response = None
    monkeypatch.setattr(
        partial,
        "verify_response",
        lambda *args: (_ for _ in ()).throw(ValueError("unverified")),
    )
    with pytest.raises(ValueError, match="unverified"):
        rt.verify_response({}, {"synthetic": True})
    assert not list(tmp_path.rglob("*.json")) and rt.response is None


def test_source_validation_and_live_admission_precede_any_intent(tmp_path):
    rt = bare(tmp_path)
    rt.source_preflight = lambda: (_ for _ in ()).throw(ValueError("source rejected"))
    rt.live_gate = lambda amount: pytest.fail("must not admit before source validation")
    with pytest.raises(ValueError):
        rt.plan()
    assert not rt.started()


def test_exact_fresh_admission_required_before_any_mutation(tmp_path):
    rt = bare(tmp_path)
    rt.admitted = None
    with pytest.raises(ValueError):
        rt.validate({})
    assert not rt.started()
