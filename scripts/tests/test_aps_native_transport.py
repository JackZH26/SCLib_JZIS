"""Pinned code/capsule transport, confined Docker job and caller commit states."""

from pathlib import Path
import sys
import json

import pytest

SITE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SITE / x) for x in ("scripts", "api", "ingestion")]
import aps_ner_native_host as host  # noqa:E402
import aps_ner_native_worker as worker  # noqa:E402
import aps_ner_native_transport as transport  # noqa:E402
import materials_aps_native_intake as intake  # noqa:E402
from services.source_registry import provenance_sha256 as digest  # noqa:E402
from test_aps_native_intake import seed, build  # noqa:E402
from test_materials_aps_catalogue_proposal import inputs as inputs, native as native  # noqa:E402,F401
from test_materials_aps_catalogue_registration import backup_database  # noqa:E402
from test_materials_aps_ner_canonical import isolated as isolated, run_case  # noqa:E402,F401


def envelope():
    bundle = dict(
        schema="aps-native-runtime-bundle/1",
        source_git_head="a" * 40,
        files={
            "scripts/aps_ner_native_worker.py": "# synthetic private worker\n",
            "api/models/db.py": "# synthetic model\n",
        },
    )
    capsule = {"synthetic_capsule_fixture": True}
    return dict(
        schema="aps-private-native-job/1",
        job_id="b" * 32,
        bundle=bundle,
        bundle_sha256=digest(bundle),
        request=dict(
            mode="verify", source_capsule=capsule, source_capsule_sha256=digest(capsule)
        ),
        expected_api_container_id="c" * 64,
    )


def test_transport_requires_pins_independent_of_stdin_and_confined_code_paths():
    value = envelope()
    assert (
        host.checked(
            value, value["bundle_sha256"], value["request"]["source_capsule_sha256"]
        )
        == value
    )


@pytest.mark.parametrize(
    "case", ["bundle_pin", "source_pin", "path", "alias_path", "mode", "git", "extra"]
)
def test_even_rehashed_request_cannot_change_independent_pins_or_paths(case):
    value = envelope()
    bundle_pin, source_pin = (
        value["bundle_sha256"],
        value["request"]["source_capsule_sha256"],
    )
    if case == "bundle_pin":
        value["bundle"]["files"]["api/models/db.py"] = "changed"
    elif case == "source_pin":
        value["request"]["source_capsule"]["synthetic_capsule_fixture"] = False
        value["request"]["source_capsule_sha256"] = digest(
            value["request"]["source_capsule"]
        )
    elif case == "path":
        value["bundle"]["files"]["api/../../escape.py"] = "changed"
    elif case == "alias_path":
        value["bundle"]["files"]["api/./ambiguous.py"] = "changed"
    elif case == "mode":
        value["request"]["mode"] = "arbitrary-sql"
    elif case == "git":
        value["bundle"]["source_git_head"] = "unverified"
    else:
        value["command"] = "unrequested"
    value["bundle_sha256"] = digest(value["bundle"])
    if case not in {"bundle_pin", "source_pin"}:
        bundle_pin = value["bundle_sha256"]
    with pytest.raises(ValueError):
        host.checked(value, bundle_pin, source_pin)


def test_one_job_uses_stdin_existing_image_readonly_mounts_and_only_named_database_environment():
    argv = host.job_argv(
        "sclib-aps-native-fixture", Path("/private/release"), "sha256:synthetic-image"
    )
    assert argv[:3] == ["docker", "run", "-i"]
    assert "--pull=never" in argv and "--read-only" in argv and "--cap-drop=ALL" in argv
    assert "--cpus=0.6" in argv and "--memory=512m" in argv
    assert all(
        item.endswith(",readonly") for item in argv if item.startswith("type=bind,")
    )
    assert "SCLIB_APS_PRIVATE_DATABASE_URL" in argv and not any(
        "postgresql://" in item for item in argv
    )
    assert not any(item in {"--privileged", "--network=host", "-p"} for item in argv)


def test_local_observation_pointer_is_atomic_without_importing_frozen_ingestion(
    tmp_path, monkeypatch
):
    import builtins

    (tmp_path / "reports").mkdir()
    (tmp_path / "state/campaign").mkdir(parents=True)
    reference = transport.retain(
        tmp_path, "observation-", {"synthetic": "verified private response"}
    )
    original = builtins.__import__

    def checked_import(name, *args, **kwargs):
        if name.startswith("ingestion"):
            raise AssertionError(
                "The API parent must not load frozen ingestion helpers"
            )
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", checked_import)
    transport.publish_reference(tmp_path, reference)
    pointer = tmp_path / "state/campaign/private-native-transport-current.json"
    assert json.loads(pointer.read_bytes()) == reference
    assert pointer.stat().st_mode & 0o777 == 0o600
    assert not list(pointer.parent.glob(".native-current-*"))


