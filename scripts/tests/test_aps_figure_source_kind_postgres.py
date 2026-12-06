"""Real PostgreSQL DDL tests, exclusively inside run_disposable_tests services."""

import asyncio
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "api"))

from models.materials_source_kinds_v1 import (  # noqa: E402
    CONSTRAINT,
    LEGACY_KINDS,
    downgrade_statements,
    upgrade_statements,
)
from test_safety import (  # noqa: E402
    validate_test_environment,
    verify_postgres_identity,
)


@pytest.fixture
def capability():
    if not os.environ.get("SCLIB_TEST_CAPABILITY"):
        pytest.skip("Use scripts/run_disposable_tests.py for PostgreSQL DDL tests")
    return validate_test_environment()


async def run_case(capability, scenario):
    # The private runner capability is validated before importing clients,
    # connecting,or creating the synthetic table. Never use a caller-supplied DSN.
    from sqlalchemy import text
    from sqlalchemy.engine import make_url
    from sqlalchemy.ext.asyncio import create_async_engine

    validate_test_environment(database_url=capability.database_url)
    engine = create_async_engine(
        make_url(capability.database_url).set(drivername="postgresql+asyncpg")
    )
    try:
        async with engine.begin() as connection:
            await connection.run_sync(verify_postgres_identity, capability)
            # Only the isolated database created for this test invocation.
            await connection.execute(
                text("DROP TABLE IF EXISTS public.material_claims")
            )
            legacy = ",".join("'" + x + "'" for x in LEGACY_KINDS)
            await connection.execute(
                text(
                    "CREATE TABLE public.material_claims (id text PRIMARY KEY,"
                    "source_kind text NOT NULL,CONSTRAINT "
                    + CONSTRAINT
                    + " CHECK (source_kind IN ("
                    + legacy
                    + ")))"
                )
            )
            for kind in LEGACY_KINDS:
                await connection.execute(
                    text("INSERT INTO public.material_claims VALUES (:id,:kind)"),
                    dict(id=kind, kind=kind),
                )
            await scenario(connection)
    finally:
        await engine.dispose()


async def apply(connection, statements):
    from sqlalchemy import text

    for statement in statements:
        await connection.execute(text(statement))


def test_upgrade_accepts_real_figure_kind_preserving_every_legacy_kind(capability):
    async def scenario(connection):
        from sqlalchemy import text
        from sqlalchemy.exc import IntegrityError

        with pytest.raises(IntegrityError):
            async with connection.begin_nested():
                await connection.execute(
                    text("INSERT INTO material_claims VALUES ('before','figure')")
                )
        await apply(connection, upgrade_statements())
        await connection.execute(
            text("INSERT INTO material_claims VALUES ('figure','figure')")
        )
        assert (
            await connection.execute(
                text("SELECT id,source_kind FROM material_claims ORDER BY id")
            )
        ).all() == sorted(
            [*(tuple((x, x)) for x in LEGACY_KINDS), ("figure", "figure")]
        )
        with pytest.raises(IntegrityError):
            async with connection.begin_nested():
                await connection.execute(
                    text("INSERT INTO material_claims VALUES ('bad','invented')")
                )

    asyncio.run(run_case(capability, scenario))


def test_downgrade_refuses_retained_figure_without_changing_data_or_constraint(
    capability,
):
    async def scenario(connection):
        from sqlalchemy import text
        from sqlalchemy.exc import DBAPIError

        await apply(connection, upgrade_statements())
        await connection.execute(
            text("INSERT INTO material_claims VALUES ('figure','figure')")
        )
        before = (
            await connection.execute(
                text("SELECT id,source_kind FROM material_claims ORDER BY id")
            )
        ).all()
        with pytest.raises(DBAPIError, match="Refusing figure-source downgrade"):
            async with connection.begin_nested():
                await apply(connection, downgrade_statements())
        assert (
            await connection.execute(
                text("SELECT id,source_kind FROM material_claims ORDER BY id")
            )
        ).all() == before
        await connection.execute(
            text("INSERT INTO material_claims VALUES ('figure2','figure')")
        )

    asyncio.run(run_case(capability, scenario))


def test_legacy_only_downgrade_preserves_rows_and_restores_old_constraint(capability):
    async def scenario(connection):
        from sqlalchemy import text
        from sqlalchemy.exc import IntegrityError

        await apply(connection, upgrade_statements())
        await apply(connection, downgrade_statements())
        assert (
            await connection.execute(
                text("SELECT source_kind FROM material_claims ORDER BY source_kind")
            )
        ).scalars().all() == sorted(LEGACY_KINDS)
        with pytest.raises(IntegrityError):
            async with connection.begin_nested():
                await connection.execute(
                    text("INSERT INTO material_claims VALUES ('figure','figure')")
                )

    asyncio.run(run_case(capability, scenario))
