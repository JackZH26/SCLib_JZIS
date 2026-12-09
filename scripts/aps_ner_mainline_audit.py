"""Finite mainline source-audit transport; paper failures retain settled cost.

The caller owns the guarded controller transaction, installs the exact paper
review scope, and supplies the fixed input/job allowlist. No standalone paid
entry point is provided. Existing parser, job identity and pricing are reused.
"""

from __future__ import annotations

from contextlib import closing, contextmanager
from collections.abc import Mapping
import fcntl
import json
import os
from pathlib import Path
import re


class GlobalAuditHold(ValueError):
    """Accounting, source identity or provider failure; stop the controller."""


class PaperScientificHold(ValueError):
    """Known-cost HTTP-200 output failed the original scientific parser."""


def classify_return(raw, http, *, requested_model, parse):
    """Classify meaning only after the caller verified request/raw HTTP hashes.

    A local scientific failure never grants acceptance. Pricing is decided by
    the native budget.settle function, not this classification.
    """
    if not isinstance(raw, Mapping) or not isinstance(http, Mapping):
        return dict(
            action="unknown",
            state="provider_completion_or_charge_unknown",
            reason="malformed_return",
        )
    if type(http.get("http_status")) is not int:
        return dict(
            action="unknown",
            state="provider_completion_or_charge_unknown",
            reason="invalid_http_status",
        )
    if http["http_status"] != 200:
        return dict(
            action="stop_global",
            state="provider_failed",
            reason="http_provider_failure",
        )
    model = raw.get("model")
    if (
        not isinstance(raw.get("id"), str)
        or not raw["id"]
        or raw.get("service_tier") != "default"
        or not isinstance(model, str)
        or not re.fullmatch(re.escape(requested_model) + r"(?:-.+)?", model)
    ):
        return dict(
            action="unknown",
            state="provider_completion_or_charge_unknown",
            reason="response_identity_changed",
        )
    try:
        records = parse(raw)
    except (ValueError, KeyError, TypeError) as error:
        return dict(
            action="defer_paper",
            state="invalid_scientific_output",
            reason="original_source_audit_parser_rejected_output",
            parser_error_type=type(error).__name__,
        )
    return dict(action="continue", state="audit_completed", records=records)


def settle_return(db, job, raw, http, classification, budget):
    """Use the original atomic ledger settlement; never edit or clear holds."""
    raw = raw if isinstance(raw, Mapping) else {}
    receipt = dict(
        state=classification["state"],
        response_id=raw.get("id"),
        response_sha256=http["response_sha256"],
        http=http,
        job_id=job,
    )
    if classification["action"] == "unknown":
        budget.unknown(db, job, classification["reason"], receipt)
        raise GlobalAuditHold("mainline_audit_response_identity_unknown")
    if classification["action"] == "defer_paper":
        receipt["scientific_output_failure"] = {
            key: value for key, value in classification.items() if key != "records"
        }
    settled = budget.settle(db, job, raw.get("usage") or {}, receipt)
    if settled["state"] == "provider_completion_or_charge_unknown":
        raise GlobalAuditHold("mainline_audit_charge_requires_reconciliation")
    row = db.execute(
        "SELECT state,assessed,receipt_json FROM attempts WHERE job_id=?", (job,)
    ).fetchone()
    if row["state"] != "settled" or row["assessed"] is None:
        raise GlobalAuditHold("mainline_audit_global_financial_hold")
    if json.loads(row["receipt_json"]) != settled:
        raise GlobalAuditHold("mainline_audit_settlement_replay_changed")
    if classification["action"] == "defer_paper":
        raise PaperScientificHold("mainline_audit_known_cost_scientific_failure:" + job)
    return settled


