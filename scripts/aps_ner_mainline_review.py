"""One-paper source-review views with the complete capture-batch inventory.

This adapter is process-local and explicit. Ordinary review functions continue
to reject a scoped sheet unless its exact manifest projection is installed.
It dispatches no model requests and grants no scientific or public admission.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import sys

SCHEMA = "aps-mainline-paper-review-scope/1"
NORMAL = {"awaiting_source_review", "reused_awaiting_review"}


def encoded(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def pin(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError("aps_mainline_review_" + reason)


def check_partition(scope, manifest):
    """A one-paper review never erases the other batch members or their state."""
    require(
        scope.get("schema") == SCHEMA
        and scope.get("batch_id") == pin(manifest),
        "scope_identity",
    )
    inventory = [
        {key: row[key] for key in ("doi", "capture_id", "sha256")}
        for row in manifest["entries"]
    ]
    require(
        scope.get("capture_inventory") == inventory
        and scope.get("batch_denominator") == len(inventory),
        "capture_inventory_changed",
    )
    members = scope.get("members")
    require(
        isinstance(members, list)
        and len(members) == len(inventory)
        and [m.get("doi") for m in members] == [m["doi"] for m in inventory],
        "members_missing",
    )
    selected = [m for m in members if m.get("doi") == scope.get("selected_doi")]
    require(
        len(selected) == 1
        and selected[0].get("state") in NORMAL
        and selected[0].get("packet_sha256") == scope.get("selected_packet_sha256"),
        "selected_not_normal",
    )
    for member in members:
        require(
            member.get("state") in NORMAL | {"deferred_exception"},
            "member_not_terminal",
        )
        require(
            type(member.get("ordinal")) is int and member["ordinal"] >= 500,
            "historical_scope_forbidden",
        )
        require(bool(member.get("complete_ref")), "completion_missing")
        if member["state"] == "deferred_exception":
            require(bool(member.get("exception_task")), "exception_task_missing")
        else:
            require(
                bool(member.get("packet_sha256")) and bool(member.get("packet_path")),
                "packet_missing",
            )
    require(
        scope.get("scientific_acceptance") is False
        and scope.get("published") is False
        and scope.get("excluded_members_are_accepted") is False,
        "implicit_acceptance",
    )
    return selected[0]


def read_file(root, ref):
    relative = Path(ref["path"])
    require(not relative.is_absolute() and ".." not in relative.parts, "reference_path")
    path = root / relative
    require(path.resolve(strict=True) == path and path.is_file(), "reference_alias")
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == ref["sha256"], "reference_bytes_changed")
    return json.loads(raw)


def reference(root, path):
    path = Path(path)
    require(
        path.is_relative_to(root) and path.resolve(strict=True) == path, "evidence_path"
    )
    return dict(
        path=str(path.relative_to(root)),
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )


def validate(root, scope, *, verifier=None):
    from ingestion.materials_ner.aps_transfer import verify_local_batch
    from ingestion.materials_ner.contract import digest
    from aps_ner_continuation import rows, verify_scope

    plan = read_file(root, scope["continuation_plan_ref"])
    planned = verify_scope(plan, rows(root))
    recovered = None
    if "continuation_recovery_ref" in scope:
        import aps_ner_continuation as continuation
        from aps_ner_continuation_recovery import validate as validate_recovery

        recovered = validate_recovery(root, scope["continuation_recovery_ref"], continuation)
        require(scope["continuation_plan_ref"]["sha256"] == recovered["original_plan_sha256"], "recovery_plan")
    require(
        [(m["ordinal"], m["doi"].lower()) for m in scope["members"]]
        == [
            (r["ordinal"], r["doi"].lower())
            for r in planned
            if r["batch_id"] == scope["batch_id"]
        ],
        "plan_members_changed",
    )
    verifier = verifier or verify_local_batch
    selected_doi = scope["selected_doi"]
    manifest = verifier(root, scope["batch_id"], selected_doi)
    selected = check_partition(scope, manifest)
    require(pin(manifest) == scope["manifest_sha256"], "manifest_changed")
    with sqlite3.connect(
        (root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        for member in scope["members"]:
            current = db.execute(
                "SELECT * FROM papers WHERE ordinal=?", (member["ordinal"],)
            ).fetchone()
            require(
                current is not None
                and current["doi"].lower() == member["doi"].lower()
                and current["state"] == member["state"]
                and current["batch_id"] == scope["batch_id"],
                "queue_changed",
            )
            complete = read_file(root, member["complete_ref"])
            expected_complete = (
                root
                / "state/campaign/continuations"
                / pin(plan)
                / "papers"
                / f"{member['ordinal']}-complete.json"
            )
            if recovered is not None:
                origin = recovered["member_origins"][member["ordinal"]]
                require(member["complete_ref"] == origin["complete_ref"], "recovery_completion")
                expected_complete = root / origin["complete_ref"]["path"]
            require(
                member["complete_ref"]["path"]
                == str(expected_complete.relative_to(root)),
                "foreign_completion",
            )
            require(
                complete["ordinal"] == member["ordinal"]
                and complete["doi"].lower() == member["doi"].lower()
                and complete["state"] == member["state"],
                "completion_changed",
            )
            if member["state"] == "deferred_exception":
                require(
                    complete["exception_task"] == member["exception_task"],
                    "exception_changed",
                )
                task = member["exception_task"]
                archived = read_file(
                    root, dict(path=task["receipt_path"], sha256=task["receipt_sha256"])
                )
                require(
                    archived["task_id"] == task["task_id"]
                    and archived["published"] is False,
                    "exception_receipt_changed",
                )
            else:
                require(
                    current["packet_path"] == member["packet_path"],
                    "queue_packet_changed",
                )
                packet = read_file(root, member["packet_ref"])
                result_packet = read_file(
                    root,
                    dict(
                        path=str(Path(complete["packet"]["path"]).relative_to(root)),
                        sha256=complete["packet"]["sha256"],
                    ),
                )
                require(
                    result_packet == {**packet, "receipt_path": member["packet_path"]},
                    "completion_packet_changed",
                )
                require(
                    digest(packet) == member["packet_sha256"]
                    and packet["state"] == "awaiting_source_review"
                    and packet["doi"].lower() == member["doi"].lower(),
                    "packet_changed",
                )
    return manifest, selected


@contextmanager
def installed(root, scope):
    """Retain original source checks; restrict only the explicit review view."""
    from ingestion.materials_ner import aps_review as review

    original_verify, original_sheet = review.verify_local_batch, review._sheet
    root = Path(root)
    manifest, selected = validate(root, scope, verifier=original_verify)

    def projected(candidate_root, batch_id):
        require(
            Path(candidate_root) == root and batch_id == scope["batch_id"],
            "foreign_scope",
        )
        current, _ = validate(root, scope, verifier=original_verify)
        require(current == manifest, "manifest_replay_changed")
        return {
            **current,
            "entries": [
                entry
                for entry in current["entries"]
                if entry["doi"] == scope["selected_doi"]
            ],
        }

    def sheet(*args, **kwargs):
        # All original candidate/window/anchor checks run unchanged.
        result = original_sheet(*args, **kwargs)
        require(
            set(result["coverage"]) == {scope["selected_doi"]}
            and all(row["doi"] == scope["selected_doi"] for row in result["rows"]),
            "cross_paper_rows",
        )
        require(
            result["coverage"][scope["selected_doi"]]["receipts"]
            == [selected["packet_sha256"]],
            "packet_selector_changed",
        )
        return {**result, "mainline_paper_scope": deepcopy(scope)}

    review.verify_local_batch, review._sheet = projected, sheet
    try:
        yield review
    finally:
        review.verify_local_batch, review._sheet = original_verify, original_sheet


def build(root, plan_path, *, recovery_ref=None):
    from ingestion.materials_ner.aps_transfer import read_local_manifest
    from ingestion.materials_ner.contract import digest
    from aps_ner_continuation import read, rows, verify_scope, once

    plan = read(plan_path)
    selected = verify_scope(plan, rows(root))
    folder = root / "state/campaign/continuations" / pin(plan)
    recovered = None
    if recovery_ref is None:
        require(read(folder / "status.json")["state"] == "completed_extraction_slice", "slice_not_complete")
    else:
        import aps_ner_continuation as continuation
        from aps_ner_continuation_recovery import validate as validate_recovery

        recovered = validate_recovery(root, recovery_ref, continuation)
        require(reference(root, plan_path)["sha256"] == recovered["original_plan_sha256"], "recovery_plan")
    scopes = []
    for batch_id in sorted({row["batch_id"] for row in selected}):
        manifest = read_local_manifest(root, batch_id)
        queue = {
            row["doi"].lower(): row for row in selected if row["batch_id"] == batch_id
        }
        require(
            set(queue) == {entry["doi"].lower() for entry in manifest["entries"]},
            "partial_capture_batch",
        )
        members = []
        for entry in manifest["entries"]:
            row = queue[entry["doi"].lower()]
            complete_path = folder / "papers" / f"{row['ordinal']}-complete.json"
            if recovered is not None:
                complete_path = root / recovered["member_origins"][row["ordinal"]]["complete_ref"]["path"]
            complete = read(complete_path)
            member = dict(
                doi=entry["doi"],
                ordinal=row["ordinal"],
                state=row["state"],
                complete_ref=reference(root, complete_path),
                exception_task=complete["exception_task"],
            )
            if row["state"] in NORMAL:
                path = Path(row["packet_path"])
                member.update(
                    packet_path=str(path),
                    packet_ref=reference(root, path),
                    packet_sha256=digest(read(path)),
                )
            members.append(member)
        for member in members:
            if member["state"] not in NORMAL:
                continue
            scope = dict(
                schema=SCHEMA,
                batch_id=batch_id,
                continuation_plan_ref=reference(root, plan_path),
                manifest_sha256=pin(manifest),
                capture_inventory=[
                    {key: e[key] for key in ("doi", "capture_id", "sha256")}
                    for e in manifest["entries"]
                ],
                batch_denominator=len(manifest["entries"]),
                members=members,
                selected_doi=member["doi"],
                selected_packet_sha256=member["packet_sha256"],
                excluded_members_are_accepted=False,
                scientific_acceptance=False,
                published=False,
            )
            if recovered is not None:
                scope["continuation_recovery_ref"] = deepcopy(recovery_ref)
            validate(root, scope)
            ref = once(
                root / "state/campaign/mainline-review-scopes" / (pin(scope) + ".json"),
                scope,
            )
            scopes.append(ref)
    require(
        len(scopes) + sum(row["state"] == "deferred_exception" for row in selected)
        == len(selected),
        "paper_denominator_lost",
    )
    return scopes


def prepare(root, scope_path):
    from aps_ner_continuation import read, once

    scope = read(scope_path)
    with installed(root, scope) as review:
        report = review.prepare_review(
            root,
            scope["batch_id"],
            packet_ids={scope["selected_doi"]: scope["selected_packet_sha256"]},
            sample_limit=None,
            context_version=4,
        )
        # Rebuild through the original candidate reader in a separate pass.
        sheet = read(Path(report["sheet_path"]))
        replay = review._sheet(
            root,
            scope["batch_id"],
            {scope["selected_doi"]: scope["selected_packet_sha256"]},
            sheet["coverage"],
            None,
            4,
        )
        require(sheet == replay, "fresh_sheet_replay_changed")
    report.update(
        mainline_scope_ref=reference(root, scope_path),
        audit_request_policy="responses_chunked_source_audit/4",
        automatic_paid_retry=False,
        dispatch_authorized=False,
    )
    ref = once(
        root / "state/campaign/mainline-reviews" / (pin(report) + ".json"), report
    )
    return dict(
        doi=scope["selected_doi"],
        review_ref=ref,
        eligible=report["eligible"],
        sample_size=report["sample_size"],
        scope_sha256=pin(scope),
        published=False,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build", "prepare"))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--continuation-code", type=Path, required=True)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--scope", type=Path)
    args = parser.parse_args()
    require(
        os.environ.get("SCLIB_APS_RESOURCE_ROOT") == str(args.root),
        "resource_guard_required",
    )
    with (args.root / "state/campaign/controller.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            fcntl.flock(lock, fcntl.LOCK_UN)
            raise ValueError("aps_mainline_review_parent_lock_required")
    sys.path.insert(0, str(args.continuation_code))
    from aps_ner_continuation import bootstrap

    bootstrap(args.root)
    result = (
        build(args.root, args.plan)
        if args.action == "build"
        else prepare(args.root, args.scope)
    )
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
