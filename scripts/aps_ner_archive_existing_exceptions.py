#!/usr/bin/env python3
"""Import only the pinned phase-500 backlog; never dispatch or alter its queue.

Run under the original resource guard and a parent-owned controller.lock.
The standalone module can be selected from a frozen code capsule with
--module and --module-sha256; no private release imports are necessary.
"""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import fcntl
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import sqlite3


FOLLOWUP = "5d24364e3c23401da8ef403d191df448d9cc3703ef624c8ed93b305ee2c754bc"
MATRIX = "8aaa361aa964e26262d32607853b7498befc769b37c3c1637c24b3bce90550da"
EXECUTION = "846194b81a9de12f65c02df97bcd5744c68fcc85aaf301f0fda13170fa64f9a1"
SOURCE = "173af715fa051ea6a6d457f35dc0ca000dca3ef30dd38988b6f6609e51c29623"
PREFLIGHT = "84cf33bdb83010b8587ddafcc89d67c3d945f851910abdd74280e27a69367b62"
STAGE = "29c9d46d37883884e148d751196aef0b2a329bff38ad8de8f2655808544b72ff"
ADMISSION = "df0f387d2902adef756320fc122007b017b21787afcad69e3e704a027e9259c6"
CHECKPOINT = "4d399a2185a00ebf72111c5c535bee95519d64a20e56a47064d06cda4e67021b"
CAMPAIGN = "aps-full-20261204"
ROUTES = {
    "inspect_source_for_recovery": (18, "source_recovery_required"),
    "retain_indeterminate": (12, "scientific_indeterminate"),
    "incomplete_unreviewed": (2, "missing_coverage_review"),
    "deferred_protected_source": (2, "protected_source_no_retry"),
    "retain_existing_quarantine": (158, None),
    "retain_no_target_diagnostic": (108, None),
}


def require(condition, reason):
    if not condition:
        raise ValueError("aps_exception_import_" + reason)


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), allow_nan=False).encode()


def digest(value):
    return sha256(encoded(value)).hexdigest()


def read(root, relative, pin):
    path = root / relative
    require(path.is_relative_to(root) and path.resolve(strict=True) == path, "artifact_path")
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == pin, "artifact_pin")
    return json.loads(raw), {"path": str(path.relative_to(root)), "sha256": pin}


def referenced(root, ref):
    path = Path(ref["report_path"])
    if path.is_absolute():
        require(path.is_relative_to(root), "reference_outside_root")
        path = path.relative_to(root)
    path = root / path
    require(path.is_relative_to(root) and path.resolve(strict=True) == path, "reference_alias")
    raw = path.read_bytes()
    value = json.loads(raw)
    # Existing review pointers pin canonical object identity; some reports are
    # pretty-printed control.encoded JSON. Preserve that identity and separately
    # pin the exact retained bytes used by the archive evidence validator.
    require(digest(value) == ref["report_sha256"], "reference_object_pin")
    return value, {"path": str(path.relative_to(root)), "sha256": sha256(raw).hexdigest()}


def controller_held(root):
    path = root / "state/campaign/controller.lock"
    require(path.resolve(strict=True) == path, "controller_alias")
    fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        fcntl.flock(fd, fcntl.LOCK_UN)
        raise ValueError("aps_exception_import_parent_controller_lock_required")
    finally:
        os.close(fd)


