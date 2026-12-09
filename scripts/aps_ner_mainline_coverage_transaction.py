"""One paper, original coverage questions, exact new-connection cost replay."""

from datetime import datetime
import hashlib
import json
from pathlib import Path

from aps_ner_mainline_audit_transaction import (
    assert_supervised,
    budget_preview,
    canonical,
    check_delta,
    now,
    pin,
)


def require(ok, reason):
    if not ok:
        raise ValueError("aps_mainline_coverage_transaction_" + reason)


def reference(root, path):
    require(path.resolve(strict=True) == path, "reference_alias")
    return dict(
        path=str(path.relative_to(root)),
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )


def read_ref(root, ref):
    from aps_ner_continuation import read

    rel = Path(ref["path"])
    require(not rel.is_absolute() and ".." not in rel.parts, "reference_path")
    path = root / rel
    require(reference(root, path) == ref, "reference_changed")
    return read(path)


def retain(root, path, value):
    from aps_ner_continuation import once
    from ingestion.materials_ner.aps_capacity import reserve_capacity

    with reserve_capacity(root, len(canonical(value)) + 4096):
        once(path, value)
    return reference(root, path)


def parked_tasks(root, doi):
    from aps_ner_continuation import read

    folder = root / "state/campaign/exception-tasks"
    index = read(folder / "index.json")
    result = []
    for task_id, item in index["tasks"].items():
        path = folder / item["path"]
        require(path.parent == folder and path.stem == task_id, "task_path_changed")
        ref = reference(root, path)
        require(ref["sha256"] == item["receipt_sha256"], "task_receipt_changed")
        task = read(path)
        require(task["task_id"] == task_id, "task_identity_changed")
        if task["identity"]["doi"].casefold() == doi.casefold():
            result.append(ref)
    return result


def transaction_key(admission):
    return pin(
        dict(
            source=admission["source_sha256"],
            original_questions=admission["history"]["original_question_sha256"],
            policy="responses_coverage_calibration/2",
        )
    )


def derive(root, preparation_path):
    import aps_ner_mainline_coverage_admission as admission
    from aps_ner_continuation import ledger, read

    assert_supervised(root)
    original = read(preparation_path)
    require(
        not parked_tasks(root, original["doi"]),
        "paper_has_independent_task_no_dispatch",
    )
    value = admission.derive(root, preparation_path)
    require(
        value["history"]["new_dispatch_permitted"] is True
        and not value["history"]["collisions"],
        "prior_original_question_no_repeat",
    )
    summary, entries = ledger(root)
    require(
        summary["ledger_sha256"] == value["ledger_sha256"],
        "ledger_changed_during_admission",
    )
    value["ledger_before_ref"] = retain(
        root, root / "reports/ledger-snapshots" / (pin(entries) + ".json"), entries
    )
    value["doi"] = original["doi"]
    value["schema"] = "aps-mainline-coverage-transaction-admission/1"
    return value


