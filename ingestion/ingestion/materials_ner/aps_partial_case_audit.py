"""Replay complete partial-history source audits without inventing a prior final.

Only the fixed La/Ta repair scope can use this first policy. All old paid returns,
including retired records, stay bound as history. An append-only resolution can
clear the incomplete-source gate only after every new paid part really exists.
This module has no provider dispatch entry.
"""

from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import re

from . import aps_ner_audit as audit, aps_review as review
from .aps_control import read_object
from .contract import canonical, digest

POLICY = "responses_partial_case_source_audit/1"
PLAN_SCHEMA = "aps-partial-source-case-reuse-plan/1"
RESOLUTION_SCHEMA = "aps-complete-partial-source-resolution/1"
BATCH = "53b04197a34bd897df8fbd382e418c8fbd554d00ab57970126e9105c6f657594"
PARTIAL = "17ac864ad76d64c20801b19cf139e5fbada3dc3861fdd6797cd817db38f63fe3"
CHANGED = {("10.1103/cbbg-r8ns", "r1")} | {("10.1103/cbw7-hg35", "r" + str(i)) for i in range(1, 5)}


def require(ok, reason):
    if not ok:
        raise ValueError("aps_partial_case_audit_" + reason)


def checked(root, relative):
    path = root / relative
    require(
        path.is_relative_to(root)
        and path.resolve(strict=True) == path
        and path.is_file()
        and path.stat().st_size <= 32 * 1024**2,
        "artifact_path",
    )
    return read_object(path)


def source_view(root, sheet):
    require(
        sheet["batch_id"] == BATCH
        and sheet["synthetic_only"] is False
        and sheet["sampling"]["limit"] is None
        and sheet["review_context_policy"] == "aps-source-review-context/4"
        and not sheet.get("retained_source_quarantines"),
        "finite_complete_sheet",
    )
    packets = {
        doi: c["receipts"][0]
        for doi, c in sheet["coverage"].items()
        if c["status"] in {"candidates", "no_target_in_processed_windows"}
    }
    require(
        review._sheet(root, BATCH, packets, sheet["coverage"], None, 4) == sheet,
        "full_sheet_replay_changed",
    )
    source = review._audit_input(root, sheet, digest(sheet))
    require(
        len(sheet["rows"]) == 98
        and len(source["cases"]) == 15
        and [c["row_id"] for c in source["cases"]] == sheet["sample_row_ids"],
        "complete_denominator",
    )
    return source


def changed_mapping(old_sheet, sheet):
    from . import aps_relative_pressure_review as pressure

    def key(row):
        return tuple(
            row[k]
            for k in (
                "doi",
                "result_id",
                "window",
                "capture_id",
                "bundle_sha256",
                "member_sha256",
                "source_result_sha256",
            )
        )

    old = {key(r): r for r in old_sheet["rows"]}
    new = {key(r): r for r in sheet["rows"]}
    require(
        len(old) == len(old_sheet["rows"]) == len(new) == len(sheet["rows"]) == 98
        and set(old) == set(new),
        "paper_candidate_identity_changed",
    )
    changed = {
        a["row_id"]: new[k]["row_id"] for k, a in old.items() if a["row_id"] != new[k]["row_id"]
    }
    targets = {(a["doi"], a["result_id"]) for a in old.values() if a["row_id"] in changed}
    require(len(changed) == 5 and targets == CHANGED, "changed_candidate_scope")
    for k, a in old.items():
        b = new[k]
        if a["row_id"] in changed:
            if a["doi"] == "10.1103/cbbg-r8ns":
                proof = "laniga_criterion_context_overlay"
                require(not a.get(proof) and b.get(proof), "missing_explicit_source_overlay")
            else:
                # attach_core verifies the candidate's capsule and then projects
                # only its bound qualification into the review row's core.
                qualification = b["core"].get(pressure.FIELD)
                require(
                    not a["core"].get(pressure.FIELD)
                    and isinstance(qualification, dict)
                    and qualification.get("policy") == pressure.POLICY,
                    "missing_bound_pressure_projection",
                )
    return changed


def validate_partition(plan):
    require(
        plan["denominator"] == 15
        and len(plan["reused_verified_cases"]) == 6
        and len(plan["changed_cases"]) == 5
        and len(plan["never_attempted_cases"]) == 4
        and not plan["blocked_paid_cases"]
        and Counter(r["aggregate_verdict"] for r in plan["reused_verified_cases"])
        == dict(correct=5, indeterminate=1),
        "partial_partition",
    )