def snapshot(root):
    """Read all financial rows, but retain only one receipt in memory at a time."""
    out, first500, jobs = {}, [], {}
    for name, relative, sql in (
        ("queue", "state/campaign/queue.sqlite3", "SELECT * FROM papers ORDER BY ordinal"),
        ("ledger", "ner/campaign/budget.sqlite3", "SELECT * FROM attempts ORDER BY job_id"),
    ):
        path = root / relative
        require(path.resolve(strict=True) == path, "database_alias")
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            checksum, count = sha256(), 0
            for row in db.execute(sql):
                row = dict(row)
                checksum.update(encoded(row) + b"\n")
                count += 1
                if name == "queue" and row["ordinal"] < 500:
                    first500.append(row)
                if name == "ledger":
                    require(row["state"] == "settled" and type(row["assessed"]) is int
                            and row["assessed"] >= 0, "unsettled_financial_state")
                    jobs[row["job_id"]] = row["state"]
            if name == "ledger":
                holds = [dict(row) for row in db.execute("SELECT * FROM campaign_hold ORDER BY id")]
                require(not holds, "campaign_hold")
                checksum.update(encoded(holds))
            out[name] = {"stream_sha256": checksum.hexdigest(), "rows": count}
    require([row["ordinal"] for row in first500] == list(range(500)), "original500_inventory")
    out["first500_sha256"] = digest(first500)
    return out, first500, jobs


