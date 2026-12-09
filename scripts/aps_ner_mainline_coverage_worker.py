"""Prepare normal mainline coverage without old phase pointers or API calls."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys


def require(ok, reason):
    if not ok:
        raise ValueError("aps_mainline_coverage_worker_" + reason)


def run(root, plans, tasks):
    from aps_ner_continuation import ledger, rows, read, verify_scope, pin
    from ingestion.materials_ner.aps_capacity import capacity_write
    import aps_ner_mainline_coverage as coverage
    import aps_ner_mainline_review as review

    before, _ = ledger(root)
    queue_before = pin(rows(root))
    reviews = {}
    for path in sorted((root / "state/campaign/mainline-reviews").glob("*.json")):
        report = read(path)
        require(pin(report) == path.stem, "existing_review_changed")
        scope = review.read_file(root, report["mainline_scope_ref"])
        doi = scope["selected_doi"].lower()
        require(doi not in reviews, "ambiguous_existing_review")
        reviews[doi] = path
    results, cohorts, new_reviews, equivalence, exceptions, hold_tasks = (
        [],
        [],
        [],
        [],
        [],
        [],
    )
    for plan_path in plans:
        plan = read(plan_path)
        selected = verify_scope(plan, rows(root))
        cohort = coverage.prepare_cohort(root, plan_path)
        cohorts.append(cohort)
        new_scopes = None
        for row in selected:
            if row["state"] == "deferred_exception":
                exceptions.append(
                    dict(ordinal=row["ordinal"], doi=row["doi"], state=row["state"])
                )
                continue
            doi = row["doi"].lower()
            result = coverage.prepare_ner(root, row, cohort)
            if result["state"] == "requires_original_review_sheet":
                if doi not in reviews:
                    if new_scopes is None:
                        new_scopes = {}
                        for ref in review.build(root, plan_path):
                            scope = read(Path(ref["path"]))
                            new_scopes[scope["selected_doi"].lower()] = Path(
                                ref["path"]
                            )
                    prepared = review.prepare(root, new_scopes[doi])
                    reviews[doi] = Path(prepared["review_ref"]["path"])
                    new_reviews.append(prepared)
                result = coverage.prepare(root, reviews[doi])
            elif doi in reviews:
                # Existing original source-reader projections establish exact
                # row identity/status equivalence for the cheap diagnostic view.
                saved = read(Path(result["path"]))
                original = read(Path(read(reviews[doi])["sheet_path"]))
                view = saved["ner_diagnostic_view"]
                fields = (
                    "doi",
                    "packet_sha256",
                    "window",
                    "status",
                    "row_id",
                    "result_id",
                    "source_result_sha256",
                    "holds",
                )
                require(
                    view["rows"]
                    == [{k: r[k] for k in fields} for r in original["rows"]],
                    "native_held_view_not_equivalent",
                )
                equivalence.append(
                    dict(
                        doi=row["doi"],
                        rows=len(view["rows"]),
                        original_sheet_sha256=pin(original),
                    )
                )
            if result["state"] == "coverage_preparation_held":
                saved = read(Path(result["path"]))
                jobs = sorted(
                    {
                        w["extraction_job_id"]
                        for w in saved["source"]["window_obligations"]
                    }
                )
                summary, _ = ledger(root, jobs)
                reason = dict(
                    code="source_recovery_required",
                    scope="paper",
                    source_identity_verified=True,
                    source_integrity_verified=True,
                    global_control_verified=True,
                    paid_job_ids=jobs,
                    preparation_hold=saved["packing_proof"],
                )
                require(
                    tasks.classify_failure(reason, summary)["action"] == "defer_paper",
                    "preparation_hold_not_local",
                )
                task = tasks.archive_task(
                    root,
                    campaign_id="aps-full-20261204",
                    doi=doi,
                    ordinal=row["ordinal"],
                    stage="mainline_coverage_preparation",
                    reason=reason,
                    evidence_refs=[review.reference(root, Path(result["path"]))],
                    paid_job_ids=jobs,
                    origin=dict(
                        original_packet_sha256=pin(read(Path(row["packet_path"]))),
                        extraction_job_ids=jobs,
                        kind="complete_candidate_cannot_fit_fixed_coverage_request",
                    ),
                )
                hold_tasks.append(task)
            results.append(result)
            print(
                json.dumps(
                    dict(
                        ordinal=row["ordinal"],
                        doi=row["doi"],
                        state=result["state"],
                        cases=result["cases"],
                        requests=result["requests"],
                    )
                ),
                flush=True,
            )
    require(
        sum(len(review.read_file(root, r)["members"]) for r in cohorts)
        == len(results) + len(exceptions),
        "paper_denominator_lost",
    )
    after, _ = ledger(root)
    require(
        before == after and queue_before == pin(rows(root)), "production_state_changed"
    )
    result = dict(
        schema="aps-mainline-coverage-cohort-preparation/1",
        cohorts=cohorts,
        papers=len(results) + len(exceptions),
        prepared=results,
        extraction_exceptions=exceptions,
        preparation_hold_tasks=hold_tasks,
        new_source_reviews=new_reviews,
        native_view_equivalence=equivalence,
        diagnostic_cases=sum(r["cases"] for r in results),
        proposed_requests=sum(r["requests"] for r in results),
        preparation_held_dois=[
            r["doi"] for r in results if r["state"] == "coverage_preparation_held"
        ],
        production_queue_and_ledger_unchanged=True,
        ledger_sha256=before["ledger_sha256"],
        new_api_requests=0,
        new_cost_nanodollars=0,
        paid_history_dedup_complete=False,
        dispatch_authorized=False,
        coverage_review_complete=False,
        scientific_acceptance=False,
        published=False,
    )
    raw = coverage.encoded(result)
    path = (
        root
        / "reports"
        / ("aps-mainline-coverage-cohort-preparation-" + coverage.pin(result) + ".json")
    )
    capacity_write(root, path, raw)
    return dict(
        path=str(path),
        sha256=coverage.pin(result),
        papers=result["papers"],
        diagnostic_cases=result["diagnostic_cases"],
        proposed_requests=result["proposed_requests"],
        preparation_held_dois=result["preparation_held_dois"],
        new_api_requests=0,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--plan", type=Path, action="append", required=True)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    require(os.environ.get("SCLIB_APS_RESOURCE_ROOT") == str(root), "guard_required")
    with (root / "state/campaign/controller.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            fcntl.flock(lock, fcntl.LOCK_UN)
            raise ValueError("aps_mainline_coverage_worker_parent_lock_required")
    folder = Path(__file__).resolve().parents[1]
    raw = (folder / "manifest.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == folder.name, "code_manifest_changed")
    code = json.loads(raw)
    for rel, pin in code["files"].items():
        path = folder / rel
        require(
            path.resolve(strict=True) == path
            and hashlib.sha256(path.read_bytes()).hexdigest() == pin,
            "code_changed",
        )
    sys.path.insert(
        0, str(root / "reports/continuation-code" / code["continuation_code"])
    )
    from aps_ner_continuation import bootstrap

    tasks = bootstrap(root)
    sys.path.insert(0, str(folder / "scripts"))
    print(json.dumps(run(root, args.plan, tasks)), flush=True)


if __name__ == "__main__":
    main()
