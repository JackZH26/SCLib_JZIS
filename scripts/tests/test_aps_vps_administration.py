"""Private transport pins, secret confinement and real read-only PostgreSQL."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from uuid import uuid4

import pytest

SITE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SITE / path) for path in ("scripts", "api", "ingestion")]
import aps_ner_vps_admin_host as host  # noqa: E402
import aps_ner_vps_admin_worker as worker  # noqa: E402
from materials_aps_catalogue_review import registration_plan  # noqa: E402
from services.source_registry import provenance_sha256 as digest  # noqa: E402
from test_materials_aps_catalogue_proposal import inputs as inputs, native as native  # noqa: E402,F401
from test_materials_aps_catalogue_registration import seed_paper  # noqa: E402
from test_materials_aps_ner_canonical import isolated as isolated, run_case  # noqa: E402,F401


def envelope():
    bundle = dict(
        schema="aps-vps-admin-bundle/1",
        source_git_head="a" * 40,
        files={name: "# bounded fixture\n" for name in host.FILES},
    )
    plan = {"fixture": True}
    return dict(
        schema="aps-vps-admin-request/1",
        job_id="a" * 32,
        mode="preflight",
        bundle=bundle,
        bundle_sha256=host.digest(bundle),
        plan=plan,
        plan_sha256=host.digest(plan),
        expected_api_container_id="b" * 64,
        expected_database_container_id="c" * 64,
    )


def test_transport_allowlist_accepts_only_hash_pinned_readonly_envelope():
    value = envelope()
    assert host.checked_request(deepcopy(value)) == value


@pytest.mark.parametrize(
    "message,expected",
    [
        ("aps_vps_admin_paper_anchor_changed", "aps_vps_admin_paper_anchor_changed"),
        ("SQL failed with password=synthetic-secret", None),
        ("aps_vps_transport_failed https://private.example/secret", None),
    ],
)
def test_only_finite_error_codes_can_leave_vps(message, expected):
    assert host.safe_reason(ValueError(message)) == expected


@pytest.mark.parametrize(
    "case", ["mode", "path", "bundle_hash", "plan_hash", "api_pin", "job_id", "extra"]
)
def test_transport_rejects_mutation_and_command_surface(case):
    value = envelope()
    if case == "mode":
        value["mode"] = "register"
    elif case == "path":
        value["bundle"]["files"]["../config.py"] = "changed"
        value["bundle_sha256"] = host.digest(value["bundle"])
    elif case == "bundle_hash":
        value["bundle"]["files"][next(iter(host.FILES))] = "changed"
    elif case == "plan_hash":
        value["plan"]["fixture"] = False
    elif case == "api_pin":
        value["expected_api_container_id"] = "sclib-api"
    elif case == "job_id":
        value["job_id"] = "../escape"
    else:
        value["sql"] = "SELECT 1"
    with pytest.raises(ValueError):
        host.checked_request(value)


def test_database_secret_stays_in_vps_child_environment_and_endpoint_is_checked():
    secret = "synthetic-secret-that-must-not-enter-argv"
    context = dict(
        user="api_role",
        database_name="owned_fixture",
        port=5432,
        resolved_ips=["192.0.2.2"],
    )
    database = dict(
        NetworkSettings={"Networks": {"private": {"IPAddress": "192.0.2.2"}}},
        Config={"Env": ["POSTGRES_USER=backup_owner", "POSTGRES_PASSWORD=" + secret]},
    )
    environment = host.pg_environment(context, database)
    assert (
        environment["PGPASSWORD"] == secret
        and environment["PGDATABASE"] == "owned_fixture"
    )
    assert secret not in json.dumps(host.pg_argv("pg_dump", "--no-password"))
    assert "--dbname" not in host.pg_argv("pg_dump", "--no-password")
    database["NetworkSettings"]["Networks"]["private"]["IPAddress"] = "192.0.2.3"
    with pytest.raises(ValueError, match="endpoint_not_in_pinned_container"):
        host.pg_environment(context, database)


@pytest.mark.parametrize("case", ["reuse", "stale", "tampered"])
def test_retained_backup_reuse_avoids_duplicate_archives_and_rejects_changed_bytes(
    tmp_path, monkeypatch, case
):
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    monkeypatch.setattr(host, "ROOT", root)
    folder = host.private_directory(root / "backups")
    archive, listing = folder / "fixture.dump", folder / "fixture.list"
    archive.write_bytes(b"PGDMP synthetic unit fixture, not a real backup")
    listing.write_bytes(b"TABLE papers")
    now = datetime.now(timezone.utc)
    descriptor = dict(
        schema="aps-catalogue-pg-backup/1",
        target={"identity_sha256": "a" * 64, "schema_sha256": "b" * 64},
        created_at=(now - timedelta(days=2) if case == "stale" else now).isoformat(),
        archive_path=str(archive),
        archive_sha256=host.stream_sha(archive),
        archive_list_path=str(listing),
        archive_list_sha256=host.stream_sha(listing),
        archive_readable=True,
    )
    host.remember_backup(descriptor)
    if case == "tampered":
        archive.write_bytes(b"changed")
        with pytest.raises(ValueError, match="backup_bytes_changed"):
            host.existing_backup(descriptor["target"], now)
    else:
        assert host.existing_backup(descriptor["target"], now) == (
            None if case == "stale" else descriptor
        )
    assert set(folder.glob("*.dump")) == {archive}


def test_real_postgres_preflight_is_readonly_and_proposes_five_rows_without_writing(
    isolated, inputs
):
    import sqlalchemy as sa
    from models.db import Base

    async def scenario(factory):
        _, _, plan = await seed_paper(factory, inputs)
        async with factory() as db, db.begin():
            await db.execute(sa.text("SET TRANSACTION READ ONLY"))
            before = {
                name: await db.scalar(
                    sa.select(sa.func.count()).select_from(Base.metadata.tables[name])
                )
                for name in worker.TABLES
            }
            result = await worker.preflight(
                db, plan, digest(plan), plan["observed_target"]
            )
            after = {
                name: await db.scalar(
                    sa.select(sa.func.count()).select_from(Base.metadata.tables[name])
                )
                for name in worker.TABLES
            }
            assert before == after and sum(result["planned_rows"].values()) == 5
            assert all(not rows for rows in result["existing_rows"].values())
            assert (
                result["read_only_transaction_verified"]
                and result["database_writes"] == 0
            )
            assert (
                not result["target_designated_for_import"]
                and not result["scientific_acceptance"]
            )
            assert set(result) & {"private_backup", "password", "database_url"} == set()
            with pytest.raises(sa.exc.DBAPIError):
                async with db.begin_nested():
                    await db.execute(
                        sa.text(
                            "INSERT INTO works (canonical_title) VALUES ('forbidden')"
                        )
                    )

    run_case(isolated, scenario)


@pytest.mark.parametrize(
    "case",
    [
        "readwrite",
        "plan_bytes",
        "expired",
        "paper_changed",
        "competing_work",
        "local_hold",
    ],
)
def test_real_postgres_preflight_rejects_stale_or_held_source(
    isolated, inputs, monkeypatch, case
):
    import sqlalchemy as sa
    from models.db import Base

    async def scenario(factory):
        _, _, plan = await seed_paper(factory, inputs)
        pin = digest(plan)
        if case == "plan_bytes":
            plan["published"] = True
        elif case == "expired":
            old = datetime.now(timezone.utc) - timedelta(days=2)
            assessment = deepcopy(plan["assessment"])
            assessment["lifecycle"].update(
                source_captured_at=old.isoformat(),
                expires_at=(old + timedelta(days=1)).isoformat(),
            )
            plan = registration_plan(
                plan["source_proposal"], assessment, digest(assessment)
            )
            pin = digest(plan)
        elif case in {"paper_changed", "competing_work"}:
            async with factory() as db, db.begin():
                if case == "paper_changed":
                    await db.execute(
                        sa.update(Base.metadata.tables["papers"])
                        .where(
                            Base.metadata.tables["papers"].c.id
                            == plan["existing_paper_anchor"]["id"]
                        )
                        .values(title="Changed source anchor")
                    )
                else:
                    await db.execute(
                        sa.insert(Base.metadata.tables["works"]).values(
                            id=uuid4(),
                            canonical_title="Distinct existing work",
                            canonical_doi=plan["source"]["doi"],
                            publication_status="active",
                        )
                    )
        elif case == "local_hold":

            async def hold(*args):
                from services.source_lifecycle_status import overlay_source_lifecycle

                return {
                    plan["existing_paper_anchor"]["id"]: overlay_source_lifecycle(
                        "published", "d" * 64
                    )
                }

            monkeypatch.setattr(worker, "resolve_paper_lifecycle", hold)
        async with factory() as db, db.begin():
            if case != "readwrite":
                await db.execute(sa.text("SET TRANSACTION READ ONLY"))
            with pytest.raises(ValueError):
                await worker.preflight(db, plan, pin, plan["observed_target"])

    run_case(isolated, scenario)
