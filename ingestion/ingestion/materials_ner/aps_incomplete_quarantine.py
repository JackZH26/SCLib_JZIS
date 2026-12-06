"""Administrative quarantine for an incomplete, mathematically failed audit.

This is never a source review, a handoff, or a successful throughput endpoint.
It preserves the entire original sheet and all paid evidence without retrying.
Registration requires prior, independently verified retirement of malformed
returns. This module itself neither retires attempts nor changes their costs.
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

POLICY = "aps-incomplete-source-quarantine/1"
STATE = "awaiting_incomplete_source_resolution"


def _check(ok, reason):
    if not ok:
        raise ValueError("aps_incomplete_quarantine_" + reason)


def _batch(value):
    _check(
        isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value),
        "batch_identity",
    )
    return value


def pointer_path(root, batch):
    return Path(root) / "state/campaign/incomplete-audit-current" / (_batch(batch) + ".json")


def require_complete(root, batch=None):
    """Fail before any scientific evaluation, milestone, or downstream dispatch."""
    folder = Path(root) / "state/campaign/incomplete-audit-current"
    _check(not folder.is_symlink(), "incomplete_source_review_blocks_completion")
    if not folder.exists() and not folder.is_symlink():
        return
    if batch is not None:
        path = pointer_path(root, batch)
        blocked = path.exists() or path.is_symlink()
    else:
        # Unknown files also fail closed; a broken pointer is not a resolution.
        blocked = folder.is_symlink() or any(folder.iterdir())
    _check(not blocked, "incomplete_source_review_blocks_completion")


def build(root, review_path):
    """Construct a proposal, including full-sheet replay, without writing it."""
    from . import aps_partial_audit as partial, aps_review as review
    from .aps_control import read_object
    from .contract import digest

    root, review_path = Path(root), Path(review_path)
    inventory = partial.inspect_partial(root, review_path)
    summary = inventory["summary"]
    _check(summary["threshold_unreachable"] is True, "threshold_still_reachable")
    _check(
        summary["all_selected_sources_checked"] is False, "use_complete_review_for_complete_scope"
    )
    batch, pin = _batch(inventory["batch_id"]), inventory["sheet_sha256"]
    sheet = read_object(root / "reviews" / batch / pin / "sheet.json")
    _check(digest(sheet) == pin and sheet["batch_id"] == batch, "sheet_identity")
    _check(sheet["sampling"]["limit"] is None, "complete_candidate_scope_required")
    selected = {r["row_id"] for r in sheet["rows"] if r["status"] == "eligible_for_source_audit"}
    _check(selected == set(sheet["sample_row_ids"]), "all_eligible_candidates_required")
    versions = {None: 1, **{f"aps-source-review-context/{n}": n for n in range(2, 8)}}
    _check(sheet.get("review_context_policy") in versions, "unknown_context")
    packets = {
        doi: item["receipts"][0]
        for doi, item in sheet["coverage"].items()
        if item["status"] in {"candidates", "no_target_in_processed_windows"}
    }
    args = (
        root,
        batch,
        packets,
        sheet["coverage"],
        None,
        versions[sheet.get("review_context_policy")],
    )
    retained = sheet.get("retained_source_quarantines")
    replay = review._sheet(*args, retained) if retained else review._sheet(*args)
    _check(replay == sheet, "full_sheet_changed")
    # The global ledger hash is an as-of observation. Other batches may settle
    # later, so bind this record to the exact per-attempt ledger hashes instead.
    scoped = deepcopy(inventory)
    scoped.pop("ledger_snapshot_sha256")
    _check(review_path.is_relative_to(root), "review_reference_outside_root")
    ready = not any(c["state"] == "malformed_held" for c in inventory["chunks"])
    return dict(
        schema=POLICY,
        batch_id=batch,
        sheet_sha256=pin,
        review_context_policy=sheet.get("review_context_policy"),
        review_reference=str(review_path.relative_to(root)),
        source_inventory=scoped,
        source_inventory_sha256=digest(scoped),
        packet_sha256=packets,
        all_sheet_rows=len(sheet["rows"]),
        row_dispositions={r["row_id"]: "quarantined" for r in sheet["rows"]},
        selected_rows=summary["selected_rows"],
        fully_source_reviewed_rows=summary["fully_reviewed_rows"],
        unresolved_selected_rows=summary["selected_rows"] - summary["fully_reviewed_rows"],
        ready_for_registration=ready,
        source_review_complete=False,
        disposition="quarantined_incomplete_source_review",
        state=STATE,
        scientific_acceptance=False,
        independent_expert_gold=False,
        full_paper_recall_measured=False,
        eligible_for_private_handoff=False,
        eligible_for_phase_advancement=False,
        eligible_for_publication=False,
        eligible_for_complete_throughput=False,
        provider_calls=0,
        published=False,
    )


def register(root, review_path):
    """Append a separate quarantine record; caller must own the controller lock."""
    from .aps_capacity import capacity_write
    from .aps_control import put_once
    from .contract import canonical, digest

    root = Path(root)
    record = build(root, review_path)
    _check(record["ready_for_registration"] is True, "retirement_required_before_registration")
    path = (
        root / "state/campaign/incomplete-audits" / record["batch_id"] / (digest(record) + ".json")
    )
    pointer = dict(report_path=str(path.relative_to(root)), report_sha256=digest(record))
    capacity_write(root, path, canonical(record).encode())
    put_once(pointer_path(root, record["batch_id"]), canonical(pointer).encode())
    return pointer


def replay_if_present(root, batch, packets=None):
    """Revalidate all source/receipt evidence; never return a completed audit."""
    from .aps_control import read_object
    from .contract import digest

    root = Path(root)
    folder = root / "state/campaign/incomplete-audit-current"
    _check(not folder.is_symlink(), "pointer_directory_symlink")
    if not folder.exists():
        return None
    pointer = pointer_path(root, batch)
    if not pointer.exists() and not pointer.is_symlink():
        return None
    _check(not pointer.is_symlink(), "pointer_symlink")
    ref = read_object(pointer)
    expected = root / "state/campaign/incomplete-audits" / batch / (ref["report_sha256"] + ".json")
    _check(ref["report_path"] == str(expected.relative_to(root)), "record_path")
    record = read_object(expected)
    _check(
        digest(record) == ref["report_sha256"]
        and record.get("schema") == POLICY
        and record.get("batch_id") == batch
        and record.get("ready_for_registration") is True,
        "record_identity",
    )
    replay = build(root, root / record["review_reference"])
    _check(replay == record, "source_or_receipt_changed")
    from .aps_audit_context_upgrade import required_context

    required = required_context(root, batch)
    _check(
        required is None
        or record["review_context_policy"] == f"aps-source-review-context/{required}",
        "active_context_scope_changed",
    )
    if packets is not None:
        _check(record["packet_sha256"] == packets, "active_packet_scope_changed")
    return record


def controller_result(root, reports, incomplete):
    """An incomplete cohort has no completed-audit milestone or throughput rate."""
    _check(incomplete, "no_incomplete_batches")
    return dict(
        state=STATE,
        audit_reports=reports,
        incomplete_audits=[
            dict(
                batch_id=r["batch_id"],
                sheet_sha256=r["sheet_sha256"],
                pointer=str(pointer_path(root, r["batch_id"])),
                unresolved_selected_rows=r["unresolved_selected_rows"],
            )
            for r in incomplete
        ],
        incomplete_batch_count=len(incomplete),
        completed_audit_batch_count=len(reports),
        source_review_complete=False,
        complete_pipeline_papers_per_hour=None,
        scientific_acceptance=False,
        published=False,
    )
