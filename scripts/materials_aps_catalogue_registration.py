"""Trusted pending catalogue registration, not a public API or NER admission.

Only a pre-reviewed, hash-pinned administrative plan enters this helper. It
never makes source requests, clears holds or commits the caller's transaction.
An actual write also requires a readable, hash-verified target-bound backup.
"""

from collections import Counter
from datetime import timezone
import hashlib
from pathlib import Path
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from materials_aps_catalogue_review import registration_plan, instant, verify_candidate_context, paper_anchor_link_matches
from materials_aps_ner_target import target_identity
from models.db import Base
from services.source_lifecycle import resolve_paper_lifecycle, resolve_work_lifecycle
from services.source_lifecycle_status import lifecycle_review_required
from services.source_registry import provenance_sha256 as digest, _json

TABLES = (
    "evidence_artifacts",
    "works",
    "materials",
    "source_snapshots",
    "paper_work_map",
)


def require(ok, reason):
    if not ok:
        raise ValueError("aps_catalogue_registration_" + reason)


def stream_sha(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def verify_backup(root, backup, target, now):
    require(
        isinstance(backup, dict)
        and set(backup)
        == {
            "schema",
            "target",
            "created_at",
            "archive_path",
            "archive_sha256",
            "archive_list_path",
            "archive_list_sha256",
            "archive_readable",
        },
        "target_bound_backup_required",
    )
    require(
        backup["schema"] == "aps-catalogue-pg-backup/1"
        and backup["target"] == target
        and backup["archive_readable"] is True,
        "backup_target_mismatch",
    )
    require(
        0 <= (now - instant(backup["created_at"])).total_seconds() <= 86400,
        "backup_stale_or_future",
    )
    root = Path(root).resolve(strict=True)
    paths = []
    for field, hash_field in (
        ("archive_path", "archive_sha256"),
        ("archive_list_path", "archive_list_sha256"),
    ):
        path = Path(backup[field])
        require(
            path.is_absolute()
            and path.is_relative_to(root / "backups")
            and path.resolve(strict=True) == path
            and path.is_file(),
            "backup_path_changed",
        )
        require(stream_sha(path) == backup[hash_field], "backup_bytes_changed")
        paths.append(path)
    with paths[0].open("rb") as stream:
        require(stream.read(5) == b"PGDMP", "custom_pg_dump_required")
    require(paths[1].stat().st_size <= 16 * 1024**2, "archive_listing_size")
    listing = paths[1].read_bytes()
    require(
        0 < len(listing) <= 16 * 1024**2
        and b"TABLE" in listing
        and b"papers" in listing,
        "readable_archive_listing_required",
    )


async def _put(db, name, row):
    table = Base.metadata.tables[name]
    key = "paper_id" if name == "paper_work_map" else "id"
    values = {
        k: UUID(v) if v is not None and isinstance(table.c[k].type, sa.Uuid) else v
        for k, v in row.items()
    }
    created = (
        await db.execute(
            insert(table)
            .values(
                **{
                    k: sa.null()
                    if v is None and isinstance(table.c[k].type, sa.JSON)
                    else v
                    for k, v in values.items()
                }
            )
            .on_conflict_do_nothing(index_elements=[key])
            .returning(table.c[key])
        )
    ).scalar_one_or_none() is not None
    actual = dict(
        (
            await db.execute(
                sa.select(table)
                .where(table.c[key] == values[key])
                .with_for_update(read=True)
            )
        )
        .mappings()
        .one()
    )
    require(
        all(_json(actual[k]) == _json(v) for k, v in values.items()),
        "immutable_row_conflict:" + name,
    )
    return created, actual


async def apply(
    db,
    plan,
    expected_plan_sha256,
    target,
    *,
    dry_run=True,
    backup_root=None,
    backup=None,
):
    """Savepoint-only registration; caller commits catalogue and pending claims."""
    require(
        type(dry_run) is bool
        and db.in_transaction()
        and not db.new
        and not db.dirty
        and not db.deleted,
        "clean_explicit_outer_transaction_required",
    )
    require(
        digest(plan) == expected_plan_sha256
        and plan
        == registration_plan(
            plan["source_proposal"], plan["assessment"], plan["assessment_sha256"]
        ),
        "reviewed_plan_changed",
    )
    require(
        set(target) == {"identity_sha256", "schema_sha256"}
        and target == plan["observed_target"],
        "pinned_target_required",
    )
    require(
        (await db.execute(sa.text("SHOW transaction_isolation"))).scalar_one()
        == "serializable",
        "serializable_required",
    )
    now = (
        (await db.execute(sa.text("SELECT CURRENT_TIMESTAMP")))
        .scalar_one()
        .astimezone(timezone.utc)
    )
    require(
        instant(plan["assessment"]["lifecycle"]["source_captured_at"])
        <= now
        <= instant(plan["assessment"]["lifecycle"]["expires_at"]),
        "registered_status_assessment_expired",
    )
    if not dry_run:
        verify_backup(backup_root, backup, target, now)
    transaction = await db.begin_nested()
    try:
        for name in ("research_integrity", "research_publication", "source_lifecycle"):
            await db.execute(sa.text(f"SELECT public.sclib_{name}_lock_v1()"))
        await db.execute(sa.text("SELECT pg_advisory_xact_lock(1002402)"))
        await db.execute(
            sa.text(
                "LOCK TABLE papers,works,paper_work_map,materials,source_snapshots,evidence_artifacts,source_lifecycle_events IN ROW SHARE MODE"
            )
        )
        require(await target_identity(db) == target, "target_or_schema_changed")
        candidate_verification = await verify_candidate_context(db, plan, for_update=True)
        anchor = plan["existing_paper_anchor"]
        table = Base.metadata.tables["papers"]
        paper = dict(
            (
                await db.execute(
                    sa.select(table)
                    .where(table.c.id == anchor["id"])
                    .with_for_update(read=True)
                )
            )
            .mappings()
            .one()
        )
        require(
            digest(paper) == anchor["row_sha256"]
            and paper["source"] == "aps"
            and paper["id_scheme"] == "doi"
            and paper["doi"].lower() == plan["source"]["doi"]
            and paper["status"] == "published"
            and paper_anchor_link_matches(plan, paper),
            "paper_anchor_changed",
        )
        status = (await resolve_paper_lifecycle(db, [paper["id"]])).get(paper["id"])
        require(
            status == "published" and not lifecycle_review_required(status),
            "local_source_lifecycle_hold",
        )
        work = plan["rows"]["works"][0]
        table = Base.metadata.tables["works"]
        conditions = [sa.func.lower(table.c.canonical_doi) == plan["source"]["doi"]]
        if plan["source"].get("arxiv_id"):
            conditions.append(table.c.canonical_arxiv_id == plan["source"]["arxiv_id"])
        candidates = (
            (await db.execute(sa.select(table.c.id).where(sa.or_(*conditions))))
            .scalars()
            .all()
        )
        require(
            all(str(candidate) == work["id"] for candidate in candidates),
            "competing_work_identity",
        )
        counts, readback = Counter(inserted=0, verified_existing=0), {}
        for name in TABLES:
            readback[name] = []
            for row in plan["rows"][name]:
                created, actual = await _put(db, name, row)
                counts["inserted" if created else "verified_existing"] += 1
                readback[name].append(actual)
        statuses = await resolve_work_lifecycle(db, [work["id"]])
        require(
            statuses.get(work["id"]) == "active"
            and not lifecycle_review_required(statuses.get(work["id"])),
            "local_work_lifecycle_hold",
        )

        def pin(name):
            actual = readback[name][0]
            return dict(
                id=str(
                    actual["paper_id"] if name == "paper_work_map" else actual["id"]
                ),
                row_sha256=digest(actual),
            )

        material_pins = {
            str(m["id"]): dict(id=str(m["id"]), row_sha256=digest(m))
            for m in readback["materials"]
        }
        bindings = dict(
            purpose="pending_candidates",
            paper=dict(id=paper["id"], row_sha256=digest(paper)),
            work=pin("works"),
            paper_work_map=pin("paper_work_map"),
            snapshot=pin("source_snapshots"),
            samples={
                a["assertion_key"]: dict(
                    material=material_pins[a["material_id"]],
                    basis="explicit_source_scoped_catalogue_assignment",
                    source_sample_id=a["source_sample_id"],
                    graph_sha256=a["graph_sha256"],
                )
                for a in plan["source_sample_assignments"]
            },
        )
        result = dict(
            schema="aps-catalogue-registration-receipt/1",
            plan_sha256=expected_plan_sha256,
            dry_run=dry_run,
            **counts,
            readback=_json(readback),
            pending_writer_bindings=bindings,
            caller_must_commit_outer_transaction=True,
            outer_transaction_committed=False,
            science_or_ner_admission_granted=False,
            public_release_authorized=False,
        )
        if candidate_verification is not None:
            readback["papers"] = candidate_verification["paper_rows"]
            result["readback"] = _json(readback)
            result["unmerged_candidate_context_sha256"] = candidate_verification["context_sha256"]
            result["unmerged_paper_ids"] = candidate_verification["unmerged_paper_ids"]
        if dry_run:
            await transaction.rollback()
        else:
            await transaction.commit()
        return result
    except BaseException:
        if transaction.is_active:
            await transaction.rollback()
        raise
