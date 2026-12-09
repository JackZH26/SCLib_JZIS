"""One-shot production adapter for the fixed, fully source-bound partial audit."""

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time

import aps_ner_partial_transaction_prepare as tx

PREPARATION = "a4589802e0e70941d60ef001288d2cc62d60016f293a17591ab716afe8f5ff73"
PREPARER = "76d9151f1c2496d5b856ffe8d8d20659f2bff6b6164393f220dd6f9d97cbff7c"
SNAPSHOT = "6cbde2c1e868be876d3ea1b685f992df098c553d6cbfac9f326d431708e24154"
POLICY = "aps-partial-audit-transaction/1"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_partial_executor_" + reason)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def sync(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def checked_path(root, path, *, existing=False):
    path = Path(path)
    if not path.is_absolute():
        path = root / path
    require(
        path.is_relative_to(root) and path.resolve(strict=existing) == path,
        "plain_scoped_path",
    )
    return path


def install_queue(root, before, replacements):
    """One SQLite transaction changes only the two source packet pointers."""
    updates = {r["before"]["doi"]: r for r in replacements}
    require(
        len(replacements) == len(updates) == 2
        and set(updates) == set(tx.DOIS.values()),
        "queue_targets",
    )
    proposed = [
        updates[r["doi"]]["after"] if r["doi"] in updates else r for r in before
    ]
    paths = {doi: u["after"]["packet_path"] for doi, u in updates.items()}
    tx.queue_after(before, proposed, paths)
    for doi, update in updates.items():
        require(update["before"] == before[tx.ORDINALS[doi]], "queue_expected_before")
        checked_path(root, paths[doi], existing=True)
    db_path = checked_path(root, "state/campaign/queue.sqlite3", existing=True)
    with sqlite3.connect(db_path, isolation_level=None) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        try:
            current = [
                dict(r) for r in db.execute("SELECT * FROM papers ORDER BY ordinal")
            ]
            require(current == before, "queue_compare_and_swap")
            for doi, update in updates.items():
                db.execute(
                    "UPDATE papers SET packet_path=? WHERE ordinal=?",
                    (paths[doi], update["before"]["ordinal"]),
                )
            actual = [
                dict(r) for r in db.execute("SELECT * FROM papers ORDER BY ordinal")
            ]
            tx.queue_after(before, actual, paths)
            db.commit()
        except BaseException:
            if db.in_transaction:
                db.rollback()
            raise
    require(
        tx.rows(root, "state/campaign/queue.sqlite3", "papers", "ordinal") == proposed,
        "queue_new_session_readback",
    )


def activate(root):
    software = root.parent / "materials-aps-ner-software"
    current, target = software / "current", software / "releases" / tx.CANDIDATE
    require(
        current.is_symlink() and current.resolve() == software / "releases" / tx.ACTIVE,
        "active_compare_and_swap",
    )
    require(
        target.resolve(strict=True) == target and target.is_dir(), "candidate_directory"
    )
    temporary = software / (".partial-activation-" + tx.STAGE)
    require(
        not temporary.exists() and not temporary.is_symlink(),
        "activation_already_started",
    )
    temporary.symlink_to(target)
    os.replace(temporary, current)
    sync(software)
    require(current.resolve() == target, "activation_readback")


def pacing_step(before, after):
    require(
        after["dispatches"] == before["dispatches"] + 1
        and after["active_requests"] == 0
        and after["max_in_flight"] == 3
        and after["last_http_status"] == 200,
        "paid_dispatch_counter",
    )
    if after["stage"] == before["stage"]:
        require(
            after["stage_started"] == before["stage_started"]
            and after["successes"] == before["successes"] + 1,
            "success_counter",
        )
    else:
        require(
            before["stage"] < 2
            and after["stage"] == before["stage"] + 1
            and before["successes"] >= [96, 160][before["stage"]]
            and bool(before["rate_headers"])
            and after["stage_started"] - before["stage_started"] >= 1800
            and after["successes"] == 1,
            "unearned_ramp",
        )


def parse_disk(text):
    lines = text.splitlines()
    require(len(lines) == 2 and len(lines[1].split()) >= 6, "vps_disk_shape")
    value = int(lines[1].split()[3]) * 1024
    require(value >= 64 * 1024**3, "vps_disk_floor")
    return value


