"""Inventory retained 500-paper decisions and prepare new coverage diagnostics.

This is not a fresh replay of the preceding 400 original papers, a new source
verdict, an acceptance override, or a provider dispatch entry. The actual frozen
coverage preparer is exercised for papers 400..499 only.
"""

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from aps_ner_wn_registration_execute import snapshot
from aps_ner_wn_registration_prepare import zero_budget, rows
from aps_ner_laniga_partial_preflight import baseline_history, bounded

RELEASE = "de97638916678753c49a307060d123014d51e14fb5b73357ad6171d415950f58"
QUEUE = "68af2ec9e96389abcdef15a5dcd6e37b348680c9a57b47e499b8bc89c8ef7485"
POLICY = "aps-phase500-acceptance-coverage-preflight/1"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_acceptance_matrix_" + reason)


def digest(value):
    from ingestion.materials_ner.contract import digest as calculate
    return calculate(value)


def read(root, path, pin=None):
    from ingestion.materials_ner.aps_control import read_object

    path = root / path
    require(path.resolve(strict=True) == path and path.is_relative_to(root), "artifact_path")
    value = read_object(path)
    require(pin is None or digest(value) == pin, "artifact_identity")
    return value


def reference(root, relative):
    ref = read(root, relative)
    return ref, read(root, ref["report_path"], ref["report_sha256"])


def summarize(sheet, report, decision=None):
    candidates = {r["row_id"]: r for r in sheet["rows"]}
    require(len(candidates) == len(sheet["rows"]), "duplicate_candidate")
    eligible = {r["row_id"] for r in sheet["rows"] if r["status"] == "eligible_for_source_audit"}
    require(set(sheet["sample_row_ids"]) == eligible, "incomplete_eligible_scope")
    base = dict(batch_id=sheet["batch_id"], papers=len(sheet["coverage"]),
                candidates=len(candidates), eligible=len(eligible),
                fresh_original_source_replayed=False, full_paper_recall_measured=False,
                independent_expert_gold=False, native_production_admitted=False)
    if decision is None:
        require(report == dict(state="no_eligible_candidates_requires_coverage_review", batch_id=sheet["batch_id"],
                               scientific_acceptance=False, provider_calls=0)
                and not eligible and all(r["status"] == "held" for r in candidates.values()), "empty_batch_contract")
        return dict(base, source_adjudication_complete=True, source_gate="no_eligible_requires_coverage",
                    verdict_counts={}, disposition_counts=dict(quarantined=len(candidates)),
                    source_batch_threshold_passed=False)
    require(digest(sheet) == report["sheet_sha256"] and digest(decision) == report["decision_sha256"]
            and decision["sheet_sha256"] == digest(sheet) and sheet["sampling"]["limit"] is None,
            "complete_final_identity")
    judgments = decision["records"]
    require(len(judgments) == len(eligible) and {j["row_id"] for j in judgments} == eligible,
            "individual_adjudication_incomplete")
    counts = Counter(j["verdict"] for j in judgments)
    metric = report["metric"]
    require(set(counts) <= {"correct", "incorrect", "indeterminate"}
            and all(counts[k] == metric[k] for k in ("correct", "incorrect", "indeterminate"))
            and metric["n"] == len(judgments)
            and metric["threshold_met"] == (len(judgments) > 0 and counts["correct"] * 10 >= len(judgments) * 9),
            "metric_denominator")
    dispositions = report["row_dispositions"]
    require(set(dispositions) == set(candidates) and set(dispositions.values()) <= {"accepted", "quarantined"},
            "complete_dispositions")
    for judgment in judgments:
        require(judgment["verdict"] == "correct" or dispositions[judgment["row_id"]] == "quarantined",
                "negative_promoted")
    for rid, candidate in candidates.items():
        require(candidate["status"] == "eligible_for_source_audit" or dispositions[rid] == "quarantined",
                "held_promoted")
    passed = report["scientific_acceptance"] is True
    require((passed and metric["threshold_met"] and report["batch_disposition"] == "accepted")
            or (not passed and report["batch_disposition"] == "quarantined"
                and all(v == "quarantined" for v in dispositions.values())), "batch_admission")
    return dict(base, source_adjudication_complete=True,
                source_gate="passed_source_batch" if passed else "completed_but_quarantined",
                verdict_counts=dict(counts), disposition_counts=dict(Counter(dispositions.values())),
                source_batch_threshold_passed=passed,
                current_final_is_model_assisted=report["reviewer_kind"] == "model_assisted")


