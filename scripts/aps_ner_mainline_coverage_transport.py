"""Coverage-only transport for a separately admitted, one-shot paper transaction.

There is no CLI or generic policy switch. The caller must supply a frozen
input/job allowlist and retain complete independent accounting replay. The
ROW4 transport and every historical receipt remain unchanged.
"""

from contextlib import closing
from datetime import datetime, timezone
import fcntl
from pathlib import Path

from aps_ner_mainline_audit import GlobalAuditHold, classify_return, settle_return
from aps_ner_mainline_audit_transaction import assert_supervised, budget_preview


def fresh_source(checked_at):
    try:
        checked = datetime.fromisoformat(checked_at)
        valid = (
            checked.tzinfo is not None
            and 0 <= (datetime.now(timezone.utc) - checked).total_seconds() <= 900
        )
    except (ValueError, TypeError):
        valid = False
    if not valid:
        raise GlobalAuditHold("mainline_coverage_source_verification_expired")


def strict_output(raw, chunk):
    from ingestion.materials_ner import aps_ner_audit as audit

    # No diagnostic_rows fallback, ID substitution or manufactured verdict.
    return audit.parsed_output(raw, chunk, policy=audit.COVERAGE_ENUM_POLICY)


def paid_chunk(
    root,
    source,
    chunk,
    runtime,
    funds,
    *,
    expected_input_sha256,
    allowed_jobs,
    source_checked_at,
):
    from ingestion.materials_ner import (
        aps_ner_audit as audit,
        aps_ner_budget as budget,
        aps_resources as resources,
    )
    from ingestion.materials_ner.aps_capacity import capacity_write, reserve_capacity
    from ingestion.materials_ner.aps_wn_source_overlay import deny_protected_dispatch
    from ingestion.materials_ner.contract import canonical, digest
    from ingestion.materials_ner.providers import ProviderFailure

    root = Path(root)
    assert_supervised(root)
    fresh_source(source_checked_at)
    policy = audit.COVERAGE_ENUM_POLICY
    if (
        source.get("schema") != "aps-coverage-calibration-input/2"
        or source.get("packing_policy") != "aps-coverage-source-packing/1"
        or digest(source) != expected_input_sha256
        or not 1 <= len(chunk.get("cases", [])) <= 8
        or sum(len(c["text"]) for c in chunk.get("contexts", {}).values()) > 25000
        or any(
            c.get("core_to_verify", {}).get("review_kind")
            not in {"no_target_window", "held_candidate"}
            for c in chunk["cases"]
        )
    ):
        raise GlobalAuditHold("mainline_coverage_fixed_input_changed")
    deny_protected_dispatch(source, chunk)
    body = audit.request_body(chunk, policy=policy)
    job = audit.job_id(source, chunk, policy=policy)
    if job not in allowed_jobs:
        raise GlobalAuditHold("mainline_coverage_unapproved_job")
    maximum_inputs = len(canonical(body).encode()) + 1024
    if maximum_inputs > 60000:
        raise GlobalAuditHold("mainline_coverage_request_bound_exceeded")
    profile = runtime.profile
    if (
        profile.get("key_slot") != "key-03"
        or profile.get("automatic_attempts") != 1
        or profile.get("store") is not False
        or profile.get("service_tier") != "default"
        or runtime.credential_instance != funds["account_ref"]
        or budget.validate_budget(root / "control/campaign-budget.json", profile)
        != funds
    ):
        raise GlobalAuditHold("mainline_coverage_payer_or_budget_changed")
    directory = root / "ner/campaign/attempts" / job
    # Refuse all old directories before writing any byte, even request-only
    # preparations. They need a separate read-only resolution.
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    except FileExistsError:
        raise GlobalAuditHold("mainline_coverage_attempt_exists_no_reentry") from None
    with (
        (directory / "lock").open("ab") as lock,
        reserve_capacity(root, 64 * 1024**2),
        closing(budget.open_ledger(root / "ner/campaign")) as db,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX)
        if db.execute("SELECT 1 FROM attempts WHERE job_id=?", (job,)).fetchone():
            raise GlobalAuditHold("mainline_coverage_ledger_attempt_exists")
        current = datetime.now(timezone.utc)
        entries = [
            dict(r) for r in db.execute("SELECT * FROM attempts ORDER BY job_id")
        ]
        budget_preview(
            entries,
            funds,
            budget.maximum_cost(funds, maximum_inputs, 12000),
            current,
            current,
        )
        capacity_write(root, directory / "request.json", canonical(body).encode())

        def dispatch_guard():
            resources.before_dispatch()
            fresh_source(source_checked_at)

        old = budget.reserve_with_wait(
            db,
            job,
            "source-audit:" + source["batch_id"],
            funds,
            maximum_inputs,
            12000,
            dispatch_guard,
        )
        if old is not None:
            raise GlobalAuditHold("mainline_coverage_no_automatic_reentry")
        capacity_write(
            root,
            directory / "job.json",
            canonical(
                dict(
                    kind=policy,
                    job_id=job,
                    key_slot="key-03",
                    account_ref=runtime.credential_instance,
                    input_sha256=expected_input_sha256,
                    chunk_sha256=digest(chunk),
                )
            ).encode(),
        )
        capacity_write(
            root,
            directory / "dispatch-intent.json",
            canonical(dict(job_id=job, request_body_sha256=digest(body))).encode(),
        )
        # A resource pause may outlast admission even after reservation. Keep
        # that reservation unresolved rather than fabricate a zero-cost return.
        fresh_source(source_checked_at)
        try:
            runtime.provider().extract(
                body["input"],
                body["text"]["format"]["schema"],
                dict(
                    model=body["model"],
                    reasoning="high",
                    max_output_tokens=12000,
                    service_tier="default",
                    timeout_seconds=900,
                    aps_request_audit=True,
                ),
                directory,
            )
        except ProviderFailure:
            pass
        try:
            raw, http = audit.retained_return(directory, body)
        except (ValueError, OSError, KeyError, TypeError):
            budget.unknown(db, job, "mainline_coverage_return_or_charge_unknown")
            raise GlobalAuditHold("mainline_coverage_unverified_return") from None
        classification = classify_return(
            raw,
            http,
            requested_model=body["model"],
            parse=lambda data: strict_output(data, chunk),
        )
        if classification["action"] == "defer_paper":
            classification["reason"] = "original_coverage_parser_rejected_output"
        capacity_write(
            root,
            directory / "mainline-coverage-classification.json",
            canonical(
                dict(
                    schema="aps-mainline-coverage-classification/1",
                    job_id=job,
                    input_sha256=expected_input_sha256,
                    request_body_sha256=digest(body),
                    response_sha256=http["response_sha256"],
                    classification={
                        k: v for k, v in classification.items() if k != "records"
                    },
                    automatic_retry=False,
                    scientific_acceptance=False,
                    published=False,
                )
            ).encode(),
        )
        settle_return(db, job, raw, http, classification, budget)
        return dict(
            job_id=job,
            response_sha256=http["response_sha256"],
            response_id=raw["id"],
            model=raw["model"],
            chunk_sha256=digest(chunk),
        ), classification["records"]
