"""Versioned exact-case reuse with row-bound fresh audits; old policy stays frozen."""

from hashlib import sha256
from pathlib import Path
import re
import fcntl
import json
import sqlite3

from . import aps_case_reuse as reuse, aps_ner_audit as audit, aps_review
from .aps_capacity import capacity_write
from .aps_control import read_object
from .contract import canonical, digest

POLICY = "responses_case_reuse_source_audit/2"
OLD_POLICY = audit.CASE_REUSE_POLICY


def require(ok, reason):
    if not ok:
        raise ValueError("aps_case_audit_v2_" + reason)


def require_dispatch_context(root):
    """An inactive candidate or a held controller cannot dispatch through this API."""
    from aps_ner_cohort500 import supervised

    root = Path(root).resolve(strict=True)
    status = read_object(root / "state/campaign/status.json")
    require(
        status.get("state") == "auditing" and status.get("action") == "audit",
        "controller_not_auditing",
    )
    release = Path(__file__).resolve().parents[4]
    require(
        (root.parent / "materials-aps-ner-software/current").resolve() == release,
        "inactive_runtime",
    )
    supervised(root)
    with (root / "state/campaign/controller.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        fcntl.flock(lock, fcntl.LOCK_UN)
    raise ValueError("aps_case_audit_v2_parent_controller_lock_required")


def replay_part(root, fresh, piece):
    """Bind a retained v4 return to its original job, dispatch and settled charge."""
    job_id = audit.job_id(fresh, piece, policy=audit.ROW_POLICY)
    directory = Path(root) / "ner/campaign/attempts" / job_id
    body = audit.request_body(piece, policy=audit.ROW_POLICY)
    require(directory.resolve() == directory, "attempt_symlink")
    require(
        (directory / "request.json").read_bytes() == canonical(body).encode(), "request_changed"
    )
    job = read_object(directory / "job.json")
    require(
        job.get("kind") == audit.ROW_POLICY
        and job.get("job_id") == job_id
        and job.get("input_sha256") == digest(fresh)
        and job.get("chunk_sha256") == digest(piece),
        "job_changed",
    )
    require(
        read_object(directory / "dispatch-intent.json")
        == dict(job_id=job_id, request_body_sha256=digest(body)),
        "dispatch_changed",
    )
    raw, http = audit.retained_return(directory, body)
    with sqlite3.connect(
        (Path(root) / "ner/campaign/budget.sqlite3").resolve().as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM attempts WHERE job_id=?", (job_id,)).fetchone()
    require(
        row is not None and row["state"] == "settled" and row["assessed"] is not None,
        "fresh_charge_not_settled",
    )
    receipt = json.loads(row["receipt_json"])
    require(
        receipt.get("state") == "audit_completed"
        and http["http_status"] == 200
        and receipt["response_sha256"] == http["response_sha256"]
        and receipt["response_id"] == raw["id"]
        and receipt["job_id"] == job_id
        and receipt["http"] == http,
        "fresh_receipt_changed",
    )
    require(
        row["assessed"]
        == audit.budget.usage_cost(json.loads(row["config_json"]), raw.get("usage") or {})
        and row["assessed"] <= row["reserved"],
        "fresh_charge_changed",
    )
    audit.parsed_output(raw, piece, policy=audit.ROW_POLICY)
    return raw, http


def preflight_attempts(root, fresh):
    """Reuse exact settled jobs, but never switch policy to rebill a paid scope."""
    root = Path(root)
    pieces = audit.chunks(fresh, policy=audit.ROW_POLICY)
    fresh_pin = digest(fresh)
    expected = {audit.job_id(fresh, p, policy=audit.ROW_POLICY): p for p in pieces}
    with sqlite3.connect(
        (root / "ner/campaign/budget.sqlite3").resolve().as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        rows = {r["job_id"]: dict(r) for r in db.execute("SELECT * FROM attempts")}
        require(
            db.execute("SELECT COUNT(*) FROM campaign_hold").fetchone()[0] == 0, "campaign_hold"
        )
    require(
        all(r["state"] == "settled" and r["assessed"] is not None for r in rows.values()),
        "unsettled_ledger",
    )
    for directory in (root / "ner/campaign/attempts").iterdir():
        require(
            directory.is_dir() and not directory.is_symlink() and directory.name in rows,
            "orphan_attempt",
        )
        job = read_object(directory / "job.json")
        if job.get("input_sha256") == fresh_pin:
            require(
                directory.name in expected and job.get("kind") == audit.ROW_POLICY,
                "same_scope_different_request",
            )
    for job, piece in expected.items():
        if job in rows:
            replay_part(root, fresh, piece)
    return pieces


def prior_info(root, plan):
    """Read metadata only after the frozen plan's source has fully replayed."""
    if plan["prior_audit"] is None or not plan["reused_cases"]:
        return set(), set()
    reference = plan["prior_audit"]
    evaluation = read_object(Path(reference["report_path"]))
    require(digest(evaluation) == reference["report_sha256"], "source_changed")
    provenance = evaluation.get("reviewer_provenance") or {}
    require(
        evaluation["reviewer_kind"] == "model_assisted"
        and provenance.get("method")
        in {
            audit.ENUM_POLICY,
            audit.ROW_POLICY,
            OLD_POLICY,
            POLICY,
            "responses_original_figure_semantic_bridge/1",
        },
        "unsupported_prior_auditor",
    )
    folder = root / "reviews" / plan["batch_id"] / evaluation["sheet_sha256"] / "audit-runs"
    path = folder / provenance["response_filename"]
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == provenance["response_sha256"], "prior_manifest_changed")
    response = read_object(path)
    if provenance["method"] in {OLD_POLICY, POLICY}:
        return set(response["case_reuse"]["model_versions"]), set(response["provider_response_ids"])
    if provenance["method"] == "responses_original_figure_semantic_bridge/1":
        return set(response["figure_bridge"]["model_versions"]), set(
            response["provider_response_ids"]
        )
    return {p["model"] for p in response["chunks"]}, {p["response_id"] for p in response["chunks"]}


def compose(root, sheet, plan, parts):
    """Replay every prior judgment and every fresh paid return before any evaluation."""
    from .aps_retained_quarantine import capture

    root = Path(root)
    source = aps_review._audit_input(root, sheet, digest(sheet))
    require(sheet["sampling"]["limit"] is None, "complete_scope_required")
    reused = reuse.verify(root, sheet, plan)
    require(
        all(
            c["row_id"] in reused
            for c in source["cases"]
            if c["core_to_verify"].get("figure_scope_qualification")
        ),
        "original_figure_cases_require_verified_exact_reuse",
    )
    versions, old_ids = prior_info(root, plan)
    required = capture(root, sheet, prior_reference=plan["prior_audit"])
    require(
        all(item in sheet.get("retained_source_quarantines", []) for item in required),
        "retained_quarantine_missing",
    )
    fresh = reuse.fresh_input(source, plan)
    require(
        not any(c["core_to_verify"].get("figure_scope_qualification") for c in fresh["cases"]),
        "fresh_original_figure_cases_cannot_use_text_dispatch",
    )
    pieces = audit.chunks(fresh, policy=audit.ROW_POLICY)
    require(isinstance(parts, list) and len(parts) == len(pieces), "fresh_parts_incomplete")
    extraction_ids = {
        p.get("response_id")
        for r in sheet["rows"]
        for p in read_object(root / r["packet_path"])["attempts"]
    }
    records, seen = [], set()
    for part, piece in zip(parts, pieces, strict=True):
        job = audit.job_id(fresh, piece, policy=audit.ROW_POLICY)
        require(
            part["job_id"] == job and part["chunk_sha256"] == digest(piece), "fresh_request_changed"
        )
        raw, http = replay_part(root, fresh, piece)
        require(
            http["http_status"] == 200
            and part["response_sha256"] == http["response_sha256"]
            and part["response_id"] == raw["id"]
            and part["model"] == raw["model"]
            and raw["id"] not in extraction_ids | old_ids | seen,
            "fresh_response_changed_or_reused",
        )
        seen.add(raw["id"])
        versions.add(raw["model"])
        records.extend(audit.parsed_output(raw, piece, policy=audit.ROW_POLICY))
    if fresh["cases"]:
        records = audit.aggregate(fresh, records)
    require(
        {r["row_id"] for r in records} == set(plan["fresh_row_ids"])
        and len(records) == len(plan["fresh_row_ids"]),
        "fresh_verdicts_incomplete",
    )
    merged = {**reused, **{r["row_id"]: r for r in records}}
    require(
        len(merged) == len(source["cases"])
        and set(merged) == {c["row_id"] for c in source["cases"]},
        "case_partition_incomplete",
    )
    judgments = [merged[c["row_id"]] for c in source["cases"]]
    counts = {
        v: sum(r["verdict"] == v for r in judgments)
        for v in ("correct", "incorrect", "indeterminate")
    }
    output = dict(
        sheet_sha256=digest(sheet),
        input_sha256=digest(source),
        records=judgments,
        extra_quarantines=[],
        batch_disposition="accepted"
        if aps_review._metric(counts)["threshold_met"]
        else "quarantined",
    )
    require(
        versions and all(re.fullmatch(r"gpt-6-luna(?:-.+)?", v) for v in versions),
        "source_model_unknown",
    )
    labels = sorted(versions)
    # This envelope is explicitly local provenance, never an invented API return.
    model = labels[0] if len(labels) == 1 else "composite-source-models:" + digest(labels)
    response = dict(
        schema=POLICY,
        provider_generated=False,
        model=model,
        sheet_sha256=digest(sheet),
        input_sha256=digest(source),
        reuse_plan=plan,
        fresh_policy=audit.ROW_POLICY,
        fresh_input_sha256=digest(fresh),
        fresh_chunks=parts,
        provider_response_ids=sorted(old_ids | seen),
        audit=output,
        case_reuse=dict(
            reused_cases=len(reused),
            fresh_cases=len(records),
            new_provider_calls=len(parts),
            model_versions=labels,
        ),
    )
    return {**response, "id": "aps-case-audit:" + digest(response)}


def verify_response(root, sheet, response):
    require(isinstance(response, dict) and response.get("schema") == POLICY, "unsupported_manifest")
    expected = compose(root, sheet, response["reuse_plan"], response["fresh_chunks"])
    require(digest(response) == digest(expected), "manifest_or_verdict_changed")
    return expected["audit"]


def run(root, review_path, *, profile_path, budget_path):
    root = Path(root)
    review = read_object(Path(review_path))
    require(review.get("audit_request_policy") == POLICY, "explicit_policy_required")
    require_dispatch_context(root)
    folder = Path(review["sheet_path"]).parent
    require(folder.resolve().is_relative_to(root.resolve()), "review_outside_archive")
    sheet = read_object(folder / "sheet.json")
    require(
        digest(sheet) == review["sheet_sha256"] and not sheet["synthetic_only"],
        "real_frozen_sheet_required",
    )
    require(
        read_object(root / "state/campaign/status.json").get("batch_id") == sheet["batch_id"],
        "controller_batch_changed",
    )
    source = read_object(folder / "source-audit-input.json")
    require(source == aps_review._audit_input(root, sheet, digest(sheet)), "target_input_changed")
    if (folder / "final-decision.json").exists():
        final = read_object(folder / "final-decision.json")
        return aps_review.evaluate_review(
            root, sheet["batch_id"], folder / f"decision-{final['decision_sha256']}.json"
        )
    require(
        source["cases"] and sheet["sampling"]["limit"] is None, "complete_nonempty_scope_required"
    )
    for doi in sheet["coverage"]:
        audit.authorize(root, doi, "model")
    runtime = audit.load_runtime(profile_path)
    funds = audit.budget.validate_budget(budget_path, runtime.profile)
    require(funds["schema"] == "aps-ner-campaign-budget/1", "shared_campaign_budget_required")
    plan_path = folder / "case-reuse-plan.json"
    if plan_path.exists():
        plan = read_object(plan_path)
        reuse.verify(root, sheet, plan)
    else:
        plan = reuse.build(root, sheet)
    # Also recheck a resumed plan before dispatching even one request.
    prior_info(root, plan)
    from .aps_retained_quarantine import capture

    required = capture(root, sheet, prior_reference=plan["prior_audit"])
    require(
        all(item in sheet.get("retained_source_quarantines", []) for item in required),
        "retained_quarantine_missing",
    )
    capacity_write(root, plan_path, canonical(plan).encode())
    fresh = reuse.fresh_input(source, plan)
    require(
        not any(c["core_to_verify"].get("figure_scope_qualification") for c in fresh["cases"]),
        "fresh_original_figure_cases_cannot_use_text_dispatch",
    )
    parts = []
    from .aps_throughput import ordered_map

    preflight_attempts(root, fresh)
    for part, _ in ordered_map(
        root,
        funds,
        lambda piece: audit.paid_chunk(root, fresh, piece, runtime, funds, policy=audit.ROW_POLICY),
        audit.chunks(fresh, policy=audit.ROW_POLICY),
    ):
        parts.append(part)
    response = compose(root, sheet, plan, parts)
    raw = canonical(response).encode()
    filename = digest(response) + ".json"
    capacity_write(root, folder / "audit-runs" / filename, raw)
    verify_response(root, sheet, response)
    output = response["audit"]
    decision = {
        **output,
        "schema": "aps-source-review/2",
        "reviewer": "Verified prior source cases plus fresh Responses API audit",
        "reviewer_kind": "model_assisted",
        "reviewer_provenance": dict(
            model="gpt-6-luna",
            version=response["model"],
            method=POLICY,
            run_id=response["id"],
            input_sha256=digest(source),
            response_filename=filename,
            response_sha256=sha256(raw).hexdigest(),
        ),
    }
    decision.pop("input_sha256")
    return aps_review.evaluate_review(root, sheet["batch_id"], decision)
