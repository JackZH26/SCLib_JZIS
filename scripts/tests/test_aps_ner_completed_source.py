"""Historical replay retains native receipts and rejects changed live state."""

from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import aps_ner_completed_source as subject
from test_aps_ner_mainline_audit_transaction import m, paid as paid


def entries(root, budget):
    with closing(budget.open_ledger(root / "ner/campaign")) as db:
        return [dict(r) for r in db.execute("SELECT * FROM attempts ORDER BY job_id")]


@pytest.fixture
def appended(paid):
    root, admission, folder, job, budget, _ = paid
    original = entries(root, budget)
    later = deepcopy(next(r for r in original if r["job_id"] == job))
    later["job_id"] = "d" * 64
    directory = folder.parent / later["job_id"]
    directory.mkdir()
    for p in folder.glob("*.json"):
        (directory / p.name).write_bytes(p.read_bytes())
    for name, changes in (
        ("job.json", dict(job_id=later["job_id"])),
        ("dispatch-intent.json", dict(job_id=later["job_id"])),
        ("provider-response.json", dict(id="later-response")),
    ):
        p = directory / name
        p.write_bytes(m.canonical({**json.loads(p.read_bytes()), **changes}))
    http = json.loads((directory / "http-receipt.json").read_bytes())
    http["response_sha256"] = subject.sha(
        (directory / "provider-response.json").read_bytes()
    )
    (directory / "http-receipt.json").write_bytes(m.canonical(http))
    receipt = json.loads(later["receipt_json"])
    receipt.update(
        job_id=later["job_id"],
        response_id="later-response",
        http=http,
        response_sha256=http["response_sha256"],
    )
    later["receipt_json"] = m.canonical(receipt).decode()
    with closing(budget.open_ledger(root / "ner/campaign")) as db:
        db.execute(
            "INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?)", tuple(later.values())
        )
    return root, admission, original, later, directory, budget


def test_original_parser_receipt_and_live_ledger_survive_a_later_paid_job(appended):
    root, admission, original, _, _, budget = appended
    native_source = m.replay_new
    expected = subject.source_replayer(m)(
        root, admission, allow_partial=False, completed_entries=original
    )
    current = entries(root, budget)
    with pytest.raises(ValueError, match="foreign_or_repeated_attempt"):
        m.replay_new(root, admission, allow_partial=False)
    view, later = subject.transaction_view(admission, current)
    actual = subject.source_replayer(m)(
        root, admission, allow_partial=False, completed_entries=view
    )
    assert actual == expected and actual[0]["assessed_nanodollars"] == 35000
    assert len(later) == 1 and m.replay_new is native_source
    assert entries(root, budget) == current
    view[0]["doi"] = "mutated return"
    later[0]["receipt_json"] = "mutated return"
    assert entries(root, budget) == current


@pytest.mark.parametrize(
    "field",
    ["doi", "at", "state", "reserved", "assessed", "config_json", "receipt_json"],
)
def test_every_baseline_field_remains_protected(appended, field):
    _, admission, original, later, _, _ = appended
    current = deepcopy([*original, later])
    next(r for r in current if r["job_id"] == "original")[field] = "changed"
    with pytest.raises(ValueError, match="old_row_changed"):
        subject.transaction_view(admission, current)


@pytest.mark.parametrize(
    "mutation", ["duplicate", "missing", "reserved", "unknown", "paid_before"]
)
def test_later_work_never_hides_unknown_or_repeated_accounting(appended, mutation):
    _, admission, original, later, _, _ = appended
    current = deepcopy([*original, later])
    if mutation == "duplicate":
        current.append(deepcopy(later))
    elif mutation == "missing":
        current = [
            r for r in current if r["job_id"] != admission["requests"][0]["job_id"]
        ]
    elif mutation == "reserved":
        current[-1]["state"] = "reserved"
    elif mutation == "unknown":
        current[-1]["assessed"] = None
    else:
        admission = deepcopy(admission)
        admission["ledger_before"].append(
            next(r for r in original if r["job_id"] != "original")
        )
    with pytest.raises(ValueError):
        subject.transaction_view(admission, current)


def test_append_receipts_use_native_cost_and_all_actual_files(appended):
    from ingestion.materials_ner import aps_ner_audit as audit

    root, admission, original, later, directory, budget = appended
    before = {p.name: p.read_bytes() for p in directory.glob("*.json")}
    proof = subject.verify_later_charges(root, [later], original, audit, budget, m.pin)
    assert proof[0]["assessed_nanodollars"] == 35000
    assert len(proof[0]["files"]) == 5
    assert {p.name: p.read_bytes() for p in directory.glob("*.json")} == before
    assert subject.transaction_view(admission, entries(root, budget))[1] == [later]


