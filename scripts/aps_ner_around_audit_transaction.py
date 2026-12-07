"""One-shot application and audit of the single staged clbr approximation correction.

Only this new stage may activate its verified runtime, replace one queue packet,
and dispatch its one genuinely changed audit case. Any interrupted transaction
is held for reconciliation; this entry never resumes or retries an intent.
"""

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time
from zoneinfo import ZoneInfo

POLICY = "aps-around-audit-transaction/1"
PARENT = "d4e0643c8c446a1c28094f6f85d1a2adbb223236f7685efb281982e537b9073d"
CANDIDATE = "387017535042ce7d49afbccdb1688350caabb90ae22cdb51e9e4e788049fc939"
STAGE = "59bf4236b4f4b2b66c4a254595d2fde4f304d3ea224f8263f5ae879ad3b541b6"
COMPAT = "4e258ce03405be7837640c676b5a80dd9f4f1e48857454b0d4e7fd704fea01a2"
SOURCE = "e27d8063b94c56fc9e08d63004299f6028aefda26bf133c63a2ed3528e41113d"
BATCH = "532b06b600dec40dfe20f85e6325af2adcd1ea8f1f541a506a270e0503bdd2fb"
FAILED = "53b04197a34bd897df8fbd382e418c8fbd554d00ab57970126e9105c6f657594"
JOB = "27a61cdc51804d1d40c6d9fb22e7f18d3e83ff5066f634f88429785cdc29a623"
SHEET = "adc9158a3413d71c0b63e636847031ce83b6e2919ed1036c05a823490614402f"
REQUEST = "2f7fe52f615195fcc54cf0105fa2a24716a40adbc2c8f8dd08caa83543eacf45"
CHUNK = "99179af3dad9aa60c6b03fdd9dec341828023f5546a029c6735818c1e5baf7a7"
WORST = 11_533_250
NEW_ROW = "040305d3d5a213f2b31c437773cea957999cf5a3e686a0fa19d21846e7f0a828"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_around_transaction_" + reason)


