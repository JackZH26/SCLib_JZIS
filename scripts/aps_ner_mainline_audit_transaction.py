"""Guarded, one-shot source review for an explicitly scoped mainline paper.

An unchanged question cannot acquire a new attempt by changing a transaction
timestamp. Scientific failures become durable paper tasks only after exact
new-connection accounting replay; unknown failures retain their global hold.
"""

from __future__ import annotations

from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

FIRST_PLAN = "fd05d88b2c5aebc419d5f182e6c175c0b02d5a537511a67609154106481d8219"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_mainline_transaction_" + reason)


def canonical(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def pin(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def now():
    return datetime.now(timezone.utc)


def assert_supervised(root):
    require(
        os.environ.get("SCLIB_APS_RESOURCE_ROOT") == str(root),
        "resource_guard_required",
    )
    with (root / "state/campaign/controller.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            fcntl.flock(lock, fcntl.LOCK_UN)
            raise ValueError("aps_mainline_transaction_parent_lock_required")


def budget_preview(entries, funds, worst, checked, current):
    require(
        checked.tzinfo is not None
        and current.tzinfo is not None
        and 0 <= (current - checked).total_seconds() <= 900,
        "freshness",
    )
    require(
        datetime.fromisoformat(funds["period_start"])
        <= checked
        <= current
        < datetime.fromisoformat(funds["period_end"]),
        "budget_period",
    )
    expected = dict(
        full_cap_usd="400",
        phase_cap_usd="25",
        daily_cap_usd="40",
        daily_timezone="Asia/Singapore",
        model="gpt-6-luna",
        automatic_key_switch=False,
        account_balance_verified=False,
        input_usd_per_million="0.10",
        output_usd_per_million="0.50",
        cached_input_usd_per_million="0.01",
        cache_write_30m_usd_per_million="0.125",
        cache_write_12h_usd_per_million="0.25",
        period_end="2027-01-01T00:00:00+00:00",
        price_version="openai-standard-gpt-6-luna-20261204",
    )
    require(
        all(
            type(funds.get(k)) is type(v) and funds[k] == v for k, v in expected.items()
        ),
        "budget_contract",
    )
    require(
        type(worst) is int
        and worst > 0
        and len({r["job_id"] for r in entries}) == len(entries)
        and all(
            r["state"] == "settled"
            and type(r["assessed"]) is int
            and r["assessed"] >= 0
            for r in entries
        ),
        "unsettled_ledger",
    )
    zone = ZoneInfo("Asia/Singapore")
    require(
        checked.astimezone(zone).date() == current.astimezone(zone).date(),
        "day_changed",
    )
    start = current.astimezone(zone).replace(hour=0, minute=0, second=0, microsecond=0)
    stamps = [datetime.fromisoformat(r["at"]) for r in entries]
    require(all(t.tzinfo is not None and t <= current for t in stamps), "ledger_clock")
    total = sum(r["assessed"] for r in entries)
    daily = sum(
        r["assessed"] for r, t in zip(entries, stamps, strict=True) if t >= start
    )
    require(
        total + worst < 25 * 10**9
        and total + worst < 400 * 10**9
        and daily + worst < 40 * 10**9,
        "budget_cap",
    )
    return dict(
        checked_at=checked.isoformat(),
        settled_nanodollars=total,
        daily_settled_nanodollars=daily,
        worst_nanodollars=worst,
        balance_claimed=False,
        atomic_reserve_still_required=True,
    )


def check_delta(before, after, jobs, *, allow_partial):
    old, new = {r["job_id"]: r for r in before}, {r["job_id"]: r for r in after}
    require(
        len(old) == len(before) and len(new) == len(after), "duplicate_ledger_identity"
    )
    require(
        all(new.get(key) == row for key, row in old.items()), "prior_ledger_changed"
    )
    added = set(new) - set(old)
    require(
        not added - set(jobs) and not set(jobs) & set(old),
        "foreign_or_repeated_attempt",
    )
    count = len(added)
    require(
        added == set(jobs[:count]) and (allow_partial or count == len(jobs)),
        "nonprefix_or_missing_attempts",
    )
    require(
        count > 0
        and all(
            new[j]["state"] == "settled"
            and type(new[j]["assessed"]) is int
            and new[j]["assessed"] >= 0
            for j in added
        ),
        "unsettled_new_attempts",
    )
    return [new[job] for job in jobs[:count]]


def history(root, entries, requests, target_doi):
    """All retained requests are byte-pinned; same-paper prior audits fail closed.

    The DOI filter is deliberately conservative and is not a claim of global
    scientific equivalence. The two original synthetic request omissions remain
    explicit, bound to their original imported ledger rows.
    """
    from aps_ner_continuation import read

    plan_path = root / "control/continuations" / (FIRST_PLAN + ".json")
    require(
        hashlib.sha256(plan_path.read_bytes()).hexdigest() == FIRST_PLAN,
        "initial_plan_changed",
    )
    plan = read(plan_path)
    baseline_ref = plan["ledger_baseline"]
    baseline_path = Path(baseline_ref["path"])
    require(
        hashlib.sha256(baseline_path.read_bytes()).hexdigest()
        == baseline_ref["sha256"],
        "baseline_proof_changed",
    )
    initial = read(baseline_path)
    baselines = {r["job_id"]: r for r in initial if r["job_id"].startswith("baseline:")}
    current = {r["job_id"]: r for r in entries}
    require(
        len(baselines) == 3
        and {k for k in current if k.startswith("baseline:")} == set(baselines)
        and all(current[k] == row for k, row in baselines.items()),
        "imported_baseline_changed",
    )
    proposed = {r["request_sha256"] for r in requests}
    checksum = hashlib.sha256()
    seen, files, omissions, request_only = set(), 0, [], []

    def inspect(job, path, kind):
        nonlocal files
        require(path.resolve(strict=True) == path, "history_request_alias")
        raw = path.read_bytes()
        body = json.loads(raw)
        require(pin(body) not in proposed, "retained_identical_request")
        if str(kind).startswith("responses_"):
            # Every ordinary source/coverage payload retains the explicit DOI.
            # Unknown historical shapes mentioning it need separate read-only
            # analysis; this entry point never pays to resolve that ambiguity.
            require(
                target_doi.casefold()
                not in json.dumps(body, ensure_ascii=False).casefold(),
                "prior_same_paper_source_question_requires_read_only_resolution",
            )
        checksum.update(
            canonical(
                dict(
                    job_id=job,
                    path=str(path.relative_to(root)),
                    sha256=hashlib.sha256(raw).hexdigest(),
                )
            )
        )
        files += 1

    for folder in sorted((root / "ner/campaign/attempts").iterdir()):
        require(
            folder.is_dir() and folder.resolve(strict=True) == folder,
            "history_attempt_alias",
        )
        path = folder / "request.json"
        if not path.exists():
            require(folder.name not in current, "ledger_request_missing")
            continue
        kind = (
            read(folder / "job.json").get("kind")
            if (folder / "job.json").exists()
            else None
        )
        inspect(folder.name, path, kind)
        if folder.name in current:
            seen.add(folder.name)
        else:
            require(
                not any(
                    (folder / n).exists()
                    for n in (
                        "dispatch-intent.json",
                        "http-receipt.json",
                        "provider-response.json",
                    )
                ),
                "orphan_history",
            )
            request_only.append(folder.name)
    for job, row in baselines.items():
        receipt = json.loads(row["receipt_json"])
        if row["doi"].startswith("synthetic-connectivity:"):
            omissions.append(
                dict(
                    job_id=job,
                    doi=row["doi"],
                    original_row_sha256=pin(row),
                    raw_request_available=False,
                )
            )
        else:
            path = root / "ner/pilot/attempts" / receipt["job_id"] / "request.json"
            inspect(job, path, None)
            require(
                pin(read(path)) == receipt["http"]["request_body_sha256"],
                "pilot_request_changed",
            )
        seen.add(job)
    require(
        seen == set(current) and len(omissions) == 2, "history_inventory_incomplete"
    )
    return dict(
        schema="aps-mainline-audit-history/1",
        ledger_sha256=pin(entries),
        retained_request_files=files,
        request_stream_sha256=checksum.hexdigest(),
        original_synthetic_request_omissions=omissions,
        request_only_directories=request_only,
        prior_same_paper_source_questions=0,
        policy="conservative_same_paper_source_history/1",
    )


def derive(root, review_path):
    from ingestion.materials_ner import aps_ner_audit as audit, aps_ner_budget as budget
    from ingestion.materials_ner.api_runtime import load_runtime
    from aps_ner_continuation import read, ledger, replay_paid, rows
    import aps_ner_mainline_review as review_scope

    assert_supervised(root)
    source_checked = now()
    report = read(review_path)
    scope = review_scope.read_file(root, report["mainline_scope_ref"])
    review_scope.validate(root, scope)
    with review_scope.installed(root, scope) as review:
        sheet = read(Path(report["sheet_path"]))
        require(
            pin(sheet) == report["sheet_sha256"]
            and sheet["mainline_paper_scope"] == scope,
            "sheet_changed",
        )
        replay = review._sheet(
            root,
            scope["batch_id"],
            {scope["selected_doi"]: scope["selected_packet_sha256"]},
            sheet["coverage"],
            None,
            4,
        )
        require(replay == sheet, "source_sheet_replay_changed")
        source = read(Path(report["audit_input_path"]))
        require(
            pin(source) == report["audit_input_sha256"]
            and source == review._audit_input(root, sheet, pin(sheet)),
            "source_input_changed",
        )
    require(
        source["cases"]
        and all(c["doi"] == scope["selected_doi"] for c in source["cases"]),
        "not_one_eligible_paper",
    )
    cfg = read(root / "control/campaign.json")
    runtime = load_runtime(Path(cfg["profile_path"]))
    require(cfg["key_slot"] == runtime.profile["key_slot"] == "key-03", "key_changed")
    funds = budget.validate_budget(
        root / "control/campaign-budget.json", runtime.profile
    )
    require(funds["account_ref"] == runtime.credential_instance, "account_changed")
    requests = []
    for chunk in audit.chunks(source, audit.ROW_POLICY):
        body = audit.request_body(chunk, policy=audit.ROW_POLICY)
        size = len(canonical(body))
        require(size + 1024 <= 60000, "request_input_bound")
        job = audit.job_id(source, chunk, policy=audit.ROW_POLICY)
        require(
            not (root / "ner/campaign/attempts" / job).exists(),
            "existing_attempt_no_reentry",
        )
        requests.append(
            dict(
                job_id=job,
                chunk=chunk,
                chunk_sha256=pin(chunk),
                request=body,
                request_sha256=pin(body),
                request_bytes=size,
                maximum_inputs=size + 1024,
                worst_nanodollars=budget.maximum_cost(funds, size + 1024, 12000),
            )
        )
    require(
        requests and len({r["job_id"] for r in requests}) == len(requests),
        "duplicate_or_empty_requests",
    )
    _, entries = ledger(root)
    selected = next(m for m in scope["members"] if m["doi"] == scope["selected_doi"])
    replay_paid(root, read(Path(selected["packet_path"])))
    dedup = history(root, entries, requests, scope["selected_doi"])
    checked = now()
    require(
        0 <= (checked - source_checked).total_seconds() <= 900,
        "source_verification_expired",
    )
    money = budget_preview(
        entries, funds, sum(r["worst_nanodollars"] for r in requests), checked, checked
    )
    result = dict(
        schema="aps-mainline-source-audit-admission/1",
        checked_at=checked.isoformat(),
        source_checked_at=source_checked.isoformat(),
        review_ref=review_scope.reference(root, review_path),
        scope=scope,
        source=source,
        sheet_sha256=pin(sheet),
        source_sha256=pin(source),
        requests=requests,
        funds=funds,
        key_slot="key-03",
        account_ref=funds["account_ref"],
        budget=money,
        history=dedup,
        ledger_before=entries,
        queue_sha256=pin(rows(root)),
        scientific_acceptance=False,
        published=False,
        dispatch_authorized=False,
    )
    return result, runtime


def transaction_key(admission):
    return pin(
        dict(
            scope=pin(admission["scope"]),
            sheet=admission["sheet_sha256"],
            source=admission["source_sha256"],
            policy="responses_chunked_source_audit/4",
        )
    )


def retain(root, path, value):
    from ingestion.materials_ner.aps_capacity import capacity_write

    raw = canonical(value)
    capacity_write(root, path, raw)
    return dict(path=str(path), sha256=hashlib.sha256(raw).hexdigest())


def replay_new(root, admission, *, allow_partial):
    from ingestion.materials_ner import aps_ner_audit as audit, aps_ner_budget as budget
    from aps_ner_continuation import read, ledger, rows
    import aps_ner_mainline_audit as transport

    _, after = ledger(root)
    jobs = [r["job_id"] for r in admission["requests"]]
    added = check_delta(
        admission["ledger_before"], after, jobs, allow_partial=allow_partial
    )
    require(pin(rows(root)) == admission["queue_sha256"], "ner_queue_changed")
    previous_ids = {
        json.loads(r["receipt_json"]).get("response_id")
        for r in admission["ledger_before"]
    }
    outputs = []
    for entry, item in zip(added, admission["requests"], strict=False):
        job = item["job_id"]
        folder = root / "ner/campaign/attempts" / job
        request, context, intent = [
            read(folder / name)
            for name in ("request.json", "job.json", "dispatch-intent.json")
        ]
        require(
            request == item["request"]
            and context
            == dict(
                kind=audit.ROW_POLICY,
                job_id=job,
                key_slot="key-03",
                account_ref=admission["account_ref"],
                input_sha256=admission["source_sha256"],
                chunk_sha256=item["chunk_sha256"],
            )
            and intent == dict(job_id=job, request_body_sha256=pin(request)),
            "paid_identity_changed",
        )
        raw, http = audit.retained_return(folder, request)
        classification = transport.classify_return(
            raw,
            http,
            requested_model=request["model"],
            parse=lambda data: audit.parsed_output(
                data, item["chunk"], policy=audit.ROW_POLICY
            ),
        )
        require(
            classification["action"] in {"continue", "defer_paper"},
            "unverified_new_return",
        )
        receipt = json.loads(entry["receipt_json"])
        funds = json.loads(entry["config_json"])
        require(
            funds == admission["funds"]
            and receipt["state"] == classification["state"]
            and receipt["job_id"] == job
            and receipt["http"] == http
            and receipt["response_sha256"] == http["response_sha256"]
            and receipt["response_id"] == raw["id"]
            and raw["id"] not in previous_ids,
            "paid_receipt_changed_or_reused",
        )
        previous_ids.add(raw["id"])
        assessed = budget.usage_cost(funds, raw["usage"])
        require(
            assessed == entry["assessed"]
            and entry["reserved"] == item["worst_nanodollars"]
            and receipt["budget"]
            == dict(
                currency="USD",
                unit="nanodollar",
                reserved=entry["reserved"],
                estimated_upper_cost=assessed,
                price_version=funds["price_version"],
                budget_configuration_sha256=pin(funds),
                actual_invoice_reconciled=False,
            ),
            "new_charge_changed",
        )
        if classification["action"] == "defer_paper":
            require(
                receipt["scientific_output_failure"]
                == {k: v for k, v in classification.items() if k != "records"},
                "failure_diagnostic_changed",
            )
        outputs.append(
            dict(
                job_id=job,
                assessed_nanodollars=assessed,
                classification={
                    k: v for k, v in classification.items() if k != "records"
                },
            )
        )
    return outputs


def execute(root, review_path, tasks):
    from ingestion.materials_ner import aps_resources as resources
    from aps_ner_continuation import read, ledger
    import aps_ner_mainline_review as review_scope
    import aps_ner_mainline_audit as transport

    admission, runtime = derive(root, review_path)

    def once(path, value):
        return retain(root, path, value)

    folder = root / "state/campaign/mainline-audits" / transaction_key(admission)
    require(not (folder / "intent.json").exists(), "transaction_no_automatic_reentry")
    once(folder / "admission.json", admission)
    resources.before_dispatch()
    budget_preview(
        admission["ledger_before"],
        admission["funds"],
        admission["budget"]["worst_nanodollars"],
        datetime.fromisoformat(admission["checked_at"]),
        now(),
    )
    once(
        folder / "intent.json",
        dict(
            at=now().isoformat(),
            pid=os.getpid(),
            admission_sha256=pin(admission),
            automatic_retry=False,
        ),
    )
    failure, evaluation = None, None
    try:
        with (
            review_scope.installed(root, admission["scope"]),
            transport.installed(
                expected_input_sha256=admission["source_sha256"],
                allowed_jobs={r["job_id"] for r in admission["requests"]},
            ) as audit,
        ):
            paid = audit.paid_chunk

            def bound_payer(
                root, source, chunk, current_runtime, current_funds, *, policy
            ):
                require(
                    pin(current_funds) == pin(admission["funds"])
                    and current_runtime.credential_instance == admission["account_ref"],
                    "payer_changed_before_dispatch",
                )
                require(
                    0
                    <= (
                        now() - datetime.fromisoformat(admission["source_checked_at"])
                    ).total_seconds()
                    <= 900,
                    "source_verification_expired_before_dispatch",
                )
                return paid(
                    root, source, chunk, current_runtime, current_funds, policy=policy
                )

            audit.paid_chunk = bound_payer
            cfg = read(root / "control/campaign.json")
            evaluation = audit.run_audit(
                root,
                review_path,
                profile_path=Path(cfg["profile_path"]),
                budget_path=root / "control/campaign-budget.json",
            )
    except transport.PaperScientificHold as exc:
        failure = str(exc)
    except BaseException as exc:
        once(
            folder / "held-no-automatic-reentry.json",
            dict(
                at=now().isoformat(),
                reason=str(exc)[:300],
                error_type=type(exc).__name__,
                source_acceptance_granted=False,
                published=False,
            ),
        )
        raise
    outcomes = replay_new(root, admission, allow_partial=failure is not None)
    if failure:
        require(
            outcomes[-1]["classification"]["action"] == "defer_paper"
            and all(o["classification"]["action"] == "continue" for o in outcomes[:-1]),
            "failed_prefix_changed",
        )
    else:
        require(
            all(o["classification"]["action"] == "continue" for o in outcomes),
            "unexpected_failed_science",
        )
        with review_scope.installed(root, admission["scope"]) as review:
            final = read(
                Path(read(review_path)["sheet_path"]).parent / "final-decision.json"
            )
            decision = read(
                Path(read(review_path)["sheet_path"]).parent
                / ("decision-" + final["decision_sha256"] + ".json")
            )
            require(
                review.evaluate_review(root, admission["scope"]["batch_id"], decision)
                == evaluation,
                "independent_evaluation_changed",
            )
    evaluation_ref = once(
        folder / "evaluation.json",
        dict(
            native_evaluation=evaluation,
            paid_outcomes=outcomes,
            failure=failure,
            scientific_acceptance=False,
            published=False,
        ),
    )
    task = None
    if failure or evaluation["batch_disposition"] != "accepted":
        jobs = [o["job_id"] for o in outcomes]
        summary, _ = ledger(root, jobs)
        reason = dict(
            code="paper_scientific_output_hold"
            if failure
            else "source_batch_threshold_failed",
            scope="paper",
            source_identity_verified=True,
            source_integrity_verified=True,
            global_control_verified=True,
            paid_job_ids=jobs,
        )
        require(
            tasks.classify_failure(reason, summary)["action"] == "defer_paper",
            "paper_isolation_not_admitted",
        )
        evidence = [
            dict(
                path=str(Path(evaluation_ref["path"]).relative_to(root)),
                sha256=evaluation_ref["sha256"],
            )
        ]
        evidence.append(review_scope.reference(root, folder / "admission.json"))
        for job in jobs:
            for path in sorted((root / "ner/campaign/attempts" / job).glob("*.json")):
                evidence.append(review_scope.reference(root, path))
        selected = next(
            m
            for m in admission["scope"]["members"]
            if m["doi"] == admission["scope"]["selected_doi"]
        )
        task = tasks.archive_task(
            root,
            campaign_id="aps-full-20261204",
            doi=selected["doi"].lower(),
            ordinal=selected["ordinal"],
            stage="mainline_source_review",
            reason=reason,
            evidence_refs=evidence,
            paid_job_ids=jobs,
            origin=dict(
                original_packet_sha256=selected["packet_sha256"],
                source_input_sha256=admission["source_sha256"],
                paid_job_ids=jobs,
            ),
        )
    result = dict(
        schema="aps-mainline-source-audit-execution/1",
        at=now().isoformat(),
        transaction_key=transaction_key(admission),
        doi=admission["scope"]["selected_doi"],
        admission_sha256=pin(admission),
        state="paper_deferred_no_automatic_retry"
        if task
        else "model_source_review_complete",
        evaluation=evaluation_ref,
        exception_task=task,
        completed_requests=len(outcomes),
        unreviewed_request_obligations=len(admission["requests"]) - len(outcomes),
        assessed_nanodollars=sum(o["assessed_nanodollars"] for o in outcomes),
        scientific_acceptance=False,
        full_paper_recall_measured=False,
        published=False,
    )
    return once(folder / "complete.json", result)
