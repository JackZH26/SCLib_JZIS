"""Fresh-source private capsules and atomic catalogue/native owned SQL tests."""

import base64
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys
from uuid import uuid4

import pytest

SITE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SITE / x) for x in ("scripts", "api", "ingestion")]
import materials_aps_native_intake as intake  # noqa:E402
import materials_aps_source_capsule as source_capsule  # noqa:E402
import materials_aps_ner_canonical as writer  # noqa:E402
import materials_aps_catalogue_review as review  # noqa:E402
import materials_ner_tc_export as exporter  # noqa:E402
from services.source_registry import provenance_sha256 as digest  # noqa:E402
from test_materials_aps_catalogue_proposal import inputs as inputs, native as native  # noqa:E402,F401
from test_materials_aps_catalogue_registration import assessed, backup_database  # noqa:E402
from test_materials_aps_ner_canonical import isolated as isolated, run_case  # noqa:E402,F401

MANIFEST = base64.b64decode(
    (SITE / "scripts/tests/fixtures/aps-frozen-source-manifest.b64")
    .read_bytes()
    .strip(),
    validate=True,
)
ROW_AUDIT_MANIFEST = base64.b64decode(
    (SITE / "scripts/tests/fixtures/aps-row-audit-source-manifest.b64")
    .read_bytes()
    .strip(),
    validate=True,
)
PRESSURE_MANIFEST = base64.b64decode(
    (SITE / "scripts/tests/fixtures/aps-pressure-overlay-source-manifest.b64")
    .read_bytes()
    .strip(),
    validate=True,
)
AROUND_MANIFEST = base64.b64decode(
    (SITE / "scripts/tests/fixtures/aps-around-overlay-source-manifest.b64")
    .read_bytes()
    .strip(),
    validate=True,
)
LANIGA_MANIFEST = base64.b64decode(
    (SITE / "scripts/tests/fixtures/aps-laniga-context-source-manifest.b64")
    .read_bytes()
    .strip(),
    validate=True,
)


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


PARTIAL_MANIFEST = base64.b64decode(
    (SITE / "scripts/tests/fixtures/aps-partial-verifier-source-manifest.b64")
    .read_bytes()
    .strip(),
    validate=True,
)
WN_MANIFEST = base64.b64decode(
    (SITE / "scripts/tests/fixtures/aps-wn-overlay-source-manifest.b64")
    .read_bytes()
    .strip(),
    validate=True,
)
WN_REVIEWED_MANIFEST = base64.b64decode(
    (SITE / "scripts/tests/fixtures/aps-wn-reviewed-source-manifest.b64")
    .read_bytes()
    .strip(),
    validate=True,
)


def complete_verified(value, batch, tmp_path, manifest=MANIFEST):
    value = deepcopy(value)
    stage = dict(
        value["staging"],
        schema="aps-private-canonical-staging/1",
        access="restricted",
        canonical_database_committed=False,
        published=False,
        batch_id=batch,
        rows=[item["native"] for item in value["rows"]],
    )
    raw = canonical(stage)
    path = tmp_path / (digest(stage) + ".json")
    path.write_bytes(raw)
    imported_name, imported_sha = next(iter(json.loads(manifest)["files"].items()))
    value.update(
        staging=stage,
        staging_sha256=digest(stage),
        staging_bytes_sha256=hashlib.sha256(raw).hexdigest(),
        staging_path=str(path),
        imported_source_files={imported_name: imported_sha},
        source_verifier=dict(
            frozen_release_sha256=hashlib.sha256(manifest).hexdigest(),
            worker_sha256=source_capsule.WORKER,
        ),
    )
    return value, raw


def build(verified, plan, raw, completed=None, manifest=MANIFEST):
    kinds = {item["native"]["assertion_key"]: "prose" for item in verified["rows"]}
    return source_capsule.build(
        verified,
        plan,
        kinds,
        manifest,
        raw,
        completed or datetime.now(timezone.utc).isoformat(),
    )


