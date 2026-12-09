"""Fixed remaining partition after explicit indeterminate charge reconciliation.

Existing paid responses are read directly, never passed to the paid entry.
The two pre-dispatch stopped attempts and four protected WN requests are not
eligible. No request identity, scientific input or paid policy is regenerated.
"""
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import threading
from zoneinfo import ZoneInfo

import aps_ner_coverage_partition as original
import aps_ner_coverage_response_gate as coordination
import aps_ner_coverage_unattempted as predecessor
import aps_ner_empty_anchor_diagnostic as empty_anchor

RECONCILED = "e6ef49590bd3a7c5e1a52e9da3249088f5132e2f7af93b78bec41cb4248d941c"
FORENSIC = "649870d6ace716cee311580d8becdadeaf4a5bb552cfa33680ed4ab485f6258f"
EMPTY_JOB = "f1e63f8ed55314e954771a8623712b39ad8962347fe83c7a76119fed0b3062ff"
LEDGER = "2de205f203064499c5276c07dbfdcfe1ad0d589b44df7e03382ef447d169777d"
POLICY = "aps-coverage-remaining-successor/1"
digest, read, rows, stamp = original.digest, original.read, original.rows, original.stamp


def require(ok, reason):
    if not ok:
        raise ValueError("aps_coverage_remaining_" + reason)


def code_pins():
    return predecessor.code_pins() | {
        Path(m).name: hashlib.sha256(Path(m).read_bytes()).hexdigest()
        for m in (__file__, empty_anchor.__file__)}


def replay_paid(root, source, request, piece, funds, account, row):
    validation = json.loads(row["receipt_json"]).get("response_validation_policy")
    if validation is None:
        return original.replay_paid(root, source, request, piece, funds, account, row)
    require(validation == empty_anchor.POLICY, "unknown_response_validation_policy")
    value = empty_anchor.replay(root, source, piece, account, row)
    require(json.loads(row["config_json"]) == funds and row["reserved"] == request["worst_nanodollars"]
            and value["part"]["job_id"] == request["job_id"]
            and value["part"]["chunk_sha256"] == request["chunk_sha256"], "diagnostic_request_binding")
    return value


def _paid_from_fixed_source(root, source, piece, runtime, funds):
    """Caller holds ResponseGate; each branch uses the same one provider call."""
    from ingestion.materials_ner import aps_ner_audit as audit, aps_coverage_calibration as coverage

    try:
        return audit._paid_chunk_from_source_pin(root, source, piece, runtime, funds, original.SOURCE,
                                                  policy=audit.COVERAGE_ENUM_POLICY)
    except ValueError as error:
        if str(error) != "aps_audit_return_requires_review":
            raise
    try:
        return coverage.reconcile_diagnostic(root, source, piece, policy=audit.COVERAGE_ENUM_POLICY)
    except ValueError as error:
        if str(error) != "aps_audit_verdict_not_source_bound":
            raise
    ledger = rows(root, "ner/campaign/budget.sqlite3", "attempts", "job_id")
    job = audit._job_id_from_source_pin(original.SOURCE, piece, policy=audit.COVERAGE_ENUM_POLICY)
    current = next(v for v in ledger if v["job_id"] == job)
    result = empty_anchor.reconcile(root, source, piece, runtime.credential_instance, current,
                                     expected_ledger=ledger)
    return result["part"], result["records"]


def select_requests(requests, proof):
    """Keep all original indices, including the two attempts that may not retry."""
    mapping = {v["index"]: v for v in requests}
    require(len(mapping) == len(requests), "duplicate_request_index")
    paid = {v["index"] for v in proof["verified_parts"]}
    stopped = {v["index"] for v in proof["pre_dispatch_stopped"]}
    untouched = set(proof["untouched_request_indices"])
    protected = set(proof["protected_request_indices"])
    groups = [paid, stopped, untouched, protected]
    require(sum(map(len, groups)) == len(set.union(*groups)) == len(requests)
            and set.union(*groups) == set(mapping), "partition_overlap_or_omission")
    require(protected == {v["index"] for v in requests if v["protected_source_hold"] is not None},
            "protected_partition_changed")
    require(all(mapping[v["index"]]["job_id"] == v["job_id"] for v in proof["pre_dispatch_stopped"])
            and all(mapping[v["index"]]["job_id"] == v["part"]["job_id"] for v in proof["verified_parts"]),
            "prior_job_changed")
    return [mapping[i] for i in sorted(untouched)]