def build_plan(root, sheet, reference):
    from aps_ner_partial_case_partition import partition
    from .aps_relative_pressure_overlay import historical_source

    root = Path(root).resolve(strict=True)
    expected = dict(
        report_path=f"state/campaign/incomplete-audits/{BATCH}/{PARTIAL}.json",
        report_sha256=PARTIAL,
    )
    require(reference == expected, "fixed_original_partial_required")
    history, old_sheet, old_source, inventory = historical_source(root, reference)
    source = source_view(root, sheet)
    require(set(old_sheet["coverage"]) == set(sheet["coverage"]), "coverage_scope_changed")
    for doi, previous in old_sheet["coverage"].items():
        current = sheet["coverage"][doi]
        if doi in {key[0] for key in CHANGED}:
            require(
                {k: v for k, v in previous.items() if k != "receipts"}
                == {k: v for k, v in current.items() if k != "receipts"},
                "revised_paper_coverage_changed",
            )
        else:
            require(previous == current, "unrelated_paper_coverage_changed")
    changed = changed_mapping(old_sheet, sheet)
    part = partition(old_source, source, inventory, changed)
    validate_partition(part)
    return dict(
        schema=PLAN_SCHEMA,
        batch_id=BATCH,
        prior_partial=deepcopy(reference),
        original_sheet_sha256=digest(old_sheet),
        original_input_sha256=digest(old_source),
        target_sheet_sha256=digest(sheet),
        target_input_sha256=digest(source),
        historical_report_sha256=digest(history),
        partial_inventory_sha256=digest(inventory),
        changed_rows=changed,
        partition=part,
        new_provider_calls=0,
        scientific_acceptance=False,
        published=False,
    )


def verify_plan(root, sheet, plan):
    require(isinstance(plan, dict) and plan.get("schema") == PLAN_SCHEMA, "plan_schema")
    require(build_plan(root, sheet, plan["prior_partial"]) == plan, "plan_or_source_changed")
    return plan["partition"]


def fresh_input(source, partition):
    validate_partition(partition)
    require(digest(source) == partition["target_input_sha256"], "target_input_changed")
    selected = partition["changed_cases"] + partition["never_attempted_cases"]
    ids = {r["row_id"] for r in selected}
    require(len(ids) == 9, "fresh_identity")
    cases = [deepcopy(c) for c in source["cases"] if c["row_id"] in ids]
    require(
        len(cases) == 9
        and not any(c["core_to_verify"].get("figure_scope_qualification") for c in cases),
        "fresh_source_scope",
    )
    require(
        {c["row_id"]: digest(c) for c in cases}
        == {r["row_id"]: r["case_sha256"] for r in selected},
        "fresh_case_changed",
    )
    return {**deepcopy(source), "cases": cases}


def reused_records(source, partition):
    result = {}
    cases = {c["row_id"]: c for c in source["cases"]}
    for entry in partition["reused_verified_cases"]:
        rid = entry["row_id"]
        require(
            rid in cases
            and digest(cases[rid]) == entry["case_sha256"]
            and len(entry["verified_parts"]) == 1
            and all(p["state"] == "verified" for p in entry["original_parts"]),
            "reused_case_or_parts_changed",
        )
        record = deepcopy(entry["verified_parts"][0])
        require(
            record["row_id"] == rid
            and record["verdict"] == entry["aggregate_verdict"]
            and record["source_checked"] is True
            and record["disposition"]
            == ("accepted" if record["verdict"] == "correct" else "quarantined")
            and record["checked_evidence_ids"]
            and set(record["checked_evidence_ids"]) <= set(cases[rid]["anchors"])
            and isinstance(record["rationale"], str)
            and record["rationale"].strip(),
            "reused_verdict_changed",
        )
        result[rid] = record
    require(len(result) == 6, "reused_verdict_count")
    return result


def historical_metadata(root, plan):
    from .aps_relative_pressure_overlay import historical_source

    _, _, _, inventory = historical_source(root, plan["prior_partial"])
    require(digest(inventory) == plan["partial_inventory_sha256"], "historical_inventory_changed")
    versions, response_ids = set(), set()
    for part in inventory["chunks"]:
        if part["state"] == "unattempted":
            continue
        require(part["state"] in {"verified", "retired"}, "unresolved_old_return")
        path = root / "ner/campaign/attempts" / part["job_id"] / "provider-response.json"
        raw = checked(root, str(path.relative_to(root)))
        require(
            sha256(path.read_bytes()).hexdigest() == part["response_sha256"]
            and raw["id"] == part["response_id"]
            and raw["id"] not in response_ids,
            "historical_response_identity",
        )
        response_ids.add(raw["id"])
        versions.add(raw["model"])
    require(
        versions and all(re.fullmatch(r"gpt-6-luna(?:-.+)?", v) for v in versions),
        "historical_model",
    )
    return inventory, versions, response_ids


