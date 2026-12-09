"""Freeze the exact two-request partial audit transaction, without dispatch.

This preparation is not executable authority. It binds the independently
verified final runtime, source, historical returns, budget, and protected state.
The subsequent one-shot executor must make fresh resource, credential, capacity,
and atomic budget admissions before creating its irreversible intent.
"""

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import sqlite3

from aps_ner_laniga_partial_preflight import (
    checked,
    digest,
    funds_preflight,
    historical_attempts,
    request_plan,
)
from aps_ner_partial_native_compatibility import (
    ACTIVE,
    CANDIDATE,
    STAGE,
    DOIS,
    load_stage,
    validate_prior,
)

POLICY = "aps-partial-audit-transaction-preparation/1"
SOURCE = "f4ef0e6f214c9b190bb4dd72889058f213842ddca72a010d9da27338cf1c8222"
COMPAT = "b2953402e28184f375dc481b795ad4195df603fe003ec2b437995d211d74e407"
BATCH = "53b04197a34bd897df8fbd382e418c8fbd554d00ab57970126e9105c6f657594"
PARTIAL = "17ac864ad76d64c20801b19cf139e5fbada3dc3861fdd6797cd817db38f63fe3"
LEDGER = "8efc150b20f40eb031aaf479690f9373ddcdc64d5ba0aa615b304be4af6795be"
HISTORY = "6fcb419a206171403c951a382f42ca7edf95be4a802cce6175653d2ffec62a9b"
SHEET = "e705a3a6af191c698a60abf83ca99e9488774939ed2d6365adf0184dd642a1d2"
ORDINALS = {DOIS["la"]: 468, DOIS["ta"]: 469}
JOBS = {
    "cd504321a5b75ba70e8cb7f140fe06945388bf4afa2af9aae9d887193c2dc373": (
        "a4f0d984e38260048d13c3cd2306ebdec980a7774d1cb8ff2bd37f05545b1580",
        "21d20c99eca03ba07f30d6438e3cd3de7ddbf9181c949e87690c1cb7a97fe8de",
        55237,
        20_065_250,
    ),
    "7d18af34f43befdf48f123abb8f2ec4cd4d3cae67569b4a1f7297f5c52b3b1ed": (
        "7563c5c6f48343d680374e72183cb6cd84f4f3217c833fdae8082985067b8d2a",
        "cc14875f4780f10a4967ae58a80431ce5c655298e6f12fdec995048735a03d3f",
        33862,
        14_721_500,
    ),
}
WORST = 34_786_750


def require(ok, reason):
    if not ok:
        raise ValueError("aps_partial_transaction_" + reason)


def initial_gate(status, rows):
    require(
        status.get("state") == "awaiting_incomplete_source_resolution"
        and status.get("phase_papers") == 500
        and status.get("source_review_complete") is False
        and status.get("published") is False
        and status.get("complete_pipeline_papers_per_hour") is None,
        "controller_baseline",
    )
    require(
        len(rows) == 3518
        and len({r["job_id"] for r in rows}) == 3518
        and all(
            r["state"] == "settled"
            and type(r["assessed"]) is int
            and r["assessed"] >= 0
            for r in rows
        )
        and sum(r["assessed"] for r in rows) == 5_136_959_800
        and not set(JOBS) & {r["job_id"] for r in rows},
        "ledger_baseline",
    )


def validate_requests(requests):
    require(
        len(requests) == 2 and [r["job_id"] for r in requests] == list(JOBS),
        "request_order_or_count",
    )
    ids = []
    for req in requests:
        body_pin, chunk_pin, size, worst = JOBS[req["job_id"]]
        require(
            req["policy"] == "responses_chunked_source_audit/4"
            and req["request_sha256"] == digest(req["request"]) == body_pin
            and req["chunk_sha256"] == digest(req["chunk"]) == chunk_pin
            and req["utf8_bytes"] == size
            and req["max_input_tokens_bound"] == size + 1024 <= 60000
            and req["max_output_tokens"] == 12000
            and req["worst_nanodollars"] == worst,
            "request_or_price_changed",
        )
        cases = req["chunk"]["cases"]
        require(
            0 < len(cases) <= 8 and all(not c.get("context_part") for c in cases),
            "split_or_oversized_request",
        )
        ids.extend(c["row_id"] for c in cases)
    require(
        len(ids) == len(set(ids)) == 9
        and sum(r["worst_nanodollars"] for r in requests) == WORST,
        "fresh_case_scope",
    )


