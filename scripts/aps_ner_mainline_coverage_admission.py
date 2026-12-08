"""Read-only coverage admission: original questions cannot be paid twice.

This module has no paid entry point. Historical positive source review and
coverage review ask different questions. A prior coverage part, changed row
ID, policy label or packing cannot grant another attempt at the same question.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

from aps_ner_mainline_audit_transaction import (
    FIRST_PLAN,
    assert_supervised,
    budget_preview,
    canonical,
    now,
    pin,
)


def require(ok, reason):
    if not ok:
        raise ValueError("aps_mainline_coverage_admission_" + reason)


def question(case):
    """Identity of the original diagnostic question, independent of packing."""
    require(
        isinstance(case.get("doi"), str)
        and re.fullmatch(r"10\.1103/[^\s]+", case["doi"], re.I)
        and all(
            isinstance(case.get(k), str) and re.fullmatch(r"[0-9a-f]{64}", case[k])
            for k in ("extraction_job_id", "source_response_sha256")
        ),
        "question_source_identity",
    )
    core = case.get("core_to_verify")
    require(isinstance(core, dict), "question_core_missing")
    kind = core.get("review_kind")
    if kind == "held_candidate":
        require(isinstance(core.get("raw_candidate"), dict), "original_fact_missing")
        scientific = dict(kind=kind, original_fact_sha256=pin(core["raw_candidate"]))
    elif kind == "no_target_window":
        require(
            isinstance(core.get("claim"), str) and core["claim"].strip(),
            "no_target_claim_missing",
        )
        # Rephrasing the same empty-window claim cannot create a new question.
        scientific = dict(kind=kind)
    else:
        raise ValueError("aps_mainline_coverage_admission_unknown_question_kind")
    return pin(
        dict(
            doi=case["doi"].casefold(),
            extraction_job_id=case["extraction_job_id"],
            source_response_sha256=case["source_response_sha256"],
            scientific=scientific,
        )
    )


def proposed_questions(source):
    require(isinstance(source.get("cases"), list), "case_inventory_missing")
    keys = [question(c) for c in source["cases"]]
    require(len(keys) == len(set(keys)) > 0, "duplicate_or_empty_original_questions")
    return set(keys)


def historical_questions(body, kind, instructions):
    value = body.get("input")
    coverage_kind = isinstance(kind, str) and kind.startswith(
        "responses_coverage_calibration/"
    )
    is_coverage = isinstance(value, str) and value.startswith(instructions)
    require(not coverage_kind or is_coverage, "unrecognized_historical_coverage")
    if not is_coverage:
        return set()
    chunk = json.loads(value[len(instructions) :])
    require(
        isinstance(chunk, dict)
        and isinstance(chunk.get("cases"), list)
        and chunk["cases"],
        "historical_case_inventory",
    )
    return {question(c) for c in chunk["cases"]}


def history(root, entries, source, requests):
    """Verify every retained request and preserve original baseline omissions."""
    from aps_ner_continuation import read
    from ingestion.materials_ner import aps_ner_audit as audit

    keys = proposed_questions(source)
    proposed = {r["request_sha256"] for r in requests}
    require(len(proposed) == len(requests) > 0, "duplicate_or_empty_requests")
    initial_path = root / "control/continuations" / (FIRST_PLAN + ".json")
    require(
        hashlib.sha256(initial_path.read_bytes()).hexdigest() == FIRST_PLAN,
        "initial_plan_changed",
    )
    baseline_ref = read(initial_path)["ledger_baseline"]
    baseline_path = Path(baseline_ref["path"])
    require(
        baseline_path.resolve(strict=True) == baseline_path
        and hashlib.sha256(baseline_path.read_bytes()).hexdigest()
        == baseline_ref["sha256"],
        "baseline_proof_changed",
    )
    baselines = {
        r["job_id"]: r
        for r in read(baseline_path)
        if r["job_id"].startswith("baseline:")
    }
    current = {r["job_id"]: r for r in entries}
    require(
        len(current) == len(entries)
        and len(baselines) == 3
        and {k for k in current if k.startswith("baseline:")} == set(baselines)
        and all(current[k] == row for k, row in baselines.items()),
        "imported_baseline_changed",
    )
    seen, omissions, request_only, collisions = set(), [], [], []
    stream, count, coverage_files = hashlib.sha256(), 0, 0

    def inspect(job, path, kind, receipt=None):
        nonlocal count, coverage_files
        require(path.resolve(strict=True) == path, "history_request_alias")
        raw = path.read_bytes()
        body = json.loads(raw)
        require(isinstance(body, dict), "history_request_shape")
        digest = pin(body)
        old_keys = historical_questions(body, kind, audit.COVERAGE_INSTRUCTIONS)
        if old_keys:
            coverage_files += 1
        overlap = sorted(keys & old_keys)
        if digest in proposed or overlap:
            collisions.append(
                dict(
                    job_id=job,
                    request_sha256=digest,
                    original_question_sha256=overlap,
                    exact_request_repeated=digest in proposed,
                    ledger_row_present=job in current,
                )
            )
        if receipt is not None:
            returned, http = audit.retained_return(path.parent, body)
            require(
                receipt["http"] == http
                and receipt["response_sha256"] == http["response_sha256"]
                and receipt["response_id"] == returned["id"],
                "prior_paid_request_or_return_changed",
            )
        stream.update(
            canonical(
                dict(
                    job_id=job,
                    path=str(path.relative_to(root)),
                    sha256=hashlib.sha256(raw).hexdigest(),
                )
            )
        )
        count += 1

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
        receipt = (
            json.loads(current[folder.name]["receipt_json"])
            if folder.name in current
            else None
        )
        inspect(folder.name, path, kind, receipt)
        if folder.name in current:
            seen.add(folder.name)
        else:
            require(
                not any(
                    (folder / name).exists()
                    for name in (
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
                    original_row_sha256=pin(row),
                    raw_request_available=False,
                )
            )
        else:
            path = root / "ner/pilot/attempts" / receipt["job_id"] / "request.json"
            inspect(job, path, None, receipt)
        seen.add(job)
    require(
        seen == set(current) and len(omissions) == 2, "history_inventory_incomplete"
    )
    return dict(
        schema="aps-mainline-coverage-history/1",
        ledger_sha256=pin(entries),
        retained_request_files=count,
        coverage_request_files=coverage_files,
        request_stream_sha256=stream.hexdigest(),
        original_synthetic_request_omissions=omissions,
        request_only_directories=request_only,
        original_question_sha256=sorted(keys),
        collisions=collisions,
        paid_history_dedup_complete=True,
        new_dispatch_permitted=not collisions,
        partial_prior_question_requires_read_only_resolution=bool(collisions),
        policy="original_coverage_question_before_packing/1",
    )


def refresh_preparation(root, path):
    from aps_ner_continuation import read, rows
    import aps_ner_mainline_coverage as coverage
    import aps_ner_mainline_review as refs

    require(
        path.resolve(strict=True) == path
        and path.parent.parent == root / "reports/mainline-coverage-preparations",
        "preparation_path",
    )
    prepared = read(path)
    require(pin(prepared) == path.parent.name, "preparation_changed")
    if "review_ref" in prepared:
        refs.read_file(root, prepared["review_ref"])
        replay = coverage.prepare(root, root / Path(prepared["review_ref"]["path"]))
    else:
        view = prepared["ner_diagnostic_view"]
        members = [
            r for r in rows(root) if r["doi"].casefold() == prepared["doi"].casefold()
        ]
        require(len(members) == 1, "paper_identity_ambiguous")
        replay = coverage.prepare_ner(root, members[0], view["cohort_ref"])
    require(replay["sha256"] == pin(prepared), "fresh_preparation_changed")
    require(
        prepared["requests"]
        and prepared["packing_proof"]["every_original_case_range_reconstructed"],
        "not_a_dispatchable_preparation",
    )
    return prepared


def derive(root, preparation_path):
    """Fresh evidence and budget preview; this never grants paid dispatch."""
    from aps_ner_continuation import ledger, read, rows
    from ingestion.materials_ner import aps_ner_budget as budget
    from ingestion.materials_ner.api_runtime import load_runtime

    assert_supervised(root)
    source_checked = now()
    prepared = refresh_preparation(root, preparation_path)
    cfg = read(root / "control/campaign.json")
    runtime = load_runtime(Path(cfg["profile_path"]))
    require(cfg["key_slot"] == runtime.profile["key_slot"] == "key-03", "key_changed")
    funds = budget.validate_budget(
        root / "control/campaign-budget.json", runtime.profile
    )
    require(funds["account_ref"] == runtime.credential_instance, "account_changed")
    requests = []
    for item in prepared["requests"]:
        size = len(canonical(item["request"]))
        require(size + 1024 <= 60000, "request_input_bound")
        require(
            not (root / "ner/campaign/attempts" / item["job_id"]).exists(),
            "attempt_exists_requires_read_only_resolution",
        )
        requests.append(
            dict(
                **item,
                maximum_inputs=size + 1024,
                worst_nanodollars=budget.maximum_cost(funds, size + 1024, 12000),
            )
        )
    _, entries = ledger(root)
    evidence = history(root, entries, prepared["source"], requests)
    checked = now()
    require(
        0 <= (checked - source_checked).total_seconds() <= 900, "source_check_expired"
    )
    money = budget_preview(
        entries, funds, sum(x["worst_nanodollars"] for x in requests), checked, checked
    )
    return dict(
        schema="aps-mainline-coverage-admission-preparation/1",
        checked_at=checked.isoformat(),
        source_checked_at=source_checked.isoformat(),
        preparation_path=str(preparation_path),
        preparation_sha256=pin(prepared),
        source=prepared["source"],
        source_sha256=pin(prepared["source"]),
        requests=requests,
        history=evidence,
        ledger_sha256=pin(entries),
        queue_sha256=pin(rows(root)),
        key_slot="key-03",
        account_ref=funds["account_ref"],
        funds=funds,
        budget=money,
        dispatch_authorized=False,
        new_api_requests=0,
        new_cost_nanodollars=0,
        scientific_acceptance=False,
        published=False,
    )