def matrix(root):
    import aps_ner_campaign as campaign
    import aps_ner_cohort500 as cohort

    cfg = campaign.policy(root)
    _, transition = cohort.active_scope(root, cfg)
    prior = read(root, transition["checkpoint"]["report_path"], transition["checkpoint"]["report_sha256"])
    queue = rows(root, "state/campaign/queue.sqlite3", "papers", "ordinal")
    require(digest(queue) == QUEUE, "queue_changed")
    selected = queue[:500]
    require([r["ordinal"] for r in selected] == list(range(500)), "paper_scope")
    packets = {r["doi"]: read(root, r["packet_path"]) for r in selected}
    require(all(p["synthetic_only"] is False and p["input_window_policy"]["max_source_chars"] == 25000
                and p["total_windows"] == len(p["window_source_chars"])
                and all(0 < n <= 25000 for n in p["window_source_chars"]) for p in packets.values()), "source_window_bound")
    records, refs = [], {}
    for batch in sorted({r["batch_id"] for r in selected}):
        papers = [r for r in selected if r["batch_id"] == batch]
        review_ref, prepared = reference(root, f"state/campaign/review-current/{batch}.json")
        audit_ref, report = reference(root, f"state/campaign/audit-current/{batch}.json")
        folder = (root / "reviews" / batch / report["sheet_sha256"]
                  if "sheet_sha256" in report else Path(prepared["sheet_path"]).parent)
        sheet = read(root, folder / "sheet.json", folder.name)
        expected = {r["doi"]: digest(packets[r["doi"]]) for r in papers}
        require(set(sheet["coverage"]) == set(expected)
                and all(c["receipts"] == [expected[doi]] for doi, c in sheet["coverage"].items()), "current_packet_scope")
        decision = None
        if "sheet_sha256" in report:
            decision = read(root, folder / f"decision-{report['decision_sha256']}.json", report["decision_sha256"])
            require(read(root, folder / "final-decision.json") == dict(sheet_sha256=digest(sheet), decision_sha256=digest(decision)),
                    "final_pointer")
            evaluation = read(root, folder / f"evaluation-{digest(decision)}.json")
            require(evaluation == {k: v for k, v in report.items() if k != "private_handoff"}, "evaluation_report")
            if report["scientific_acceptance"]:
                handoff_path = Path(report["private_handoff"])
                handoff = read(root, handoff_path, handoff_path.stem)
                require(handoff["evaluation_sha256"] == digest(evaluation)
                        and {r["row_id"] for r in handoff["rows"]}
                        == {rid for rid, v in report["row_dispositions"].items() if v == "accepted"}, "handoff_rows")
            else:
                require("private_handoff" not in report, "quarantined_handoff")
        value = summarize(sheet, report, decision)
        value.update(ordinal_first=min(r["ordinal"] for r in papers), ordinal_last=max(r["ordinal"] for r in papers),
                     review_reference=review_ref, audit_reference=audit_ref,
                     sheet_sha256=digest(sheet), original_source_basis="retained_checkpoint" if papers[0]["ordinal"] < 400
                     else "retained_final_and_prior_execution_proofs")
        records.append(value)
        refs[batch] = dict(review=review_ref, audit=audit_ref)
    def total(values, key):
        counter = Counter()
        for v in values:
            counter.update(v[key])
        return dict(counter)
    old = [v for v in records if v["ordinal_last"] < 400]
    require(sum(v["candidates"] for v in old) == prior["candidate_count"]
            and total(old, "disposition_counts") == prior["disposition_counts"]
            and total(old, "verdict_counts") == prior["source_verdicts"], "retained_400_checkpoint_counts")
    return dict(schema="aps-phase500-acceptance-matrix/1", papers=500, batches=records,
                aggregate_verdict_counts=total(records, "verdict_counts"),
                aggregate_disposition_counts=total(records, "disposition_counts"),
                aggregate_counts_informational_only=True, references=refs,
                retained_400_checkpoint=transition["checkpoint"], old400_originals_fresh_replayed=False,
                old400_scope_and_artifact_bindings_unchanged=True,
                retained_400_unresolved_diagnostics=prior["diagnostic_counts"],
                retained_400_no_target_unknowns=prior["unresolved_no_target_windows"],
                packet_character_bound_checked_papers=500, continuous_coverage_is_not_recall=True,
                full_paper_recall_measured=False, scientific_acceptance=False, published=False)


def claim_key(case):
    """Conservatively reject paying twice for a diagnostic on the same paid window."""
    return digest({k: case[k] for k in ("doi", "extraction_job_id", "source_response_sha256", "core_to_verify")})


