"""Prepare a bounded, zero-dispatch recovery plan for the known cohort-500 hold.

This planner never retires a request, registers a quarantine, activates software,
resumes a controller, or changes an old review. Execution needs a separate,
tested recovery operation and fresh resource, budget and source admission.
"""

from __future__ import annotations

import argparse
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3

POLICY = "aps-cohort500-recovery-plan/1"
# Exact retained incident identity; do not admit a similarly named new failure.
FAILED_JOB = "a7ba74b4449aec346b588eb6a3ca392936a9a223c92ef79a76399c5cb4d538fe"
FAILED_BATCH = "53b04197a34bd897df8fbd382e418c8fbd554d00ab57970126e9105c6f657594"
FRESH_BATCH = "8de095d4949224f6c592e026837cbe3012349af01aa33210982d39c55381d770"
FAILED_RESPONSE = "5bb44ff69f01c4ccced8a1c36559440bf19bed8d4c9fd6dd125363935c179714"
HELD_REASON = "source_audit_failed:campaign-1796578862795751000-audit.log"
ACTIVE_RELEASE = "ce799db48b3c3964458bb3bbd60ca1f04d469d953b6cd4b1b2711ab664ec0545"
AUDIT_RELEASE = "7d6e1bcac6546d3266d459343f11d9f26befcec3b9ce9c0345d400c819ef0cef"
SOURCE_WORKER = "fb24b5927c9499185b1c6a5047a909bfa6a5f033b3635ed03f5af756c05da24e"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_cohort500_recovery_" + reason)


def incident_gate(status, attempts, holds):
    require(
        status.get("state") == "held"
        and status.get("reason") == HELD_REASON
        and status.get("error_type") == "ValueError",
        "unrecognized_controller_hold",
    )
    unresolved = [
        r for r in attempts if r["state"] != "settled" or r["assessed"] is None
    ]
    require(not holds and len(unresolved) == 1, "additional_unsettled_request")
    row = unresolved[0]
    receipt = json.loads(row["receipt_json"])
    require(
        row["job_id"] == FAILED_JOB
        and row["state"] == "provider_hold"
        and row["assessed"] == 2_476_300
        and receipt.get("state") == "provider_failed"
        and receipt.get("response_sha256") == FAILED_RESPONSE,
        "failed_attempt_identity_or_charge_changed",
    )


def require_unattempted(root, source, rows, expected_jobs):
    """No rebilling under another policy, nor hiding an orphan outside SQLite."""
    known = {r["job_id"] for r in rows}
    require(
        not any(r["doi"] == "source-audit:" + source["batch_id"] for r in rows),
        "batch_already_dispatched",
    )
    require(not known.intersection(expected_jobs), "request_already_reserved")
    folder = Path(root) / "ner/campaign/attempts"
    for path in folder.iterdir() if folder.exists() else []:
        require(not path.is_symlink() and path.is_dir(), "unexpected_attempt_path")
        # Even an empty untracked directory or only a staged request blocks the
        # switch. Recovery must explain it before a new identity is selected.
        require(path.name in known, "orphan_attempt_directory")


def fresh_sheet(root, batch, packets):
    import aps_ner_campaign as campaign
    from ingestion.materials_ner import aps_review as review
    from ingestion.materials_ner.aps_audit_context_upgrade import required_context
    from ingestion.materials_ner.aps_control import read_object
    from ingestion.materials_ner.contract import digest

    prepared = campaign.prepared_review(root, batch)
    prior = read_object(Path(prepared["sheet_path"]))
    require(digest(prior) == prepared["sheet_sha256"], "prepared_sheet_changed")
    require(campaign.same_review_packets(prior, packets), "stale_prepared_packets")
    version = prepared.get("audit_context_version", 2)
    required = required_context(root, batch)
    require(required is None or required == version, "stale_prepared_context")
    retained = prior.get("retained_source_quarantines")
    return review._sheet(
        root,
        batch,
        packets,
        None,
        None,
        version,
        **({"retained_quarantines": retained} if retained else {}),
    )


