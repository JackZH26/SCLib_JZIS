"""Independent coverage fee replay, exact old rows, and source-path resolution."""

from contextlib import closing
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
from test_aps_ner_mainline_coverage_transport import pay
from test_aps_ner_mainline_coverage_transport import sandbox as sandbox

spec = importlib.util.spec_from_file_location(
    "coverage_transaction_subject",
    Path(__file__).parents[1] / "aps_ner_mainline_coverage_transaction.py",
)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


@pytest.fixture
def prepared(sandbox):
    s = sandbox
    from aps_ner_continuation import rows

    with sqlite3.connect(s.root / "state/campaign/queue.sqlite3") as db:
        db.execute("CREATE TABLE papers(ordinal INTEGER,doi TEXT,state TEXT)")
        db.execute(
            "INSERT INTO papers VALUES(500,'10.1103/synthetic','awaiting_source_review')"
        )
    with closing(s.budget.open_ledger(s.root / "ner/campaign")) as db:
        old = [dict(r) for r in db.execute("SELECT * FROM attempts ORDER BY job_id")]
    baseline = s.root / "reports/ledger-snapshots" / (s.pin(old) + ".json")
    baseline.parent.mkdir(parents=True)
    baseline.write_bytes(m.canonical(old))
    body = s.audit.request_body(s.chunk, policy=s.audit.COVERAGE_ENUM_POLICY)
    size = len(m.canonical(body)) + 1024
    admission = dict(
        source=s.source,
        source_sha256=s.pin(s.source),
        funds=s.funds,
        account_ref=s.funds["account_ref"],
        ledger_before_ref=m.reference(s.root, baseline),
        ledger_sha256=s.pin(old),
        queue_sha256=s.pin(rows(s.root)),
        requests=[
            dict(
                job_id=s.job,
                chunk=s.chunk,
                chunk_sha256=s.pin(s.chunk),
                request=body,
                request_sha256=s.pin(body),
                maximum_inputs=size,
                worst_nanodollars=s.budget.maximum_cost(s.funds, size, 12000),
            )
        ],
    )
    return s, admission


@pytest.fixture
def paid(prepared):
    s, admission = prepared
    pay(s)
    return s, admission


def test_new_connection_replay_keeps_native_uncertainty_and_exact_fee(paid):
    s, admission = paid
    original = deepcopy(admission)
    outcomes, records = m.replay_new(s.root, admission, allow_partial=False)
    assert outcomes[0]["assessed_nanodollars"] == 35000
    assert records[0]["verdict"] == "indeterminate"
    result = m.evaluate(admission["source"], admission["requests"], outcomes, records)
    assert result["requires_followup"] == ["a" * 64]
    assert (
        result["coverage_review_complete"] is True
        and result["scientific_acceptance"] is False
    )
    assert result["full_paper_recall_measured"] is False and admission == original


@pytest.mark.parametrize(
    "change",
    [
        "request",
        "context",
        "raw",
        "http",
        "classification",
        "cost",
        "old_row",
        "queue",
        "baseline",
    ],
)
def test_post_dispatch_replay_refuses_each_changed_binding_without_repair(paid, change):
    s, admission = paid
    folder = s.root / "ner/campaign/attempts" / s.job
    if change in {"request", "context", "raw", "http", "classification"}:
        name = dict(
            request="request.json",
            context="job.json",
            raw="provider-response.json",
            http="http-receipt.json",
            classification="mainline-coverage-classification.json",
        )[change]
        path = folder / name
        value = json.loads(path.read_text())
        value["changed"] = True
        path.write_bytes(m.canonical(value))
    elif change in {"cost", "old_row"}:
        with closing(s.budget.open_ledger(s.root / "ner/campaign")) as db:
            if change == "cost":
                db.execute(
                    "UPDATE attempts SET assessed=assessed+1 WHERE job_id=?", (s.job,)
                )
            else:
                db.execute(
                    "UPDATE attempts SET doi='changed' WHERE job_id='old-negative'"
                )
    elif change == "queue":
        with sqlite3.connect(s.root / "state/campaign/queue.sqlite3") as db:
            db.execute("UPDATE papers SET state='changed'")
    else:
        path = s.root / admission["ledger_before_ref"]["path"]
        path.write_text("[]")
    with pytest.raises(ValueError):
        m.replay_new(s.root, admission, allow_partial=False)
    if change == "old_row":
        with closing(s.budget.open_ledger(s.root / "ner/campaign")) as db:
            assert (
                db.execute(
                    "SELECT doi FROM attempts WHERE job_id='old-negative'"
                ).fetchone()[0]
                == "changed"
            )
            # Restore only the disposable fixture after proving no repair.
            db.execute(
                "UPDATE attempts SET doi='10.1103/old' WHERE job_id='old-negative'"
            )