class Runtime:
    def __init__(self, root):
        from aps_ner_vp_repair_stage import require_guard, runtime_pin
        from ingestion.materials_ner import aps_control, aps_resources, aps_capacity

        self.root = Path(root).resolve(strict=True)
        require_guard(self.root)
        runtime_pin(tx.CANDIDATE)
        require(
            hashlib.sha256(Path(tx.__file__).read_bytes()).hexdigest() == PREPARER,
            "preparer_changed",
        )
        aps_capacity.MIN_FREE = 100 * 1024**3
        self.control, self.resources, self.capacity = (
            aps_control,
            aps_resources,
            aps_capacity,
        )
        self.prepared = self.read(
            "reports/aps-partial-audit-transaction-preparation-"
            + PREPARATION
            + ".json",
            PREPARATION,
        )
        require(
            self.prepared["entrypoint_sha256"] == PREPARER
            and self.prepared["protected_snapshot_sha256"] == SNAPSHOT,
            "preparation_binding",
        )
        folder = "reports/partial-transaction-preparation/" + PREPARATION + "/"
        self.before = self.read(folder + "protected-snapshot.json", SNAPSHOT)
        self.old_ledger = self.read(folder + "old-ledger.json", tx.LEDGER)
        self.stage = tx.load_stage(self.root)
        staged = "reports/partial-source-restaging/" + tx.STAGE + "/"
        self.sheet = self.read(staged + "sheet.json", tx.SHEET)
        self.reuse = self.read(
            staged + "partial-reuse-plan.json",
            self.prepared["partial_reuse_plan_sha256"],
        )
        self.source = self.read(
            staged + "source-audit-input.json", self.prepared["source_input_sha256"]
        )
        self.fresh = self.read(
            staged + "fresh-input.json", self.prepared["fresh_input_sha256"]
        )
        self.requests = self.read(
            staged + "request-plan.json", self.prepared["request_plan_sha256"]
        )
        tx.validate_requests(self.requests)
        self.folder = checked_path(
            self.root, "state/campaign/partial-audit-transactions/" + tx.STAGE
        )
        self.review_folder = self.root / "reviews" / tx.BATCH / tx.SHEET
        self.mutable, self.created = {}, {}
        self.installed = self.activated = False
        self.parts = []
        self.admitted = None
        self.response = self.resolution = None

    def read(self, relative, pin=None):
        return tx.checked(self.root, relative, pin)

    def ledger(self):
        from aps_ner_bounded_audit_recovery import ledger

        return ledger(self.root)

    def started(self):
        return self.folder.exists() or self.folder.is_symlink()

    def record_file(self, path, expected=None):
        path = checked_path(self.root, path, existing=True)
        if expected is not None:
            require(self.read(str(path)) == expected, "written_value_readback")
        relative = str(path.relative_to(self.root))
        pin = hashlib.sha256(path.read_bytes()).hexdigest()
        if relative in self.before["files"]:
            require(relative in self.mutable_paths(), "immutable_artifact_write")
            self.mutable[relative] = pin
        else:
            self.created[relative] = pin

    @staticmethod
    def mutable_paths():
        return {
            "state/campaign/status.json",
            "state/campaign/notification-pending.json",
            "state/campaign/throughput.json",
            "state/campaign/local-rate-wait.json",
            f"state/campaign/review-current/{tx.BATCH}.json",
        }

    def write_state(self, relative, value):
        require(
            relative in self.mutable_paths()
            or relative == f"state/campaign/audit-current/{tx.BATCH}.json",
            "mutable_write_scope",
        )
        path = checked_path(self.root, relative)
        self.resources.write_state(path, value)
        sync(path.parent)
        self.record_file(path, value)

    def append(self, path, value):
        from ingestion.materials_ner.contract import canonical

        path = checked_path(self.root, path)
        self.capacity.capacity_write(self.root, path, canonical(value).encode())
        self.record_file(path, value)

    def event(self, name, value):
        allowed = {
            "intent",
            "activated",
            "applied",
            "verified",
            "complete",
            "failed",
        } | {"paid-" + j for j in tx.JOBS}
        require(name in allowed, "event_name")
        if name == "intent":
            require(not self.started(), "intent_already_exists")
            checked_path(self.root, self.folder)
            self.folder.mkdir(parents=True, mode=0o700, exist_ok=False)
            sync(self.folder.parent)
        else:
            require((self.folder / "intent.json").is_file(), "intent_required")
        self.control.put_once(
            checked_path(self.root, self.folder / (name + ".json")),
            self.control.encoded(value),
        )
        sync(self.folder)

    def preserved(self):
        now = tx.protected_snapshot(self.root)
        require(now["cache"] == self.before["cache"], "cache_changed")
        expected = {**self.before["files"], **self.mutable, **self.created}
        require(now["files"] == expected, "protected_files_changed")
        if self.installed:
            replacements = {
                r["after"]["doi"]: r["after"]["packet_path"]
                for r in self.prepared["queue_replacements"]
            }
            tx.queue_after(self.before["queue"], now["queue"], replacements)
        else:
            require(
                now["queue"] == self.before["queue"], "queue_changed_before_install"
            )
        expected_release = tx.CANDIDATE if self.activated else tx.ACTIVE
        require(
            Path(now["fingerprint"]["active_release"]).name == expected_release,
            "unexpected_active_runtime",
        )
        return now

    def source_preflight(self):
        from ingestion.materials_ner import (
            aps_partial_case_audit as partial,
            aps_case_audit_v2 as v2,
        )
        from aps_ner_partial_source_restage import release_manifest

        require(not self.started(), "already_started")
        now = self.preserved()
        require(now == self.before, "initial_snapshot_changed")
        current = self.ledger()
        tx.initial_gate(now["fingerprint"]["status"], current)
        require(current == self.old_ledger, "ledger_changed")
        for version in (tx.ACTIVE, tx.CANDIDATE):
            release_manifest(self.root, version)
        source_proof = self.read(
            "reports/aps-partial-native-source-compatibility-" + tx.SOURCE + ".json",
            tx.SOURCE,
        )
        tx.validate_prior(source_proof, tx.SOURCE, now["fingerprint"], self.stage)
        proof = self.read(
            "reports/aps-partial-native-source-compatibility-" + tx.COMPAT + ".json",
            tx.COMPAT,
        )
        require(
            proof["source_replay_sha256"] == tx.SOURCE and proof["phase"] == "capsule",
            "native_pair_binding",
        )
        require(
            partial.source_view(self.root, self.sheet) == self.source, "source_changed"
        )
        require(
            partial.build_plan(self.root, self.sheet, self.stage["historical_partial"])
            == self.reuse,
            "partial_history_changed",
        )
        require(
            partial.fresh_input(self.source, self.reuse["partition"]) == self.fresh,
            "fresh_cases_changed",
        )
        funds = self.read("control/campaign-budget.json")
        require(tx.request_plan(self.fresh, funds) == self.requests, "request_changed")
        require(
            v2.preflight_attempts(self.root, self.fresh)
            == [r["chunk"] for r in self.requests],
            "attempt_inventory_changed",
        )
        require(
            all(
                not (self.root / "ner/campaign/attempts" / j).exists() for j in tx.JOBS
            ),
            "fresh_attempt_exists",
        )
        history = tx.historical_attempts(self.root, current, self.fresh, self.requests)
        require(tx.digest(history) == tx.HISTORY, "paid_history_changed")
        tx.funds_preflight(current, funds, tx.WORST, datetime.now(timezone.utc))
        require(self.preserved() == self.before, "source_check_mutation")
        return dict(
            schema=POLICY,
            preparation_sha256=PREPARATION,
            executor_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            source_replayed=True,
            history_sha256=tx.HISTORY,
            request_plan_sha256=self.prepared["request_plan_sha256"],
            provider_calls=0,
            dispatch_authorized=False,
        )

    def live_gate(self, remaining):
        from ingestion.materials_ner import (
            aps_ner_audit as audit,
            aps_local_cache as cache,
        )
        import aps_ner_campaign as campaign
        import aps_ner_cohort500 as cohort

        self.resources.before_dispatch()
        cfg = campaign.policy(self.root)
        cohort.active_scope(self.root, cfg)
        self.control.check_scope(self.root, "model")
        runtime = audit.load_runtime(Path(cfg["profile_path"]))
        require(
            cfg["key_slot"] == runtime.profile["key_slot"] == "key-03", "key_selection"
        )
        funds = audit.budget.validate_budget(
            self.root / "control/campaign-budget.json", runtime.profile
        )
        cohort.budget_contract(self.read("control/campaign-budget.json"))
        if hasattr(self, "api"):
            require(
                runtime.profile == self.api.profile
                and runtime.credential_instance == self.api.credential_instance,
                "credential_binding_changed",
            )
        self.api, self.funds = runtime, funds
        for doi in self.sheet["coverage"]:
            audit.authorize(self.root, doi, "model")
        with sqlite3.connect(
            self.root / "ner/campaign/budget.sqlite3", isolation_level=None
        ) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            try:
                audit.budget.campaign_admission(db, funds, remaining)
                entries = [
                    dict(r)
                    for r in db.execute("SELECT * FROM attempts ORDER BY job_id")
                ]
                money = tx.funds_preflight(
                    entries, funds, remaining, datetime.now(timezone.utc)
                )
                db.commit()
            except BaseException:
                if db.in_transaction:
                    db.rollback()
                raise
        remote = subprocess.run(
            [
                "ssh",
                "-4",
                "-oBatchMode=yes",
                "-oStrictHostKeyChecking=yes",
                "-oConnectTimeout=10",
                "jzis-vps2",
                "df -Pk /data/sclib/aps-ner-v1",
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        free = shutil.disk_usage(self.root).free
        papers = len(cache.inventory(self.root)[1])
        require(free >= 100 * 1024**3 and papers <= 200, "mac_capacity")
        self.resources.before_dispatch()
        return dict(
            at=stamp(),
            key_slot="key-03",
            profile_sha256=tx.digest(runtime.profile),
            budget=money,
            mac_free_bytes=free,
            vps_free_bytes=parse_disk(remote.stdout),
            local_papers=papers,
            provider_calls=0,
        )

    def plan(self):
        verified = self.source_preflight()
        admission = self.live_gate(tx.WORST)
        require(
            self.preserved() == self.before and self.ledger() == self.old_ledger,
            "admission_changed_state",
        )
        plan = dict(
            schema=POLICY,
            preparation_sha256=PREPARATION,
            executor_sha256=verified["executor_sha256"],
            source_verification=verified,
            admission=admission,
            at_epoch=time.time(),
            jobs=list(tx.JOBS),
            request_count=2,
            worst_nanodollars=tx.WORST,
            source_snapshot_sha256=SNAPSHOT,
            dispatch_authorized=True,
            scientific_acceptance=False,
            published=False,
        )
        self.admitted = deepcopy(plan)
        return plan

    def validate(self, plan):
        require(
            plan == self.admitted and 0 <= time.time() - plan["at_epoch"] < 900,
            "fresh_exact_admission_required",
        )
        require(
            plan["executor_sha256"]
            == hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "executor_changed",
        )
        self.resources.before_dispatch()
        require(
            self.preserved() == self.before and self.ledger() == self.old_ledger,
            "state_changed_before_intent",
        )

    def activate(self, plan):
        self.preserved()
        activate(self.root)
        self.activated = True
        self.preserved()

    def install(self, plan):
        self.preserved()
        install_queue(
            self.root, self.before["queue"], self.prepared["queue_replacements"]
        )
        self.installed = True
        prepared = self.prepared["prepared_review"]
        path = (
            self.root
            / "state/campaign/reviews"
            / tx.BATCH
            / (tx.SHEET + "-partial.json")
        )
        self.append(path, prepared)
        self.write_state(
            f"state/campaign/review-current/{tx.BATCH}.json",
            dict(report_path=str(path), report_sha256=tx.digest(prepared)),
        )
        self.write_state(
            "state/campaign/status.json",
            dict(
                state="auditing",
                action="audit",
                batch_id=tx.BATCH,
                phase_papers=500,
                at=stamp(),
                pid=os.getpid(),
                partial_transaction_sha256=tx.digest(plan),
                published=False,
            ),
        )
        self.preserved()

    def dispatch(self, plan, job):
        from ingestion.materials_ner import (
            aps_case_audit_v2 as v2,
            aps_ner_audit as audit,
        )
        from ingestion.materials_ner.aps_throughput import ordered_map

        index = len(self.parts)
        require(index < 2 and job == list(tx.JOBS)[index], "dispatch_prefix")
        self.preserved()
        v2.require_dispatch_context(self.root)
        current = self.ledger()
        if index:
            tx.check_growth(self.old_ledger, current, [p["job_id"] for p in self.parts])
        else:
            require(current == self.old_ledger, "ledger_before_first_dispatch")
        require(
            job not in {r["job_id"] for r in current}
            and not (self.root / "ner/campaign/attempts" / job).exists(),
            "job_already_dispatched",
        )
        self.live_gate(sum(v[3] for v in list(tx.JOBS.values())[index:]))
        self.pacing_before = self.read("state/campaign/throughput.json")
        piece = self.requests[index]["chunk"]
        require(
            audit.job_id(self.fresh, piece, policy=audit.ROW_POLICY) == job,
            "dispatch_identity",
        )
        result = ordered_map(
            self.root,
            self.funds,
            lambda c: audit.paid_chunk(
                self.root, self.fresh, c, self.api, self.funds, policy=audit.ROW_POLICY
            ),
            [piece],
        )
        require(len(result) == 1, "single_dispatch_result")
        part, _ = result[0]
        return part

    def verify_paid_prefix(self, plan, parts):
        from ingestion.materials_ner import aps_case_audit_v2 as v2

        require(
            len(parts) == len(self.parts) + 1 and parts[:-1] == self.parts,
            "paid_prefix_order",
        )
        tx.check_growth(self.old_ledger, self.ledger(), [p["job_id"] for p in parts])
        for part, request in zip(parts, self.requests):
            raw, http = v2.replay_part(self.root, self.fresh, request["chunk"])
            require(
                part
                == dict(
                    job_id=request["job_id"],
                    response_sha256=http["response_sha256"],
                    response_id=raw["id"],
                    model=raw["model"],
                    chunk_sha256=request["chunk_sha256"],
                ),
                "paid_part_binding",
            )
        pacing_step(self.pacing_before, self.read("state/campaign/throughput.json"))
        for relative in (
            "state/campaign/throughput.json",
            "state/campaign/local-rate-wait.json",
        ):
            if (self.root / relative).exists():
                self.record_file(self.root / relative)
        self.parts = deepcopy(parts)
        self.preserved()

    def compose(self, plan, parts):
        from ingestion.materials_ner import aps_partial_case_audit as partial

        require(parts == self.parts and len(parts) == 2, "complete_paid_parts_required")
        return partial.compose(self.root, self.sheet, self.reuse, parts)

    def verify_response(self, plan, response):
        from ingestion.materials_ner import aps_partial_case_audit as partial

        partial.verify_response(self.root, self.sheet, response)
        tx.check_verdicts(self.reuse, response)
        tx.check_growth(self.old_ledger, self.ledger(), list(tx.JOBS))
        self.response = deepcopy(response)
        self.response_path = (
            self.review_folder / "audit-runs" / (tx.digest(response) + ".json")
        )
        self.append(self.response_path, response)
        self.preserved()

    def register_resolution(self, plan, response):
        from ingestion.materials_ner import aps_partial_case_audit as partial

        require(response == self.response, "verified_response_required")
        self.resolution = partial.register_resolution(
            self.root, self.review_folder / "sheet.json", self.response_path
        )
        pin = tx.digest(self.resolution)
        relative = f"state/campaign/incomplete-audit-resolutions/{tx.BATCH}/{pin}.json"
        self.record_file(self.root / relative, self.resolution)
        self.record_file(
            self.root
            / f"state/campaign/incomplete-audit-resolved-current/{tx.BATCH}.json",
            dict(report_path=relative, report_sha256=pin),
        )
        self.preserved()

    def evaluate(self, plan, response):
        from ingestion.materials_ner import (
            aps_partial_case_audit as partial,
            aps_review as review,
        )

        require(
            response == self.response and self.resolution is not None,
            "resolution_before_evaluation",
        )
        require(partial.resolved(self.root, tx.BATCH), "resolution_replay_failed")
        decision = dict(
            deepcopy(response["audit"]),
            schema="aps-source-review/2",
            reviewer="Verified partial history and fresh Responses API source audit",
            reviewer_kind="model_assisted",
            reviewer_provenance=dict(
                model="gpt-6-luna",
                version=response["model"],
                method=partial.POLICY,
                run_id=response["id"],
                input_sha256=tx.digest(self.source),
                response_filename=self.response_path.name,
                response_sha256=hashlib.sha256(
                    self.response_path.read_bytes()
                ).hexdigest(),
            ),
        )
        decision.pop("input_sha256")
        report = review.evaluate_review(self.root, tx.BATCH, decision)
        pin = tx.digest(decision)
        self.record_file(self.review_folder / ("decision-" + pin + ".json"), decision)
        self.record_file(
            self.review_folder / "final-decision.json",
            dict(sheet_sha256=tx.SHEET, decision_sha256=pin),
        )
        self.record_file(
            self.review_folder / ("evaluation-" + pin + ".json"),
            {k: v for k, v in report.items() if k != "private_handoff"},
        )
        if report.get("private_handoff"):
            handoff = checked_path(self.root, report["private_handoff"], existing=True)
            require(
                handoff.parent == self.root / "imports/reviewed-handoffs"
                and tx.digest(self.read(str(handoff))) == handoff.stem,
                "handoff_scope",
            )
            self.record_file(handoff)
        output = self.root / "state/campaign/audits" / tx.BATCH / (tx.SHEET + ".json")
        self.append(output, report)
        self.write_state(
            f"state/campaign/audit-current/{tx.BATCH}.json",
            dict(report_path=str(output), report_sha256=tx.digest(report)),
        )
        self.preserved()
        return report

    def finish(self, plan, report):
        import aps_ner_campaign as campaign
        from ingestion.materials_ner import aps_partial_case_audit as partial

        packets = campaign.batch_packets(self.root, tx.BATCH, 500)
        require(
            partial.resolved(self.root, tx.BATCH, packets), "final_source_resolution"
        )
        replay = campaign.completed_audit(
            self.root, tx.BATCH, packets, required_context_version=4
        )
        require(replay == report, "final_review_replay")
        charge = tx.check_growth(self.old_ledger, self.ledger(), list(tx.JOBS))
        self.preserved()
        state = tx.final_controller_state(
            self.before["fingerprint"]["status"], report, self.resolution, stamp()
        )
        state["partial_transaction_sha256"] = tx.digest(plan)
        self.write_state("state/campaign/status.json", state)
        self.write_state("state/campaign/notification-pending.json", state)
        self.preserved()
        result = dict(
            schema=POLICY,
            transaction_sha256=tx.digest(plan),
            preparation_sha256=PREPARATION,
            state=state["state"],
            new_cost_nanodollars=charge,
            request_jobs=list(tx.JOBS),
            reused_cases=6,
            fresh_cases=9,
            denominator=15,
            batch_audit=report,
            partial_resolution_sha256=tx.digest(self.resolution),
            old_ledger_unchanged=True,
            source_review_complete=False,
            complete_pipeline_papers_per_hour=None,
            published=False,
        )
        path = (
            self.root
            / "reports"
            / ("aps-partial-audit-execution-" + tx.digest(plan) + ".json")
        )
        self.control.put_once(path, self.control.encoded(result))
        return result

    def fail(self, plan, error):
        value = dict(
            state="held",
            reason="partial_audit_transaction_failed",
            error_type=type(error).__name__,
            at=stamp(),
            phase_papers=500,
            partial_transaction_sha256=tx.digest(plan),
            automatic_retry=False,
            published=False,
        )
        self.resources.write_state(self.root / "state/campaign/status.json", value)
        self.resources.write_state(
            self.root / "state/campaign/notification-pending.json", value
        )
        sync(self.root / "state/campaign")
        self.event("failed", value)
