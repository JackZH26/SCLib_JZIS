"""Private one-job SQL worker; credentials are supplied only inside the VPS."""

from datetime import timezone
import json
import os
import re
from pathlib import Path
import sys

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.pool import NullPool

from aps_ner_vps_admin_worker import preflight
import materials_aps_native_intake as intake
from materials_aps_source_capsule import validate
from models.db import _to_async_dsn
from services.source_registry import provenance_sha256 as digest

BACKUPS = Path("/data/sclib/aps-ner-v1/administration")
LIMIT = 48 * 1024**2
COMMIT_ATTEMPTED = False
COMMITTED = False


def require(ok, reason):
    if not ok:
        raise ValueError("aps_native_worker_" + reason)


async def execute(factory, request, *, backup_root=BACKUPS):
    global COMMIT_ATTEMPTED, COMMITTED
    COMMIT_ATTEMPTED = COMMITTED = False
    require(
        set(request)
        == {
            "mode",
            "catalogue_plan",
            "catalogue_plan_sha256",
            "source_capsule",
            "source_capsule_sha256",
            "target",
            "backup",
        },
        "request_shape",
    )
    mode = request["mode"]
    require(
        mode in {"verify", "dry-run", "write-pending"}, "private_pending_mode_required"
    )
    plan, capsule = request["catalogue_plan"], request["source_capsule"]
    require(
        digest(plan) == request["catalogue_plan_sha256"]
        and request["target"] == plan["observed_target"],
        "pinned_catalogue_required",
    )
    async with factory() as db:
        await db.begin()
        if mode == "verify":
            await db.execute(sa.text("SET TRANSACTION READ ONLY"))
        await db.execute(sa.text("SET LOCAL statement_timeout='60s'"))
        now = (
            (await db.execute(sa.text("SELECT clock_timestamp()")))
            .scalar_one()
            .astimezone(timezone.utc)
        )
        verified = validate(capsule, request["source_capsule_sha256"], plan, now)
        if mode == "verify":
            result = dict(
                schema="aps-private-native-source-readonly-verification/1",
                source_capsule_sha256=request["source_capsule_sha256"],
                catalogue_preflight=await preflight(
                    db, plan, request["catalogue_plan_sha256"], request["target"]
                ),
                actual_catalogue_bindings_created=False,
                canonical_rows_created=False,
                source_verification_completed=True,
                database_writes=0,
                scientific_acceptance=False,
            )
            if "mainline_source_verification_receipt" in verified:
                from copy import deepcopy

                result["mainline_source_verification"] = deepcopy(
                    verified["mainline_source_verification_receipt"]
                )
        else:
            # This pilot targets the reviewed forward migration. Older or
            # independently changed schemas are held before any SQL insertion.
            heads = (
                (
                    await db.execute(
                        sa.text(
                            "SELECT version_num FROM alembic_version ORDER BY version_num"
                        )
                    )
                )
                .scalars()
                .all()
            )
            require(
                heads == ["0119_materials_figure_source"],
                "reviewed_final_schema_required",
            )
            result = await intake.apply(
                db,
                plan,
                request["catalogue_plan_sha256"],
                capsule,
                request["source_capsule_sha256"],
                request["target"],
                dry_run=mode == "dry-run",
                backup_root=backup_root,
                backup=request["backup"],
            )
            after = (
                (await db.execute(sa.text("SELECT clock_timestamp()")))
                .scalar_one()
                .astimezone(timezone.utc)
            )
            validate(capsule, request["source_capsule_sha256"], plan, after)
        COMMIT_ATTEMPTED = mode == "write-pending"
        await db.commit()
        COMMITTED = mode == "write-pending"
    if mode == "write-pending":
        async with factory() as db, db.begin():
            await db.execute(sa.text("SET TRANSACTION READ ONLY"))
            from materials_aps_catalogue_review import verify_candidate_context

            await verify_candidate_context(db, plan)
            actual = await intake.readback_rows(db, result["readback"])
            require(
                digest(actual) == result["readback_sha256"],
                "post_commit_readback_changed",
            )
        result.update(
            outer_transaction_committed=True,
            readback_transient_until_outer_commit=False,
            new_session_readback_verified=True,
        )
    result.update(
        mode=mode,
        commit_attempted=COMMIT_ATTEMPTED,
        durable_pending_rows_possible=COMMITTED,
        public_release_authorized=False,
        credentials_exported=False,
    )
    return result


async def run(request):
    # The Docker host obtains only this database URL from the existing API
    # configuration. It never travels to the Mac or enters a command argument.
    url = os.environ["SCLIB_APS_PRIVATE_DATABASE_URL"]
    engine = create_async_engine(
        _to_async_dsn(url), poolclass=NullPool, isolation_level="SERIALIZABLE"
    )
    try:
        return await execute(
            async_sessionmaker(engine, expire_on_commit=False), request
        )
    finally:
        await engine.dispose()


def held_result(error):
    reason = str(error)
    safe = (
        reason
        if re.fullmatch(
            r"aps_(?:native_worker|native_intake|source_capsule|mainline_capsule|mainline_intake|source_sections|catalogue_registration|catalogue_review|canonical)_[a-z0-9_:]{1,160}",
            reason,
        )
        else None
    )
    return dict(
        state="native_intake_held",
        error_type=type(error).__name__,
        reason=safe,
        commit_attempted=COMMIT_ATTEMPTED,
        acknowledged_commit=COMMITTED,
        database_outcome="unknown_requires_readback"
        if COMMIT_ATTEMPTED
        else "no_persistent_native_rows",
        automatic_retry_allowed=False,
        credentials_exported=False,
    )


if __name__ == "__main__":
    import asyncio

    try:
        os.nice(19)
        raw = sys.stdin.buffer.read(LIMIT + 1)
        require(len(raw) <= LIMIT, "request_size")
        print(json.dumps(asyncio.run(run(json.loads(raw))), ensure_ascii=False))
    except Exception as error:
        print(json.dumps(held_result(error)))
        raise SystemExit(2)