@pytest.fixture(
    params=[
        MANIFEST,
        ROW_AUDIT_MANIFEST,
        PRESSURE_MANIFEST,
        AROUND_MANIFEST,
        LANIGA_MANIFEST,
        PARTIAL_MANIFEST,
        WN_MANIFEST,
        WN_REVIEWED_MANIFEST,
    ],
    ids=[
        "original-runtime",
        "row-audit-runtime",
        "pressure-overlay-runtime",
        "around-overlay-runtime",
        "laniga-context-runtime",
        "partial-verifier-runtime",
        "wn-overlay-runtime",
        "wn-reviewed-runtime",
    ],
)
def capsule_inputs(native, tmp_path, request):
    verified, raw = complete_verified(native[0], "b" * 64, tmp_path, request.param)
    row = verified["rows"][0]["native"]
    plan = dict(
        source=dict(
            doi=row["doi"],
            staging_sha256=verified["staging_sha256"],
            original_capture_id=row["capture_id"],
            bag_sha256=row["bag_sha256"],
        ),
        source_sample_assignments=[
            dict(assertion_key=row["assertion_key"], graph_sha256=digest(row["graph"]))
        ],
    )
    capsule = build(verified, plan, raw, manifest=request.param)
    return capsule, plan


def test_capsule_is_bounded_dated_software_and_exact_staging_evidence(capsule_inputs):
    capsule, plan = capsule_inputs
    original = deepcopy(capsule)
    verified = source_capsule.validate(
        capsule, digest(capsule), plan, datetime.now(timezone.utc)
    )
    assert verified == capsule["verified"] and capsule == original
    assert (
        hashlib.sha256(base64.b64decode(capsule["manifest_base64"])).hexdigest()
        in source_capsule.RELEASE_WORKERS
    )
    assert "api_key" not in capsule and "database_url" not in capsule


@pytest.mark.parametrize(
    "case",
    [
        "pin",
        "plan",
        "stale",
        "future",
        "manifest",
        "worker",
        "imported",
        "raw_stage",
        "native_graph",
        "kind",
        "member",
        "naive_capture",
        "duplicate",
        "supported_release_mismatch",
    ],
)
def test_rehashed_capsule_cannot_expand_or_replace_the_source_scope(
    capsule_inputs, case
):
    capsule, plan = deepcopy(capsule_inputs)
    pin = digest(capsule)
    row = capsule["verified"]["rows"][0]
    if case == "pin":
        pin = "0" * 64
    elif case == "plan":
        plan["source"]["doi"] = "10.1103/different"
    elif case in {"stale", "future"}:
        delta = timedelta(hours=-1) if case == "stale" else timedelta(hours=1)
        capsule["completed_at"] = (datetime.now(timezone.utc) + delta).isoformat()
    elif case == "manifest":
        capsule["manifest_base64"] = base64.b64encode(b"{}").decode()
    elif case == "worker":
        capsule["verified"]["source_verifier"]["worker_sha256"] = "0" * 64
    elif case == "imported":
        capsule["verified"]["imported_source_files"] = {"made-up.py": "0" * 64}
    elif case == "raw_stage":
        capsule["staging_bytes_base64"] = base64.b64encode(b"{}").decode()
    elif case == "native_graph":
        row["native"]["graph"]["work_id"] = "aps:10.1103/other"
    elif case == "kind":
        capsule["source_kinds"][row["native"]["assertion_key"]] = "figure"
    elif case == "member":
        row["original_member"]["sha256"] = "0" * 64
    elif case == "naive_capture":
        row["captured_at"] = "2026-12-06T12:00:00"
    elif case == "duplicate":
        capsule["verified"]["rows"].append(deepcopy(row))
    else:
        other = (
            ROW_AUDIT_MANIFEST
            if capsule["verified"]["source_verifier"]["frozen_release_sha256"]
            == source_capsule.RELEASE
            else MANIFEST
        )
        capsule["manifest_base64"] = base64.b64encode(other).decode()
    if case != "pin":
        pin = digest(capsule)
    with pytest.raises((ValueError, KeyError)):
        source_capsule.validate(capsule, pin, plan, datetime.now(timezone.utc))


