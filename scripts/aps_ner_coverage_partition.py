"""One-shot paid diagnostics for the fixed permitted portion of phase 500.

The complete 300-case source remains the denominator. WN's two cases and four
requests stay explicitly deferred; this module cannot finish whole coverage,
promote a scientific candidate, change the queue, or grant publication.
"""
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import threading

import aps_ner_acceptance_matrix as prepared
import aps_ner_coverage_final_scope as final_scope

POLICY = "aps-bounded-coverage-partition/1"
PREFLIGHT = "84cf33bdb83010b8587ddafcc89d67c3d945f851910abdd74280e27a69367b62"
SOURCE = "173af715fa051ea6a6d457f35dc0ca000dca3ef30dd38988b6f6609e51c29623"
WORST = 6211165750
digest, read, rows = prepared.digest, prepared.read, prepared.rows


def require(ok, reason):
    if not ok:
        raise ValueError("aps_coverage_partition_" + reason)


def stamp():
    return datetime.now(timezone.utc).isoformat()


def source_code():
    import aps_ner_coverage_dispatch as dispatch
    return {Path(m.__file__).name: hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()
            for m in (prepared, final_scope, dispatch)} | {
                Path(__file__).name: hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}


def ledger_growth(before, current, planned, *, inflight=False):
    old = {r["job_id"]: r for r in before}
    actual = {r["job_id"]: r for r in current}
    require(len(old) == len(before) and len(actual) == len(current), "duplicate_ledger_identity")
    require(all(actual.get(k) == v for k, v in old.items()), "old_ledger_changed")
    fresh = {k: v for k, v in actual.items() if k not in old}
    require(set(fresh) <= set(planned), "unplanned_ledger_growth")
    for job, row in fresh.items():
        require(row["reserved"] == planned[job]["worst_nanodollars"], "reservation_bound_changed")
        require(row["state"] == "settled" or inflight and row["state"] == "reserved",
                "unknown_or_provider_hold")
        if row["state"] == "settled":
            require(type(row["assessed"]) is int and 0 <= row["assessed"] <= row["reserved"],
                    "charge_outside_bound")
        else:
            require(row["assessed"] is None, "reserved_charge_shape")
    return fresh


def partition_records(source, requests, verified, aggregate):
    """Aggregate only cases with every actual part; never invent deferred votes."""
    require(len({c["row_id"] for c in source["cases"]}) == len(source["cases"]), "duplicate_source_case")
    expected = {r["index"]: r for r in requests}
    require(len(expected) == len(requests) and set(verified) <= set(expected), "unknown_part")
    need = {c["row_id"]: set() for c in source["cases"]}
    for request in requests:
        for rid in request["row_ids"]:
            require(rid in need, "unknown_planned_row")
            need[rid].add(request["index"])
    require(all(need.values()), "unpartitioned_case")
    complete, deferred, pending = [], [], []
    for case in source["cases"]:
        rid = case["row_id"]
        missing = need[rid] - set(verified)
        if not missing:
            complete.append(case)
        else:
            entry = dict(row_id=rid, missing_chunk_indices=sorted(missing),
                         verified_chunk_indices=sorted(need[rid] & set(verified)), verdict=None)
            if all(expected[i]["protected_source_hold"] for i in missing):
                entry["state"] = "deferred_protected_source"
                deferred.append(entry)
            else:
                entry["state"] = "incomplete_unreviewed"
                pending.append(entry)
    complete_ids = {c["row_id"] for c in complete}
    records = []
    for i in sorted(verified):
        require(expected[i]["protected_source_hold"] is None, "protected_part_was_paid")
        part_rows = verified[i]["records"]
        require(len(part_rows) == len(expected[i]["row_ids"])
                and {v["row_id"] for v in part_rows} == set(expected[i]["row_ids"]), "part_row_binding")
        records.extend(v for v in part_rows if v["row_id"] in complete_ids)
    combined = aggregate(dict(cases=complete), records) if complete else []
    require({r["row_id"] for r in combined} == complete_ids and len(combined) == len(complete),
            "aggregate_scope")
    return dict(total_source_cases=len(source["cases"]), complete_diagnostic_cases=len(complete),
                diagnostic_records=combined, deferred_cases=deferred, incomplete_cases=pending,
                entire_source_coverage_complete=False, scientific_acceptance=False, published=False)