def digest(value):
    return hashlib.sha256(
        json.dumps(
            value,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    ).hexdigest()


def initial_gate(status, rows):
    require(
        status.get("state") == "awaiting_incomplete_source_resolution"
        and status.get("phase_papers") == 500
        and status.get("source_review_complete") is False
        and status.get("published") is False,
        "controller_baseline",
    )
    require(
        len(rows) == 3517
        and all(r["state"] == "settled" and type(r["assessed"]) is int for r in rows),
        "ledger_baseline",
    )
    require(
        sum(r["assessed"] for r in rows) == 5_135_566_625
        and JOB not in {r["job_id"] for r in rows},
        "ledger_or_job_changed",
    )


def check_growth(before_sha, rows):
    old = [r for r in rows if r["job_id"] != JOB]
    new = [r for r in rows if r["job_id"] == JOB]
    require(
        len(old) == 3517 and digest(old) == before_sha and len(new) == 1,
        "historical_ledger_or_new_scope_changed",
    )
    row = new[0]
    require(
        row["state"] == "settled"
        and type(row["assessed"]) is int
        and 0 <= row["assessed"] <= WORST
        and row["reserved"] == WORST
        and row["doi"] == "source-audit:" + BATCH,
        "new_charge_not_exact_settled_scope",
    )
    return row["assessed"]


def check_verdicts(reuse_plan, decision):
    """The 15 old verdicts are immutable; the one new verdict is not presumed."""
    from aps_ner_around_pressure_stage import check_partition

    check_partition(reuse_plan, NEW_ROW)
    records = decision["records"]
    by_id = {r["row_id"]: r for r in records}
    old = {r["row_id"]: r["source_verdict"] for r in reuse_plan["reused_cases"]}
    require(
        len(records) == len(by_id) == 16
        and set(by_id) == set(old) | {NEW_ROW}
        and all(by_id[k] == v for k, v in old.items()),
        "prior_verdict_or_complete_partition_changed",
    )
    require(
        by_id[NEW_ROW]["verdict"] in {"correct", "incorrect", "indeterminate"}
        and by_id[NEW_ROW]["source_checked"] is True,
        "fresh_source_verdict_invalid",
    )
    return by_id[NEW_ROW]["verdict"]


def funds_preflight(rows, funds, now):
    """Read-only next-request check; dispatch still uses atomic frozen reserve."""
    require(now.tzinfo is not None, "budget_clock")
    require(
        datetime.fromisoformat(funds["period_start"])
        <= now
        < datetime.fromisoformat(funds["period_end"]),
        "budget_period",
    )
    require(
        all(r["state"] == "settled" and type(r["assessed"]) is int for r in rows),
        "budget_unsettled",
    )
    total = sum(r["assessed"] for r in rows)
    # The fixed contract is also checked by the frozen cohort controller.
    require(
        funds["full_cap_usd"] == "400"
        and funds["phase_cap_usd"] == "25"
        and funds["daily_cap_usd"] == "40"
        and funds["daily_timezone"] == "Asia/Singapore"
        and total + WORST < 25 * 10**9,
        "budget_cap",
    )
    day = now.astimezone(ZoneInfo(funds["daily_timezone"])).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    daily = sum(r["assessed"] for r in rows if datetime.fromisoformat(r["at"]) >= day)
    require(daily + WORST <= 40 * 10**9, "daily_budget_cap")


def queue_after(before, after, new_packet):
    require(
        after == {**before, "packet_path": new_packet}, "queue_changed_outside_packet"
    )


def throughput_after(before, after):
    require(
        after["dispatches"] == before["dispatches"] + 1
        and after["active_requests"] == 0
        and after["max_in_flight"] == 3
        and after["last_http_status"] == 200,
        "dispatch_counters_changed",
    )
    if after["stage"] == before["stage"]:
        require(
            after["stage_started"] == before["stage_started"]
            and after["successes"] == before["successes"] + 1,
            "ramp_counters_changed",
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


def once(runtime, plan):
    require(not runtime.started(), "transaction_already_started")
    runtime.validate(plan)
    runtime.event("intent", plan)
    try:
        runtime.activate(plan)
        runtime.event("activated", {"release": CANDIDATE})
        runtime.install(plan)
        runtime.event("applied", {"packet": plan["new_packet"], "sheet": SHEET})
        runtime.audit(plan)
        result = runtime.finish(plan)
        runtime.event("complete", result)
        return result
    except BaseException as error:
        runtime.fail(plan, error)
        raise


class Runtime:
    def __init__(self, root):
        from aps_ner_vp_repair_stage import require_guard, runtime_pin
        from ingestion.materials_ner import (
            aps_control as control,
            aps_resources as resources,
            aps_capacity,
        )
        import aps_ner_campaign as campaign
        import aps_ner_cohort500 as cohort

        self.root = Path(root).resolve(strict=True)
        aps_capacity.MIN_FREE = 100 * 1024**3
        require_guard(self.root)
        runtime_pin(CANDIDATE)
        self.control, self.resources = control, resources
        self.campaign, self.cohort = campaign, cohort
        self.software = self.root.parent / "materials-aps-ner-software"
        self.folder = self.root / "state/campaign/around-audit-transactions" / STAGE
        self.review_pointer = (
            self.root / "state/campaign/review-current" / (BATCH + ".json")
        )
        self.audit_pointer = (
            self.root / "state/campaign/audit-current" / (BATCH + ".json")
        )
        self.application_pointer = (
            self.root / "state/campaign/around-repair-current" / (BATCH + ".json")
        )
        require(
            self.folder.resolve() == self.folder
            and self.application_pointer.resolve() == self.application_pointer,
            "transaction_path",
        )

    def read(self, path):
        path = Path(path)
        require(
            path.is_relative_to(self.root) and path.resolve(strict=True) == path,
            "read_path",
        )
        return self.control.read_object(path)

    def report(self, prefix, pin):
        value = self.read(self.root / "reports" / (prefix + pin + ".json"))
        require(digest(value) == pin, "report_changed")
        return value

    def rows(self):
        with sqlite3.connect(
            (self.root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
        ) as db:
            db.row_factory = sqlite3.Row
            return [
                dict(r) for r in db.execute("SELECT * FROM papers ORDER BY ordinal")
            ]

    def ledger(self):
        from aps_ner_bounded_audit_recovery import ledger

        return ledger(self.root)  # Read-only general helper, not its old entry.

    def snapshot(self):
        from aps_ner_vp_repair_stage import fingerprint
        from aps_ner_around_source_compatibility import cache_state

        value = fingerprint(self.root)
        allowed = {
            "state/campaign/status.json",
            "state/campaign/notification-pending.json",
            "state/campaign/throughput.json",
            "state/campaign/local-rate-wait.json",
            str(self.review_pointer.relative_to(self.root)),
            str(self.audit_pointer.relative_to(self.root)),
            f"state/campaign/complete-reviews/{BATCH}/{SHEET}.json",
        }
        rows = self.rows()
        require(
            len(rows) == 28307
            and rows[481]["ordinal"] == 481
            and rows[481]["doi"] == "10.1103/clbr-64nf"
            and rows[481]["batch_id"] == BATCH,
            "queue_scope",
        )
        protected = {k: v for k, v in value["files"].items() if k not in allowed}
        for prefix in (
            "state/campaign/pressure-repair-current",
            "state/campaign/staged-repair-current",
            "state/campaign/pressure-audit-transactions",
            "state/campaign/bounded-audit-recovery",
        ):
            protected.update(
                {
                    str(p.relative_to(self.root)): hashlib.sha256(
                        p.read_bytes()
                    ).hexdigest()
                    for p in (self.root / prefix).rglob("*.json")
                }
            )
        return dict(
            protected=protected,
            other_queue_sha256=digest(rows[:481] + rows[482:]),
            target=rows[481],
            cache=cache_state(self.root),
            ledger_sha256=digest(self.ledger()),
            status=value["status"],
            active=Path(value["active_release"]).name,
            review_pointer=self.read(self.review_pointer),
            audit_pointer=self.read(self.audit_pointer),
            throughput=self.read(self.root / "state/campaign/throughput.json"),
            rate_wait=self.read(self.root / "state/campaign/local-rate-wait.json")
            if (self.root / "state/campaign/local-rate-wait.json").exists()
            else None,
            application_pointer=self.read(self.application_pointer)
            if self.application_pointer.exists()
            else None,
        )

    def prepare(self):
        from ingestion.materials_ner import (
            aps_review as review,
            aps_candidate_repair as repair,
        )
        from ingestion.materials_ner import (
            aps_case_audit_v2 as composite,
            aps_case_reuse as reuse,
        )
        from ingestion.materials_ner import (
            aps_retained_quarantine as retained,
            aps_local_cache as cache,
        )
        from aps_ner_around_pressure_stage import check_partition
        from aps_ner_vp_repair_stage import runtime_pin, fingerprint
        from aps_ner_around_source_compatibility import validate_prior

        runtime_pin(CANDIDATE)
        require(not self.started(), "transaction_already_started")
        before = self.snapshot()
        initial_gate(before["status"], self.ledger())
        require(
            before["active"] == PARENT and before["application_pointer"] is None,
            "not_initial_state",
        )
        cfg = self.campaign.admission(
            self.root
        )  # Explicit previously authorized key-03 only.
        self.cohort.active_scope(self.root, cfg)
        self.cohort.budget_contract(
            self.read(self.root / "control/campaign-budget.json")
        )
        funds_preflight(
            self.ledger(),
            self.read(self.root / "control/campaign-budget.json"),
            datetime.now(timezone.utc),
        )
        require(cfg["key_slot"] == "key-03", "key_selection")
        stage = self.report("aps-around-pressure-staging-", STAGE)
        for batch in (BATCH, FAILED):
            archive = self.read(self.root / "manifests" / (batch + ".json"))
            require(
                all(
                    (self.root / e["object_path"]).is_file() for e in archive["entries"]
                ),
                "retained_source_missing",
            )
        compatible = self.report("aps-around-native-source-compatibility-", COMPAT)
        source = self.report("aps-around-native-source-compatibility-", SOURCE)
        validate_prior(source, SOURCE, fingerprint(self.root))
        require(
            compatible["phase"] == "capsule"
            and compatible["source_replay_sha256"] == SOURCE
            and source["phase"] == "source-replay"
            and all(
                v["active_release"] == PARENT
                and v["candidate_release"] == CANDIDATE
                and v["pressure_stage_sha256"] == STAGE
                and v["protected_state_unchanged"] is True
                for v in (compatible, source)
            ),
            "compatibility_scope",
        )
        require(
            [v["release"] for v in compatible["native_replays"]] == [PARENT, CANDIDATE]
            and all(v["fresh_capsule_roundtrip"] for v in compatible["native_replays"])
            and compatible["before_state_sha256"] == source["before_state_sha256"],
            "compatibility_pair",
        )
        worker = Path(__file__).with_name("aps_ner_verified_source_worker.py")
        require(
            hashlib.sha256(worker.read_bytes()).hexdigest()
            == compatible["source_worker_sha256"],
            "independent_worker_changed",
        )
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
        require(
            int(remote.stdout.splitlines()[-1].split()[3]) * 1024 >= 64 * 1024**3
            and shutil.disk_usage(self.root).free >= 100 * 1024**3
            and len(cache.inventory(self.root)[1]) <= 200,
            "capacity",
        )
        require(
            stage["old_audit"] == before["audit_pointer"]
            and before["target"]["packet_path"]
            == str(self.root / stage["parent_packet_path"]),
            "parent_or_audit_changed",
        )
        packet_path = self.root / stage["staged_packet_path"]
        packet = self.read(packet_path)
        require(
            digest(packet) == stage["staged_packet_sha256"]
            and packet["offline_repair"] == stage["repair_capsule_sha256"],
            "staged_packet_changed",
        )
        repair.verify_packet(self.root, self.root / "ner/campaign", packet_path, packet)
        rows = [r for r in self.rows() if r["batch_id"] == BATCH]
        require(
            [r["ordinal"] for r in rows] == list(range(480, 499))
            and all(r["state"] == "awaiting_source_review" for r in rows),
            "batch_scope",
        )
        selected = {r["doi"]: digest(self.read(r["packet_path"])) for r in rows}
        selected[before["target"]["doi"]] = digest(packet)
        sheet = review._sheet(self.root, BATCH, selected, None, None, 4)
        inherited = retained.capture(
            self.root, sheet, prior_reference=before["audit_pointer"]
        )
        if inherited:
            sheet = review._sheet(self.root, BATCH, selected, None, None, 4, inherited)
        folder = self.root / "reports/around-pressure-staging" / STAGE
        artifacts = {
            name: self.read(folder / name) for name in stage["artifact_sha256"]
        }
        require(
            {k: digest(v) for k, v in artifacts.items()} == stage["artifact_sha256"],
            "artifact_changed",
        )
        require(
            sheet == artifacts["sheet.json"]
            and digest(sheet) == SHEET
            and sheet["sampling"]["limit"] is None,
            "sheet_changed",
        )
        audit_input = review._audit_input(self.root, sheet, SHEET)
        require(audit_input == artifacts["source-audit-input.json"], "source_changed")
        reuse_plan = artifacts["case-reuse-plan.json"]
        reuse.verify(self.root, sheet, reuse_plan)
        check_partition(reuse_plan, stage["new_row_id"])
        require(stage["new_row_id"] == NEW_ROW, "single_changed_row")
        fresh = reuse.fresh_input(audit_input, reuse_plan)
        require(fresh == artifacts["fresh-input.json"], "fresh_input_changed")
        pieces = composite.preflight_attempts(self.root, fresh)
        require(len(pieces) == 1 and len(fresh["cases"]) == 1, "single_fresh_request")
        piece = pieces[0]
        body = composite.audit.request_body(piece, policy=composite.audit.ROW_POLICY)
        bound = len(composite.canonical(body).encode()) + 1024
        require(
            composite.audit.job_id(fresh, piece, policy=composite.audit.ROW_POLICY)
            == JOB
            and digest(body) == REQUEST
            and digest(piece) == CHUNK
            and bound == 22133
            and composite.audit.budget.maximum_cost(
                self.read(self.root / "control/campaign-budget.json"), bound, 12000
            )
            == WORST,
            "request_identity_or_cost",
        )
        prepared = review.prepare_review(
            self.root,
            BATCH,
            packet_ids=selected,
            sample_limit=None,
            context_version=4,
            **({"retained_quarantines": inherited} if inherited else {}),
        )
        require(
            prepared["sheet_sha256"] == SHEET and prepared["sample_size"] == 16,
            "prepared_scope",
        )
        prepared.update(audit_context_version=4, audit_request_policy=composite.POLICY)
        composite.capacity_write(
            self.root,
            Path(prepared["sheet_path"]).parent / "case-reuse-plan.json",
            composite.canonical(reuse_plan).encode(),
        )
        require(self.snapshot() == before, "preparation_changed_production")
        return dict(
            schema=POLICY,
            stage_sha256=STAGE,
            source_compatibility_sha256=SOURCE,
            compatibility_sha256=COMPAT,
            prepared_at_epoch=time.time(),
            tool_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            before=before,
            new_packet=str(packet_path),
            prepared=prepared,
            reuse_plan=reuse_plan,
            job_id=JOB,
            request_sha256=REQUEST,
            new_requests=1,
            worst_nanodollars=WORST,
            scientific_acceptance=False,
            published=False,
        )

    def started(self):
        return self.folder.exists() or self.folder.is_symlink()

    def validate(self, plan):
        require(
            0 <= time.time() - plan["prepared_at_epoch"] < 900, "fresh_plan_required"
        )
        fresh = self.prepare()
        require(
            {k: v for k, v in plan.items() if k != "prepared_at_epoch"}
            == {k: v for k, v in fresh.items() if k != "prepared_at_epoch"},
            "plan_changed",
        )

    def event(self, name, value):
        self.control.put_once(
            self.folder / (name + ".json"), self.control.encoded(value)
        )
        self.sync(self.folder)

    @staticmethod
    def sync(folder):
        fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def activate(self, plan):
        require(self.snapshot() == plan["before"], "state_changed_before_activation")
        temporary = self.software / (".around-activation-" + STAGE)
        require(
            not temporary.exists() and not temporary.is_symlink(),
            "activation_path_exists",
        )
        temporary.symlink_to(self.software / "releases" / CANDIDATE)
        os.replace(temporary, self.software / "current")
        self.sync(self.software)

    def install(self, plan):
        with sqlite3.connect(
            self.root / "state/campaign/queue.sqlite3", isolation_level=None
        ) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            require(
                dict(db.execute("SELECT * FROM papers WHERE ordinal=481").fetchone())
                == plan["before"]["target"],
                "queue_compare_and_swap",
            )
            db.execute(
                "UPDATE papers SET packet_path=? WHERE ordinal=481",
                (plan["new_packet"],),
            )
            db.commit()
        path = self.root / "state/campaign/reviews" / BATCH / (SHEET + "-around.json")
        self.control.put_once(path, self.control.encoded(plan["prepared"]))
        require(
            self.read(self.review_pointer) == plan["before"]["review_pointer"],
            "review_compare_and_swap",
        )
        self.resources.write_state(
            self.review_pointer,
            dict(report_path=str(path), report_sha256=digest(plan["prepared"])),
        )
        self.resources.write_state(
            self.application_pointer,
            dict(
                schema=POLICY,
                stage_sha256=STAGE,
                transaction_path=str(self.folder),
                prior_pressure_and_method_applications_preserved=True,
                old_audit=plan["before"]["audit_pointer"],
                packet_path=plan["new_packet"],
                scientific_acceptance=False,
                published=False,
            ),
        )

    def audit(self, plan):
        now = self.snapshot()
        require(
            now["active"] == CANDIDATE
            and now["ledger_sha256"] == plan["before"]["ledger_sha256"]
            and now["audit_pointer"] == plan["before"]["audit_pointer"]
            and now["throughput"] == plan["before"]["throughput"]
            and now["rate_wait"] == plan["before"]["rate_wait"],
            "pre_dispatch_state",
        )
        self.check_preserved(plan, now)
        self.resources.write_state(
            self.root / "state/campaign/status.json",
            dict(
                state="auditing",
                action="audit",
                batch_id=BATCH,
                phase_papers=500,
                at=self.campaign.stamp(),
                pid=os.getpid(),
                around_transaction_sha256=digest(plan),
            ),
        )
        self.campaign.worker(self.root, "audit", 481)

    def check_preserved(self, plan, now):
        before = plan["before"]
        for key in ("protected", "other_queue_sha256", "cache"):
            require(now[key] == before[key], "unrelated_state_changed")
        queue_after(before["target"], now["target"], plan["new_packet"])

    def finish(self, plan):
        from ingestion.materials_ner import aps_incomplete_quarantine as incomplete
        from ingestion.materials_ner import aps_case_reuse as reuse

        charge = check_growth(plan["before"]["ledger_sha256"], self.ledger())
        after = self.snapshot()
        self.check_preserved(plan, after)
        throughput_after(plan["before"]["throughput"], after["throughput"])
        report = self.campaign.completed_audit(
            self.root,
            BATCH,
            self.campaign.batch_packets(self.root, BATCH, 500),
            required_context_version=4,
        )
        require(
            report is not None and report["sheet_sha256"] == SHEET,
            "new_audit_not_replayed",
        )
        _, _, _, decision = reuse.prior_source(
            self.root, BATCH, self.read(self.audit_pointer)
        )
        fresh_verdict = check_verdicts(plan["reuse_plan"], decision)
        reports = deepcopy(plan["before"]["status"]["audit_reports"])
        require(sum(r["batch_id"] == BATCH for r in reports) == 1, "prior_status_scope")
        reports = [report if r["batch_id"] == BATCH else r for r in reports]
        partial = incomplete.replay_if_present(
            self.root, FAILED, self.campaign.batch_packets(self.root, FAILED, 500)
        )
        require(
            partial is not None and partial["unresolved_selected_rows"] == 6,
            "incomplete_scope_changed",
        )
        self.cohort.active_scope(self.root, self.campaign.policy(self.root))
        self.check_preserved(plan, self.snapshot())
        value = dict(
            incomplete.controller_result(self.root, reports, [partial]),
            at=self.campaign.stamp(),
            phase_papers=500,
            around_transaction_sha256=digest(plan),
        )
        self.resources.write_state(self.root / "state/campaign/status.json", value)
        self.resources.write_state(
            self.root / "state/campaign/notification-pending.json",
            {**value, "budget": self.campaign.status(self.root)["budget"]},
        )
        return dict(
            schema=POLICY,
            transaction_sha256=digest(plan),
            state=value["state"],
            job_id=JOB,
            new_cost_nanodollars=charge,
            reused_verdicts_unchanged=15,
            fresh_verdict=fresh_verdict,
            batch_audit=report,
            source_review_complete=False,
            complete_pipeline_papers_per_hour=None,
            published=False,
        )

    def fail(self, plan, error):
        value = dict(
            state="held",
            reason="around_audit_transaction_failed",
            error_type=type(error).__name__,
            at=self.campaign.stamp(),
            around_transaction_sha256=digest(plan),
            phase_papers=500,
        )
        self.resources.write_state(self.root / "state/campaign/status.json", value)
        self.resources.write_state(
            self.root / "state/campaign/notification-pending.json", value
        )
        self.event("failed", value)