def merge_records(source, reused, fresh, records):
    fresh_ids = {c["row_id"] for c in fresh["cases"]}
    require(
        len(records) == len(fresh_ids) == 9
        and {r["row_id"] for r in records} == fresh_ids
        and not set(reused) & fresh_ids,
        "fresh_verdicts_incomplete",
    )
    merged = {**reused, **{r["row_id"]: r for r in records}}
    require(
        len(merged) == len(source["cases"]) == 15
        and set(merged) == {c["row_id"] for c in source["cases"]},
        "merged_denominator",
    )
    ordered = [merged[c["row_id"]] for c in source["cases"]]
    for case in source["cases"]:
        record = merged[case["row_id"]]
        require(
            record["verdict"] in {"correct", "incorrect", "indeterminate"}
            and record["source_checked"] is True
            and record["disposition"] in {"accepted", "quarantined"}
            and (record["verdict"] == "correct" or record["disposition"] == "quarantined")
            and record["checked_evidence_ids"]
            and set(record["checked_evidence_ids"]) <= set(case["anchors"])
            and isinstance(record["rationale"], str)
            and record["rationale"].strip(),
            "source_bound_verdict_required",
        )
    counts = Counter(r["verdict"] for r in ordered)
    return dict(
        sheet_sha256=source["sheet_sha256"],
        input_sha256=digest(source),
        records=deepcopy(ordered),
        extra_quarantines=[],
        batch_disposition="accepted"
        if 10 * counts["correct"] >= 9 * len(ordered)
        else "quarantined",
    )


def compose(root, sheet, plan, parts):
    """Verify real old and new paid returns; never call a provider or write a decision."""
    from .aps_case_audit_v2 import replay_part

    root = Path(root).resolve(strict=True)
    partition = verify_plan(root, sheet, plan)
    source = review._audit_input(root, sheet, digest(sheet))
    fresh = fresh_input(source, partition)
    reused = reused_records(source, partition)
    inventory, versions, old_ids = historical_metadata(root, plan)
    pieces = audit.chunks(fresh, policy=audit.ROW_POLICY)
    require(isinstance(parts, list) and len(parts) == len(pieces) == 2, "fresh_parts_incomplete")
    extraction_ids = {
        a.get("response_id")
        for row in sheet["rows"]
        for a in checked(root, row["packet_path"])["attempts"]
    }
    seen, records, expected_rows = set(), [], []
    for part, piece in zip(parts, pieces, strict=True):
        require(all(not c.get("context_part") for c in piece["cases"]), "fresh_case_split")
        expected_rows.extend(c["row_id"] for c in piece["cases"])
        require(
            part["job_id"] == audit.job_id(fresh, piece, policy=audit.ROW_POLICY)
            and part["chunk_sha256"] == digest(piece),
            "fresh_request_identity",
        )
        raw, http = replay_part(root, fresh, piece)
        require(
            part["response_sha256"] == http["response_sha256"]
            and part["response_id"] == raw["id"]
            and part["model"] == raw["model"]
            and raw["id"] not in old_ids | extraction_ids | seen
            and re.fullmatch(r"gpt-6-luna(?:-.+)?", raw["model"]),
            "fresh_response_reused_or_changed",
        )
        seen.add(raw["id"])
        versions.add(raw["model"])
        records.extend(audit.parsed_output(raw, piece, policy=audit.ROW_POLICY))
    require(len(expected_rows) == len(set(expected_rows)) == 9, "fresh_piece_partition")
    output = merge_records(source, reused, fresh, records)
    labels = sorted(versions)
    model = labels[0] if len(labels) == 1 else "composite-source-models:" + digest(labels)
    response = dict(
        schema=POLICY,
        provider_generated=False,
        model=model,
        sheet_sha256=digest(sheet),
        input_sha256=digest(source),
        audit=output,
        partial_reuse_plan=deepcopy(plan),
        partial_fresh_chunks=deepcopy(parts),
        retained_partial_inventory=inventory,
        provider_response_ids=sorted(old_ids | seen),
        partial_case_reuse=dict(
            reused_cases=6,
            fresh_cases=9,
            denominator=15,
            new_provider_calls=2,
            model_versions=labels,
            retired_verdicts_accepted=False,
            original_negative_records_preserved=True,
        ),
    )
    return {**response, "id": "aps-partial-case-audit:" + digest(response)}


def verify_response(root, sheet, response):
    require(isinstance(response, dict) and response.get("schema") == POLICY, "manifest_schema")
    expected = compose(
        root, sheet, response["partial_reuse_plan"], response["partial_fresh_chunks"]
    )
    require(response == expected, "manifest_or_verdict_changed")
    return expected["audit"]


