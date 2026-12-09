"""Recovery boundaries: exact charges, crash holds and no retired-scope dispatch."""

from copy import deepcopy
import hashlib
import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest

SPEC = importlib.util.spec_from_file_location(
    "bounded_recovery_test",
    Path(__file__).resolve().parents[1] / "aps_ner_bounded_audit_recovery.py",
)
recovery = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(recovery)


def baseline():
    rows = [dict(job_id=str(i), state="settled", assessed=0) for i in range(3513)]
    rows.append(
        dict(job_id=recovery.FAILED_JOB, state="settled", assessed=5_126_117_975)
    )
    return dict(state="held", reason=recovery.HELD, error_type="ValueError"), rows


def test_original_hold_and_charges_are_read_only():
    args = baseline()
    before = deepcopy(args)
    recovery.initial_gate(*args)
    assert args == before


@pytest.mark.parametrize(
    "fault", ["status", "reason", "error", "amount", "count", "unsettled", "attempted"]
)
def test_changed_hold_or_ledger_never_admitted(fault):
    status, rows = baseline()
    if fault == "status":
        status["state"] = "auditing"
    elif fault == "reason":
        status["reason"] = "different hold"
    elif fault == "error":
        status["error_type"] = "ProviderFailure"
    elif fault == "amount":
        rows[-1]["assessed"] += 1
    elif fault == "count":
        rows.pop(0)
    elif fault == "unsettled":
        rows[0]["state"] = "unknown"
    else:
        rows[0]["job_id"] = recovery.EXPECTED[recovery.VP][1]
    with pytest.raises(ValueError):
        recovery.initial_gate(status, rows)


def new_row(batch):
    _, job, _, maximum = recovery.EXPECTED[batch]
    return dict(
        job_id=job, state="settled", assessed=maximum, doi="source-audit:" + batch
    )


def test_only_exact_new_scopes_can_increase_ledger():
    old = baseline()[1]
    new = [new_row(b) for b in recovery.EXPECTED]
    recovery.check_growth(old, old + new, [r["job_id"] for r in new])


@pytest.mark.parametrize(
    "fault",
    [
        "old_charge",
        "removed_old",
        "unexpected_job",
        "missing_job",
        "provider_hold",
        "wrong_batch",
        "over_bound",
        "negative_charge",
    ],
)
def test_no_historical_rebilling_or_unbounded_new_attempt(fault):
    old = baseline()[1]
    item = new_row(recovery.VP)
    after = deepcopy(old) + [item]
    if fault == "old_charge":
        after[-2]["assessed"] += 1
    elif fault == "removed_old":
        after.pop(0)
    elif fault == "unexpected_job":
        after.append(dict(job_id="unexpected", state="settled", assessed=1))
    elif fault == "missing_job":
        after.pop()
    elif fault == "provider_hold":
        item["state"] = "provider_hold"
    elif fault == "wrong_batch":
        item["doi"] = "source-audit:" + recovery.FAILED
    elif fault == "over_bound":
        item["assessed"] += 1
    else:
        item["assessed"] = -1
    with pytest.raises(ValueError):
        recovery.check_growth(old, after, [recovery.EXPECTED[recovery.VP][1]])