def test_reused_old_response_identity_does_not_pass_known_cost_replay(paid):
    s, admission = paid
    before = m.read_ref(s.root, admission["ledger_before_ref"])
    original_receipt = before[0]["receipt_json"]
    prior = json.loads(before[0]["receipt_json"])
    prior["response_id"] = "synthetic-coverage-response"
    before[0]["receipt_json"] = json.dumps(prior)
    path = s.root / "reports/ledger-snapshots" / (s.pin(before) + ".json")
    path.write_bytes(m.canonical(before))
    admission["ledger_before_ref"] = m.reference(s.root, path)
    admission["ledger_sha256"] = s.pin(before)
    with closing(s.budget.open_ledger(s.root / "ner/campaign")) as db:
        db.execute(
            "UPDATE attempts SET receipt_json=? WHERE job_id='old-negative'",
            (before[0]["receipt_json"],),
        )
    with pytest.raises(ValueError, match="response_reused"):
        m.replay_new(s.root, admission, allow_partial=False)
    with closing(s.budget.open_ledger(s.root / "ner/campaign")) as db:
        assert (
            db.execute(
                "SELECT receipt_json FROM attempts WHERE job_id='old-negative'"
            ).fetchone()[0]
            == before[0]["receipt_json"]
        )
        db.execute(
            "UPDATE attempts SET receipt_json=? WHERE job_id='old-negative'",
            (original_receipt,),
        )


@pytest.mark.parametrize("verdict", ["correct", "indeterminate"])
def test_one_shot_transaction_uses_native_fee_replay_and_independent_paper_task(
    prepared, monkeypatch, verdict
):
    s, admission = prepared
    import aps_ner_mainline_audit as shared
    import aps_ner_mainline_coverage_transport as transport
    import aps_ner_mainline_coverage_admission as source_admission
    import ingestion.materials_ner.api_runtime as api
    import test_aps_ner_mainline_coverage_transport as fixture_module

    tasks = pytest.importorskip("aps_exception_tasks")
    clock = fixture_module.m.datetime
    monkeypatch.setattr(transport, "datetime", clock)
    monkeypatch.setattr(m, "now", lambda: clock.now(fixture_module.timezone.utc))
    monkeypatch.setattr(api, "load_runtime", lambda _: s.runtime)
    # Native accounting remains real in disposable SQLite. The already tested
    # shared serial scheduler is replaced only to avoid synthetic pacing waits.
    monkeypatch.setattr(
        shared, "serial_map", lambda root, funds, fn, items: [fn(i) for i in items]
    )
    admission.update(
        doi="10.1103/synthetic",
        checked_at=m.now().isoformat(),
        source_checked_at=m.now().isoformat(),
        history=dict(original_question_sha256=["d" * 64]),
        budget=dict(worst_nanodollars=admission["requests"][0]["worst_nanodollars"]),
    )
    fresh = dict(source=s.source)
    admission.update(
        preparation_path="/synthetic-unused", preparation_sha256=m.pin(fresh)
    )
    monkeypatch.setattr(source_admission, "refresh_preparation", lambda *_: fresh)
    monkeypatch.setattr(m, "parked_tasks", lambda *_: [])
    monkeypatch.setattr(m, "derive", lambda *_: admission)
    (s.root / "control/campaign.json").write_text(
        '{"profile_path":"/synthetic-unused"}'
    )
    s.state["output"]["records"][0].update(
        verdict=verdict,
        disposition="accepted" if verdict == "correct" else "quarantined",
    )
    result_ref = m.execute(s.root, Path("/synthetic-unused"), tasks)
    result = m.read_ref(s.root, result_ref)
    assert s.state["calls"] == 1 and result["assessed_nanodollars"] == 35000
    assert result["scientific_acceptance"] is False and result["published"] is False
    assert bool(result["exception_task"]) == (verdict != "correct")
    with pytest.raises(ValueError, match="no_automatic_reentry"):
        m.execute(s.root, Path("/synthetic-unused"), tasks)
    assert s.state["calls"] == 1