def prepare(root):
    import aps_ner_campaign as campaign
    import aps_ner_cohort500 as cohort
    from ingestion.materials_ner import aps_incomplete_quarantine as quarantine
    from ingestion.materials_ner import aps_ner_audit as audit, aps_ner_budget as budget
    from ingestion.materials_ner import aps_review as review, aps_local_cache as cache
    from ingestion.materials_ner.aps_control import read_object, authorize
    from ingestion.materials_ner.aps_audit_context_upgrade import required_context
    from ingestion.materials_ner.contract import canonical, digest

    root = Path(root).resolve(strict=True)
    software = root.parent / "materials-aps-ner-software"
    require(
        (software / "current").resolve().name == ACTIVE_RELEASE,
        "active_release_changed",
    )
    loaded = Path(audit.__file__).resolve().parents[4]
    require(loaded.name == AUDIT_RELEASE, "explicit_candidate_required")
    require(
        Path(campaign.__file__).resolve().parents[2] == loaded
        and Path(cohort.__file__).resolve().parents[2] == loaded,
        "mixed_controller_or_cohort_release",
    )
    manifest = read_object(loaded / "manifest.json")
    require(
        hashlib.sha256((loaded / "manifest.json").read_bytes()).hexdigest()
        == AUDIT_RELEASE,
        "candidate_manifest_changed",
    )
    for name, pin in manifest["files"].items():
        require(
            hashlib.sha256((loaded / "site" / name).read_bytes()).hexdigest() == pin,
            "candidate_file_changed",
        )
    status = read_object(root / "state/campaign/status.json")
    with sqlite3.connect(
        (root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        attempts = [
            dict(r) for r in db.execute("SELECT * FROM attempts ORDER BY job_id")
        ]
        holds = [dict(r) for r in db.execute("SELECT * FROM campaign_hold")]
    incident_gate(status, attempts, holds)
    config = campaign.policy(root)
    _, transition = cohort.active_scope(root, config)
    cohort.budget_contract(read_object(root / "control/campaign-budget.json"))
    papers = cohort.checkpoint.queue_rows(root)[400:500]
    require(
        len(papers) == 100
        and [r["ordinal"] for r in papers] == list(range(400, 500))
        and all(r["state"] == "awaiting_source_review" for r in papers),
        "cohort_scope_changed",
    )
    batches = sorted({r["batch_id"] for r in papers})
    require(
        len(batches) == 6 and FAILED_BATCH in batches and FRESH_BATCH in batches,
        "batch_scope_changed",
    )
    completed = []
    for batch in batches:
        if batch in {FAILED_BATCH, FRESH_BATCH}:
            continue
        packets = {
            r["doi"]: digest(read_object(Path(r["packet_path"])))
            for r in papers
            if r["batch_id"] == batch
        }
        pointer = read_object(root / "state/campaign/audit-current" / (batch + ".json"))
        report = read_object(Path(pointer["report_path"]))
        require(
            digest(report) == pointer["report_sha256"], "prior_audit_pointer_changed"
        )
        if report.get("state") == "no_eligible_candidates_requires_coverage_review":
            sheet = fresh_sheet(root, batch, packets)
            require(
                report
                == dict(
                    state="no_eligible_candidates_requires_coverage_review",
                    batch_id=batch,
                    scientific_acceptance=False,
                    provider_calls=0,
                )
                and not sheet["sample_row_ids"],
                "empty_audit_scope_changed",
            )
            evidence = dict(eligible=0, scientific_acceptance=False)
        else:
            result = campaign.completed_audit(
                root,
                batch,
                packets,
                required_context_version=required_context(root, batch),
            )
            require(
                result is not None and digest(result) == pointer["report_sha256"],
                "prior_audit_replay_changed",
            )
            evidence = dict(
                metric=result["metric"],
                scientific_acceptance=result["scientific_acceptance"],
            )
        completed.append(
            dict(
                batch_id=batch, papers=len(packets), pointer=pointer, evidence=evidence
            )
        )
    failed_refs = list(
        (root / "state/campaign/complete-reviews" / FAILED_BATCH).glob("*.json")
    )
    require(len(failed_refs) == 1, "ambiguous_failed_review")
    failed = quarantine.build(root, failed_refs[0])
    require(
        failed["ready_for_registration"] is False
        and failed["all_sheet_rows"] == 98
        and failed["fully_source_reviewed_rows"] == 9
        and failed["unresolved_selected_rows"] == 6,
        "failed_quarantine_scope_changed",
    )
    require(
        not (root / "state/campaign/audit-current" / (FRESH_BATCH + ".json")).exists()
        and not list(
            (root / "state/campaign/complete-reviews" / FRESH_BATCH).glob("*.json")
        ),
        "fresh_scope_already_prepared_or_completed",
    )
    selected = [r for r in papers if r["batch_id"] == FRESH_BATCH]
    require(
        [r["ordinal"] for r in selected] == list(range(440, 460)),
        "fresh_paper_scope_changed",
    )
    packets = {r["doi"]: digest(read_object(Path(r["packet_path"]))) for r in selected}
    sheet = fresh_sheet(root, FRESH_BATCH, packets)
    sheet_pin = digest(sheet)
    source = review._audit_input(root, sheet, sheet_pin)
    require(source["cases"], "use_no_eligible_path")
    for doi in packets:
        authorize(root, doi, "model")
    funds = read_object(root / "control/campaign-budget.json")
    require(
        budget.utc_timestamp(funds["period_start"])
        <= datetime.now(timezone.utc)
        < budget.utc_timestamp(funds["period_end"]),
        "budget_expired",
    )
    planned = []
    all_jobs = []
    for policy in (
        audit.LEGACY_POLICY,
        audit.POLICY,
        audit.ENUM_POLICY,
        audit.ROW_POLICY,
    ):
        # v1 cannot split oversized cases; its individual payload identity is
        # still included, and the per-batch ledger/orphan checks remain global.
        pieces = (
            [audit.payload([case]) for case in source["cases"]]
            if policy == audit.LEGACY_POLICY
            else audit.chunks(source, policy)
        )
        for piece in pieces:
            job = audit.job_id(source, piece, policy=policy)
            all_jobs.append(job)
            if policy != audit.ROW_POLICY:
                continue
            body = audit.request_body(piece, policy=policy)
            bound = len(canonical(body).encode()) + 1024
            require(bound <= 60000, "request_input_bound")
            planned.append(
                dict(
                    job_id=job,
                    request_sha256=digest(body),
                    chunk_sha256=digest(piece),
                    row_ids=[c["row_id"] for c in piece["cases"]],
                    source_chars=sum(
                        len(b["text"]) for b in piece["contexts"].values()
                    ),
                    input_upper_bound=bound,
                    output_upper_bound=12000,
                    worst_nanodollars=budget.maximum_cost(funds, bound, 12000),
                )
            )
    require_unattempted(root, source, attempts, all_jobs)
    known_cost = sum(r["assessed"] for r in attempts)
    worst = sum(r["worst_nanodollars"] for r in planned)
    # All historical campaign cost is a conservative bound for today's cost.
    require(
        all(
            known_cost + worst < budget.amount(funds[k])
            for k in ("phase_cap_usd", "daily_cap_usd", "full_cap_usd")
        ),
        "scope_budget_exhausted",
    )
    _, local = cache.inventory(root)
    require(
        len(local) <= 200 and shutil.disk_usage(root).free >= 100 * 1024**3,
        "local_capacity_gate",
    )
    versioned = (
        root
        / "state/campaign/complete-reviews"
        / FRESH_BATCH
        / (sheet_pin + "-v4.json")
    )
    require(not versioned.exists(), "versioned_review_already_exists")
    # The trusted source worker is separately pinned outside the NER manifest.
    # Check the actual adapter contract, without importing API-service modules.
    capsule = ast.parse(
        Path(__file__).with_name("materials_aps_source_capsule.py").read_text()
    )
    constants = {
        n.targets[0].id: n.value.value
        for n in capsule.body
        if isinstance(n, ast.Assign)
        and len(n.targets) == 1
        and isinstance(n.targets[0], ast.Name)
        and isinstance(n.value, ast.Constant)
    }
    worker_pin = hashlib.sha256(
        Path(__file__).with_name("aps_ner_verified_source_worker.py").read_bytes()
    ).hexdigest()
    require(
        constants.get("RELEASE") == ACTIVE_RELEASE
        and constants.get("WORKER") == SOURCE_WORKER
        and worker_pin == SOURCE_WORKER,
        "native_capsule_contract_changed",
    )
    return dict(
        schema=POLICY,
        phase_papers=500,
        target_additional_papers=0,
        active_release=ACTIVE_RELEASE,
        candidate_release=AUDIT_RELEASE,
        source_status_sha256=digest(status),
        transition_sha256=digest(transition),
        cohort_queue_sha256=digest(papers),
        ledger_snapshot_sha256=digest(attempts),
        completed_audits=completed,
        quarantine_proposal=failed,
        failed_job_id=FAILED_JOB,
        failed_response_sha256=FAILED_RESPONSE,
        failed_scope_new_requests=0,
        failed_scope_paid_retries=0,
        fresh_scope=dict(
            batch_id=FRESH_BATCH,
            papers=20,
            packet_sha256=packets,
            sheet_sha256=sheet_pin,
            input_sha256=digest(source),
            eligible_cases=len(source["cases"]),
            policy=audit.ROW_POLICY,
            review_reference=str(versioned.relative_to(root)),
            requests=planned,
            worst_nanodollars=worst,
        ),
        known_assessed_nanodollars=known_cost,
        local_original_doi_count=len(local),
        native_capsule=dict(
            current_pin=ACTIVE_RELEASE,
            candidate_pin=AUDIT_RELEASE,
            worker_sha256=worker_pin,
            worker_unchanged=True,
            compatible_with_current_capsule_pin=False,
            pin_changed=False,
        ),
        execution_ready=False,
        dispatch_authorized=False,
        provider_calls=0,
        live_retirement_performed=False,
        quarantine_registered=False,
        active_release_changed=False,
        source_review_complete=False,
        scientific_acceptance=False,
        published=False,
        remaining=[
            "Test a scoped recovery transaction and its crash/idempotence boundaries",
            "Verify native source capsule compatibility with the final release",
            "Fresh resource, budget, cache and VPS admission before live recovery",
        ],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    plan = prepare(args.root)
    from ingestion.materials_ner.aps_control import put_once
    from ingestion.materials_ner.contract import canonical, digest

    path = (
        args.root
        / "reports"
        / ("aps-cohort500-recovery-plan-" + digest(plan) + ".json")
    )
    put_once(path, canonical(plan).encode())
    print(
        json.dumps(
            dict(
                plan_path=str(path),
                plan_sha256=digest(plan),
                fresh_requests=len(plan["fresh_scope"]["requests"]),
                fresh_worst_nanodollars=plan["fresh_scope"]["worst_nanodollars"],
                execution_ready=False,
            )
        )
    )