def replay_new(root, admission, *, allow_partial):
    from aps_ner_continuation import ledger, read, rows
    from ingestion.materials_ner import aps_ner_audit as audit, aps_ner_budget as budget
    import aps_ner_mainline_coverage_transport as transport

    before = read_ref(root, admission["ledger_before_ref"])
    require(pin(before) == admission["ledger_sha256"], "baseline_ledger_changed")
    require(pin(admission["source"]) == admission["source_sha256"], "source_changed")
    _, after = ledger(root)
    items = admission["requests"]
    added = check_delta(
        before, after, [i["job_id"] for i in items], allow_partial=allow_partial
    )
    require(pin(rows(root)) == admission["queue_sha256"], "ner_queue_changed")
    previous_ids = {json.loads(r["receipt_json"]).get("response_id") for r in before}
    outcomes, records, models = [], [], set()
    for row, item in zip(added, items, strict=False):
        job = item["job_id"]
        body, chunk = item["request"], item["chunk"]
        require(
            body == audit.request_body(chunk, policy=audit.COVERAGE_ENUM_POLICY)
            and pin(body) == item["request_sha256"]
            and pin(chunk) == item["chunk_sha256"]
            and job
            == audit.job_id(
                admission["source"], chunk, policy=audit.COVERAGE_ENUM_POLICY
            ),
            "admitted_request_changed",
        )
        folder = root / "ner/campaign/attempts" / job
        source_check_ref = None
        if "transaction_folder" in admission:
            source_check_path = (
                root
                / admission["transaction_folder"]
                / "dispatch-source-checks"
                / (job + ".json")
            )
            source_check = read(source_check_path)
            source_stamp = datetime.fromisoformat(source_check["checked_at"])
            reserved_stamp = datetime.fromisoformat(row["at"])
            require(
                source_check
                == dict(
                    job_id=job,
                    checked_at=source_check["checked_at"],
                    source_sha256=admission["source_sha256"],
                    preparation_sha256=admission["preparation_sha256"],
                    actual_source_replay=True,
                    new_api_requests=0,
                )
                and source_stamp.tzinfo is not None
                and 0 <= (reserved_stamp - source_stamp).total_seconds() <= 900,
                "dispatch_source_replay_changed_or_expired",
            )
            source_check_ref = reference(root, source_check_path)
        require(
            read(folder / "request.json") == body
            and read(folder / "job.json")
            == dict(
                kind=audit.COVERAGE_ENUM_POLICY,
                job_id=job,
                key_slot="key-03",
                account_ref=admission["account_ref"],
                input_sha256=admission["source_sha256"],
                chunk_sha256=pin(chunk),
            )
            and read(folder / "dispatch-intent.json")
            == dict(job_id=job, request_body_sha256=pin(body)),
            "paid_request_identity_changed",
        )
        raw, http = audit.retained_return(folder, body)
        classification = transport.classify_return(
            raw,
            http,
            requested_model=body["model"],
            parse=lambda value: transport.strict_output(value, chunk),
        )
        if classification["action"] == "defer_paper":
            classification["reason"] = "original_coverage_parser_rejected_output"
        require(
            classification["action"] in {"continue", "defer_paper"},
            "new_return_not_verified",
        )
        receipt = json.loads(row["receipt_json"])
        require(
            json.loads(row["config_json"]) == admission["funds"]
            and row["doi"] == "source-audit:" + admission["source"]["batch_id"]
            and receipt["state"] == classification["state"]
            and receipt["http"] == http
            and receipt["response_id"] == raw["id"]
            and receipt["response_sha256"] == http["response_sha256"]
            and receipt["job_id"] == job
            and raw["id"] not in previous_ids,
            "paid_receipt_changed_or_response_reused",
        )
        previous_ids.add(raw["id"])
        assessed = budget.usage_cost(admission["funds"], raw["usage"])
        size = len(canonical(body)) + 1024
        maximum = budget.maximum_cost(admission["funds"], size, 12000)
        require(
            size == item["maximum_inputs"] <= 60000
            and maximum == item["worst_nanodollars"] == row["reserved"]
            and assessed == row["assessed"]
            and receipt["budget"]
            == dict(
                currency="USD",
                unit="nanodollar",
                reserved=maximum,
                estimated_upper_cost=assessed,
                price_version=admission["funds"]["price_version"],
                budget_configuration_sha256=pin(admission["funds"]),
                actual_invoice_reconciled=False,
            ),
            "new_charge_changed",
        )
        details = {k: v for k, v in classification.items() if k != "records"}
        if classification["action"] == "defer_paper":
            require(
                receipt["scientific_output_failure"] == details,
                "invalid_output_failure_changed",
            )
        require(
            read(folder / "mainline-coverage-classification.json")
            == dict(
                schema="aps-mainline-coverage-classification/1",
                job_id=job,
                input_sha256=admission["source_sha256"],
                request_body_sha256=pin(body),
                response_sha256=http["response_sha256"],
                classification=details,
                automatic_retry=False,
                scientific_acceptance=False,
                published=False,
            ),
            "retained_classification_changed",
        )
        outcomes.append(
            dict(
                job_id=job,
                assessed_nanodollars=assessed,
                classification=details,
                records=classification.get("records"),
                source_check_ref=source_check_ref,
            )
        )
        records.extend(classification.get("records", []))
        models.add(raw["model"])
    require(len(models) == 1, "model_changed_between_parts")
    return outcomes, records


def evaluate(source, requests, outcomes, records):
    require(bool(outcomes), "empty_paid_prefix")
    actions = [o["classification"]["action"] for o in outcomes]
    failed = actions[-1] == "defer_paper"
    require(
        all(a == "continue" for a in actions[:-1])
        and (failed or all(a == "continue" for a in actions)),
        "invalid_paid_prefix",
    )
    require(failed or len(outcomes) == len(requests), "unreviewed_request_parts")
    if failed:
        aggregated = []
    else:
        from ingestion.materials_ner import aps_ner_audit as audit

        aggregated = audit.aggregate(source, records)
    return dict(
        schema="aps-mainline-coverage-evaluation/1",
        diagnostic_records=aggregated,
        source_window_obligations=source.get("window_obligations", []),
        original_case_count=len(source["cases"]),
        completed_requests=len(outcomes),
        total_requests=len(requests),
        unreviewed_request_jobs=[r["job_id"] for r in requests[len(outcomes) :]],
        invalid_scientific_output=failed,
        requires_followup=[
            r["row_id"] for r in aggregated if r["verdict"] != "correct"
        ],
        paid_outcomes=outcomes,
        coverage_review_complete=not failed,
        full_paper_recall_measured=False,
        evidence_id_resolution_policy="exact_context_fragment_to_declared_range/1",
        scientific_acceptance=False,
        published=False,
    )