def check_growth(before, after, completed_jobs):
    """Can run after each individual dispatch, before allowing the next one."""
    require(completed_jobs in (list(JOBS)[:1], list(JOBS)), "completion_prefix")
    old = {r["job_id"]: r for r in before}
    new = {r["job_id"]: r for r in after}
    require(
        len(old) == len(before) == 3518
        and len(new) == len(after)
        and all(new.get(k) == v for k, v in old.items())
        and set(new) - set(old) == set(completed_jobs),
        "old_ledger_or_dispatch_scope_changed",
    )
    total = 0
    for job in completed_jobs:
        row = new[job]
        require(
            row["state"] == "settled"
            and type(row["assessed"]) is int
            and 0 <= row["assessed"] <= JOBS[job][3]
            and row["reserved"] == JOBS[job][3]
            and row["doi"] == "source-audit:" + BATCH,
            "new_charge_not_exact_settled_scope",
        )
        total += row["assessed"]
    return total


def queue_after(before, after, replacements):
    require(
        len(before) == len(after) == 28307 and set(replacements) == set(DOIS.values()),
        "queue_scope",
    )
    seen = set()
    for old, new in zip(before, after, strict=True):
        if old["doi"] in replacements:
            require(
                old["ordinal"] == ORDINALS[old["doi"]]
                and old["batch_id"] == BATCH
                and old["state"] == "awaiting_source_review"
                and new == {**old, "packet_path": replacements[old["doi"]]},
                "target_compare_and_swap",
            )
            seen.add(old["doi"])
        else:
            require(new == old, "unrelated_queue_changed")
    require(seen == set(replacements), "missing_target")


def check_verdicts(plan, response):
    """This is an additional state boundary; full source verification is mandatory."""
    partition = plan["partition"]
    reused = {
        r["row_id"]: r["verified_parts"][0] for r in partition["reused_verified_cases"]
    }
    fresh = {
        r["row_id"]
        for r in partition["changed_cases"] + partition["never_attempted_cases"]
    }
    records = response["audit"]["records"]
    current = {r["row_id"]: r for r in records}
    require(
        len(reused) == 6
        and len(fresh) == 9
        and not set(reused) & fresh
        and len(records) == len(current) == 15
        and set(current) == set(reused) | fresh
        and all(current[rid] == verdict for rid, verdict in reused.items())
        and all(
            current[rid]["source_checked"] is True
            and current[rid]["verdict"] in {"correct", "incorrect", "indeterminate"}
            for rid in fresh
        ),
        "complete_verdicts_or_history_changed",
    )


def final_controller_state(before, report, resolution, stamp):
    """Completing this partial source audit cannot accept the whole cohort."""
    require(
        report["batch_id"] == resolution["batch_id"] == BATCH
        and report["sheet_sha256"] == resolution["sheet_sha256"] == SHEET
        and resolution["source_review_complete"] is True
        and resolution["original_incomplete_record_retained"] is True
        and report["published"] is False
        and report["database_committed"] is False,
        "resolution_or_report_scope",
    )
    reports = before["audit_reports"]
    require(
        all(r["batch_id"] != BATCH for r in reports)
        and len(before["incomplete_audits"]) == 1
        and before["incomplete_audits"][0]["batch_id"] == BATCH,
        "prior_controller_scope",
    )
    return dict(
        state="awaiting_scientific_and_coverage_acceptance",
        audit_reports=deepcopy(reports) + [deepcopy(report)],
        incomplete_audits=[],
        incomplete_batch_count=0,
        completed_audit_batch_count=len(reports) + 1,
        partial_source_resolution_complete=True,
        source_review_complete=False,
        complete_pipeline_papers_per_hour=None,
        scientific_acceptance=False,
        published=False,
        phase_papers=500,
        at=stamp,
    )


def once(runtime, plan):
    """An explicit executor must implement every step; never resume an intent."""
    require(not runtime.started(), "transaction_already_started")
    runtime.validate(plan)
    runtime.event("intent", plan)
    try:
        runtime.activate(plan)
        runtime.event("activated", {"release": CANDIDATE})
        runtime.install(plan)
        runtime.event("applied", {"sheet_sha256": SHEET})
        parts = []
        for job in JOBS:
            # Sequential on purpose: a failed first return cannot launch the second.
            part = runtime.dispatch(plan, job)
            parts.append(part)
            runtime.verify_paid_prefix(plan, parts)
            runtime.event("paid-" + job, part)
        response = runtime.compose(plan, parts)
        runtime.verify_response(plan, response)
        runtime.event("verified", response)
        runtime.register_resolution(plan, response)
        report = runtime.evaluate(plan, response)
        result = runtime.finish(plan, report)
        runtime.event("complete", result)
        return result
    except BaseException as error:
        runtime.fail(plan, error)
        raise