def unchanged_snapshot(before, now):
    mutable = {"state/campaign/throughput.json", "state/campaign/local-rate-wait.json",
               "state/campaign/coverage-remaining-progress.json", "state/campaign/coverage-phase500-partial-current.json"}
    for first, second in [(before["files"], now["files"]),
                          (before["fingerprint"]["files"], now["fingerprint"]["files"])]:
        require({k:v for k,v in first.items() if k not in mutable}
                == {k:v for k,v in second.items() if k not in mutable}, "protected_files_changed")
    require(all(now[k] == before[k] for k in ("cache", "queue")), "queue_or_cache_changed")
    require(all(now["fingerprint"][k] == before["fingerprint"][k] for k in ("active_release", "status")),
            "production_changed")
    require(now["fingerprint"]["rows"]["campaign_holds"] == before["fingerprint"]["rows"]["campaign_holds"],
            "campaign_hold_changed")


class Runtime:
    def __init__(self, root):
        from aps_ner_vp_repair_stage import require_guard, runtime_pin
        from ingestion.materials_ner import aps_control, aps_resources

        self.root = Path(root).resolve(strict=True)
        require_guard(self.root)
        runtime_pin(original.prepared.RELEASE)
        self.control, self.resources = aps_control, aps_resources
        self.folder = self.root / "state/campaign/coverage-remaining-successors" / RECONCILED
        require(not self.folder.exists() and not self.folder.is_symlink(), "journal_exists_no_reentry")
        self.proof = read(self.root, f"reports/aps-empty-anchor-reconciliation-execution-{RECONCILED}.json", RECONCILED)
        self.forensic = read(self.root, f"reports/aps-coverage-empty-anchor-forensic-{FORENSIC}.json", FORENSIC)
        self.parent = self.root / "state/campaign/coverage-untouched-successors" / predecessor.FORENSIC
        self.parent_plan = read(self.root, self.parent / "admission.json", self.forensic["plan_sha256"])
        held = read(self.root, self.parent / "held.json", self.forensic["held_sha256"])
        require(held["state"] == "held_no_automatic_reentry"
                and held["ledger_sha256"] == self.forensic["ledger_sha256"]
                and self.proof["forensic_sha256"] == FORENSIC and self.proof["source_sha256"] == original.SOURCE
                and self.proof["ledger_sha256"] == LEDGER and self.proof["new_provider_requests"] == 0
                and self.proof["change_in_assessed_nanodollars"] == 0
                and self.proof["state"] == "known_diagnostic_charge_reconciled"
                and self.proof["old_held_journals_unchanged"] is True, "reconciled_parent_identity")
        self.reconciliation = self.root / "state/campaign/empty-anchor-reconciliations" / EMPTY_JOB
        complete = read(self.root, self.reconciliation / "complete.json")
        require(complete["state"] == "known_diagnostic_charge_reconciled"
                and complete["report_sha256"] == RECONCILED
                and read(self.root, complete["report_path"], RECONCILED) == self.proof, "reconciliation_not_complete")
        self.before = original.prepared.snapshot(self.root)
        self.baseline = self.ledger()
        require(len(self.baseline) == 3704 and digest(self.baseline) == LEDGER
                and all(v["state"] == "settled" for v in self.baseline)
                and sum(v["assessed"] for v in self.baseline) == 5588638350, "settled_baseline_changed")
        self.preflight, self.source, self.requests, self.pieces = original.load_fixed(self.root)
        self.selected = select_requests(self.requests, self.proof)
        require(len(self.selected) == 179 and len(self.proof["verified_parts"]) == 184
                and len(self.proof["pre_dispatch_stopped"]) == 2, "fixed_successor_scope")
        self.allowed = {v["job_id"]:v for v in self.selected}
        self.code = code_pins()
        require(predecessor.code_pins() == self.forensic["code"] == self.parent_plan["code"], "parent_code_changed")
        self.parent_files = self.parent_manifest()
        self.verified, self.launched = {}, set()
        self.gate, self.lock = coordination.ResponseGate(), threading.RLock()
        self.intent_written = False
        self.existing_responses = {json.loads(v["receipt_json"] or "{}").get("response_id") for v in self.baseline} - {None}

    def ledger(self):
        return rows(self.root, "ner/campaign/budget.sqlite3", "attempts", "job_id")

    def parent_manifest(self):
        values = {}
        first = self.root / "state/campaign/coverage-partition-transactions" / original.SOURCE
        shapes = [(first, {"admission.json", "intent.json", "held.json", "original-ledger.json", "protected-snapshot.json"}),
                  (self.parent, {"admission.json", "intent.json", "held.json", "baseline-ledger.json", "protected-snapshot.json", "retained-files.json"}),
                  (self.reconciliation, {"admission.json", "before-ledger.json", "protected-snapshot.json", "intent.json", "verified.json", "complete.json"})]
        for folder, names in shapes:
            require(folder.resolve(strict=True) == folder and {p.name for p in folder.iterdir()} == names,
                    "parent_journal_shape")
            for path in folder.iterdir():
                require(path.is_file() and not path.is_symlink(), "parent_journal_shape")
                values[str(path.relative_to(self.root))] = hashlib.sha256(path.read_bytes()).hexdigest()
        require({p.name:values[str(p.relative_to(self.root))] for p in first.iterdir()}
                == self.parent_plan["parent_journal"], "original_parent_journal_changed")
        return values

    def retained_requests(self):
        """Read every historical request again; reuse only the exact fixed 184 parts."""
        historical = read(self.root, "reports/phase500-acceptance-coverage/" + original.PREFLIGHT + "/history.json",
                          self.preflight["historical_request_check_sha256"])
        initial = self.root / "state/campaign/coverage-partition-transactions" / original.SOURCE
        initial_plan = read(self.root, initial / "admission.json")
        original_ledger = original.read_requests(self.root, initial / "original-ledger.json",
                                                initial_plan["original_ledger_sha256"])
        old = {v["job_id"]:v for v in original_ledger}
        current = {v["job_id"]:v for v in self.baseline}
        require(all(current.get(k) == v for k,v in old.items()), "original_3520_changed")
        bodies = {v["request_sha256"] for v in self.selected}
        require(len(bodies) == len(self.selected) and not set(self.allowed) & set(current), "paid_or_duplicate_request")
        expected_directories, total_bytes = set(), 0
        self.retained_files = {}
        for pin in historical["all_campaign_request_pins"]:
            directory = self.root / "ner/campaign/attempts" / pin["job_id"]
            require(directory.resolve(strict=True) == directory, "historical_attempt_path")
            raw = original.prepared.bounded(directory / "request.json")
            job = original.prepared.bounded(directory / "job.json")
            require(hashlib.sha256(raw).hexdigest() == pin["request_bytes_sha256"]
                    and hashlib.sha256(job).hexdigest() == pin["job_bytes_sha256"]
                    and digest(json.loads(raw)) not in bodies, "historical_request_changed_or_repeated")
            expected_directories.add(directory.name)
            total_bytes += len(raw)
            for name, value in (("request.json", raw), ("job.json", job)):
                self.retained_files[str((directory / name).relative_to(self.root))] = hashlib.sha256(value).hexdigest()
        base = [v for v in original_ledger if v["job_id"].startswith("baseline:")]
        require(original.prepared.baseline_history(self.root, base, {v["request_sha256"] for v in self.requests})
                == historical["imported_baseline_proofs"], "imported_baseline_changed")
        for item in self.proof["verified_parts"]:
            index = item["index"]
            request = self.requests[index]
            require(request["job_id"] in current and request["request_sha256"] not in bodies,
                    "previous_part_repeated")
            value = replay_paid(self.root, self.source, request, self.pieces[index], self.funds,
                                         self.api.credential_instance, current[request["job_id"]])
            require(value == {k:v for k,v in item.items() if k != "index"}, "prior_paid_return_changed")
            self.verified[index] = value
            expected_directories.add(request["job_id"])
        require(set(current) - set(old) == {v["part"]["job_id"] for v in self.verified.values()}, "unknown_history_growth")
        for item in self.proof["pre_dispatch_stopped"]:
            directory = self.root / "ner/campaign/attempts" / item["job_id"]
            require(not directory.is_symlink() and {v.name for v in directory.iterdir()} == {"lock", "request.json"},
                    "stopped_attempt_changed")
            for name, pin in item["files"].items():
                path = directory / name
                require(not path.is_symlink() and hashlib.sha256(path.read_bytes()).hexdigest() == pin["sha256"],
                        "stopped_attempt_bytes_changed")
                self.retained_files[str(path.relative_to(self.root))] = pin["sha256"]
            expected_directories.add(item["job_id"])
        for index in [*self.proof["untouched_request_indices"], *self.proof["protected_request_indices"]]:
            directory = self.root / "ner/campaign/attempts" / self.requests[index]["job_id"]
            require(not directory.exists() and not directory.is_symlink(), "untouched_or_protected_attempt_exists")
        entries = list((self.root / "ner/campaign/attempts").iterdir())
        require(all(v.is_dir() and not v.is_symlink() for v in entries)
                and {v.name for v in entries} == expected_directories, "orphan_or_unexpected_attempt")
        require(self.parent_manifest() == self.parent_files, "parent_journal_changed")
        self.retained_directories = expected_directories
        return dict(all_ledger_rows=3704, fresh_original_request_bytes=total_bytes, exact_request_matches=0,
                    retained_semantic_check_sha256=self.preflight["historical_request_check_sha256"],
                    original_requests_fresh_byte_checked=True, fixed_scope_paid_parts_replayed=184,
                    untouched_requests=179, pre_dispatch_stopped=2, protected_requests=4,
                    retained_file_manifest_sha256=digest(self.retained_files),
                    no_new_scientific_identity=True, no_global_semantic_equivalence_claim=True)

    def retained_final(self):
        """No prior attempt is writable, including either pre-dispatch stop."""
        for relative, pin in self.retained_files.items():
            path = self.root / relative
            require(path.resolve(strict=True) == path and path.is_file()
                    and hashlib.sha256(original.prepared.bounded(path)).hexdigest() == pin,
                    "retained_attempt_changed")
        for item in self.proof["pre_dispatch_stopped"]:
            directory = self.root / "ner/campaign/attempts" / item["job_id"]
            require({v.name for v in directory.iterdir()} == {"lock", "request.json"}, "stopped_attempt_changed")
        entries = list((self.root / "ner/campaign/attempts").iterdir())
        require(all(v.is_dir() and not v.is_symlink() for v in entries)
                and {v.name for v in entries} == self.retained_directories | set(self.allowed),
                "final_attempt_inventory_changed")

    def controls(self, dois):
        from ingestion.materials_ner import aps_ner_audit as audit

        self.resources.before_dispatch()
        self.control.check_scope(self.root, "model")
        require(code_pins() == self.code, "successor_code_changed")
        require((self.root.parent / "materials-aps-ner-software/current").resolve().name == original.prepared.RELEASE,
                "active_release_changed")
        require(digest(read(self.root, "control/campaign.json")) == self.campaign_pin
                and digest(read(self.root, "control/campaign-budget.json")) == self.budget_pin,
                "controls_changed")
        for doi in dois:
            audit.authorize(self.root, doi, "model")

    def preserved(self, final=False):
        unchanged_snapshot(self.before, original.prepared.snapshot(self.root))
        require(self.parent_manifest() == self.parent_files, "parent_journal_changed")
        fresh = original.ledger_growth(self.baseline, self.ledger(), self.allowed, inflight=not final)
        with sqlite3.connect((self.root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
            require(db.execute("SELECT COUNT(*) FROM campaign_hold").fetchone()[0] == 0, "campaign_hold")
        if final:
            require(set(fresh) == set(self.allowed), "successor_incomplete")
        return fresh

    def admit(self):
        import aps_ner_campaign as campaign
        import aps_ner_cohort500 as cohort
        from aps_ner_partial_transaction import parse_disk
        from ingestion.materials_ner import aps_ner_audit as audit, aps_local_cache as cache

        cfg = campaign.policy(self.root)
        raw_funds = read(self.root, "control/campaign-budget.json")
        self.api = audit.load_runtime(Path(cfg["profile_path"]))
        require(cfg["key_slot"] == self.api.profile["key_slot"] == "key-03"
                and self.api.credential_instance == self.parent_plan["account_ref"], "credential_scope_changed")
        self.funds = audit.budget.validate_budget(self.root / "control/campaign-budget.json", self.api.profile)
        cohort.budget_contract(self.funds)
        self.campaign_pin, self.budget_pin = digest(cfg), digest(raw_funds)
        scope = cohort.coverage_scope(self.root)
        source = original.final_scope.prepare(self.root, batch_ids=scope["batch_ids"], expanded=True)
        source.update(phase_scope=scope, packing_policy=cohort.PACKING)
        require(source == self.source, "fresh_source_changed")
        history = self.retained_requests()
        self.controls({doi for v in self.selected for doi in v["dois"]})
        for request in self.selected:
            require(request["worst_nanodollars"] == audit.budget.maximum_cost(
                self.funds, request["max_input_tokens"], request["max_output_tokens"]), "price_changed")
        worst = sum(v["worst_nanodollars"] for v in self.selected)
        day = datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Singapore")).replace(hour=0,minute=0,second=0,microsecond=0)
        daily = sum(v["assessed"] for v in self.baseline if datetime.fromisoformat(v["at"]) >= day)
        require(daily + worst <= 40*10**9, "daily_budget")
        with closing(audit.budget.open_ledger(self.root / "ner/campaign")) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                audit.budget.campaign_admission(db, self.funds, worst)
                require([dict(v) for v in db.execute("SELECT * FROM attempts ORDER BY job_id")] == self.baseline,
                        "atomic_baseline_changed")
                db.commit()
            except BaseException:
                if db.in_transaction:
                    db.rollback()
                raise
        remote = subprocess.run(["ssh", "-4", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes", "-oConnectTimeout=10",
                                 "jzis-vps2", "df -Pk /data/sclib/aps-ner-v1"],
                                capture_output=True, text=True, timeout=30, check=True)
        vps_free = parse_disk(remote.stdout)
        free, count = shutil.disk_usage(self.root).free, len(cache.inventory(self.root)[1])
        require(free >= 100*1024**3 and count <= 200 and self.preserved() == {}, "admission_capacity_or_mutation")
        self.plan = dict(schema=POLICY, at=stamp(), prior_reconciliation_sha256=RECONCILED,
                         source_sha256=original.SOURCE, preflight_sha256=original.PREFLIGHT,
                         code=self.code, baseline_ledger_sha256=LEDGER, parent_journal=self.parent_files,
                         proposed_job_ids=list(self.allowed), proposed_requests=179, retained_paid_requests=184,
                         pre_dispatch_stopped=2, protected_requests=4, whole_source_cases=300,
                         whole_successor_worst_nanodollars=worst, settled_nanodollars=5588638350,
                         today_settled_nanodollars=daily, historical_request_check=history,
                         mac_free_bytes=free, vps_free_bytes=vps_free, local_papers=count,
                         key_slot="key-03", account_ref=self.api.credential_instance,
                         budget_configuration_sha256=digest(self.funds), balance_claimed=False,
                         automatic_reentry=False, entire_source_coverage_complete=False, published=False)

    def progress(self, state):
        new = {i:v for i,v in self.verified.items() if self.requests[i]["job_id"] in self.allowed}
        self.resources.write_state(self.root / "state/campaign/coverage-remaining-progress.json",
            dict(schema=POLICY, at=stamp(), state=state, source_sha256=original.SOURCE, prior_reconciliation_sha256=RECONCILED,
                 pid=__import__("os").getpid(), new_verified_requests=len(new), proposed_new_requests=179,
                 retained_paid_requests=184, total_verified_requests=len(self.verified), pre_dispatch_stopped=2,
                 protected_requests=4, new_settled_nanodollars=sum(v["assessed_nanodollars"] for v in new.values()),
                 entire_source_coverage_complete=False, scientific_acceptance=False, published=False))

    def dispatch(self, request):
        from ingestion.materials_ner import aps_ner_audit as audit

        session = audit.budget.dispatch_session.get()
        require(session is not None, "bounded_session_required")
        job, index = request["job_id"], request["index"]
        with self.gate.request(self.api, stop_if=session.failed.is_set) as api:
            with self.lock:
                require(job in self.allowed and job not in self.launched, "duplicate_dispatch")
                directory = self.root / "ner/campaign/attempts" / job
                require(not directory.exists() and not directory.is_symlink(), "attempt_exists_no_retry")
                self.controls(request["dois"])
                original.ledger_growth(self.baseline, self.ledger(), self.allowed, inflight=True)
                self.launched.add(job)
            part, _ = _paid_from_fixed_source(self.root, self.source, self.pieces[index], api, self.funds)
            with self.lock:
                ledger = {v["job_id"]:v for v in self.ledger()}
                value = replay_paid(self.root, self.source, request, self.pieces[index], self.funds,
                                             self.api.credential_instance, ledger[job])
                require(value["part"] == part, "paid_part_changed")
                require(part["response_id"] not in self.existing_responses
                        and part["response_id"] not in {v["part"]["response_id"] for v in self.verified.values()},
                        "response_reused")
                require(part["model"] == next(iter(self.verified.values()))["part"]["model"], "model_changed")
                self.verified[index] = value
                self.progress("running")
            return part

    def finish(self):
        from ingestion.materials_ner import aps_ner_audit as audit

        fresh = self.preserved(final=True)
        self.retained_final()
        require(len(self.verified) == 363, "verified_scope_incomplete")
        ledger = {v["job_id"]:v for v in self.ledger()}
        for i,value in self.verified.items():
            require(replay_paid(self.root, self.source, self.requests[i], self.pieces[i], self.funds,
                    self.api.credential_instance, ledger[self.requests[i]["job_id"]]) == value, "final_independent_replay")
        outcome = original.partition_records(self.source, self.requests, self.verified, audit.aggregate)
        missing = {i for v in outcome["incomplete_cases"] + outcome["deferred_cases"] for i in v["missing_chunk_indices"]}
        require(missing == {v["index"] for v in self.proof["pre_dispatch_stopped"]}
                | set(self.proof["protected_request_indices"]), "unreviewed_denominator_changed")
        report = dict(schema=POLICY, state="untouched_partition_completed", at=stamp(), plan_sha256=digest(self.plan),
                      prior_reconciliation_sha256=RECONCILED, source_sha256=original.SOURCE,
                      new_provider_requests=179, retained_paid_requests=184,
                      verified_parts=[dict(index=i,**v) for i,v in sorted(self.verified.items())],
                      new_settled_nanodollars=sum(v["assessed"] for v in fresh.values()),
                      diagnostic_verdict_counts=dict(Counter(v["verdict"] for v in outcome["diagnostic_records"])), **outcome)
        path = self.root / "reports" / ("aps-coverage-remaining-execution-" + digest(report) + ".json")
        pointer = dict(report_path=str(path), report_sha256=digest(report))
        original.prepared.save_artifacts(self.root, [(path,report), (self.folder/"verified.json",pointer),
            (self.folder/"complete.json",dict(at=stamp(),state="untouched_partition_completed",**pointer))])
        self.resources.write_state(self.root / "state/campaign/coverage-phase500-partial-current.json",pointer)
        self.progress("untouched_partition_completed")
        self.preserved(final=True)
        return pointer

    def run(self):
        from aps_ner_coverage_dispatch import ordered_map

        self.admit()
        require(not self.folder.exists() and self.preserved() == {}, "before_intent_changed")
        original.prepared.save_artifacts(self.root, [(self.folder/"admission.json",self.plan),
            (self.folder/"baseline-ledger.json",self.baseline), (self.folder/"protected-snapshot.json",self.before),
            (self.folder/"retained-files.json",self.retained_files),
            (self.folder/"intent.json",dict(schema=POLICY,at=stamp(),plan_sha256=digest(self.plan),
                                           prior_reconciliation_sha256=RECONCILED,automatic_reentry=False))])
        self.intent_written = True
        try:
            self.progress("running")
            results = ordered_map(self.root,self.funds,self.dispatch,self.selected)
            require(len(results) == 179, "dispatch_count")
            return self.finish()
        except BaseException as error:
            original.prepared.save_artifacts(self.root, [(self.folder/"held.json",dict(schema=POLICY,at=stamp(),
                state="held_no_automatic_reentry",error_type=type(error).__name__,error=str(error),
                verified_request_indices=sorted(self.verified),ledger_sha256=digest(self.ledger()),
                source_sha256=original.SOURCE,scientific_acceptance=False,published=False))])
            self.progress("held_no_automatic_reentry")
            raise