def execute(root, preparation_path, tasks):
    from aps_ner_continuation import ledger, rows
    from ingestion.materials_ner import aps_resources as resources
    from ingestion.materials_ner.api_runtime import load_runtime
    from aps_ner_continuation import read
    from aps_ner_mainline_audit import PaperScientificHold, serial_map
    import aps_ner_mainline_coverage_transport as transport

    admission = derive(root, preparation_path)
    folder = root / "state/campaign/mainline-coverage" / transaction_key(admission)
    require(not folder.exists(), "transaction_exists_no_automatic_reentry")
    admission["transaction_folder"] = str(folder.relative_to(root))
    retain(root, folder / "admission.json", admission)
    resources.before_dispatch()
    budget_preview(
        read_ref(root, admission["ledger_before_ref"]),
        admission["funds"],
        admission["budget"]["worst_nanodollars"],
        datetime.fromisoformat(admission["checked_at"]),
        now(),
    )
    retain(
        root,
        folder / "intent.json",
        dict(
            at=now().isoformat(),
            transaction_key=folder.name,
            admission_sha256=pin(admission),
            automatic_retry=False,
        ),
    )
    runtime = load_runtime(Path(read(root / "control/campaign.json")["profile_path"]))
    failure = None
    try:

        def paid(item):
            import aps_ner_mainline_coverage_admission as source_admission

            resources.before_dispatch()
            require(
                not parked_tasks(root, admission["doi"]), "paper_parked_before_dispatch"
            )
            source_checked = now()
            fresh = source_admission.refresh_preparation(
                root, Path(admission["preparation_path"])
            )
            require(
                pin(fresh) == admission["preparation_sha256"]
                and pin(fresh["source"]) == admission["source_sha256"],
                "original_source_replay_changed",
            )
            retain(
                root,
                folder / "dispatch-source-checks" / (item["job_id"] + ".json"),
                dict(
                    job_id=item["job_id"],
                    checked_at=source_checked.isoformat(),
                    source_sha256=admission["source_sha256"],
                    preparation_sha256=admission["preparation_sha256"],
                    actual_source_replay=True,
                    new_api_requests=0,
                ),
            )
            return transport.paid_chunk(
                root,
                admission["source"],
                item["chunk"],
                runtime,
                admission["funds"],
                expected_input_sha256=admission["source_sha256"],
                allowed_jobs={r["job_id"] for r in admission["requests"]},
                source_checked_at=source_checked.isoformat(),
            )

        serial_map(root, admission["funds"], paid, admission["requests"])
    except PaperScientificHold as exc:
        failure = str(exc)
    except BaseException as exc:
        retain(
            root,
            folder / "held-no-automatic-reentry.json",
            dict(
                at=now().isoformat(),
                reason=str(exc)[:300],
                error_type=type(exc).__name__,
                published=False,
            ),
        )
        raise
    outcomes, records = replay_new(root, admission, allow_partial=failure is not None)
    result = evaluate(admission["source"], admission["requests"], outcomes, records)
    require(
        result["invalid_scientific_output"] == (failure is not None),
        "failure_boundary_changed",
    )
    ref = retain(root, folder / "evaluation.json", result)
    task = None
    if failure or result["requires_followup"]:
        jobs = [r["job_id"] for r in outcomes]
        summary, _ = ledger(root, jobs)
        reason = dict(
            code="paper_scientific_output_hold"
            if failure
            else "source_recovery_required",
            scope="paper",
            source_identity_verified=True,
            source_integrity_verified=True,
            global_control_verified=True,
            paid_job_ids=jobs,
            coverage_case_ids=result["requires_followup"],
            unreviewed_request_jobs=result["unreviewed_request_jobs"],
        )
        require(
            tasks.classify_failure(reason, summary)["action"] == "defer_paper",
            "paper_isolation_not_admitted",
        )
        evidence = [ref, reference(root, folder / "admission.json")]
        for job in jobs:
            evidence.extend(
                reference(root, p)
                for p in sorted((root / "ner/campaign/attempts" / job).glob("*.json"))
            )
        selected = [
            r for r in rows(root) if r["doi"].casefold() == admission["doi"].casefold()
        ]
        require(len(selected) == 1, "paper_identity_ambiguous")
        task = tasks.archive_task(
            root,
            campaign_id="aps-full-20261204",
            doi=admission["doi"].casefold(),
            ordinal=selected[0]["ordinal"],
            stage="mainline_coverage_review",
            reason=reason,
            evidence_refs=evidence,
            paid_job_ids=jobs,
            origin=dict(
                original_source_sha256=admission["source_sha256"],
                original_question_sha256=admission["history"][
                    "original_question_sha256"
                ],
                paid_job_ids=jobs,
            ),
        )
    return retain(
        root,
        folder / "complete.json",
        dict(
            schema="aps-mainline-coverage-execution/1",
            at=now().isoformat(),
            transaction_key=folder.name,
            admission_sha256=pin(admission),
            doi=admission["doi"],
            state="paper_deferred_no_automatic_retry"
            if task
            else "model_coverage_diagnostic_complete",
            evaluation_ref=ref,
            exception_task=task,
            completed_requests=len(outcomes),
            unreviewed_request_obligations=len(admission["requests"]) - len(outcomes),
            assessed_nanodollars=sum(r["assessed_nanodollars"] for r in outcomes),
            scientific_acceptance=False,
            full_paper_recall_measured=False,
            published=False,
        ),
    )
