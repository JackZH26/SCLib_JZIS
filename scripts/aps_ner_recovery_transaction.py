"""Journal a finite local recovery; never dispatch, resume, activate or accept.

The caller owns controller.lock and the frozen resource supervisor. The CLI is
read-only: applying this component requires a separately reviewed invocation.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sqlite3

POLICY = "aps-cohort500-local-recovery/1"
PLAN = "e7f91cc5408fba08b38439853ac525d5d376f6941bbf783d6790a42ae0a65bd4"
JOB = "a7ba74b4449aec346b588eb6a3ca392936a9a223c92ef79a76399c5cb4d538fe"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_local_recovery_" + reason)


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def compare_snapshot(before, after, proof=None, proof_ref=None):
    """Only the known row's administrative state/receipt may change."""
    require(set(before) == set(after), "snapshot_shape_changed")
    require(
        {k: v for k, v in before.items() if k != "failed_row"}
        == {k: v for k, v in after.items() if k != "failed_row"},
        "unrelated_state_or_charge_changed",
    )
    old, new = before["failed_row"], after["failed_row"]
    if proof is None:
        require(old == new, "unexpected_attempt_transition")
        return
    require(
        proof["job_id"] == JOB
        and proof["original_receipt"] == json.loads(old["receipt_json"])
        and proof["new_provider_requests"] == 0
        and proof["scientific_verdict_accepted"] is False,
        "retirement_proof_identity",
    )
    receipt = json.loads(old["receipt_json"])
    expected = {
        **receipt,
        "state": "audit_return_quarantined",
        "prior_validation_receipt": receipt,
        "scientific_verdict_accepted": False,
        "local_reconciliation": proof_ref,
    }
    require(
        new == {**old, "state": "settled", "receipt_json": canonical(expected)},
        "retirement_changed_more_than_administrative_receipt",
    )


def run_local(backend):
    """Restart at every boundary without a new request or fabricated verdict.

    Every operation is verified against an immutable baseline. In particular,
    absence of a completion marker never permits an arbitrary settled row.
    """
    intent = backend.read_event("intent")
    if intent is None:
        backend.preflight()
        intent = dict(
            schema=POLICY,
            plan_sha256=PLAN,
            root=backend.identity,
            before=backend.snapshot(),
        )
        intent["sha256"] = digest(intent)
        backend.save_event("intent", intent)
    require(
        set(intent) == {"schema", "plan_sha256", "root", "before", "sha256"}
        and intent["schema"] == POLICY
        and intent["plan_sha256"] == PLAN
        and intent["root"] == backend.identity
        and intent["sha256"]
        == digest({k: v for k, v in intent.items() if k != "sha256"}),
        "journal_identity",
    )
    current = backend.snapshot()
    if current["failed_row"]["state"] == "provider_hold":
        require(
            backend.read_event("retired") is None
            and backend.read_event("complete") is None,
            "ledger_rolled_back_after_journal",
        )
        compare_snapshot(intent["before"], current)
    else:
        # Verify the existing local proof before calling even an idempotent
        # retirement helper; do not treat any settled row as recoverable.
        proof, ref = backend.existing_retirement()
        compare_snapshot(intent["before"], current, proof, ref)
    proof, ref = backend.retire()
    compare_snapshot(intent["before"], backend.snapshot(), proof, ref)
    backend.save_event("retired", dict(intent_sha256=digest(intent), proof=ref))
    pointer, record = backend.register_and_replay()
    require(
        record["source_review_complete"] is False
        and record["scientific_acceptance"] is False
        and record["eligible_for_complete_throughput"] is False,
        "quarantine_is_not_scientific_acceptance",
    )
    compare_snapshot(intent["before"], backend.snapshot(), proof, ref)
    result = dict(
        schema=POLICY,
        intent_sha256=digest(intent),
        retirement=ref,
        incomplete_quarantine=pointer,
        provider_calls=0,
        controller_resumed=False,
        active_release_changed=False,
        source_review_complete=False,
        scientific_acceptance=False,
        complete_pipeline_papers_per_hour=None,
        published=False,
    )
    backend.save_event("complete", result)
    return result