def rows(root, relative, table, order):
    require(
        (relative, table, order)
        in {
            ("ner/campaign/budget.sqlite3", "attempts", "job_id"),
            ("state/campaign/queue.sqlite3", "papers", "ordinal"),
        },
        "read_scope",
    )
    with sqlite3.connect((root / relative).as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY {order}")]


def protected_snapshot(root):
    """All existing review history stays immutable; only new exact artifacts may grow."""
    from aps_ner_vp_repair_stage import fingerprint
    from aps_ner_around_source_compatibility import cache_state

    base = fingerprint(root)
    files = dict(base["files"])
    prefixes = (
        "reviews",
        "imports/reviewed-handoffs",
        "state/campaign/reviews",
        "state/campaign/audits",
        "state/campaign/incomplete-audits",
        "state/campaign/incomplete-audit-resolutions",
        "state/campaign/incomplete-audit-resolved-current",
        "state/campaign/around-audit-transactions",
        "state/campaign/pressure-audit-transactions",
        "state/campaign/bounded-audit-recovery",
        "state/campaign/pressure-repair-current",
        "state/campaign/staged-repair-current",
        "state/campaign/around-repair-current",
    )
    for prefix in prefixes:
        folder = root / prefix
        require(not folder.is_symlink(), "protected_folder_symlink")
        for path in folder.rglob("*"):
            require(not path.is_symlink(), "protected_artifact_symlink")
            if path.is_file():
                files[str(path.relative_to(root))] = hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()
    return dict(
        files=files,
        fingerprint=base,
        cache=cache_state(root),
        queue=rows(root, "state/campaign/queue.sqlite3", "papers", "ordinal"),
    )


def prepare(root):
    from aps_ner_vp_repair_stage import require_guard, runtime_pin, fingerprint, save
    from aps_ner_partial_source_restage import release_manifest
    from aps_ner_bounded_audit_recovery import ledger
    from ingestion.materials_ner import aps_partial_case_audit as partial
    from ingestion.materials_ner import aps_review as review
    from ingestion.materials_ner import aps_case_audit_v2 as v2

    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(CANDIDATE)
    before = protected_snapshot(root)
    old_ledger = ledger(root)
    initial_gate(before["fingerprint"]["status"], old_ledger)
    require(
        Path(before["fingerprint"]["active_release"]).name == ACTIVE
        and digest(old_ledger) == LEDGER,
        "production_identity",
    )
    for release in (ACTIVE, CANDIDATE):
        release_manifest(root, release)
    stage = load_stage(root)
    source = checked(
        root,
        "reports/aps-partial-native-source-compatibility-" + SOURCE + ".json",
        SOURCE,
    )
    compat = checked(
        root,
        "reports/aps-partial-native-source-compatibility-" + COMPAT + ".json",
        COMPAT,
    )
    validate_prior(source, SOURCE, before["fingerprint"], stage)
    require(
        compat["schema"] == source["schema"]
        and compat["phase"] == "capsule"
        and compat["source_replay_sha256"] == SOURCE
        and all(
            compat[k] == source[k]
            for k in (
                "active_release",
                "candidate_release",
                "entrypoint_sha256",
                "joint_stage_sha256",
                "before_state_sha256",
                "source_worker_sha256",
            )
        )
        and compat["protected_state_unchanged"] is True
        and compat["runtime_activated"] is False
        and [r["release"] for r in compat["native_replays"]] == [ACTIVE, CANDIDATE]
        and all(r["fresh_capsule_roundtrip"] for r in compat["native_replays"]),
        "fresh_native_compatibility_binding",
    )
    worker = Path(__file__).with_name("aps_ner_verified_source_worker.py")
    require(
        hashlib.sha256(worker.read_bytes()).hexdigest()
        == compat["source_worker_sha256"],
        "native_worker_changed",
    )
    folder = "reports/partial-source-restaging/" + STAGE + "/"
    sheet = checked(root, folder + "sheet.json", SHEET)
    source_input = partial.source_view(root, sheet)
    require(
        source_input == checked(root, folder + "source-audit-input.json"),
        "source_replay_changed",
    )
    reuse = partial.build_plan(root, sheet, stage["historical_partial"])
    require(
        reuse == checked(root, folder + "partial-reuse-plan.json"),
        "historical_partition_changed",
    )
    fresh = partial.fresh_input(source_input, reuse["partition"])
    require(fresh == checked(root, folder + "fresh-input.json"), "fresh_input_changed")
    funds = checked(root, "control/campaign-budget.json")
    requests = request_plan(fresh, funds)
    validate_requests(requests)
    require(
        requests == checked(root, folder + "request-plan.json"), "request_plan_changed"
    )
    require(
        v2.preflight_attempts(root, fresh) == [r["chunk"] for r in requests]
        and all(not (root / "ner/campaign/attempts" / job).exists() for job in JOBS),
        "fresh_request_already_attempted",
    )
    history = historical_attempts(root, old_ledger, fresh, requests)
    require(
        digest(history) == HISTORY == stage["historical_attempts_sha256"],
        "paid_history_changed",
    )
    money = funds_preflight(old_ledger, funds, WORST, datetime.now(timezone.utc))
    selected = {
        doi: c["receipts"][0]
        for doi, c in sheet["coverage"].items()
        if c["status"] in {"candidates", "no_target_in_processed_windows"}
    }
    new_packets = {
        doi: str(root / target["packet_path"])
        for doi, target in stage["targets"].items()
    }
    queued = before["queue"]
    replacements = []
    for old in queued:
        if old["doi"] in new_packets:
            target = stage["targets"][old["doi"]]
            require(
                digest(checked(root, old["packet_path"]))
                == target["parent_packet_sha256"],
                "original_queue_packet_changed",
            )
            replacements.append(
                dict(before=old, after={**old, "packet_path": new_packets[old["doi"]]})
            )
    proposed = [
        {**r, "packet_path": new_packets[r["doi"]]} if r["doi"] in new_packets else r
        for r in queued
    ]
    queue_after(queued, proposed, new_packets)
    prepared = review.prepare_review(
        root, BATCH, packet_ids=selected, sample_limit=None, context_version=4
    )
    require(
        prepared["sheet_sha256"] == SHEET and prepared["sample_size"] == 15,
        "prepared_review_scope",
    )
    prepared.update(audit_context_version=4, audit_request_policy=partial.POLICY)
    review_folder = Path(prepared["sheet_path"]).parent
    save(root, review_folder / "partial-reuse-plan.json", reuse)
    old_pointer = checked(root, f"state/campaign/incomplete-audit-current/{BATCH}.json")
    require(
        old_pointer == stage["historical_partial"], "original_partial_pointer_changed"
    )
    for relative in (
        f"state/campaign/incomplete-audit-resolved-current/{BATCH}.json",
        f"state/campaign/audit-current/{BATCH}.json",
        "state/campaign/partial-audit-transactions/" + STAGE,
    ):
        path = root / relative
        require(
            not path.exists() and not path.is_symlink(),
            "transaction_or_resolution_exists",
        )
    after = protected_snapshot(root)
    # Preparation may only append the exact independently derived review files.
    allowed = {
        str((review_folder / name).relative_to(root))
        for name in (
            "sheet.json",
            "source-audit-input.json",
            "decision-template-v2.json",
            "partial-reuse-plan.json",
        )
    }
    require(
        after["fingerprint"] == before["fingerprint"]
        and after["cache"] == before["cache"]
        and after["queue"] == before["queue"]
        and all(after["files"].get(k) == v for k, v in before["files"].items())
        and set(after["files"]) - set(before["files"]) <= allowed,
        "preparation_changed_existing_state",
    )
    report = dict(
        schema=POLICY,
        active_release=ACTIVE,
        candidate_release=CANDIDATE,
        restaging_sha256=STAGE,
        native_source_sha256=SOURCE,
        native_capsule_sha256=COMPAT,
        entrypoint_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        batch_id=BATCH,
        sheet_sha256=SHEET,
        source_input_sha256=digest(source_input),
        partial_reuse_plan_sha256=digest(reuse),
        fresh_input_sha256=digest(fresh),
        request_plan_sha256=digest(requests),
        historical_attempts_sha256=digest(history),
        old_ledger_sha256=LEDGER,
        old_ledger_count=3518,
        protected_snapshot_sha256=digest(after),
        original_incomplete_pointer=old_pointer,
        queue_replacements=replacements,
        prepared_review=prepared,
        request_jobs=list(JOBS),
        request_count=2,
        fresh_cases=9,
        reused_cases=6,
        denominator=15,
        worst_nanodollars=WORST,
        budget_preflight=money,
        required_before_intent=[
            "unchanged runtime, exact source, complete paid history and protected state",
            "fresh parent lock, resource guard, Mac >=100 GiB and VPS >=64 GiB",
            "existing authorized key-03 profile and credential validation",
            "atomic settled plus ALL outstanding reserves plus remaining request worst",
            "absent once-only transaction intent and both never-dispatched jobs",
        ],
        sequential_dispatch=True,
        retry_allowed=False,
        executor_installed=False,
        dispatch_authorized=False,
        provider_calls=0,
        runtime_activated=False,
        source_review_complete=False,
        scientific_acceptance=False,
        published=False,
    )
    pin = digest(report)
    destination = root / "reports/partial-transaction-preparation" / pin
    save(root, destination / "protected-snapshot.json", after)
    save(root, destination / "old-ledger.json", old_ledger)
    save(root, destination / "prepared-review.json", prepared)
    path = (
        root
        / "reports"
        / ("aps-partial-audit-transaction-preparation-" + pin + ".json")
    )
    save(root, path, report)
    require(fingerprint(root) == before["fingerprint"], "state_changed_after_report")
    return dict(
        report_path=str(path),
        report_sha256=pin,
        provider_calls=0,
        dispatch_authorized=False,
    )
