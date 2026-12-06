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


def test_first_job_creates_all_administration_parents_privately(tmp_path, monkeypatch):
    root = tmp_path / "administration"
    monkeypatch.setattr(host, "ROOT", root)
    host.prepare_private_root()
    job = host.private_directory(root / "backups" / ("a" * 32))
    assert all(
        path.stat().st_mode & 0o777 == 0o700
        for path in (root, root / "jobs", root / "backups", job)
    )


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
    environment = host.pg_environment(context, database, "f" * 32)
    assert (
        environment["PGPASSWORD"] == secret
        and environment["PGDATABASE"] == "owned_fixture"
    )
    assert secret not in json.dumps(host.pg_argv("pg_dump", "--no-password"))
    assert "--dbname" not in host.pg_argv("pg_dump", "--no-password")
    database["NetworkSettings"]["Networks"]["private"]["IPAddress"] = "192.0.2.3"
    with pytest.raises(ValueError, match="endpoint_not_in_pinned_container"):
        host.pg_environment(context, database, "f" * 32)


@pytest.mark.parametrize(
    "program,environment,arguments,expected",
    [
        (
            "pg_dump",
            b"PGAPPNAME=sclib-aps-admin-fixture\0",
            b"pg_dump\0--format=custom\0",
            True,
        ),
        (
            "pg_restore",
            b"PGAPPNAME=sclib-aps-admin-fixture\0",
            b"/usr/bin/pg_restore\0--list\0",
            True,
        ),
        ("pg_dump", b"PGAPPNAME=unrelated-backup\0", b"pg_dump\0", False),
        ("postgres", b"PGAPPNAME=sclib-aps-admin-fixture\0", b"postgres\0", False),
        ("pg_dump", b"PGAPPNAME=sclib-aps-admin-fixture-extra\0", b"pg_dump\0", False),
        (
            "pg_dump",
            b"PGAPPNAME=sclib-aps-admin-fixture\0",
            b"unrelated-command\0",
            False,
        ),
    ],
)
def test_only_exact_marked_backup_clients_are_owned(
    program, environment, arguments, expected
):
    assert (
        host.owned_client(program, environment, arguments, "sclib-aps-admin-fixture")
        is expected
    )


@pytest.mark.parametrize("failure", ["timeout", "exit"])
def test_backup_timeout_stops_only_marked_job_and_retains_partial_artifact(
    tmp_path, monkeypatch, failure
):
    from types import SimpleNamespace
    import subprocess

    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    monkeypatch.setattr(host, "ROOT", root)
    database = dict(
        NetworkSettings={"Networks": {"private": {"IPAddress": "192.0.2.2"}}},
        Config={"Env": ["POSTGRES_USER=backup_owner"]},
    )
    monkeypatch.setattr(host, "inspect", lambda *args: database)
    monkeypatch.setattr(
        host.shutil, "disk_usage", lambda path: SimpleNamespace(free=1024**4)
    )
    context = dict(
        user="api_role",
        database_name="owned_fixture",
        port=5432,
        resolved_ips=["192.0.2.2"],
    )
    binding = {"synthetic": "test cluster"}
    before = dict(
        target={"identity_sha256": "a" * 64, "schema_sha256": "b" * 64},
        backup_binding_sha256=host.digest(binding),
        database_size_bytes=1,
    )
    value = dict(job_id="c" * 32, expected_database_container_id="d" * 64)

    def run(command, **kwargs):
        if "psql" in command:
            return SimpleNamespace(returncode=0, stdout=host.canonical(binding))
        assert (
            "pg_dump" in command
            and kwargs["env"]["PGAPPNAME"] == "sclib-aps-admin-" + value["job_id"]
        )
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        return SimpleNamespace(returncode=1)

    monkeypatch.setattr(host.subprocess, "run", run)
    stopped = []

    def stop(job, pin):
        stopped.append((job, pin))
        return [123]

    monkeypatch.setattr(host, "terminate_owned_clients", stop)
    with pytest.raises(
        subprocess.TimeoutExpired if failure == "timeout" else ValueError
    ):
        host.make_backup(value, before, context)
    folder = root / "backups" / value["job_id"]
    assert (folder / "before.dump").is_file()
    assert stopped == [(value["job_id"], value["expected_database_container_id"])]
    receipt = json.loads((folder / "interrupted-client.json").read_bytes())
    assert (
        receipt["terminated_owned_pids"] == [123]
        and receipt["partial_archive_retained"]
    )
    assert not (folder / "descriptor.json").exists()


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