def paid_chunk(
    root,
    audit_input,
    chunk,
    runtime,
    funds,
    *,
    expected_input_sha256,
    allowed_jobs,
    policy,
):
    from ingestion.materials_ner import (
        aps_ner_audit as audit,
        aps_ner_budget as budget,
        aps_resources,
    )
    from ingestion.materials_ner.aps_capacity import capacity_write, reserve_capacity
    from ingestion.materials_ner.aps_wn_source_overlay import deny_protected_dispatch
    from ingestion.materials_ner.contract import canonical, digest
    from ingestion.materials_ner.providers import ProviderFailure

    root = Path(root)
    if os.environ.get("SCLIB_APS_RESOURCE_ROOT") != str(root):
        raise GlobalAuditHold("mainline_audit_resource_supervisor_required")
    with (root / "state/campaign/controller.lock").open("a") as parent_lock:
        try:
            fcntl.flock(parent_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            fcntl.flock(parent_lock, fcntl.LOCK_UN)
            raise GlobalAuditHold("mainline_audit_parent_controller_lock_required")
    if policy != audit.ROW_POLICY or digest(audit_input) != expected_input_sha256:
        raise GlobalAuditHold("mainline_audit_fixed_scientific_input_changed")
    deny_protected_dispatch(audit_input, chunk)
    body = audit.request_body(chunk, policy=policy)
    job = audit.job_id(audit_input, chunk, policy=policy)
    if job not in allowed_jobs:
        raise GlobalAuditHold("mainline_audit_unapproved_job")
    maximum_inputs = len(canonical(body).encode()) + 1024
    if maximum_inputs > 60000:
        raise GlobalAuditHold("mainline_audit_input_bound_exceeded")
    profile = runtime.profile
    if (
        profile.get("key_slot") != "key-03"
        or profile.get("automatic_attempts") != 1
        or profile.get("store") is not False
        or profile.get("service_tier") != "default"
        or runtime.credential_instance != funds["account_ref"]
    ):
        raise GlobalAuditHold("mainline_audit_account_or_profile_changed")
    directory = Path(root) / "ner/campaign/attempts" / job
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / "lock").open("ab") as lock, reserve_capacity(root, 64 * 1024**2):
        fcntl.flock(lock, fcntl.LOCK_EX)
        capacity_write(root, directory / "request.json", canonical(body).encode())
        with closing(budget.open_ledger(Path(root) / "ner/campaign")) as db:
            if db.execute("SELECT 1 FROM attempts WHERE job_id=?", (job,)).fetchone():
                raise GlobalAuditHold(
                    "mainline_audit_existing_attempt_requires_read_only_replay"
                )
            if any(
                (directory / name).exists()
                for name in (
                    "job.json",
                    "dispatch-intent.json",
                    "http-receipt.json",
                    "provider-response.json",
                )
            ):
                raise GlobalAuditHold(
                    "mainline_audit_existing_artifacts_require_read_only_reconciliation"
                )
            old = budget.reserve_with_wait(
                db,
                job,
                "source-audit:" + audit_input["batch_id"],
                funds,
                maximum_inputs,
                12000,
                aps_resources.before_dispatch,
            )
            if old is not None:
                raise GlobalAuditHold("mainline_audit_no_automatic_reentry")
            capacity_write(
                root,
                directory / "job.json",
                canonical(
                    dict(
                        kind=policy,
                        job_id=job,
                        key_slot=profile["key_slot"],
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
                budget.unknown(db, job, "mainline_audit_response_or_charge_unknown")
                raise GlobalAuditHold(
                    "mainline_audit_retained_return_unverified"
                ) from None
            classification = classify_return(
                raw,
                http,
                requested_model=body["model"],
                parse=lambda data: audit.parsed_output(data, chunk, policy=policy),
            )
            capacity_write(
                root,
                directory / "mainline-scientific-classification.json",
                canonical(
                    dict(
                        schema="aps-mainline-audit-classification/1",
                        job_id=job,
                        input_sha256=expected_input_sha256,
                        request_body_sha256=digest(body),
                        response_sha256=http["response_sha256"],
                        classification={
                            key: value
                            for key, value in classification.items()
                            if key != "records"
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


def serial_map(root, funds, function, items, *, stop_if=None):
    """One request in flight keeps a paper-local failure's boundary explicit."""
    from ingestion.materials_ner import aps_ner_budget as budget
    from ingestion.materials_ner.aps_throughput import verify_inventory
    from aps_ner_continuation_dispatch import ContinuationSession

    with closing(budget.open_ledger(Path(root) / "ner/campaign")) as db:
        budget.campaign_admission(db, funds)
        verify_inventory(root, db)
    session = ContinuationSession(root, funds["throughput"], funds["account_ref"])
    token = budget.dispatch_session.set(session)
    results = []
    try:
        for item in items:
            value = function(item)
            results.append(value)
            session.release_all_settled()
            if stop_if and stop_if(value):
                break
        return results
    except BaseException:
        session.stop()
        raise
    finally:
        try:
            session.release_all_settled()
            with session.lock:
                session.save()
        finally:
            budget.dispatch_session.reset(token)


@contextmanager
def installed(*, expected_input_sha256, allowed_jobs):
    from ingestion.materials_ner import aps_ner_audit as audit, aps_throughput

    original_paid, original_map = audit.paid_chunk, aps_throughput.ordered_map

    def fixed(root, audit_input, chunk, runtime, funds, *, policy):
        return paid_chunk(
            root,
            audit_input,
            chunk,
            runtime,
            funds,
            expected_input_sha256=expected_input_sha256,
            allowed_jobs=allowed_jobs,
            policy=policy,
        )

    audit.paid_chunk, aps_throughput.ordered_map = fixed, serial_map
    try:
        yield audit
    finally:
        audit.paid_chunk, aps_throughput.ordered_map = original_paid, original_map