def test_public_prepare_always_calls_frozen_source_worker_before_loading_artifacts(
    tmp_path, monkeypatch
):
    import aps_ner_verified_source

    calls = []

    def unavailable(root, pin):
        calls.append((root, pin))
        raise RuntimeError("Synthetic source worker stop")

    monkeypatch.setattr(aps_ner_verified_source, "verify_staging", unavailable)
    for _ in range(2):
        with pytest.raises(RuntimeError, match="Synthetic source worker stop"):
            source_capsule.prepare(
                tmp_path, {"source": {"staging_sha256": "a" * 64}}, {}
            )
    assert len(calls) == 2


def test_native_capsule_trusts_only_the_eight_explicit_runtime_worker_pairs():
    assert source_capsule.RELEASE_WORKERS == {
        hashlib.sha256(MANIFEST).hexdigest(): source_capsule.WORKER,
        hashlib.sha256(ROW_AUDIT_MANIFEST).hexdigest(): source_capsule.WORKER,
        hashlib.sha256(PRESSURE_MANIFEST).hexdigest(): source_capsule.WORKER,
        hashlib.sha256(AROUND_MANIFEST).hexdigest(): source_capsule.WORKER,
        hashlib.sha256(LANIGA_MANIFEST).hexdigest(): source_capsule.WORKER,
        hashlib.sha256(PARTIAL_MANIFEST).hexdigest(): source_capsule.WORKER,
        hashlib.sha256(WN_MANIFEST).hexdigest(): source_capsule.WORKER,
        hashlib.sha256(WN_REVIEWED_MANIFEST).hexdigest(): source_capsule.WORKER,
    }
    assert hashlib.sha256(MANIFEST).hexdigest() == source_capsule.RELEASE


async def seed(factory, inputs, tmp_path):
    import sqlalchemy as sa
    from models.db import Base

    verified, metadata, source, observation = deepcopy(inputs)
    doi = "10.1103/" + uuid4().hex
    row = verified["rows"][0]["native"]
    row["doi"] = doi
    row["capture_id"] = digest(["synthetic capture", doi])
    row["bag_sha256"] = digest(["synthetic bag", doi])
    row["graph"]["work_id"] = "aps:" + doi
    metadata["identifiers"]["doi"] = doi
    verified, raw = complete_verified(verified, source["manifest_sha256"], tmp_path)
    source.update(
        doi=doi,
        staging_sha256=verified["staging_sha256"],
        metadata_data_sha256=digest(metadata),
        original_capture_id=row["capture_id"],
        bag_sha256=row["bag_sha256"],
    )
    observation["source_relation"].update(
        doi=doi,
        staging_sha256=verified["staging_sha256"],
        original_capture_id=row["capture_id"],
    )
    async with factory() as db, db.begin():
        table = Base.metadata.tables["papers"]
        await db.execute(
            sa.insert(table).values(
                id="aps:" + doi,
                source="aps",
                id_scheme="doi",
                doi=doi,
                external_id=doi,
                title=metadata["title"]["value"],
                authors=[],
                abstract="Synthetic isolated composite intake test",
                status="published",
            )
        )
        paper = dict(
            (await db.execute(sa.select(table).where(table.c.id == "aps:" + doi)))
            .mappings()
            .one()
        )
        observation["papers"] = [
            dict(
                id=paper["id"],
                source="aps",
                id_scheme="doi",
                doi=doi,
                external_id=doi,
                paper_status="published",
                row_sha256=digest(paper),
            )
        ]
        observation["fingerprint"] = await writer.target_identity(db)
    proposal, assessment = assessed((verified, metadata, source, observation))
    plan = review.registration_plan(proposal, assessment, digest(assessment))
    return verified, plan, raw