def request(plan, capsule, mode, backup=None):
    return dict(
        mode=mode,
        catalogue_plan=plan,
        catalogue_plan_sha256=digest(plan),
        source_capsule=capsule,
        source_capsule_sha256=digest(capsule),
        target=plan["observed_target"],
        backup=backup,
    )


async def schema_head(factory, head):
    import sqlalchemy as sa

    async with factory() as db, db.begin():
        await db.execute(
            sa.text(
                "CREATE TABLE IF NOT EXISTS alembic_version (version_num varchar(50) PRIMARY KEY)"
            )
        )
        await db.execute(sa.text("DELETE FROM alembic_version"))
        await db.execute(
            sa.text("INSERT INTO alembic_version VALUES (:head)"), {"head": head}
        )


def test_owned_worker_verification_is_readonly_and_has_no_catalogue_or_claim_creation(
    isolated, inputs, tmp_path
):
    async def scenario(factory):
        verified, plan, raw = await seed(factory, inputs, tmp_path)
        result = await worker.execute(
            factory, request(plan, build(verified, plan, raw), "verify")
        )
        assert (
            result["database_writes"] == 0 and result["source_verification_completed"]
        )
        assert (
            not result["actual_catalogue_bindings_created"]
            and not result["canonical_rows_created"]
        )
        assert (
            not result["commit_attempted"]
            and not result["durable_pending_rows_possible"]
        )

    run_case(isolated, scenario)


@pytest.mark.parametrize("mode", ["dry-run", "write-pending"])
def test_owned_worker_holds_unmigrated_schema_before_native_writes(
    isolated, inputs, tmp_path, mode
):
    async def scenario(factory):
        verified, plan, raw = await seed(factory, inputs, tmp_path)
        await schema_head(factory, "0118_google_search")
        with pytest.raises(ValueError, match="reviewed_final_schema_required"):
            await worker.execute(
                factory, request(plan, build(verified, plan, raw), mode)
            )
        assert not worker.COMMIT_ATTEMPTED and not worker.COMMITTED

    run_case(isolated, scenario)


def test_owned_worker_commit_is_followed_by_new_session_full_readback(
    isolated, inputs, tmp_path
):
    async def scenario(factory):
        verified, plan, raw = await seed(factory, inputs, tmp_path)
        await schema_head(factory, "0119_materials_figure_source")
        backup = backup_database(isolated, tmp_path, plan["observed_target"])
        result = await worker.execute(
            factory,
            request(plan, build(verified, plan, raw), "write-pending", backup),
            backup_root=tmp_path,
        )
        assert (
            result["outer_transaction_committed"]
            and result["new_session_readback_verified"]
        )
        assert result["commit_attempted"] and result["durable_pending_rows_possible"]
        assert (
            not result["scientific_acceptance"]
            and not result["public_release_authorized"]
        )

    run_case(isolated, scenario)


def test_postcommit_readback_failure_is_unknown_and_cannot_claim_rollback_or_retry(
    isolated, inputs, tmp_path, monkeypatch
):
    async def scenario(factory):
        verified, plan, raw = await seed(factory, inputs, tmp_path)
        await schema_head(factory, "0119_materials_figure_source")
        backup = backup_database(isolated, tmp_path, plan["observed_target"])
        original = intake.readback_rows
        calls = []

        async def changed(*args):
            calls.append(True)
            if len(calls) == 2:
                raise ValueError("Synthetic postcommit readback failure")
            return await original(*args)

        monkeypatch.setattr(intake, "readback_rows", changed)
        with pytest.raises(ValueError, match="postcommit readback failure") as error:
            await worker.execute(
                factory,
                request(plan, build(verified, plan, raw), "write-pending", backup),
                backup_root=tmp_path,
            )
        held = worker.held_result(error.value)
        assert held["commit_attempted"] and held["acknowledged_commit"]
        assert (
            held["database_outcome"] == "unknown_requires_readback"
            and not held["automatic_retry_allowed"]
        )
        assert held["reason"] is None

    run_case(isolated, scenario)