def request_history(root, ledger, source, requests):
    from ingestion.materials_ner import aps_ner_audit as audit

    ids = {r["job_id"] for r in ledger}
    require(len(ids) == len(ledger) and all(r["state"] == "settled" for r in ledger), "settled_history")
    planned = {r["job_id"] for r in requests}
    bodies = {r["request_sha256"] for r in requests}
    require(len(planned) == len(bodies) == len(requests) and not planned & ids, "previous_job_or_duplicate_request")
    claims = {claim_key(c) for c in source["cases"]}
    source_pin = digest(source)
    require(len(claims) == len(source["cases"]), "duplicate_diagnostic_claim_requires_explicit_reuse")
    baseline = [r for r in ledger if r["job_id"].startswith("baseline:")]
    baseline_proofs = baseline_history(root, baseline, bodies)
    entries = sorted((root / "ner/campaign/attempts").iterdir())
    require(all(p.is_dir() and not p.is_symlink() for p in entries)
            and {p.name for p in entries} == ids - {r["job_id"] for r in baseline}, "complete_attempt_inventory")
    pins, coverage_jobs, source_jobs, total_bytes = [], 0, 0, 0
    for directory in entries:
        raw_job, raw = bounded(directory / "job.json"), bounded(directory / "request.json")
        job, body = json.loads(raw_job), json.loads(raw)
        require(hashlib.sha256(raw).hexdigest() not in bodies and digest(body) not in bodies
                and job.get("input_sha256") != source_pin, "previous_input_or_request")
        kind = job.get("kind", "")
        if kind in {audit.COVERAGE_POLICY, audit.COVERAGE_ENUM_POLICY}:
            coverage_jobs += 1
            text = body["input"]
            require(text.startswith(audit.COVERAGE_INSTRUCTIONS), "coverage_instruction_identity")
            piece = json.loads(text[len(audit.COVERAGE_INSTRUCTIONS):])
            require(audit.request_body(piece, policy=kind) == body and digest(piece) == job["chunk_sha256"],
                    "historical_coverage_serializer")
            require(not claims & {claim_key(c) for c in piece["cases"]}, "same_diagnostic_different_policy_or_row")
        elif kind.startswith("responses_chunked_source_audit/"):
            source_jobs += 1
        pins.append(dict(job_id=directory.name, request_bytes_sha256=hashlib.sha256(raw).hexdigest(),
                         job_bytes_sha256=hashlib.sha256(raw_job).hexdigest()))
        total_bytes += len(raw)
    return dict(attempts_checked=len(ledger), all_campaign_request_pins=pins,
                imported_baseline_proofs=baseline_proofs, coverage_requests_semantically_compared=coverage_jobs,
                source_requests_byte_compared=source_jobs, campaign_request_bytes=total_bytes,
                synthetic_probe_requests_not_retained=sum(not p["raw_request_available"] for p in baseline_proofs),
                exact_request_matches=0, repeated_window_diagnostic_claim_matches=0,
                no_global_scientific_equivalence_claim=True)


def save_artifacts(root, artifacts):
    """Reserve the complete private report once; each write retains all checks."""
    from ingestion.materials_ner.aps_capacity import allocated, BLOCK, reserve_capacity, capacity_write
    from ingestion.materials_ner.contract import canonical

    payloads = [(path, canonical(value).encode()) for path, value in artifacts]
    require(len({path for path, _ in payloads}) == len(payloads), "duplicate_report_path")
    # Also reserve one directory block per artifact, conservatively. The active
    # lease still checks each write's live disk floor, total charge and root.
    size = sum(allocated(len(raw)) + BLOCK for _, raw in payloads)
    with reserve_capacity(root, size):
        for path, raw in payloads:
            capacity_write(root, path, raw)