def read_requests(root, path, pin):
    """The fixed request artifact is an array, unlike control objects."""
    path = root / path
    require(path.resolve(strict=True) == path and path.is_relative_to(root), "request_artifact_path")
    value = json.loads(path.read_bytes())
    require(isinstance(value, list) and all(isinstance(r, dict) for r in value)
            and digest(value) == pin, "request_artifact_identity")
    return value


def load_fixed(root):
    from ingestion.materials_ner import aps_ner_audit as audit
    from ingestion.materials_ner.aps_wn_source_overlay import deny_protected_dispatch

    report = read(root, f"reports/aps-phase500-acceptance-coverage-preflight-{PREFLIGHT}.json", PREFLIGHT)
    folder = root / "reports/phase500-acceptance-coverage" / PREFLIGHT
    source = read(root, folder / "source.json", SOURCE)
    requests = read_requests(root, folder / "requests.json", report["requests_sha256"])
    pieces = audit.chunks(source, policy=audit.COVERAGE_ENUM_POLICY)
    require(report["provider_calls"] == 0 and report["production_changed"] is False
            and report["release"] == prepared.RELEASE and report["execution_ready"] is False,
            "preflight_identity")
    require(len(source["cases"]) == 300 and len(requests) == len(pieces) == 369, "fixed_scope")
    for i, (request, piece) in enumerate(zip(requests, pieces, strict=True)):
        require(request["index"] == i and request["chunk_sha256"] == digest(piece)
                and read(root, folder / "chunks" / f"{i:04d}-{digest(piece)}.json") == piece,
                "chunk_identity")
        body = audit.request_body(piece, policy=audit.COVERAGE_ENUM_POLICY)
        require(request["request_sha256"] == digest(body)
                and request["job_id"] == audit._job_id_from_source_pin(SOURCE, piece, policy=audit.COVERAGE_ENUM_POLICY)
                and request["row_ids"] == [c["row_id"] for c in piece["cases"]], "request_identity")
        hold = None
        try:
            deny_protected_dispatch(source, piece)
        except ValueError as error:
            require(str(error) == "aps_wn_overlay_protected_source_new_payment_denied", "unexpected_source_hold")
            hold = str(error)
        require(hold == request["protected_source_hold"], "protected_partition_changed")
    allowed = [r for r in requests if r["protected_source_hold"] is None]
    require(len(allowed) == 365 and len({r["job_id"] for r in requests}) == 369
            and sum(r["worst_nanodollars"] for r in allowed) == WORST, "permitted_scope_changed")
    return report, source, requests, pieces


def replay_paid(root, source, request, piece, funds, account, ledger_row):
    from ingestion.materials_ner import aps_ner_audit as audit, aps_coverage_calibration as coverage

    require(request["protected_source_hold"] is None, "protected_replay")
    job = request["job_id"]
    folder = root / "ner/campaign/attempts" / job
    body = audit.request_body(piece, policy=audit.COVERAGE_ENUM_POLICY)
    require(read(root, folder / "request.json") == body
            and read(root, folder / "dispatch-intent.json") == dict(job_id=job, request_body_sha256=digest(body))
            and read(root, folder / "job.json") ==
            dict(kind=audit.COVERAGE_ENUM_POLICY, job_id=job, key_slot="key-03", account_ref=account,
                 input_sha256=SOURCE, chunk_sha256=digest(piece)), "actual_request_binding")
    raw, http = audit.retained_return(folder, body)
    require(http["http_status"] == 200, "non_success_http")
    records, failures = coverage.diagnostic_rows(raw, piece, policy=audit.COVERAGE_ENUM_POLICY)
    require(ledger_row["state"] == "settled" and ledger_row["job_id"] == job
            and json.loads(ledger_row["config_json"]) == funds
            and ledger_row["doi"] == "source-audit:" + source["batch_id"]
            and ledger_row["reserved"] == request["worst_nanodollars"]
            and ledger_row["assessed"] == audit.budget.usage_cost(funds, raw["usage"]), "settled_charge")
    receipt = json.loads(ledger_row["receipt_json"])
    require(receipt["response_sha256"] == http["response_sha256"] and receipt["response_id"] == raw["id"]
            and receipt["http"] == http and receipt["job_id"] == job, "settled_receipt")
    require(receipt["budget"] == dict(currency="USD", unit="nanodollar",
            reserved=ledger_row["reserved"], estimated_upper_cost=ledger_row["assessed"],
            price_version=funds["price_version"], budget_configuration_sha256=digest(funds),
            actual_invoice_reconciled=False), "receipt_budget_binding")
    if failures:
        require(receipt["state"] == "audit_diagnostic_quarantined"
                and receipt["scientific_verdict_accepted"] is False, "unbound_diagnostic_not_reconciled")
        proof = read(root, receipt["local_reconciliation"]["path"], receipt["local_reconciliation"]["sha256"])
        require(proof["job_id"] == job and proof["response_sha256"] == http["response_sha256"]
                and proof["records"] == records and proof["binding_failures"] == failures
                and proof["original_receipt"] == receipt["prior_validation_receipt"]
                and proof["new_provider_requests"] == 0, "local_reconciliation_proof")
    else:
        require(receipt["state"] == "audit_completed", "completed_receipt_state")
    part = dict(job_id=job, response_sha256=http["response_sha256"], response_id=raw["id"],
                model=raw["model"], chunk_sha256=digest(piece))
    return dict(part=part, records=records, binding_failures=failures,
                assessed_nanodollars=ledger_row["assessed"], ledger_row_sha256=digest(ledger_row))


