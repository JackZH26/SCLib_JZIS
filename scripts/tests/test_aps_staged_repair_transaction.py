"""A staged packet cannot change fees, science or unrelated queue/pointer state."""

from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "staged_repair",
    Path(__file__).resolve().parents[1] / "aps_ner_staged_repair_transaction.py",
)
tx = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tx)


class Crash(RuntimeError):
    pass


class Backend:
    identity = "/private/synthetic-fixture"

    def __init__(self, crash=None):
        self.events = {}
        self.crash = crash
        self.created = False
        self.preparations = 0
        self.mutations = []
        self.desired = dict(
            new_packet="staged-packet",
            review_pointer={"sha256": "new-review"},
            scoped_repair_pointer={"sha256": "pending-application"},
            artifact_sha256={"sheet": "full-sheet"},
        )
        self.current = dict(
            protected=dict(
                ledger="same-fee",
                old_audit="old-negative",
                global_repair="old-400",
                controller="held",
                runtime="ce79",
                other_queue="28306-unchanged",
                originals=200,
            ),
            target_queue=dict(
                ordinal=415,
                doi=tx.DOI,
                packet_path="old-packet",
                state="awaiting_source_review",
            ),
            review_pointer={"sha256": "old-review"},
            scoped_repair_pointer=None,
        )

    def cut(self, point):
        if self.crash == point:
            self.crash = None
            raise Crash(point)

    def read_event(self, name):
        return deepcopy(self.events.get(name))

    def save_event(self, name, value):
        if name in self.events:
            tx.require(self.events[name] == value, "existing_event_changed")
        self.events[name] = deepcopy(value)
        self.cut(name)

    def prepare(self):
        self.preparations += 1
        tx.require(
            self.current["target_queue"]["packet_path"] == "old-packet"
            and self.current["scoped_repair_pointer"] is None,
            "not_original_state",
        )
        return deepcopy(self.desired)

    def validate(self, intent):
        tx.require(intent["desired"] == self.desired, "desired_changed")

    def snapshot(self):
        return deepcopy(self.current)

    def materialize(self, intent, *, allow_create):
        tx.require(self.created or allow_create, "prepared_artifact_missing")
        self.created = True
        self.cut("artifacts")

    def transition(self, name, before, after):
        tx.require(self.current == before, "compare_and_swap")
        self.current = deepcopy(after)
        self.mutations.append(name)
        self.cut(name + "_committed")


@pytest.mark.parametrize(
    "boundary",
    [
        None,
        "intent",
        "artifacts",
        "prepared",
        "queue_committed",
        "queue",
        "review_committed",
        "review",
        "scoped_repair_committed",
        "scoped_repair",
        "complete",
    ],
)
def test_every_commit_boundary_resumes_without_recompile_or_duplicate_application(
    boundary,
):
    backend = Backend(boundary)
    before = backend.snapshot()
    if boundary:
        with pytest.raises(Crash):
            tx.run_local(backend)
    result = tx.run_local(backend)
    assert tx.run_local(backend) == result
    assert backend.preparations == 1
    assert backend.mutations == ["queue", "review", "scoped_repair"]
    assert backend.current == tx.states(before, backend.desired)[3]
    assert backend.current["protected"] == before["protected"]
    assert result["provider_calls"] == 0
    assert (
        result["controller_resumed"]
        is result["active_release_changed"]
        is result["scientific_acceptance"]
        is False
    )


@pytest.mark.parametrize(
    "field",
    [
        "ledger",
        "old_audit",
        "global_repair",
        "controller",
        "runtime",
        "other_queue",
        "originals",
    ],
)
def test_unrelated_drift_stops_before_further_writes(field):
    backend = Backend("queue_committed")
    with pytest.raises(Crash):
        tx.run_local(backend)
    backend.current["protected"][field] = "changed"
    with pytest.raises(ValueError):
        tx.run_local(backend)
    assert backend.mutations == ["queue"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("doi", "foreign"),
        ("state", "accepted"),
        ("ordinal", 416),
        ("packet_path", "unreviewed-packet"),
    ],
)
def test_target_row_can_only_change_its_exact_packet_pointer(field, value):
    backend = Backend("intent")
    with pytest.raises(Crash):
        tx.run_local(backend)
    backend.current["target_queue"][field] = value
    with pytest.raises(ValueError):
        tx.run_local(backend)
    assert backend.mutations == []


@pytest.mark.parametrize(
    "event", ["intent", "prepared", "queue", "review", "scoped_repair"]
)
def test_completed_application_cannot_silently_repair_a_missing_journal(event):
    backend = Backend()
    tx.run_local(backend)
    del backend.events[event]
    with pytest.raises(ValueError):
        tx.run_local(backend)


@pytest.mark.parametrize(
    "event", ["intent", "prepared", "queue", "review", "scoped_repair", "complete"]
)
def test_corrupt_journal_is_rejected(event):
    backend = Backend()
    tx.run_local(backend)
    backend.events[event]["changed"] = True
    with pytest.raises(ValueError):
        tx.run_local(backend)


def test_prepared_artifacts_cannot_be_recreated_after_marker():
    backend = Backend("prepared")
    with pytest.raises(Crash):
        tx.run_local(backend)
    backend.created = False
    with pytest.raises(ValueError, match="prepared_artifact_missing"):
        tx.run_local(backend)
    assert backend.mutations == []


@pytest.mark.parametrize(
    "after", ["intent", "queue", "review", "scoped_repair", "complete"]
)
def test_rolled_back_active_state_cannot_follow_a_later_commit_marker(after):
    backend = Backend(after)
    original = backend.snapshot()
    with pytest.raises(Crash):
        tx.run_local(backend)
    if after == "intent":
        backend.current["scoped_repair_pointer"] = backend.desired[
            "scoped_repair_pointer"
        ]
    else:
        backend.current = original
    with pytest.raises(ValueError):
        tx.run_local(backend)


def test_scoped_pending_proof_cannot_be_substituted_by_scientific_acceptance():
    backend = Backend("prepared")
    with pytest.raises(Crash):
        tx.run_local(backend)
    backend.desired["scoped_repair_pointer"] = {"accepted": True}
    with pytest.raises(ValueError, match="desired_changed"):
        tx.run_local(backend)