def prepare(root):
    import aps_ner_cohort500 as cohort
    from aps_ner_vp_repair_stage import require_guard, runtime_pin
    from ingestion.materials_ner import aps_ner_audit as audit
    import aps_ner_coverage_final_scope as coverage
    from ingestion.materials_ner.aps_wn_source_overlay import deny_protected_dispatch
    from ingestion.materials_ner.contract import canonical

    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(RELEASE)
    before = snapshot(root)
    require(Path(before["fingerprint"]["active_release"]).name == RELEASE
            and before["fingerprint"]["status"]["state"] == "awaiting_scientific_and_coverage_acceptance", "production_state")
    result = matrix(root)
    scope = cohort.coverage_scope(root)
    source = coverage.prepare(root, batch_ids=scope["batch_ids"], expanded=True)
    selected = {}
    for binding in source["source_reviews"]:
        sheet = read(root, f"reviews/{binding['batch_id']}/{binding['sheet_sha256']}/sheet.json", binding["sheet_sha256"])
        selected.update({doi: c["receipts"][0] for doi, c in sheet["coverage"].items()})
    require(selected == scope["new_papers"], "fresh_100_coverage_scope")
    source.update(phase_scope=scope, packing_policy=cohort.PACKING)
    source_pin = digest(source)
    require(not (root / "state/campaign/coverage-phase500-current.json").exists()
            and not (root / "state/campaign/coverage-phase500-input-current.json").exists(), "coverage_already_started")
    funds = read(root, "control/campaign-budget.json")
    ledger = rows(root, "ner/campaign/budget.sqlite3", "attempts", "job_id")
    money = zero_budget(ledger, funds, datetime.now(timezone.utc))
    requests, chunks = [], audit.chunks(source, policy=audit.COVERAGE_ENUM_POLICY)
    for i, piece in enumerate(chunks):
        body = audit.request_body(piece, policy=audit.COVERAGE_ENUM_POLICY)
        max_inputs = len(canonical(body).encode()) + 1024
        require(max_inputs <= 60000 and len(piece["cases"]) <= 8, "request_bound")
        blocked = None
        try:
            deny_protected_dispatch(source, piece)
        except ValueError as error:
            require(str(error) == "aps_wn_overlay_protected_source_new_payment_denied", "unknown_dispatch_guard_failure")
            blocked = str(error)
        requests.append(dict(index=i, chunk_sha256=digest(piece), request_sha256=digest(body),
                             job_id=audit._job_id_from_source_pin(source_pin, piece, policy=audit.COVERAGE_ENUM_POLICY),
                             row_ids=[c["row_id"] for c in piece["cases"]], dois=sorted({c["doi"] for c in piece["cases"]}),
                             max_input_tokens=max_inputs, max_output_tokens=12000,
                             worst_nanodollars=audit.budget.maximum_cost(funds, max_inputs, 12000),
                             protected_source_hold=blocked))
    history = request_history(root, ledger, source, requests)
    require(snapshot(root) == before, "production_changed")
    allowed = [p for p in requests if p["protected_source_hold"] is None]
    deferred = [p for p in requests if p["protected_source_hold"] is not None]
    worst = sum(p["worst_nanodollars"] for p in allowed)
    require(money["settled_nanodollars"] + worst <= 25 * 10**9
            and money["today_settled_nanodollars"] + worst <= 40 * 10**9, "planned_budget_cap")
    report = dict(schema=POLICY, at=datetime.now(timezone.utc).isoformat(), release=RELEASE,
                  entrypoint_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  coverage_adapter_sha256=hashlib.sha256(Path(coverage.__file__).read_bytes()).hexdigest(),
                  matrix_sha256=digest(result), source_sha256=source_pin, requests_sha256=digest(requests),
                  historical_request_check_sha256=digest(history), protected_snapshot_sha256=digest(before),
                  new_papers=100, new_batches=len(scope["batch_ids"]), diagnostic_cases=len(source["cases"]),
                  request_count=len(requests), currently_permitted_request_count=len(allowed),
                  deferred_request_count=len(deferred), deferred_requests=deferred,
                  diagnostic_kinds=dict(Counter(c["core_to_verify"]["review_kind"] for c in source["cases"])),
                  planned_permitted_worst_nanodollars=worst, budget_observation=money,
                  all_old_400_source_artifacts_retained=True, new100_frozen_coverage_source_replayed=True,
                  source_adjudication_complete_batches=sum(b["source_adjudication_complete"] for b in result["batches"]),
                  failed_source_batches=[b["batch_id"] for b in result["batches"] if b["source_gate"] == "completed_but_quarantined"],
                  provider_calls=0, reserve_nanodollars=0, production_changed=False, execution_ready=False,
                  scientific_acceptance=False, full_paper_recall_measured=False, published=False,
                  next_required="Bounded diagnostic execution must preserve the complete input and explicitly deferred protected cases; do not run the whole coverage CLI or relax its payment guard.")
    folder = root / "reports/phase500-acceptance-coverage" / digest(report)
    artifacts = [(folder / (name + ".json"), value) for name, value in
                 (("matrix", result), ("source", source), ("requests", requests),
                  ("history", history), ("protected-snapshot", before))]
    artifacts.extend((folder / "chunks" / f"{i:04d}-{digest(piece)}.json", piece)
                     for i, piece in enumerate(chunks))
    path = root / "reports" / ("aps-phase500-acceptance-coverage-preflight-" + digest(report) + ".json")
    # Publish the final report last. A partially written directory is never a
    # completed preflight, and the evidence is retained on any write failure.
    artifacts.append((path, report))
    save_artifacts(root, artifacts)
    return dict(report_path=str(path), report_sha256=digest(report), folder=str(folder),
                cases=len(source["cases"]), permitted_requests=len(allowed), deferred_requests=len(deferred),
                planned_worst_nanodollars=worst, provider_calls=0)