@pytest.mark.parametrize(
    "mutation",
    [
        "account",
        "key",
        "intent",
        "http",
        "usage",
        "fee",
        "reserve",
        "price",
        "reused_id",
        "alias",
    ],
)
def test_appended_returns_and_charges_cannot_be_ignored(appended, mutation):
    from ingestion.materials_ner import aps_ner_audit as audit

    root, _, original, later, directory, budget = appended
    if mutation in {"account", "key"}:
        p = directory / "job.json"
        v = json.loads(p.read_bytes())
        v["account_ref" if mutation == "account" else "key_slot"] = "foreign"
        p.write_bytes(m.canonical(v))
    elif mutation == "intent":
        p = directory / "dispatch-intent.json"
        v = json.loads(p.read_bytes())
        v["job_id"] = "foreign"
        p.write_bytes(m.canonical(v))
    elif mutation == "http":
        p = directory / "http-receipt.json"
        v = json.loads(p.read_bytes())
        v["http_status"] = 429
        p.write_bytes(m.canonical(v))
    elif mutation == "usage":
        p = directory / "provider-response.json"
        v = json.loads(p.read_bytes())
        v["usage"]["output_tokens"] += 1
        p.write_bytes(m.canonical(v))
    elif mutation == "fee":
        later["assessed"] += 1
    elif mutation == "reserve":
        later["reserved"] += 1
    elif mutation == "price":
        v = json.loads(later["config_json"])
        v["output_usd_per_million"] = "1.50"
        later["config_json"] = m.canonical(v).decode()
    elif mutation == "reused_id":
        original = deepcopy(original)
        original[0]["receipt_json"] = json.dumps(dict(response_id="later-response"))
    else:
        p = directory / "provider-response.json"
        target = directory / "renamed-response.json"
        p.rename(target)
        p.symlink_to(target.name)
    with pytest.raises((ValueError, OSError)):
        subject.verify_later_charges(root, [later], original, audit, budget, m.pin)


def test_unknown_native_parser_is_rejected():
    class Changed:
        def replay_new(root, admission, *, allow_partial):
            return []

    with pytest.raises(ValueError, match="native_replay_changed"):
        subject.source_replayer(Changed)


def test_original_queue_guard_and_explicit_snapshot_both_survive_later_progress(paid):
    from aps_ner_continuation import rows

    root, admission, _, _, budget, _ = paid
    old_queue = rows(root)
    view, _ = subject.transaction_view(admission, entries(root, budget))
    with sqlite3.connect(root / "state/campaign/queue.sqlite3") as db:
        db.execute(
            "INSERT INTO papers VALUES(501,'10.1103/later','awaiting_source_review')"
        )
    current = rows(root)
    with pytest.raises(ValueError, match="ner_queue_changed"):
        subject.source_replayer(m)(
            root, admission, allow_partial=False, completed_entries=view
        )
    outcome = subject.source_replayer(m)(
        root,
        admission,
        allow_partial=False,
        completed_entries=view,
        completed_queue=old_queue,
    )
    assert outcome[0]["assessed_nanodollars"] == 35000
    assert rows(root) == current and m.pin(old_queue) == admission["queue_sha256"]


@pytest.fixture
def queue_progress():
    original = [
        dict(
            ordinal=n,
            doi=f"10.1103/paper{n}",
            state="pending",
            batch_id=None,
            packet_path=None,
            details=None,
        )
        for n in range(3)
    ]
    original[0].update(
        state="awaiting_source_review",
        batch_id="old",
        packet_path="old-packet",
        details='{"negative":true}',
    )
    current = deepcopy(original)
    current[1].update(
        state="awaiting_source_review",
        batch_id="new",
        packet_path="new-packet",
        details='{"windows":1}',
    )
    return (
        dict(queue_sha256=m.pin(original)),
        original,
        current,
        {1: deepcopy(current[1])},
    )


def test_historical_queue_hash_and_complete_progress_are_both_required(queue_progress):
    admission, original, current, expected = queue_progress
    before = deepcopy(current)
    assert (
        subject.queue_view(
            admission, current, original_end=1, expected_progress=expected, pin=m.pin
        )
        == original
    )
    assert current == before
    assert (
        subject.queue_view(
            admission, original, original_end=1, expected_progress={}, pin=m.pin
        )
        == original
    )


@pytest.mark.parametrize(
    "ordinal,field",
    [
        (n, k)
        for n in range(3)
        for k in ("ordinal", "doi", "state", "batch_id", "packet_path", "details")
    ],
)
def test_no_protected_proven_or_future_queue_field_can_change(
    queue_progress, ordinal, field
):
    admission, _, current, expected = queue_progress
    current[ordinal][field] = "tampered"
    with pytest.raises(ValueError):
        subject.queue_view(
            admission, current, original_end=1, expected_progress=expected, pin=m.pin
        )


@pytest.mark.parametrize("mutation", ["missing", "hole"])
def test_queue_progress_cannot_omit_or_jump_a_completed_paper(queue_progress, mutation):
    admission, _, current, expected = queue_progress
    expected = {} if mutation == "missing" else {2: expected[1]}
    with pytest.raises(ValueError):
        subject.queue_view(
            admission, current, original_end=1, expected_progress=expected, pin=m.pin
        )