def resolution_record(root, sheet_path, response_path):
    """Derive source completeness from all real receipts, not an optimistic score."""
    root, sheet_path, response_path = (
        Path(root).resolve(strict=True),
        Path(sheet_path),
        Path(response_path),
    )
    sheet = checked(root, str(sheet_path))
    response = checked(root, str(response_path))
    folder = root / "reviews" / BATCH / digest(sheet)
    require(
        sheet_path == folder / "sheet.json"
        and response_path == folder / "audit-runs" / (digest(response) + ".json"),
        "resolution_scope_path",
    )
    verify_response(root, sheet, response)
    reference = response["partial_reuse_plan"]["prior_partial"]
    prior = checked(root, f"state/campaign/incomplete-audit-current/{BATCH}.json")
    require(prior == reference, "original_incomplete_pointer_changed")
    return dict(
        schema=RESOLUTION_SCHEMA,
        batch_id=BATCH,
        prior_partial=deepcopy(reference),
        sheet_path=str(sheet_path.relative_to(root)),
        sheet_sha256=digest(sheet),
        response_path=str(response_path.relative_to(root)),
        response_sha256=digest(response),
        policy=POLICY,
        source_review_complete=True,
        denominator=15,
        scientific_acceptance=False,
        published=False,
        original_incomplete_record_retained=True,
    )


def register_resolution(root, sheet_path, response_path):
    """Append a resolution; never delete or overwrite the original quarantine."""
    from .aps_case_audit_v2 import require_dispatch_context
    from .aps_capacity import capacity_write
    from .aps_control import put_once

    root = Path(root).resolve(strict=True)
    require_dispatch_context(root)
    status = checked(root, "state/campaign/status.json")
    require(status.get("batch_id") == BATCH, "resolution_controller_scope")
    record = resolution_record(root, sheet_path, response_path)
    relative = f"state/campaign/incomplete-audit-resolutions/{BATCH}/{digest(record)}.json"
    capacity_write(root, root / relative, canonical(record).encode())
    pointer = dict(report_path=relative, report_sha256=digest(record))
    put_once(
        root / "state/campaign/incomplete-audit-resolved-current" / (BATCH + ".json"),
        canonical(pointer).encode(),
    )
    return record


def resolved(root, batch, packets=None):
    from .aps_audit_context_upgrade import required_context

    root = Path(root).resolve(strict=True)
    require(isinstance(batch, str) and re.fullmatch(r"[0-9a-f]{64}", batch), "batch_identity")
    path = root / "state/campaign/incomplete-audit-resolved-current" / (batch + ".json")
    require(not path.parent.is_symlink() and not path.is_symlink(), "resolution_pointer_path")
    if not path.exists():
        return False
    require(batch == BATCH, "unsupported_resolution_batch")
    require(required_context(root, batch) in {None, 4}, "resolved_context_scope_changed")
    ref = checked(root, str(path))
    expected_path = (
        f"state/campaign/incomplete-audit-resolutions/{batch}/{ref['report_sha256']}.json"
    )
    require(ref["report_path"] == expected_path, "resolution_record_path")
    record = checked(root, expected_path)
    require(digest(record) == ref["report_sha256"], "resolution_record_changed")
    replay = resolution_record(root, root / record["sheet_path"], root / record["response_path"])
    require(replay == record, "resolution_source_changed")
    if packets is not None:
        sheet = checked(root, record["sheet_path"])
        selected = {
            doi: c["receipts"][0]
            for doi, c in sheet["coverage"].items()
            if c["status"] in {"candidates", "no_target_in_processed_windows"}
        }
        require(selected == packets, "resolved_packet_scope_changed")
    return True


def require_complete(root, batch=None):
    """Retain the old fail-closed gate, allowing only an independently replayed resolution."""
    root = Path(root).resolve(strict=True)
    folder = root / "state/campaign/incomplete-audit-current"
    require(not folder.is_symlink(), "incomplete_source_review_blocks_completion")
    if batch is not None:
        require(isinstance(batch, str) and re.fullmatch(r"[0-9a-f]{64}", batch), "batch_identity")
        paths = [folder / (batch + ".json")]
    elif folder.exists():
        paths = list(folder.iterdir())
    else:
        paths = []
    for path in paths:
        if not path.exists() and not path.is_symlink():
            continue
        require(
            not path.is_symlink()
            and path.is_file()
            and re.fullmatch(r"[0-9a-f]{64}\.json", path.name),
            "incomplete_pointer_path",
        )
        require(resolved(root, path.stem), "incomplete_source_review_blocks_completion")
