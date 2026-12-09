"""Exercise crashes between independent filesystem and ledger commits."""

from copy import deepcopy
import importlib.util
import json
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "local_recovery",
    Path(__file__).resolve().parents[1] / "aps_ner_recovery_transaction.py",
)
tx = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tx)


class Crash(RuntimeError):
    pass


class Backend:
    identity = "/private/disposable"

    def __init__(self, crash=None):
        self.events = {}
        self.crash = crash
        self.retire_count = 0
        self.register_count = 0
        self.preflight_count = 0
        self.registered = False
        self.original_receipt = dict(
            state="provider_failed",
            response_sha256="retained",
            negative="keep pressure uncertainty",
        )
        self.current = dict(
            files={"original": "original-hash", "status": "held-hash"},
            queue_sha256="queue",
            active_release="ce79",
            local_originals=["first", "second"],
            other_ledger_sha256="all-other-rows",
            attempt_count=3514,
            assessed_nanodollars=5126117975,
            failed_row=dict(
                job_id=tx.JOB,
                state="provider_hold",
                assessed=2476300,
                reserved=12435750,
                at="unchanged",
                receipt_json=tx.canonical(self.original_receipt),
            ),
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
        else:
            self.events[name] = deepcopy(value)
        self.cut(name)

    def preflight(self):
        self.preflight_count += 1
        tx.require(self.current["failed_row"]["state"] == "provider_hold", "stale_plan")

    def snapshot(self):
        return deepcopy(self.current)

    def existing_retirement(self):
        tx.require(hasattr(self, "proof"), "proof_missing")
        return deepcopy(self.proof), deepcopy(self.ref)

    def retire(self):
        if self.current["failed_row"]["state"] == "provider_hold":
            self.retire_count += 1
            self.proof = dict(
                job_id=tx.JOB,
                original_receipt=self.original_receipt,
                new_provider_requests=0,
                scientific_verdict_accepted=False,
            )
            self.ref = dict(path="proof.json", sha256=tx.digest(self.proof))
            self.current["failed_row"].update(
                state="settled",
                receipt_json=tx.canonical(
                    {
                        **self.original_receipt,
                        "state": "audit_return_quarantined",
                        "prior_validation_receipt": self.original_receipt,
                        "scientific_verdict_accepted": False,
                        "local_reconciliation": self.ref,
                    }
                ),
            )
        self.cut("ledger_committed")
        return self.existing_retirement()

    def register_and_replay(self):
        if not self.registered:
            self.register_count += 1
            self.registered = True
        self.cut("quarantine_committed")
        return {"report_sha256": "isolation"}, dict(
            source_review_complete=False,
            scientific_acceptance=False,
            eligible_for_complete_throughput=False,
        )


@pytest.mark.parametrize(
    "boundary",
    [None, "intent", "ledger_committed", "retired", "quarantine_committed", "complete"],
)
def test_each_crash_boundary_resumes_once_without_dispatch_or_verdict_promotion(
    boundary,
):
    backend = Backend(boundary)
    before = backend.snapshot()
    if boundary:
        with pytest.raises(Crash):
            tx.run_local(backend)
    result = tx.run_local(backend)
    assert tx.run_local(backend) == result
    assert (
        backend.retire_count == backend.register_count == backend.preflight_count == 1
    )
    assert result["provider_calls"] == 0
    assert (
        result["source_review_complete"]
        is result["controller_resumed"]
        is result["scientific_acceptance"]
        is False
    )
    assert result["complete_pipeline_papers_per_hour"] is None
    assert backend.proof["original_receipt"] == json.loads(
        before["failed_row"]["receipt_json"]
    )
    tx.compare_snapshot(before, backend.snapshot(), backend.proof, backend.ref)


@pytest.mark.parametrize(
    "field",
    [
        "files",
        "queue_sha256",
        "active_release",
        "local_originals",
        "other_ledger_sha256",
        "attempt_count",
        "assessed_nanodollars",
    ],
)
def test_drift_after_crash_refuses_further_mutations(field):
    backend = Backend("intent")
    with pytest.raises(Crash):
        tx.run_local(backend)
    backend.current[field] = "changed"
    with pytest.raises(ValueError, match="unrelated_state_or_charge_changed"):
        tx.run_local(backend)
    assert backend.retire_count == backend.register_count == 0


@pytest.mark.parametrize(
    "field,value",
    [
        ("assessed", 9),
        ("reserved", 9),
        ("at", "changed"),
        ("job_id", "foreign"),
        ("state", "unknown"),
    ],
)
def test_known_row_cannot_hide_an_unrelated_transition(field, value):
    backend = Backend("ledger_committed")
    with pytest.raises(Crash):
        tx.run_local(backend)
    backend.current["failed_row"][field] = value
    with pytest.raises(ValueError):
        tx.run_local(backend)
    assert backend.register_count == 0


def test_paid_or_scientifically_accepted_retirement_proof_is_rejected():
    backend = Backend("ledger_committed")
    with pytest.raises(Crash):
        tx.run_local(backend)
    backend.proof["scientific_verdict_accepted"] = True
    with pytest.raises(ValueError, match="retirement_proof_identity"):
        tx.run_local(backend)
    assert backend.register_count == 0


def test_corrupt_intent_is_rejected_before_any_retirement():
    backend = Backend("intent")
    with pytest.raises(Crash):
        tx.run_local(backend)
    backend.events["intent"]["before"]["assessed_nanodollars"] += 1
    with pytest.raises(ValueError, match="journal_identity"):
        tx.run_local(backend)
    assert backend.retire_count == 0


def test_lost_intent_cannot_make_an_already_settled_row_a_new_incident():
    backend = Backend("ledger_committed")
    with pytest.raises(Crash):
        tx.run_local(backend)
    backend.events.clear()
    with pytest.raises(ValueError, match="stale_plan"):
        tx.run_local(backend)


def test_ledger_rollback_after_complete_is_not_silently_repeated():
    backend = Backend()
    before = backend.snapshot()
    tx.run_local(backend)
    backend.current = before
    with pytest.raises(ValueError, match="ledger_rolled_back_after_journal"):
        tx.run_local(backend)
    assert backend.retire_count == 1


def test_corrupt_completion_marker_cannot_be_overwritten():
    backend = Backend()
    tx.run_local(backend)
    backend.events["complete"]["scientific_acceptance"] = True
    with pytest.raises(ValueError, match="existing_event_changed"):
        tx.run_local(backend)


def test_generic_settlement_without_retirement_proof_is_rejected():
    backend = Backend("intent")
    with pytest.raises(Crash):
        tx.run_local(backend)
    backend.current["failed_row"]["state"] = "settled"
    with pytest.raises(ValueError, match="proof_missing"):
        tx.run_local(backend)
    assert backend.retire_count == 0


def quarantine_pair():
    inventory = dict(
        chunks=[
            dict(
                job_id=tx.JOB,
                state="malformed_held",
                row_ids=["a", "b"],
                ledger_row_sha256="before",
                unaccepted_original_records=[
                    dict(verdict="incorrect", rationale="Keep 5% uncertainty.")
                ],
            )
        ],
        summary=dict(
            rows=[
                dict(
                    row_id="a", unresolved_part_states=["malformed_held", "unattempted"]
                ),
                dict(row_id="b", unresolved_part_states=["malformed_held"]),
                dict(row_id="c", unresolved_part_states=["unattempted"]),
            ],
            fully_reviewed_rows=9,
        ),
    )
    old = dict(
        ready_for_registration=False,
        source_inventory=inventory,
        source_inventory_sha256=tx.digest(inventory),
        unresolved_selected_rows=6,
        source_review_complete=False,
    )
    new = deepcopy(old)
    new["ready_for_registration"] = True
    new["source_inventory"]["chunks"][0].update(
        state="retired", ledger_row_sha256="after", retirement_sha256="proof"
    )
    new["source_inventory"]["summary"]["rows"][0]["unresolved_part_states"] = [
        "retired",
        "unattempted",
    ]
    new["source_inventory"]["summary"]["rows"][1]["unresolved_part_states"] = [
        "retired"
    ]
    new["source_inventory_sha256"] = tx.digest(new["source_inventory"])
    return old, new


def test_retirement_changes_part_state_but_preserves_unreviewed_count_and_negative():
    old, new = quarantine_pair()
    retained = deepcopy((old, new))
    tx.compare_quarantine(old, new, "after", "proof")
    assert (old, new) == retained


@pytest.mark.parametrize(
    "fault",
    [
        "negative",
        "unattempted",
        "reviewed_count",
        "unresolved_count",
        "source_complete",
        "row_hash",
        "proof_hash",
        "missing_part_transition",
    ],
)
def test_retirement_cannot_hide_review_or_scope_changes(fault):
    old, new = quarantine_pair()
    inventory = new["source_inventory"]
    chunk = inventory["chunks"][0]
    if fault == "negative":
        chunk["unaccepted_original_records"][0]["verdict"] = "correct"
    elif fault == "unattempted":
        inventory["summary"]["rows"][2]["unresolved_part_states"] = []
    elif fault == "reviewed_count":
        inventory["summary"]["fully_reviewed_rows"] = 15
    elif fault == "unresolved_count":
        new["unresolved_selected_rows"] = 0
    elif fault == "source_complete":
        new["source_review_complete"] = True
    elif fault == "row_hash":
        chunk["ledger_row_sha256"] = "other"
    elif fault == "proof_hash":
        chunk["retirement_sha256"] = "other"
    else:
        inventory["summary"]["rows"][0]["unresolved_part_states"] = [
            "malformed_held",
            "unattempted",
        ]
    new["source_inventory_sha256"] = tx.digest(inventory)
    with pytest.raises(ValueError, match="quarantine_scope_changed"):
        tx.compare_quarantine(old, new, "after", "proof")