def test_owned_postgres_composite_commits_then_new_fresh_capsule_replays_zero_and_exports_nothing(
    isolated, inputs, tmp_path
):
    async def scenario(factory):
        verified, plan, raw = await seed(factory, inputs, tmp_path)
        backup = backup_database(isolated, tmp_path, plan["observed_target"])
        receipts, pins = [], []
        for _ in range(2):
            capsule = build(verified, plan, raw)
            pins.append(digest(capsule))
            async with factory() as db, db.begin():
                receipt = await intake.apply(
                    db,
                    plan,
                    digest(plan),
                    capsule,
                    digest(capsule),
                    plan["observed_target"],
                    dry_run=False,
                    backup_root=tmp_path,
                    backup=backup,
                )
                assert (
                    not receipt["outer_transaction_committed"]
                    and not receipt["scientific_acceptance"]
                )
                receipts.append(receipt)
        assert pins[0] != pins[1]
        assert (
            receipts[0]["catalogue_inserted"] == 5
            and receipts[0]["native_inserted"] > 0
        )
        assert all(
            receipts[1][field] == 0
            for field in ("catalogue_inserted", "native_inserted", "registry_inserted")
        )
        assert (
            receipts[0]["canonical"]["readback"] == receipts[1]["canonical"]["readback"]
        )
        assert (
            receipts[0]["canonical_plan_sha256"] == receipts[1]["canonical_plan_sha256"]
        )
        assert receipts[0]["readback"] == receipts[1]["readback"]
        async with factory() as db:
            committed = await intake.readback_rows(db, receipts[0]["readback"])
            assert digest(committed) == receipts[0]["readback_sha256"]
            assert all(
                row["binding_status"] == "pending"
                for row in committed["claim_source_occurrences"]
            )
        claim = receipts[0]["canonical"]["readback"]["material_claims"][0]
        assert claim["validity_status"] == "pending" and claim["value_kelvin"] == 37
        assert (
            claim["magnetic_field_t"] is None
            and "production_admission" not in claim["extraction_metadata"]
        )
        report, _ = await exporter.export(
            isolated.render_as_string(hide_password=False), tmp_path / "public-export"
        )
        assert report["rows"] == 0

    run_case(isolated, scenario)


@pytest.mark.parametrize(
    "case", ["dry_run", "middle_failure", "missing_backup", "expired_capsule"]
)
def test_owned_postgres_composite_rolls_back_catalogue_and_all_native_rows(
    isolated, inputs, tmp_path, monkeypatch, case
):
    import sqlalchemy as sa
    from models.db import Base

    async def scenario(factory):
        verified, plan, raw = await seed(factory, inputs, tmp_path)
        backup = backup_database(isolated, tmp_path, plan["observed_target"])
        capsule = build(verified, plan, raw)
        if case == "expired_capsule":
            capsule["completed_at"] = (
                datetime.now(timezone.utc) - timedelta(hours=1)
            ).isoformat()
        elif case == "middle_failure":
            original = writer._put

            async def fail(db, name, row):
                if name == "material_claims":
                    raise ValueError("Synthetic native middle failure")
                return await original(db, name, row)

            monkeypatch.setattr(writer, "_put", fail)
        tables = (
            "works",
            "materials",
            "source_snapshots",
            "paper_work_map",
            *writer.TABLES,
            "source_revisions",
            "source_captures",
            "claim_source_occurrences",
        )
        async with factory() as db, db.begin():
            before = {
                name: await db.scalar(
                    sa.select(sa.func.count()).select_from(Base.metadata.tables[name])
                )
                for name in tables
            }
            if case == "dry_run":
                result = await intake.apply(
                    db,
                    plan,
                    digest(plan),
                    capsule,
                    digest(capsule),
                    plan["observed_target"],
                    backup_root=tmp_path,
                    backup=backup,
                )
                assert result["dry_run"] and result["native_inserted"] > 0
            else:
                with pytest.raises(ValueError):
                    await intake.apply(
                        db,
                        plan,
                        digest(plan),
                        capsule,
                        digest(capsule),
                        plan["observed_target"],
                        dry_run=False,
                        backup_root=tmp_path,
                        backup=None if case == "missing_backup" else backup,
                    )
            after = {
                name: await db.scalar(
                    sa.select(sa.func.count()).select_from(Base.metadata.tables[name])
                )
                for name in tables
            }
            assert before == after
        # Explicitly commit the caller even after a failed/dry inner operation;
        # row absence must not depend on closing an uncommitted test session.
        async with factory() as db:
            for name in tables:
                assert (
                    await db.scalar(
                        sa.select(sa.func.count()).select_from(
                            Base.metadata.tables[name]
                        )
                    )
                    == before[name]
                )

    run_case(isolated, scenario)