class Runtime:
    def __init__(self, root):
        from aps_ner_vp_repair_stage import require_guard, runtime_pin
        from ingestion.materials_ner import aps_control, aps_resources

        self.root = Path(root).resolve(strict=True)
        require_guard(self.root)
        runtime_pin(prepared.RELEASE)
        self.control, self.resources = aps_control, aps_resources
        self.folder = self.root / "state/campaign/coverage-partition-transactions" / SOURCE
        require(not self.folder.exists() and not self.folder.is_symlink(), "intent_exists_no_reentry")
        self.before = prepared.snapshot(self.root)
        self.original_ledger = self.ledger()
        self.report, self.source, self.requests, self.pieces = load_fixed(self.root)
        self.allowed = {r["job_id"]: r for r in self.requests if r["protected_source_hold"] is None}
        self.code = source_code()
        self.verified, self.launched = {}, set()
        self.lock = threading.RLock()
        self.intent_written = False
        self.original_responses = {json.loads(r["receipt_json"] or "{}").get("response_id")
                                   for r in self.original_ledger} - {None}

    def ledger(self):
        return rows(self.root, "ner/campaign/budget.sqlite3", "attempts", "job_id")

    def preserved(self, *, final=False):
        now = prepared.snapshot(self.root)
        allowed_files = {"state/campaign/throughput.json", "state/campaign/local-rate-wait.json",
                         "state/campaign/coverage-partition-progress.json",
                         "state/campaign/coverage-phase500-partial-current.json"}
        for container in ("files",):
            require({k: v for k, v in now[container].items() if k not in allowed_files}
                    == {k: v for k, v in self.before[container].items() if k not in allowed_files},
                    "protected_evidence_changed")
        require({k: v for k, v in now["fingerprint"]["files"].items() if k not in allowed_files}
                == {k: v for k, v in self.before["fingerprint"]["files"].items() if k not in allowed_files},
                "protected_control_changed")
        require(now["cache"] == self.before["cache"] and now["queue"] == self.before["queue"]
                and now["fingerprint"]["active_release"] == self.before["fingerprint"]["active_release"]
                and now["fingerprint"]["status"] == self.before["fingerprint"]["status"], "production_changed")
        fresh = ledger_growth(self.original_ledger, self.ledger(), self.allowed, inflight=not final)
        with sqlite3.connect((self.root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
            require(db.execute("SELECT COUNT(*) FROM campaign_hold").fetchone()[0] == 0, "campaign_hold")
        if final:
            require(set(fresh) == set(self.allowed), "permitted_ledger_incomplete")
        return fresh

    def controls(self, dois=None):
        from ingestion.materials_ner import aps_ner_audit as audit

        self.resources.before_dispatch()
        self.control.check_scope(self.root, "model")
        require(source_code() == self.code, "executor_code_changed")
        require((self.root.parent / "materials-aps-ner-software/current").resolve().name == prepared.RELEASE,
                "active_release_changed")
        require(digest(read(self.root, "control/campaign.json")) == self.campaign_pin
                and digest(read(self.root, "control/campaign-budget.json")) == self.budget_pin,
                "campaign_or_budget_changed")
        for doi in self.dispatch_dois if dois is None else dois:
            audit.authorize(self.root, doi, "model")

    def admit(self):
        import aps_ner_campaign as campaign
        import aps_ner_cohort500 as cohort
        from aps_ner_partial_transaction import parse_disk
        from ingestion.materials_ner import aps_ner_audit as audit, aps_local_cache as cache

        require(self.before["fingerprint"]["status"]["state"] == "awaiting_scientific_and_coverage_acceptance",
                "phase_not_awaiting_acceptance")
        cfg = campaign.policy(self.root)
        scope = cohort.coverage_scope(self.root)
        fresh = final_scope.prepare(self.root, batch_ids=scope["batch_ids"], expanded=True)
        fresh.update(phase_scope=scope, packing_policy=cohort.PACKING)
        require(fresh == self.source, "fresh_source_changed")
        history = prepared.request_history(self.root, self.original_ledger, self.source, self.requests)
        require(digest(history) == self.report["historical_request_check_sha256"], "fresh_history_changed")
        require(all(not (self.root / "ner/campaign/attempts" / r["job_id"]).exists() for r in self.requests),
                "planned_attempt_exists")
        funds = read(self.root, "control/campaign-budget.json")
        money = prepared.zero_budget(self.original_ledger, funds, datetime.now(timezone.utc))
        require(money["settled_nanodollars"] + WORST < 25 * 10**9
                and money["today_settled_nanodollars"] + WORST <= 40 * 10**9, "whole_partition_budget")
        self.api = audit.load_runtime(Path(cfg["profile_path"]))
        require(cfg["key_slot"] == self.api.profile["key_slot"] == "key-03", "selected_key")
        self.funds = audit.budget.validate_budget(self.root / "control/campaign-budget.json", self.api.profile)
        cohort.budget_contract(funds)
        self.campaign_pin, self.budget_pin = digest(cfg), digest(funds)
        self.dispatch_dois = {d for request in self.allowed.values() for d in request["dois"]}
        self.controls()
        with closing(audit.budget.open_ledger(self.root / "ner/campaign")) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                audit.budget.campaign_admission(db, self.funds, WORST)
                require([dict(r) for r in db.execute("SELECT * FROM attempts ORDER BY job_id")] == self.original_ledger,
                        "atomic_admission_ledger_changed")
                db.commit()
            except BaseException:
                if db.in_transaction:
                    db.rollback()
                raise
        remote = subprocess.run(["ssh", "-4", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes",
                                 "-oConnectTimeout=10", "jzis-vps2", "df -Pk /data/sclib/aps-ner-v1"],
                                capture_output=True, text=True, timeout=30, check=True)
        free, count = shutil.disk_usage(self.root).free, len(cache.inventory(self.root)[1])
        require(free >= 100 * 1024**3 and count <= 200, "mac_capacity")
        vps_free = parse_disk(remote.stdout)
        require(self.preserved() == {}, "admission_mutated_ledger")
        for request in self.requests:
            require(request["worst_nanodollars"] == audit.budget.maximum_cost(
                self.funds, request["max_input_tokens"], request["max_output_tokens"]), "request_price_changed")
        self.plan = dict(schema=POLICY, at=stamp(), source_sha256=SOURCE, preflight_sha256=PREFLIGHT,
                         release=prepared.RELEASE, code=self.code, original_ledger_sha256=digest(self.original_ledger),
                         original_snapshot_sha256=digest(self.before),
                         historical_request_check_sha256=digest(history), budget=money,
                         whole_partition_worst_nanodollars=WORST, mac_free_bytes=free,
                         vps_free_bytes=vps_free, local_papers=count, key_slot="key-03",
                         profile_sha256=digest(self.api.profile), account_ref=self.api.credential_instance,
                         permitted_jobs=list(self.allowed), deferred_requests=[r for r in self.requests if r["protected_source_hold"]],
                         complete_source_cases=300, provider_calls_before_intent=0, published=False)
        return self.plan

    def start(self):
        require(not self.folder.exists(), "intent_exists_no_reentry")
        require(self.preserved() == {}, "before_intent_changed")
        prepared.save_artifacts(self.root, [
            (self.folder / "admission.json", self.plan), (self.folder / "original-ledger.json", self.original_ledger),
            (self.folder / "protected-snapshot.json", self.before),
            (self.folder / "intent.json", dict(schema=POLICY, at=stamp(), plan_sha256=digest(self.plan),
                                              source_sha256=SOURCE, automatic_reentry=False)),
        ])
        self.intent_written = True

    def progress(self, state):
        self.resources.write_state(self.root / "state/campaign/coverage-partition-progress.json",
            dict(schema=POLICY, state=state, source_sha256=SOURCE, at=stamp(),
                 pid=os.getpid(),
                 verified_requests=len(self.verified), permitted_requests=365, deferred_requests=4,
                 verified_settled_nanodollars=sum(v["assessed_nanodollars"] for v in self.verified.values()),
                 entire_source_coverage_complete=False, scientific_acceptance=False, published=False))

    def dispatch(self, request):
        from ingestion.materials_ner import aps_ner_audit as audit, aps_coverage_calibration as coverage

        job, index = request["job_id"], request["index"]
        with self.lock:
            require(job in self.allowed and job not in self.launched, "duplicate_or_protected_dispatch")
            require(not (self.root / "ner/campaign/attempts" / job).exists(), "attempt_exists_no_retry")
            self.controls(request["dois"])
            ledger_growth(self.original_ledger, self.ledger(), self.allowed, inflight=True)
            self.launched.add(job)
        piece = self.pieces[index]
        try:
            part, _ = audit._paid_chunk_from_source_pin(self.root, self.source, piece, self.api,
                                                       self.funds, SOURCE, policy=audit.COVERAGE_ENUM_POLICY)
        except ValueError as error:
            if str(error) != "aps_audit_return_requires_review":
                raise
            # The frozen, zero-provider reconciliation preserves the original
            # response/receipt and quarantines unbound diagnostics explicitly.
            part, _ = coverage.reconcile_diagnostic(self.root, self.source, piece, policy=audit.COVERAGE_ENUM_POLICY)
        with self.lock:
            ledger = {r["job_id"]: r for r in self.ledger()}
            verified = replay_paid(self.root, self.source, request, piece, self.funds,
                                   self.api.credential_instance, ledger[job])
            require(verified["part"] == part, "returned_part_changed")
            seen = self.original_responses | {v["part"]["response_id"] for v in self.verified.values()}
            require(part["response_id"] not in seen, "response_id_reused")
            require(not self.verified or part["model"] == next(iter(self.verified.values()))["part"]["model"],
                    "model_changed")
            self.verified[index] = verified
            self.progress("running")
        return part

    def finish(self):
        from ingestion.materials_ner import aps_ner_audit as audit

        require(len(self.verified) == 365, "permitted_requests_incomplete")
        fresh = self.preserved(final=True)
        for i in sorted(self.verified):
            request = self.requests[i]
            require(replay_paid(self.root, self.source, request, self.pieces[i], self.funds,
                                self.api.credential_instance, fresh[request["job_id"]]) == self.verified[i],
                    "independent_post_dispatch_replay")
        outcome = partition_records(self.source, self.requests, self.verified, audit.aggregate)
        require(outcome["complete_diagnostic_cases"] == 298 and len(outcome["deferred_cases"]) == 2
                and not outcome["incomplete_cases"], "partial_completion_scope")
        report = dict(schema=POLICY, state="permitted_partition_completed", at=stamp(),
                      plan_sha256=digest(self.plan), source_sha256=SOURCE, preflight_sha256=PREFLIGHT,
                      verified_parts=[dict(index=i, **v) for i, v in sorted(self.verified.items())],
                      new_settled_nanodollars=sum(r["assessed"] for r in fresh.values()),
                      diagnostic_verdict_counts=dict(Counter(r["verdict"] for r in outcome["diagnostic_records"])),
                      **outcome)
        path = self.root / "reports" / ("aps-coverage-partition-execution-" + digest(report) + ".json")
        pointer = dict(report_path=str(path), report_sha256=digest(report))
        prepared.save_artifacts(self.root, [(path, report), (self.folder / "verified.json", pointer),
            (self.folder / "complete.json", dict(state="permitted_partition_completed", at=stamp(), **pointer))])
        self.resources.write_state(self.root / "state/campaign/coverage-phase500-partial-current.json", pointer)
        self.progress("permitted_partition_completed")
        self.preserved(final=True)
        return pointer

    def run(self):
        from aps_ner_coverage_dispatch import ordered_map

        self.admit()
        self.start()
        try:
            self.progress("running")
            parts = ordered_map(self.root, self.funds, self.dispatch, list(self.allowed.values()))
            require(len(parts) == 365, "dispatch_partition_incomplete")
            return self.finish()
        except BaseException as error:
            # Attempt directories and the real shared ledger remain the paid
            # journal, including already dispatched requests drained by the pool.
            if self.intent_written:
                evidence = dict(schema=POLICY, state="held_no_automatic_reentry", at=stamp(),
                                error_type=type(error).__name__, error=str(error),
                                verified_request_indices=sorted(self.verified),
                                ledger_sha256=digest(self.ledger()), source_sha256=SOURCE,
                                scientific_acceptance=False, published=False)
                prepared.save_artifacts(self.root, [(self.folder / "held.json", evidence)])
                self.progress("held_no_automatic_reentry")
            raise