@pytest.fixture
def simulated(tmp_path, monkeypatch):
    root = tmp_path / "runtime/materials-aps-ner-v1"
    software = root.parent / "materials-aps-ner-software"
    release = software / "releases" / recovery.CANDIDATE
    parent = software / "releases" / recovery.PARENT
    release.mkdir(parents=True)
    parent.mkdir()
    (software / "current").symlink_to(parent)
    folder = root / "state/campaign"
    folder.mkdir(parents=True)

    def write(path, value):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(recovery.raw(value))

    status, rows = baseline()
    write(folder / "status.json", status)
    initial = deepcopy(rows)
    calls = []
    failure = dict(event=None, fired=False)

    def put_once(path, value):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            assert path.read_bytes() == value
        else:
            path.write_bytes(value)
        if failure["event"] == path.name and not failure["fired"]:
            failure["fired"] = True
            raise RuntimeError("injected crash")

    scopes = []
    for ordinal, batch in enumerate(recovery.EXPECTED, 400):
        prior = dict(report_path="old-" + batch, report_sha256="old")
        write(folder / "review-current" / (batch + ".json"), prior)
        scopes.append(
            dict(
                batch_id=batch,
                ordinal=ordinal,
                prior_pointer=prior,
                report_path=str(folder / "reviews" / (batch + ".json")),
                prepared=dict(audit_request_policy="exact"),
                job_id=recovery.EXPECTED[batch][1],
            )
        )

    def worker(_root, action, ordinal):
        assert action == "audit"
        scope = next(s for s in scopes if s["ordinal"] == ordinal)
        batch = scope["batch_id"]
        assert batch != recovery.FAILED
        assert recovery.read(folder / "status.json")["batch_id"] == batch
        assert (software / "current").resolve() == release
        calls.append(batch)
        if failure["event"] == "worker":
            raise RuntimeError("provider failure")
        rows.append(new_row(batch))
        path = folder / "audits" / (batch + ".json")
        result = dict(scientific_acceptance=False, batch_id=batch)
        write(path, result)
        write(
            folder / "audit-current" / (batch + ".json"),
            dict(report_path=str(path), report_sha256=recovery.digest(result)),
        )

    monkeypatch.setitem(
        sys.modules,
        "aps_ner_campaign",
        SimpleNamespace(
            worker=worker,
            stamp=lambda: "now",
            policy=lambda _: {},
            batch_packets=lambda *a: {},
            status=lambda _: {"budget": {}},
        ),
    )
    monkeypatch.setitem(
        sys.modules, "aps_ner_cohort500", SimpleNamespace(active_scope=lambda *a: None)
    )
    package = ModuleType("ingestion.materials_ner")
    package.aps_resources = SimpleNamespace(write_state=write)
    package.aps_incomplete_quarantine = SimpleNamespace(
        replay_if_present=lambda *a: dict(batch_id=recovery.FAILED),
        controller_result=lambda *a: dict(
            state="awaiting_incomplete_source_resolution",
            scientific_acceptance=False,
            source_review_complete=False,
            complete_pipeline_papers_per_hour=None,
        ),
    )
    monkeypatch.setitem(sys.modules, "ingestion", ModuleType("ingestion"))
    monkeypatch.setitem(sys.modules, "ingestion.materials_ner", package)
    monkeypatch.setitem(
        sys.modules,
        "ingestion.materials_ner.aps_control",
        SimpleNamespace(put_once=put_once, encoded=recovery.raw),
    )
    monkeypatch.setattr(recovery, "context", lambda _: release)
    monkeypatch.setattr(recovery, "protected", lambda _: {"old queue": "unchanged"})
    monkeypatch.setattr(recovery, "ledger", lambda _: deepcopy(rows))
    plan = dict(
        schema=recovery.POLICY,
        prepared_at_epoch=recovery.time.time(),
        tool_sha256=hashlib.sha256(Path(recovery.__file__).read_bytes()).hexdigest(),
        new_requests=2,
        worst_nanodollars=32_902_000,
        failed_scope_new_requests=0,
        protected=recovery.protected(root),
        ledger=initial,
        source_status=status,
        compatibility_sha256="pinned",
        prior_reports=[],
        scopes=scopes,
    )
    monkeypatch.setattr(recovery, "prepare", lambda *a: deepcopy(plan))
    return SimpleNamespace(
        root=root,
        plan=plan,
        calls=calls,
        failure=failure,
        software=software,
        folder=folder,
    )


def test_exact_two_scope_completion_never_marks_pipeline_complete(simulated):
    s = simulated
    result = recovery.execute(s.root, s.plan)
    assert set(s.calls) == set(recovery.EXPECTED)
    assert result["state"] == "awaiting_incomplete_source_resolution"
    state = recovery.read(s.folder / "status.json")
    assert state["complete_pipeline_papers_per_hour"] is None
    assert state["scientific_acceptance"] is state["source_review_complete"] is False
    assert not (s.folder / "cohort500-measurement/source_audit_completed.json").exists()
    with pytest.raises(ValueError):
        recovery.execute(s.root, s.plan)
    assert len(s.calls) == 2


@pytest.mark.parametrize(
    "event",
    [
        "activated.json",
        "worker",
        recovery.VP + "-complete.json",
        recovery.FRESH + "-complete.json",
    ],
)
def test_failure_after_activation_is_held_and_never_auto_retried(simulated, event):
    s = simulated
    s.failure["event"] = event
    with pytest.raises(RuntimeError):
        recovery.execute(s.root, s.plan)
    assert recovery.read(s.folder / "status.json")["state"] == "held"
    before = list(s.calls)
    with pytest.raises(ValueError):
        recovery.execute(s.root, s.plan)
    assert s.calls == before
    assert recovery.FAILED not in s.calls


@pytest.mark.parametrize(
    "fault",
    [
        "expired",
        "future",
        "tool",
        "requests",
        "bound",
        "retry",
        "status",
        "preflight",
        "journal",
    ],
)
def test_pre_dispatch_changes_cannot_activate_or_call(simulated, monkeypatch, fault):
    s = simulated
    plan = deepcopy(s.plan)
    if fault == "expired":
        plan["prepared_at_epoch"] -= 901
    elif fault == "future":
        plan["prepared_at_epoch"] += 60
    elif fault == "tool":
        plan["tool_sha256"] = "changed"
    elif fault == "requests":
        plan["new_requests"] = 3
    elif fault == "bound":
        plan["worst_nanodollars"] += 1
    elif fault == "retry":
        plan["failed_scope_new_requests"] = 1
    elif fault == "status":
        plan["source_status"]["reason"] = "another hold"
    elif fault == "preflight":
        changed = deepcopy(plan)
        changed["scopes"] = []
        monkeypatch.setattr(recovery, "prepare", lambda *a: changed)
    else:
        (s.folder / "bounded-audit-recovery" / recovery.digest(plan)).mkdir(
            parents=True
        )
    with pytest.raises(ValueError):
        recovery.execute(s.root, plan)
    assert not s.calls
    assert (s.software / "current").resolve().name == recovery.PARENT
