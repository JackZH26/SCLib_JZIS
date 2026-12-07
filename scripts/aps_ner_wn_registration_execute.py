"""One-shot, zero-provider registration of the fixed complete WN source review.

The old partial resolution never changes. A new complete-review successor is
registered before the single queue pointer and runtime pointer may move.
"""

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import time

import aps_ner_wn_registration_prepare as prepared
import aps_ner_prepare_wn_successor_release as builder

POLICY = "aps-wn-zero-provider-registration-transaction/1"
BATCH, DOI, digest = prepared.BATCH, prepared.DOI, prepared.digest


def require(ok, reason):
    if not ok:
        raise ValueError("aps_wn_registration_executor_" + reason)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def sync(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def snapshot(root):
    result = prepared.protected_snapshot(root)
    for prefix in ("state/campaign/complete-review-successions",
                   "state/campaign/complete-review-successor-current",
                   "state/campaign/partial-audit-transactions",
                   "state/campaign/wn-registration-transactions"):
        directory = root / prefix
        require(not directory.is_symlink(), "history_symlink")
        for path in directory.rglob("*"):
            require(not path.is_symlink(), "history_symlink")
            if path.is_file():
                result["files"][str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def install_queue(root, before, replacement):
    plan = prepared.queue_plan(before, replacement["after"]["packet_path"])
    require(plan == replacement, "queue_plan_changed")
    expected = [replacement["after"] if r["doi"] == DOI else r for r in before]
    path = root / "state/campaign/queue.sqlite3"
    require(path.resolve(strict=True) == path, "queue_path")
    with sqlite3.connect(path, isolation_level=None) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        try:
            actual = [dict(r) for r in db.execute("SELECT * FROM papers ORDER BY ordinal")]
            require(actual == before, "queue_compare_and_swap")
            changed = db.execute("UPDATE papers SET packet_path=? WHERE ordinal=? AND doi=? AND packet_path=?",
                                 (replacement["after"]["packet_path"], 477, DOI,
                                  replacement["before"]["packet_path"]))
            require(changed.rowcount == 1, "single_queue_update")
            actual = [dict(r) for r in db.execute("SELECT * FROM papers ORDER BY ordinal")]
            require(actual == expected, "queue_transaction_readback")
            db.commit()
        except BaseException:
            if db.in_transaction:
                db.rollback()
            raise
    require(prepared.rows(root, "state/campaign/queue.sqlite3", "papers", "ordinal") == expected,
            "queue_new_session_readback")


class Runtime:
    def __init__(self, root):
        from aps_ner_vp_repair_stage import require_guard, runtime_pin
        from ingestion.materials_ner import aps_control, aps_resources, aps_review, aps_wn_review_successor

        self.root = Path(root).resolve(strict=True)
        require_guard(self.root)
        self.control, self.resources = aps_control, aps_resources
        self.review, self.successor = aps_review, aps_wn_review_successor
        self.release = Path(aps_wn_review_successor.__file__).resolve().parents[4]
        runtime_pin(self.release.name)
        self.folder = self.root / "state/campaign/wn-registration-transactions" / self.successor.SHEET
        require(not self.folder.exists() and not self.folder.is_symlink(), "intent_already_exists_no_reentry")
        self.before = snapshot(self.root)
        self.ledger = prepared.rows(self.root, "ner/campaign/budget.sqlite3", "attempts", "job_id")
        self.created, self.mutable = {}, {}
        self.activated = self.installed = False
        self.stage, self.values = prepared.native.load_stage(self.root)
        self.replacement = prepared.queue_plan(self.before["queue"], str(self.root / self.stage["packet_path"]))
        self.review_folder = self.root / "reviews" / BATCH / self.successor.SHEET
        require(not self.review_folder.exists(), "final_scope_already_started")

    def remember(self, path, value=None):
        path = Path(path)
        require(path.is_relative_to(self.root) and path.resolve(strict=True) == path, "written_path")
        if value is not None:
            require(self.control.read_object(path) == value, "written_value")
        relative = str(path.relative_to(self.root))
        allowed = {"state/campaign/status.json", "state/campaign/notification-pending.json",
                   f"state/campaign/review-current/{BATCH}.json", f"state/campaign/audit-current/{BATCH}.json"}
        pin = hashlib.sha256(path.read_bytes()).hexdigest()
        if relative in self.before["files"]:
            require(relative in allowed, "immutable_history_write")
            self.mutable[relative] = pin
        else:
            self.created[relative] = pin

    def append(self, path, value):
        from ingestion.materials_ner.contract import canonical

        self.control.put_once(path, canonical(value).encode())
        self.remember(path, value)

    def write_state(self, relative, value):
        require(relative in {"state/campaign/status.json", "state/campaign/notification-pending.json",
                             f"state/campaign/review-current/{BATCH}.json", f"state/campaign/audit-current/{BATCH}.json"},
                "mutable_scope")
        path = self.root / relative
        self.resources.write_state(path, value)
        sync(path.parent)
        self.remember(path, value)

    def event(self, name, value):
        require(name in {"intent", "registered", "activated", "applied", "verified", "complete", "failed"}, "event_scope")
        if name == "intent":
            require(not self.folder.exists(), "intent_already_exists_no_reentry")
            self.folder.mkdir(parents=True, mode=0o700, exist_ok=False)
            sync(self.folder.parent)
        else:
            require((self.folder / "intent.json").is_file(), "missing_intent")
        self.append(self.folder / (name + ".json"), value)
        sync(self.folder)

    def preserved(self):
        now = snapshot(self.root)
        require(now["files"] == {**self.before["files"], **self.mutable, **self.created}, "protected_history_changed")
        require(now["cache"] == self.before["cache"], "cache_changed")
        expected_queue = [self.replacement["after"] if self.installed and r["doi"] == DOI else r for r in self.before["queue"]]
        require(now["queue"] == expected_queue, "queue_changed")
        old_rows, new_rows = self.before["fingerprint"]["rows"], now["fingerprint"]["rows"]
        require({k: v for k, v in old_rows.items() if "queue" not in k}
                == {k: v for k, v in new_rows.items() if "queue" not in k}, "ledger_or_holds_changed")
        expected = self.release.name if self.activated else builder.ACTIVE
        require(Path(now["fingerprint"]["active_release"]).name == expected, "active_runtime_changed")
        return now

    def preflight(self):
        import aps_ner_campaign as campaign
        import aps_ner_source_compatibility as common
        from aps_ner_around_source_compatibility import check_imports
        from ingestion.materials_ner import aps_wn_scoped_case_audit as scoped
        from ingestion.materials_ner.aps_local_cache import inventory
        from ingestion.materials_ner.aps_wn_reviewed_overlay import compiler_identity

        self.preserved()
        status = self.before["fingerprint"]["status"]
        require(status["state"] == "awaiting_scientific_and_coverage_acceptance" and status["phase_papers"] == 500,
                "production_state")
        self.control.check_scope(self.root, "model")
        cfg = campaign.policy(self.root)
        require(cfg["key_slot"] == "key-03" and cfg["phase_papers"] == 500, "authorized_profile_scope")
        budget = prepared.zero_budget(self.ledger, self.control.read_object(self.root / "control/campaign-budget.json"),
                                      datetime.now(timezone.utc))
        with sqlite3.connect((self.root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
            require(db.execute("SELECT count(*) FROM campaign_hold").fetchone()[0] == 0, "campaign_hold")
        free, count = shutil.disk_usage(self.root).free, len(inventory(self.root)[1])
        require(free >= 100 * 1024**3 and count <= 200, "local_capacity")
        parent = self.release.parent / builder.PARENT
        parent_manifest = json.loads(common.manifest(parent))
        manifest = json.loads(common.manifest(self.release))
        content = {name: (parent / "site" / name).read_bytes() for name in parent_manifest["files"]}
        expected = builder.transform(content, (Path(builder.__file__).parents[1] / builder.MODULE).read_bytes())
        require(manifest == {**parent_manifest, "files": {k: hashlib.sha256(v).hexdigest() for k, v in sorted(expected.items())}},
                "exact_frozen_transform")
        compiler = compiler_identity()
        for name, pin in compiler.items():
            relative = name if name.startswith("scripts/") else "ingestion/ingestion/materials_ner/" + name
            require(parent_manifest["files"][relative] == manifest["files"][relative] == pin,
                    "science_compiler_identity_changed")
        sheet, source = self.values["sheet"], self.values["source-audit-input"]
        require(self.review._sheet(self.root, BATCH, prepared.selectors(sheet), sheet["coverage"], None, 4) == sheet
                and self.review._audit_input(self.root, sheet, digest(sheet)) == source, "real_source_replay")
        response = scoped.compose(self.root, sheet)
        decision = prepared.decision(response, source)
        require(response == self.values["scoped-review-manifest"] and decision == self.values["staged-decision"],
                "reconstructed_scientific_input")
        kind, provenance = self.review._reviewer(self.root, self.root / self.stage["stage_path"], sheet, decision)
        require(kind == "model_assisted" and provenance == self.values["verified-reviewer-provenance"], "independent_reviewer")
        # Exercise the actual native source worker under this new manifest. Its
        # unchanged parent proof is not used as a substitute for this execution.
        verified = prepared.native.child(self.root, self.release, common.WORKER, [str(self.root), common.STAGE])
        require(hashlib.sha256(common.WORKER.read_bytes()).hexdigest()
                == "fb24b5927c9499185b1c6a5047a909bfa6a5f033b3635ed03f5af756c05da24e", "native_worker_identity")
        check_imports(verified["imported_source_files"], manifest)
        semantic = {k: v for k, v in verified.items() if k != "imported_source_files"}
        require(digest(semantic) == prepared.native.TA_SEMANTIC and len(verified["rows"]) == 2,
                "actual_native_source_semantics")
        self.preserved()
        plan = dict(schema=POLICY, at=stamp(), admitted_epoch=time.time(), candidate_release=self.release.name,
                    active_release=builder.ACTIVE, executor_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                    prepared_module_sha256=hashlib.sha256(Path(prepared.__file__).read_bytes()).hexdigest(),
                    snapshot_sha256=digest(self.before), queue_replacement=self.replacement, budget=budget,
                    sheet_sha256=digest(sheet), response_sha256=digest(response), decision_sha256=digest(decision),
                    reviewer_provenance_sha256=digest(provenance), science_compiler_identity=compiler,
                    native_source_sha256=digest(semantic), native_imported_files=verified["imported_source_files"],
                    native_worker_sha256=hashlib.sha256(common.WORKER.read_bytes()).hexdigest(),
                    new_provider_calls=0, new_independent_votes=0, local_paper_count=count, mac_free_bytes=free,
                    sql_connections=0, sql_capsule_admission=False, scientific_acceptance=False, published=False)
        # Private admission evidence is outside mutable production state.
        directory = self.root / "reports/wn-registration-admission" / digest(plan)
        for name, value in (("plan", plan), ("protected-snapshot", self.before), ("native-source", verified)):
            self.control.put_once(directory / (name + ".json"), self.control.encoded(value))
        self.response, self.decision = response, decision
        return plan

    def register(self, plan):
        require(0 <= time.time() - plan["admitted_epoch"] < 900, "stale_admission")
        self.resources.before_dispatch()
        self.control.check_scope(self.root, "model")
        self.preserved()
        require(plan["executor_sha256"] == hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), "executor_changed")
        self.write_state("state/campaign/status.json", dict(state="registering_source_review", action="wn_zero_provider_registration",
                         batch_id=BATCH, phase_papers=500, at=stamp(), pid=os.getpid(), transaction_sha256=digest(plan), published=False))
        result = self.review.prepare_review(self.root, BATCH, packet_ids=prepared.selectors(self.values["sheet"]),
                                            sample_limit=None, context_version=4)
        require(result["sheet_sha256"] == self.successor.SHEET and result["audit_input_sha256"] == self.successor.SOURCE,
                "prepared_review_changed")
        for filename in ("sheet.json", "source-audit-input.json", "decision-template-v2.json"):
            self.remember(self.review_folder / filename)
        self.append(self.review_folder / "audit-runs" / (digest(self.response) + ".json"), self.response)
        # evaluate_review independently reconstructs all source claims and the
        # disclosed derived provenance; no staged final file is copied.
        report = self.review.evaluate_review(self.root, BATCH, self.decision)
        for filename in (f"decision-{self.successor.DECISION}.json", "final-decision.json",
                         f"evaluation-{self.successor.DECISION}.json"):
            self.remember(self.review_folder / filename)
        self.remember(Path(report["private_handoff"]))
        succession = self.successor.register(self.root)
        for path in (self.root / f"state/campaign/complete-review-successions/{BATCH}/{digest(succession)}.json",
                     self.root / f"state/campaign/complete-review-successor-current/{BATCH}.json"):
            self.remember(path)
        result.update(audit_context_version=4, audit_request_policy="responses_wn_scoped_claim_reuse/1")
        review_path = self.root / f"state/campaign/reviews/{BATCH}/{self.successor.SHEET}.json"
        audit_path = self.root / f"state/campaign/audits/{BATCH}/{self.successor.SHEET}.json"
        self.append(review_path, result)
        self.append(audit_path, report)
        self.event("registered", dict(succession_sha256=digest(succession), audit_report_sha256=digest(report),
                                      new_provider_calls=0))
        self.preserved()
        return report, review_path, audit_path, result, succession

    def activate(self):
        self.control.check_scope(self.root, "model")
        self.resources.before_dispatch()
        self.preserved()
        require(shutil.disk_usage(self.root).free >= 100 * 1024**3, "activation_disk_floor")
        software = self.root.parent / "materials-aps-ner-software"
        current = software / "current"
        require(current.is_symlink() and current.resolve().name == builder.ACTIVE, "activation_compare_and_swap")
        temporary = software / (".wn-registration-" + self.successor.SHEET)
        require(not temporary.exists() and not temporary.is_symlink(), "activation_already_started")
        temporary.symlink_to(self.release)
        os.replace(temporary, current)
        sync(software)
        self.activated = True
        self.event("activated", dict(release=self.release.name))
        install_queue(self.root, self.before["queue"], self.replacement)
        self.installed = True
        self.event("applied", self.replacement)
        self.preserved()

    def finish(self, plan, registered):
        import aps_ner_campaign as campaign

        report, review_path, audit_path, reviewed, succession = registered
        for kind, path, value in (("review", review_path, reviewed), ("audit", audit_path, report)):
            self.write_state(f"state/campaign/{kind}-current/{BATCH}.json",
                             dict(report_path=str(path), report_sha256=digest(value)))
        selected = campaign.batch_packets(self.root, BATCH, 500)
        require(campaign.pending_source_audit(self.root, BATCH, selected) is None, "new_controller_scope")
        require(campaign.completed_audit(self.root, BATCH, selected, required_context_version=4) == report,
                "completed_controller_audit")
        self.preserved()
        self.event("verified", dict(audit_report_sha256=digest(report), succession_sha256=digest(succession),
                                    actual_controller_replay=True, zero_provider_calls=True))
        state = deepcopy(self.before["fingerprint"]["status"])
        require(sum(r["batch_id"] == BATCH for r in state["audit_reports"]) == 1, "status_batch_scope")
        state["audit_reports"] = [report if r["batch_id"] == BATCH else r for r in state["audit_reports"]]
        state.update(at=stamp(), wn_registration_transaction_sha256=digest(plan))
        require(state["scientific_acceptance"] is False and state["source_review_complete"] is False
                and state["complete_pipeline_papers_per_hour"] is None and state["published"] is False,
                "whole_phase_not_accepted")
        self.write_state("state/campaign/status.json", state)
        self.write_state("state/campaign/notification-pending.json", state)
        result = dict(schema=POLICY, transaction_sha256=digest(plan), candidate_release=self.release.name,
                      state="complete", audit_report=report, succession_sha256=digest(succession),
                      provider_calls=0, new_cost_nanodollars=0, new_independent_votes=0,
                      all_3520_ledger_rows_unchanged=True, other_28306_queue_rows_unchanged=True,
                      source_review_complete=False, scientific_acceptance=False,
                      complete_pipeline_papers_per_hour=None, published=False, sql_connections=0,
                      sql_capsule_admission=False)
        self.event("complete", result)
        self.preserved()
        path = self.root / "reports" / ("aps-wn-registration-execution-" + digest(plan) + ".json")
        self.control.put_once(path, self.control.encoded(result))
        return dict(report_path=str(path), report_sha256=digest(result), transaction_sha256=digest(plan))

    def run(self):
        plan = self.preflight()
        self.event("intent", plan)
        try:
            registered = self.register(plan)
            self.activate()
            return self.finish(plan, registered)
        except BaseException as error:
            held = dict(state="held", at=stamp(), reason="wn_registration_transaction_failed",
                        error_type=type(error).__name__, phase_papers=500,
                        wn_registration_transaction_sha256=digest(plan), automatic_retry=False, published=False)
            self.write_state("state/campaign/status.json", held)
            self.write_state("state/campaign/notification-pending.json", held)
            self.event("failed", held)
            raise