def test_unreviewed_parts_never_become_a_complete_or_accepted_diagnostic(monkeypatch):
    # These rejection paths are independent of the optional frozen native
    # aggregation module, which is absent from the installed API CI runtime.
    import builtins

    original_import = builtins.__import__

    def without_native_audit(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "ingestion.materials_ner" and "aps_ner_audit" in fromlist:
            raise ImportError("native aggregation intentionally unavailable")
        return original_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", without_native_audit)
    source = dict(cases=[dict(row_id="a")], window_obligations=[dict(window=0)])
    requests = [dict(job_id="first"), dict(job_id="second")]
    valid = [dict(classification=dict(action="continue"))]
    with pytest.raises(ValueError, match="unreviewed_request_parts"):
        m.evaluate(source, requests, valid, [])
    failed = [dict(classification=dict(action="defer_paper"))]
    result = m.evaluate(source, requests, failed, [])
    assert result["coverage_review_complete"] is False
    assert result["unreviewed_request_jobs"] == ["second"]
    assert (
        result["diagnostic_records"] == []
        and result["source_window_obligations"] == source["window_obligations"]
    )


def test_transaction_timestamp_does_not_unlock_the_same_original_question():
    a = dict(
        source_sha256="source",
        history=dict(original_question_sha256=["question"]),
        checked_at="old",
    )
    assert m.transaction_key(a) == m.transaction_key({**a, "checked_at": "new"})


def test_snapshot_reference_cannot_escape_runtime_or_accept_changed_bytes(tmp_path):
    with pytest.raises(ValueError, match="reference_path"):
        m.read_ref(tmp_path, dict(path="../outside", sha256="a" * 64))
    path = tmp_path / "old.json"
    path.write_text("[]")
    ref = m.reference(tmp_path, path)
    path.write_text("[1]")
    with pytest.raises(ValueError, match="reference_changed"):
        m.read_ref(tmp_path, ref)


def test_positive_preparation_resolves_relative_review_against_runtime(
    tmp_path, monkeypatch
):
    admission = pytest.importorskip("aps_ner_mainline_coverage_admission")
    coverage = pytest.importorskip("aps_ner_mainline_coverage")
    path = tmp_path / "state/campaign/mainline-reviews/original.json"
    path.parent.mkdir(parents=True)
    path.write_text("{}")
    prepared = dict(
        review_ref=m.reference(tmp_path, path),
        requests=[{}],
        packing_proof=dict(every_original_case_range_reconstructed=True),
    )
    target = (
        tmp_path
        / "reports/mainline-coverage-preparations"
        / m.pin(prepared)
        / "preparation.json"
    )
    target.parent.mkdir(parents=True)
    target.write_bytes(m.canonical(prepared))
    seen = []

    def original_reader(root, review_path):
        assert root == tmp_path and review_path == path
        seen.append(review_path)
        return dict(sha256=m.pin(prepared))

    monkeypatch.setattr(coverage, "prepare", original_reader)
    assert admission.refresh_preparation(tmp_path, target) == prepared and seen == [
        path
    ]


def test_parked_paper_is_kept_out_of_normal_paid_work(tmp_path):
    folder = tmp_path / "state/campaign/exception-tasks"
    folder.mkdir(parents=True)
    task_id = "a" * 64
    task = dict(
        task_id=task_id,
        identity=dict(doi="10.1103/synthetic"),
        status="parked_batch_review",
    )
    path = folder / (task_id + ".json")
    path.write_bytes(m.canonical(task))
    (folder / "index.json").write_bytes(
        m.canonical(
            dict(tasks={task_id: dict(path=path.name, receipt_sha256=m.pin(task))})
        )
    )
    assert m.parked_tasks(tmp_path, "10.1103/SYNTHETIC") == [
        m.reference(tmp_path, path)
    ]
    assert m.parked_tasks(tmp_path, "10.1103/different") == []
