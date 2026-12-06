"""Apply one already verified VP packet without recompilation or paid requests.

The controller stays held. Old audit pointers and the prior global repair receipt
stay intact. The CLI only prepares a plan; a guarded caller executes the journal.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import sqlite3

POLICY = "aps-staged-repair-application/1"
STAGE = "2e570922f7beb221b65996d0b1c93d342feb1381372a56732f8e21c7983d6f61"
CANDIDATE = "1ac1793e99d982cc6948689fcbd9607d880a59afcf243880217a6a0e873e51d9"
ACTIVE = "ce799db48b3c3964458bb3bbd60ca1f04d469d953b6cd4b1b2711ab664ec0545"
BATCH = "2f478ad9f2f1d4eb5dc02d8a24a2db703cdc0ac017fe646824f43920d44afe3a"
DOI = "10.1103/9xpr-52xx"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_staged_repair_" + reason)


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


def states(before, desired):
    """The only permitted active changes, in their crash-recoverable order."""
    values = [deepcopy(before)]
    changes = [
        (
            "target_queue",
            {**before["target_queue"], "packet_path": desired["new_packet"]},
        ),
        ("review_pointer", desired["review_pointer"]),
        ("scoped_repair_pointer", desired["scoped_repair_pointer"]),
    ]
    for key, value in changes:
        next_state = deepcopy(values[-1])
        next_state[key] = value
        values.append(next_state)
    require(len({digest(v) for v in values}) == 4, "transition_not_distinct")
    return values


def run_local(backend):
    intent = backend.read_event("intent")
    if intent is None:
        require(
            all(
                backend.read_event(name) is None
                for name in ("prepared", "queue", "review", "scoped_repair", "complete")
            ),
            "intent_missing",
        )
        desired = backend.prepare()
        before = backend.snapshot()
        intent = dict(
            schema=POLICY,
            stage_sha256=STAGE,
            root=backend.identity,
            desired=desired,
            before=before,
        )
        intent["sha256"] = digest(intent)
        backend.save_event("intent", intent)
    require(
        set(intent) == {"schema", "stage_sha256", "root", "desired", "before", "sha256"}
        and intent["schema"] == POLICY
        and intent["stage_sha256"] == STAGE
        and intent["root"] == backend.identity
        and intent["sha256"]
        == digest({k: v for k, v in intent.items() if k != "sha256"}),
        "journal_identity",
    )
    backend.validate(intent)
    allowed = states(intent["before"], intent["desired"])
    names = ("queue", "review", "scoped_repair")
    markers = [backend.read_event(name) for name in names]
    count = sum(m is not None for m in markers)
    require(
        all(m is not None for m in markers[:count])
        and all(m is None for m in markers[count:]),
        "journal_gap",
    )
    current = backend.snapshot()
    require(current in allowed, "unrelated_or_out_of_order_state_change")
    index = allowed.index(current)
    require(index in {count, count + 1}, "rollback_or_unjournaled_transition")
    require(
        backend.read_event("complete") is None or (count == 3 and index == 3),
        "completed_journal_or_state_rolled_back",
    )
    prepared = dict(
        intent_sha256=digest(intent),
        artifact_sha256=intent["desired"]["artifact_sha256"],
    )
    old_prepared = backend.read_event("prepared")
    require(
        index == 0 or old_prepared is not None,
        "active_change_without_prepared_artifacts",
    )
    require(old_prepared is None or old_prepared == prepared, "prepared_marker_changed")
    backend.materialize(intent, allow_create=old_prepared is None)
    backend.save_event("prepared", prepared)
    for step, name in enumerate(names, 1):
        marker = dict(intent_sha256=digest(intent), state_sha256=digest(allowed[step]))
        old = backend.read_event(name)
        require(old is None or old == marker, "step_marker_changed")
        current = backend.snapshot()
        require(current in allowed, "unrelated_or_out_of_order_state_change")
        index = allowed.index(current)
        if old is None:
            require(index in {step - 1, step}, "unrecorded_prior_transition")
            if index == step - 1:
                backend.transition(name, allowed[step - 1], allowed[step])
            require(
                backend.snapshot() == allowed[step],
                "transition_changed_unrelated_state",
            )
            backend.save_event(name, marker)
        else:
            require(index >= step, "state_rolled_back")
    require(backend.snapshot() == allowed[3], "final_state_changed")
    result = dict(
        schema=POLICY,
        intent_sha256=digest(intent),
        application=intent["desired"]["scoped_repair_pointer"],
        review=intent["desired"]["review_pointer"],
        provider_calls=0,
        controller_resumed=False,
        active_release_changed=False,
        old_audit_preserved=True,
        source_review_complete=False,
        scientific_acceptance=False,
        published=False,
    )
    old = backend.read_event("complete")
    require(old is None or old == result, "complete_marker_changed")
    backend.save_event("complete", result)
    return result


class Runtime:
    def __init__(self, root):
        from ingestion.materials_ner import aps_case_audit_v2 as v2
        from ingestion.materials_ner.aps_control import read_object

        self.root = Path(root).resolve(strict=True)
        self.identity = str(self.root)
        self.v2, self.read = v2, read_object
        self.folder = self.root / "state/campaign/staged-repair-applications" / STAGE
        release = Path(v2.__file__).resolve().parents[4]
        require(release.name == CANDIDATE, "candidate_required")
        raw = (release / "manifest.json").read_bytes()
        require(
            hashlib.sha256(raw).hexdigest() == CANDIDATE, "candidate_manifest_changed"
        )
        for name, pin in json.loads(raw)["files"].items():
            require(
                hashlib.sha256((release / "site" / name).read_bytes()).hexdigest()
                == pin,
                "candidate_file_changed",
            )
        self.stage = self.read(
            self.root / "reports" / f"aps-vp-repair-staging-{STAGE}.json"
        )
        require(
            digest(self.stage) == STAGE and self.stage["root"] == self.identity,
            "stage_changed",
        )
        self.stage_folder = self.root / self.stage["stage_directory"]
        self.review_pointer_path = (
            self.root / "state/campaign/review-current" / f"{BATCH}.json"
        )
        self.scoped_pointer_path = (
            self.root / "state/campaign/staged-repair-current" / f"{BATCH}.json"
        )
        self.artifacts = None

    def safe(self, path):
        path = Path(path)
        require(
            path.is_relative_to(self.root) and ".." not in path.parts, "outside_archive"
        )
        require(
            not any(
                p.is_symlink()
                for p in (path, *path.parents)
                if p.is_relative_to(self.root)
            ),
            "symlink_path",
        )
        return path

    def supervised(self):
        import fcntl
        from aps_ner_cohort500 import supervised

        supervised(self.root)
        with (self.root / "state/campaign/controller.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
            fcntl.flock(lock, fcntl.LOCK_UN)
        raise ValueError("aps_staged_repair_parent_controller_lock_required")

    def queue_path(self):
        return self.safe(self.root / "state/campaign/queue.sqlite3")

    def queue_rows(self):
        with sqlite3.connect(self.queue_path().as_uri() + "?mode=ro", uri=True) as db:
            db.row_factory = sqlite3.Row
            return [
                dict(r) for r in db.execute("SELECT * FROM papers ORDER BY ordinal")
            ]

    def pointer(self, path):
        path = self.safe(path)
        return self.read(path) if path.exists() else None

    def snapshot(self):
        from ingestion.materials_ner import aps_local_cache as cache

        rows = self.queue_rows()
        target = [r for r in rows if r["doi"] == DOI]
        require(len(target) == 1, "target_queue_missing")
        budget_path = self.safe(self.root / "ner/campaign/budget.sqlite3")
        with sqlite3.connect(budget_path.as_uri() + "?mode=ro", uri=True) as db:
            db.row_factory = sqlite3.Row
            ledger = [
                dict(r) for r in db.execute("SELECT * FROM attempts ORDER BY job_id")
            ]
            holds = [dict(r) for r in db.execute("SELECT * FROM campaign_hold")]
        require(
            len(ledger) == 3514
            and not holds
            and all(
                r["state"] == "settled" and r["assessed"] is not None for r in ledger
            )
            and sum(r["assessed"] for r in ledger) == 5126117975,
            "ledger_changed",
        )
        paths = list((self.root / "state/campaign").glob("*.json"))
        for prefix in (
            "control",
            "state/campaign/review-current",
            "state/campaign/audit-current",
            "state/campaign/complete-reviews",
            "state/campaign/incomplete-audit-current",
            "state/campaign/incomplete-audits",
            "state/campaign/cohort500-measurement",
        ):
            paths.extend((self.root / prefix).rglob("*"))
        files = {}
        for path in sorted(set(paths)):
            if path.name == "resources.json" or path == self.review_pointer_path:
                continue
            self.safe(path)
            if path.is_file():
                files[str(path.relative_to(self.root))] = hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()
        status = self.read(self.root / "state/campaign/status.json")
        require(
            status.get("state") == "held"
            and status.get("reason")
            == "source_audit_failed:campaign-1796578862795751000-audit.log",
            "controller_changed",
        )
        active = (self.root.parent / "materials-aps-ner-software/current").resolve()
        require(active.name == ACTIVE, "active_runtime_changed")
        _, originals = cache.inventory(self.root)
        require(len(originals) <= 200, "original_capacity")
        return dict(
            protected=dict(
                files=files,
                other_queue_sha256=digest([r for r in rows if r["doi"] != DOI]),
                ledger_sha256=digest(ledger),
                active_release=str(active),
                originals=sorted(originals),
            ),
            target_queue=target[0],
            review_pointer=self.pointer(self.review_pointer_path),
            scoped_repair_pointer=self.pointer(self.scoped_pointer_path),
        )

    def sources(self):
        """Select the existing ce79 capsule explicitly; never call build_packet."""
        from ingestion.materials_ner import aps_candidate_repair as repair
        from ingestion.materials_ner import aps_retained_quarantine as retained

        self.supervised()
        artifacts = {
            name: self.read(self.safe(self.stage_folder / name))
            for name in self.stage["artifact_sha256"]
        }
        require(
            {name: digest(v) for name, v in artifacts.items()}
            == self.stage["artifact_sha256"],
            "staged_artifacts_changed",
        )
        sheet = artifacts["sheet.json"]
        packet_path = self.safe(self.root / self.stage["staged_packet_path"])
        packet = self.read(packet_path)
        require(
            digest(packet) == self.stage["staged_packet_sha256"]
            and packet["offline_repair"] == self.stage["repair_capsule_sha256"],
            "staged_packet_changed",
        )
        repair.verify_packet(self.root, self.root / "ner/campaign", packet_path, packet)
        rows = [r for r in self.queue_rows() if r["batch_id"] == BATCH]
        require(
            len(rows) == 20
            and [r["ordinal"] for r in rows] == list(range(400, 420))
            and all(r["state"] == "awaiting_source_review" for r in rows),
            "batch_scope_changed",
        )
        selected = {r["doi"]: digest(self.read(Path(r["packet_path"]))) for r in rows}
        selected[DOI] = digest(packet)
        rebuilt = self.v2.aps_review._sheet(self.root, BATCH, selected, None, None, 4)
        old = self.pointer(self.root / "state/campaign/audit-current" / f"{BATCH}.json")
        require(old == self.stage["old_audit"], "old_audit_changed")
        inherited = retained.capture(self.root, rebuilt, prior_reference=old)
        if inherited:
            rebuilt = self.v2.aps_review._sheet(
                self.root, BATCH, selected, None, None, 4, inherited
            )
        require(
            rebuilt == sheet
            and sheet["sampling"]["limit"] is None
            and not sheet["synthetic_only"],
            "full_sheet_changed",
        )
        source = self.v2.aps_review._audit_input(self.root, sheet, digest(sheet))
        require(source == artifacts["source-audit-input.json"], "source_changed")
        plan = artifacts["case-reuse-plan.json"]
        reused = self.v2.reuse.verify(self.root, sheet, plan)
        require(
            len(reused) == 6
            and all(
                r["verdict"] == "correct" and r["source_checked"] is True
                for r in reused.values()
            ),
            "prior_six_cases_changed",
        )
        fresh = self.v2.reuse.fresh_input(source, plan)
        require(
            fresh == artifacts["fresh-input.json"] and len(fresh["cases"]) == 3,
            "fresh_scope_changed",
        )
        pieces = self.v2.preflight_attempts(self.root, fresh)
        require(
            len(pieces) == 1
            and self.v2.audit.job_id(fresh, pieces[0], policy=self.v2.audit.ROW_POLICY)
            == "f4b3f0e572999ea15d58a29001c47cabb43b88c432027640a8d44983605df290",
            "fresh_request_changed",
        )
        # This application is only for the already priced, still unattempted scope.
        require(
            not (
                self.root
                / "ner/campaign/attempts"
                / "f4b3f0e572999ea15d58a29001c47cabb43b88c432027640a8d44983605df290"
            ).exists(),
            "fresh_request_already_attempted",
        )
        folder = self.root / "reviews" / BATCH / digest(sheet)
        template = dict(
            schema="aps-source-review/2",
            sheet_sha256=digest(sheet),
            reviewer="",
            reviewer_kind=None,
            reviewer_provenance=None,
            batch_disposition=None,
            extra_quarantines=[],
            records=[
                dict(
                    row_id=rid,
                    verdict=None,
                    disposition=None,
                    source_checked=False,
                    checked_evidence_ids=[],
                    rationale="",
                )
                for rid in sheet["sample_row_ids"]
            ],
        )
        ref = dict(
            state="awaiting_source_review",
            sheet_sha256=digest(sheet),
            sheet_path=str(folder / "sheet.json"),
            decision_template=str(folder / "decision-template-v2.json"),
            audit_input_path=str(folder / "source-audit-input.json"),
            audit_input_sha256=digest(source),
            eligible=sum(
                r["status"] == "eligible_for_source_audit" for r in sheet["rows"]
            ),
            sample_size=len(sheet["sample_row_ids"]),
            coverage=sheet["coverage"],
            synthetic_only=False,
            scientific_acceptance=False,
            published=False,
            audit_context_version=4,
            audit_request_policy=self.v2.POLICY,
        )
        ref_path = (
            self.root / "state/campaign/reviews" / BATCH / (digest(sheet) + ".json")
        )
        pointer = dict(report_path=str(ref_path), report_sha256=digest(ref))
        application = dict(
            schema=POLICY,
            stage_sha256=STAGE,
            plan_sha256=self.stage["plan_sha256"],
            candidate_runtime=CANDIDATE,
            original_audit=old,
            packets=[
                dict(
                    doi=DOI,
                    batch_id=BATCH,
                    old_packet=str(self.root / self.stage["original_packet_path"]),
                    new_packet=str(packet_path),
                    repair_id=packet["offline_repair"],
                )
            ],
            reviews={BATCH: ref},
            reused_cases=6,
            fresh_cases=3,
            provider_calls=0,
            controller_resumed=False,
            scientific_acceptance=False,
            published=False,
            next_step="independent_source_audit_required",
        )
        application_path = (
            self.root / "repairs/staged-applications" / (digest(application) + ".json")
        )
        self.artifacts = {
            str(path.relative_to(self.root)): value
            for path, value in [
                (folder / "sheet.json", sheet),
                (folder / "source-audit-input.json", source),
                (folder / "decision-template-v2.json", template),
                (folder / "case-reuse-plan.json", plan),
                (ref_path, ref),
                (application_path, application),
            ]
        }
        return dict(
            new_packet=str(packet_path),
            review_pointer=pointer,
            scoped_repair_pointer=dict(
                report_path=str(application_path), report_sha256=digest(application)
            ),
            artifact_sha256={p: digest(v) for p, v in self.artifacts.items()},
        )

    def prepare(self):
        before = self.snapshot()
        require(
            before["target_queue"]["ordinal"] == 415
            and before["target_queue"]["batch_id"] == BATCH
            and before["target_queue"]["packet_path"]
            == str(self.root / self.stage["original_packet_path"])
            and before["review_pointer"] is not None
            and before["scoped_repair_pointer"] is None,
            "not_original_state",
        )
        desired = self.sources()
        require(self.snapshot() == before, "source_replay_changed_active_state")
        return desired

    def validate(self, intent):
        desired = self.sources()
        require(desired == intent["desired"], "desired_artifacts_changed")
        require(
            intent["before"]["target_queue"]["packet_path"]
            == str(self.root / self.stage["original_packet_path"])
            and intent["before"]["scoped_repair_pointer"] is None,
            "baseline_changed",
        )

    def artifact_path(self, relative):
        return self.safe(self.root / relative)

    def materialize(self, intent, *, allow_create):
        from ingestion.materials_ner.aps_capacity import capacity_write

        require(self.artifacts is not None, "source_replay_required")
        for relative, value in self.artifacts.items():
            require(
                digest(value) == intent["desired"]["artifact_sha256"][relative],
                "artifact_binding_changed",
            )
            path = self.artifact_path(relative)
            if path.exists():
                require(
                    path.read_bytes() == canonical(value).encode(), "artifact_changed"
                )
            else:
                require(allow_create, "prepared_artifact_missing")
                self.supervised()
                capacity_write(self.root, path, canonical(value).encode())
                self.sync(path.parent)

    @staticmethod
    def sync(folder):
        fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def read_event(self, name):
        path = self.safe(self.folder / (name + ".json"))
        return self.read(path) if path.exists() else None

    def save_event(self, name, value):
        from ingestion.materials_ner.aps_capacity import capacity_write

        self.supervised()
        path = self.safe(self.folder / (name + ".json"))
        capacity_write(self.root, path, canonical(value).encode())
        self.sync(path.parent)

    def write_pointer(self, path, old, new):
        from ingestion.materials_ner.aps_resources import write_state

        require(self.pointer(path) == old, "pointer_compare_and_swap_failed")
        write_state(self.safe(path), new)
        self.sync(path.parent)

    def transition(self, name, before, after):
        self.supervised()
        require(self.snapshot() == before, "state_changed_before_commit")
        if name == "queue":
            with sqlite3.connect(self.queue_path(), isolation_level=None) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA synchronous=FULL")
                db.execute("BEGIN IMMEDIATE")
                current = db.execute(
                    "SELECT * FROM papers WHERE ordinal=415"
                ).fetchone()
                require(
                    current is not None and dict(current) == before["target_queue"],
                    "queue_compare_and_swap_failed",
                )
                db.execute(
                    "UPDATE papers SET packet_path=? WHERE ordinal=415",
                    (after["target_queue"]["packet_path"],),
                )
                db.commit()
        elif name == "review":
            self.write_pointer(
                self.review_pointer_path,
                before["review_pointer"],
                after["review_pointer"],
            )
        elif name == "scoped_repair":
            self.write_pointer(
                self.scoped_pointer_path,
                before["scoped_repair_pointer"],
                after["scoped_repair_pointer"],
            )
        else:
            raise ValueError("aps_staged_repair_unknown_transition")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    backend = Runtime(parser.parse_args().root)
    desired = backend.prepare()
    print(
        canonical(
            dict(
                schema=POLICY,
                stage_sha256=STAGE,
                desired=desired,
                before_sha256=digest(backend.snapshot()),
                provider_calls=0,
                application_performed=False,
            )
        )
    )