def load_module(path, pin):
    path = Path(path).absolute()
    require(path.resolve(strict=True) == path and sha256(path.read_bytes()).hexdigest() == pin,
            "module_pin")
    spec = importlib.util.spec_from_file_location("aps_exception_tasks_imported", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validate_report_chain(followup, execution, source):
    """The pinned successor completed its partition, not all source coverage."""
    require(followup.get("schema") == "aps-coverage-followup-inventory/1"
            and execution.get("schema") == "aps-coverage-remaining-successor/1"
            and source.get("schema") == "aps-coverage-calibration-input/2"
            and followup.get("source_sha256") == execution.get("source_sha256") == SOURCE
            and followup.get("completed_execution_sha256") == EXECUTION
            and execution.get("state") == "untouched_partition_completed", "report_chain")
    require(followup.get("entire_source_coverage_complete") is False
            and execution.get("entire_source_coverage_complete") is False
            and followup.get("total_cases") == execution.get("total_source_cases") == 300
            and execution.get("complete_diagnostic_cases") == 296
            and len(execution.get("incomplete_cases", [])) == 2
            and len(execution.get("deferred_cases", [])) == 2
            and len(execution.get("verified_parts", [])) == 363
            and execution.get("retained_paid_requests") == 184
            and execution.get("new_provider_requests") == 179, "partition_obligations")


def import_existing(root, module):
    root = Path(root).absolute()
    require(root.resolve(strict=True) == root, "root_alias")
    controller_held(root)
    before, papers, settled_jobs = snapshot(root)
    by_doi = {row["doi"].lower(): row for row in papers}
    require(len(by_doi) == 500, "duplicate_doi")
    followup, fref = read(root, f"reports/aps-coverage-followup-inventory-{FOLLOWUP}.json", FOLLOWUP)
    matrix, mref = read(root, f"reports/aps-phase500-acceptance-matrix-{MATRIX}.json", MATRIX)
    execution, eref = read(root, f"reports/aps-coverage-remaining-execution-{EXECUTION}.json", EXECUTION)
    source, sref = read(root, f"reports/phase500-acceptance-coverage/{PREFLIGHT}/source.json", SOURCE)
    stage, stref = read(root, f"reports/transition-review-stage-projections/{STAGE}.json", STAGE)
    admission, adref = read(root, f"reports/transition-review-admission-projections/{ADMISSION}.json", ADMISSION)
    checkpoint, cref = referenced(root, matrix["retained_400_checkpoint"])
    require(matrix["retained_400_checkpoint"]["report_sha256"] == CHECKPOINT, "old400_checkpoint")
    validate_report_chain(followup, execution, source)
    require(matrix["papers"] == 500 and len(matrix["batches"]) == 29
            and matrix["old400_originals_fresh_replayed"] is False, "matrix_scope")
    require(all(item["published"] is False and item["scientific_acceptance"] is False
                for item in (matrix, followup, execution)), "unexpected_acceptance")
    require(stage["dispatch_authorized"] is False and admission["dispatch_authorized"] is False,
            "pending_stage_scope")
    rows = followup["rows"]
    require(len(rows) == followup["total_cases"] == 300
            and Counter(row["route"] for row in rows) == Counter({key: value[0] for key, value in ROUTES.items()}),
            "route_inventory")
    source_cases = {digest(case): case for case in source["cases"]}
    require(len(source_cases) == 300 and len({row["case_sha256"] for row in rows}) == 300,
            "case_inventory")
    groups, terminal = defaultdict(list), []
    for row in rows:
        case = source_cases.get(row["case_sha256"])
        require(case is not None and case["doi"].lower() == row["doi"]
                and case["row_id"] == row["row_id"] and row["doi"] in by_doi
                and 400 <= by_doi[row["doi"]]["ordinal"] < 500, "case_source_scope")
        require(row["scientific_acceptance"] is False, "case_acceptance")
        if ROUTES[row["route"]][1] is None:
            terminal.append({"case_sha256": row["case_sha256"], "doi": row["doi"],
                             "row_id": row["row_id"], "route": row["route"],
                             "source_report": fref, "new_task_created": False})
        else:
            groups[row["doi"]].append(row)
    require(len(groups) == 20 and sum(map(len, groups.values())) == 34 and len(terminal) == 266,
            "followup_scope")

    tasks, links = [], []
    for doi, cases in sorted(groups.items()):
        ordinal = by_doi[doi]["ordinal"]
        parent_reason = {"code": "source_review_pending", "scope": "paper",
                         "blocking_scope": "publication_only", "original_source_fresh_replayed": False}
        parent_origin = {"kind": "coverage_doi", "source_sha256": SOURCE, "doi": doi}
        parent_id, _ = module.task_identity(campaign_id=CAMPAIGN, doi=doi, ordinal=ordinal,
                                           stage="phase500-exception-parent", reason=parent_reason,
                                           origin=parent_origin)
        children, parent_jobs = [], set()
        refs = [fref, eref] + ([stref, adref] if doi == "10.1103/blwl-l16s" else [])
        for row in sorted(cases, key=lambda x: x["case_sha256"]):
            case = source_cases[row["case_sha256"]]
            paid = sorted({case["extraction_job_id"], *(part["job_id"] for part in row["parts"])})
            require(all(settled_jobs.get(job) == "settled" for job in paid), "case_paid_job")
            parent_jobs.update(paid)
            why = {"code": ROUTES[row["route"]][1], "scope": "candidate",
                   "import_route": row["route"], "original_row_id": row["row_id"],
                   "parent_task_id": parent_id, "paid_job_ids": paid,
                   "source_report": fref, "original_source_fresh_replayed": False,
                   "original_diagnostic": row["diagnostic"], "original_missing": row["missing"],
                   "blocking_scope": "publication_only", "new_source_verdict_claimed": False}
            origin = {"kind": "coverage_case", "source_sha256": SOURCE,
                      "case_sha256": row["case_sha256"], "original_job_id": case["extraction_job_id"],
                      "source_response_sha256": case["source_response_sha256"],
                      "original_row_id": case["row_id"]}
            task = module.archive_task(root, campaign_id=CAMPAIGN, doi=doi, ordinal=ordinal,
                                       stage="phase500-coverage-exception", reason=why,
                                       evidence_refs=refs, paid_job_ids=paid, origin=origin)
            tasks.append(task)
            children.append(task["task_id"])
        parent_reason.update(child_task_ids=children, paid_job_ids=sorted(parent_jobs))
        parent = module.archive_task(root, campaign_id=CAMPAIGN, doi=doi, ordinal=ordinal,
                                     stage="phase500-exception-parent", reason=parent_reason,
                                     evidence_refs=refs, paid_job_ids=sorted(parent_jobs), origin=parent_origin)
        require(parent["task_id"] == parent_id, "parent_identity")
        tasks.append(parent)
        links.append({"doi": doi, "parent_task_id": parent_id, "child_task_ids": children})

    batch_tasks = []
    for batch in matrix["batches"]:
        if batch["source_gate"] == "passed_source_batch":
            continue
        require(batch["source_gate"] in {"no_eligible_requires_coverage", "completed_but_quarantined"},
                "unrecognized_batch_gate")
        members = [row for row in papers if batch["ordinal_first"] <= row["ordinal"] <= batch["ordinal_last"]]
        require(len(members) == batch["papers"] and all(row["batch_id"] == batch["batch_id"] for row in members),
                "batch_membership")
        _, review_ref = referenced(root, batch["review_reference"])
        _, audit_ref = referenced(root, batch["audit_reference"])
        why = {"code": "source_batch_threshold_failed" if batch["source_gate"] == "completed_but_quarantined"
               else "missing_coverage_review", "scope": "batch", "source_gate": batch["source_gate"],
               "members": [{"ordinal": row["ordinal"], "doi": row["doi"]} for row in members],
               "original_matrix_batch": batch, "blocking_scope": "publication_only",
               "original_source_fresh_replayed": False, "batch_correct_rows_not_promoted": True}
        task = module.archive_task(root, campaign_id=CAMPAIGN, doi=members[0]["doi"].lower(),
                                   ordinal=members[0]["ordinal"], stage="phase500-batch-exception", reason=why,
                                   evidence_refs=[mref, review_ref, audit_ref, cref], paid_job_ids=[],
                                   origin={"kind": "source_batch", "original_batch_id": batch["batch_id"],
                                           "original_sheet_sha256": batch["sheet_sha256"]})
        tasks.append(task)
        batch_tasks.append({"batch_id": batch["batch_id"], "task": task})
    require(len(batch_tasks) == 4, "batch_task_count")
    after, _, _ = snapshot(root)
    require(before == after, "protected_state_changed")
    controller_held(root)
    report = {"schema": "aps-existing-exception-import/1", "campaign_id": CAMPAIGN,
              "input_references": [fref, mref, eref, sref, stref, adref, cref],
              "source_cases": 300, "followup_cases": 34, "doi_parent_tasks": 20,
              "batch_tasks": batch_tasks, "case_child_tasks": 34, "total_task_receipts": len(tasks),
              "doi_links": links, "task_receipts": tasks, "terminal_references": terminal,
              "terminal_reference_count": 266, "route_counts": dict(Counter(row["route"] for row in rows)),
              "protected_before": before, "protected_after": after,
              "old400_basis": "retained_checkpoint_only_not_fresh_original_source_replay",
              "old400_unresolved_diagnostics_retained": matrix["retained_400_unresolved_diagnostics"],
              "old400_no_target_unknowns_retained": matrix["retained_400_no_target_unknowns"],
              "mgti_stage_and_admission_evidence_only": True,
              "financial_admission_or_paid_retry_granted": False,
              "new_api_requests": 0, "new_cost_nanodollars": 0, "queue_or_ledger_modified": False,
              "scientific_acceptance": False, "published": False}
    raw = encoded(report)
    folder = root / "reports/exception-task-imports"
    module._mkdir(folder)
    path = folder / (sha256(raw).hexdigest() + ".json")
    module._atomic_write(path, raw, immutable=True)
    return {"report_path": str(path), "report_sha256": sha256(raw).hexdigest(),
            "task_receipts": len(tasks), "doi_parents": 20, "case_children": 34,
            "batch_tasks": 4, "terminal_references": 266, "new_api_requests": 0,
            "new_cost_nanodollars": 0, "published": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--module", type=Path, required=True)
    parser.add_argument("--module-sha256", required=True)
    args = parser.parse_args()
    module = load_module(args.module, args.module_sha256)
    print(json.dumps(import_existing(args.root, module), sort_keys=True))


if __name__ == "__main__":
    main()