def compare_quarantine(old, current, retired_row_sha256, retirement_sha256):
    """Allow only the known administrative retirement, including part states."""
    expected = deepcopy(old)
    require(expected["ready_for_registration"] is False, "proposal_already_ready")
    expected["ready_for_registration"] = True
    inventory = expected["source_inventory"]
    selected = [c for c in inventory["chunks"] if c["job_id"] == JOB]
    require(
        len(selected) == 1 and selected[0]["state"] == "malformed_held",
        "proposal_incident_changed",
    )
    chunk = selected[0]
    chunk.update(
        state="retired",
        ledger_row_sha256=retired_row_sha256,
        retirement_sha256=retirement_sha256,
    )
    for row in inventory["summary"]["rows"]:
        if row["row_id"] in chunk["row_ids"]:
            row["unresolved_part_states"] = [
                "retired" if s == "malformed_held" else s
                for s in row["unresolved_part_states"]
            ]
    expected["source_inventory_sha256"] = digest(inventory)
    require(current == expected, "quarantine_scope_changed")


class Runtime:
    """Adapter to the already verified frozen retirement/isolation components."""

    def __init__(self, root):
        import importlib.util
        from ingestion.materials_ner import aps_incomplete_quarantine as isolation
        from ingestion.materials_ner import aps_ner_audit as audit
        from ingestion.materials_ner.aps_control import read_object

        spec = importlib.util.spec_from_file_location(
            "bounded_recovery_plan",
            Path(__file__).with_name("aps_ner_cohort500_recovery.py"),
        )
        self.planner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.planner)
        self.root = Path(root).resolve(strict=True)
        self.identity = str(self.root)
        self.isolation, self.audit, self.read = isolation, audit, read_object
        release = Path(audit.__file__).resolve().parents[4]
        require(
            release.name == self.planner.AUDIT_RELEASE, "candidate_runtime_required"
        )
        manifest = release / "manifest.json"
        require(
            hashlib.sha256(manifest.read_bytes()).hexdigest() == release.name,
            "manifest_changed",
        )
        for name, pin in self.read(manifest)["files"].items():
            require(
                hashlib.sha256((release / "site" / name).read_bytes()).hexdigest()
                == pin,
                "frozen_file_changed",
            )
        self.plan = self.read(
            self.root / "reports" / ("aps-cohort500-recovery-plan-" + PLAN + ".json")
        )
        require(digest(self.plan) == PLAN, "plan_changed")
        self.folder = self.root / "state/campaign/local-recovery" / PLAN
        self.review_path = (
            self.root / self.plan["quarantine_proposal"]["review_reference"]
        )
        self.review_ref = self.read(self.review_path)
        self.source = self.read(Path(self.review_ref["audit_input_path"]))
        require(
            digest(self.source) == self.review_ref["audit_input_sha256"],
            "source_input_changed",
        )
        self.policy = self.review_ref["audit_request_policy"]
        pieces = [
            p
            for p in audit.chunks(self.source, self.policy)
            if audit.job_id(self.source, p, policy=self.policy) == JOB
        ]
        require(len(pieces) == 1, "exact_failed_chunk_required")
        self.piece = pieces[0]

    def _safe(self, path):
        require(path.is_relative_to(self.root), "path_outside_root")
        require(
            not any(
                p.is_symlink()
                for p in (path, *path.parents)
                if p.is_relative_to(self.root)
            ),
            "symlink_path",
        )
        return path

    def read_event(self, name):
        path = self._safe(self.folder / (name + ".json"))
        return self.read(path) if path.exists() else None

    def save_event(self, name, value):
        import os
        from ingestion.materials_ner.aps_capacity import capacity_write

        self.supervised()
        path = self._safe(self.folder / (name + ".json"))
        capacity_write(self.root, path, canonical(value).encode())
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def supervised(self):
        import fcntl
        import aps_ner_cohort500 as cohort

        cohort.supervised(self.root)
        with (self.root / "state/campaign/controller.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
            fcntl.flock(lock, fcntl.LOCK_UN)
        raise ValueError("aps_local_recovery_parent_controller_lock_required")

    def snapshot(self):
        import aps_ner_cohort_checkpoint as checkpoint
        from ingestion.materials_ner import aps_local_cache as cache

        with sqlite3.connect(
            (self.root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
        ) as db:
            db.row_factory = sqlite3.Row
            rows = [
                dict(r) for r in db.execute("SELECT * FROM attempts ORDER BY job_id")
            ]
            holds = [dict(r) for r in db.execute("SELECT * FROM campaign_hold")]
        failed = [r for r in rows if r["job_id"] == JOB]
        require(len(failed) == 1 and not holds, "unexpected_ledger_hold")
        require(
            all(
                r["state"] == "settled" and r["assessed"] is not None
                for r in rows
                if r["job_id"] != JOB
            ),
            "other_unsettled_attempt",
        )
        files = {}
        prefixes = [
            "control",
            "state/campaign/complete-reviews",
            "state/campaign/audit-current",
            "state/campaign/cohort500-measurement",
        ]
        paths = [p for prefix in prefixes for p in (self.root / prefix).rglob("*")]
        # The parent supervisor updates this one heartbeat while we run. The
        # controller status, notification, budgets and other receipts stay pinned.
        paths += [
            p
            for p in (self.root / "state/campaign").glob("*.json")
            if p.name != "resources.json"
        ]
        for prefix in ("incomplete-audit-current", "incomplete-audits"):
            folder = self.root / "state/campaign" / prefix
            self._safe(folder)
            for path in folder.rglob("*"):
                relative = path.relative_to(folder)
                if relative.parts[0] not in {
                    self.planner.FAILED_BATCH,
                    self.planner.FAILED_BATCH + ".json",
                }:
                    paths.append(path)
        paths += list((self.root / "ner/campaign/attempts" / JOB).iterdir())
        for path in sorted(set(paths)):
            self._safe(path)
            if path.is_file():
                files[str(path.relative_to(self.root))] = hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()
        _, originals = cache.inventory(self.root)
        software = self.root.parent / "materials-aps-ner-software/current"
        require(
            software.resolve().name == self.planner.ACTIVE_RELEASE,
            "active_release_changed",
        )
        self.planner.require_unattempted(
            self.root,
            {"batch_id": self.planner.FRESH_BATCH},
            rows,
            [r["job_id"] for r in self.plan["fresh_scope"]["requests"]],
        )
        return dict(
            files=files,
            queue_sha256=digest(checkpoint.queue_rows(self.root)),
            active_release=str(software.resolve()),
            local_originals=sorted(originals),
            other_ledger_sha256=digest([r for r in rows if r["job_id"] != JOB]),
            attempt_count=len(rows),
            assessed_nanodollars=sum(r["assessed"] for r in rows),
            failed_row=failed[0],
        )

    def preflight(self):
        require(self.planner.prepare(self.root) == self.plan, "stale_recovery_plan")
        require(
            not self.isolation.pointer_path(
                self.root, self.planner.FAILED_BATCH
            ).exists(),
            "preexisting_quarantine",
        )

    def existing_retirement(self):
        row = self.snapshot()["failed_row"]
        receipt = json.loads(row["receipt_json"])
        ref = receipt.get("local_reconciliation", {})
        require(set(ref) == {"path", "sha256"}, "missing_retirement_reference")
        path = self._safe(Path(ref["path"]))
        require(
            path
            == self.root
            / "reports"
            / ("source-audit-retirement-" + ref["sha256"] + ".json"),
            "retirement_path",
        )
        proof = self.read(path)
        require(digest(proof) == ref["sha256"], "retirement_hash")
        return proof, ref

    def retire(self):
        from ingestion.materials_ner.aps_audit_recovery import (
            quarantine_completed_anchor_error,
        )

        self.supervised()
        proof = quarantine_completed_anchor_error(
            self.root, self.source, self.piece, self.policy
        )
        actual, ref = self.existing_retirement()
        require(actual == proof, "retirement_receipt_mismatch")
        return proof, ref

    def register_and_replay(self):
        self.supervised()
        if self.read_event("complete") is not None:
            require(
                self.isolation.pointer_path(
                    self.root, self.planner.FAILED_BATCH
                ).exists(),
                "completed_quarantine_pointer_missing",
            )
        proposal = self.isolation.build(self.root, self.review_path)
        old = self.plan["quarantine_proposal"]
        # Exactly one malformed return becomes administratively retired. Every
        # original judgment, case, source, fee and incomplete count stays put.
        _, ref = self.existing_retirement()
        compare_quarantine(
            old, proposal, digest(self.snapshot()["failed_row"]), ref["sha256"]
        )
        pointer = self.isolation.register(self.root, self.review_path)
        record = self.isolation.replay_if_present(
            self.root, self.planner.FAILED_BATCH, old["packet_sha256"]
        )
        require(record == proposal, "registered_quarantine_changed")
        return pointer, record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    runtime = Runtime(args.root)
    runtime.preflight()
    snapshot = runtime.snapshot()
    print(
        canonical(
            dict(
                schema=POLICY,
                plan_sha256=PLAN,
                snapshot_sha256=digest(snapshot),
                readonly_preflight_passed=True,
                provider_calls=0,
                recovery_applied=False,
            )
        )
    )
