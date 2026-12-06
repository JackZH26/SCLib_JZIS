"""Authored catalogue review and owned SQL backup/commit/replay boundaries."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import shutil
import subprocess
import sys
from uuid import uuid4

import pytest

SITE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SITE / p) for p in ("scripts", "api", "ingestion")]
import materials_aps_catalogue_review as review  # noqa:E402
import materials_aps_catalogue_registration as registration  # noqa:E402
import materials_aps_ner_canonical as writer  # noqa:E402
import materials_aps_ner_projection as canonical  # noqa:E402
import materials_ner_tc_export as exporter  # noqa:E402
from services.source_registry import provenance_sha256 as digest  # noqa:E402
from test_materials_aps_catalogue_proposal import (  # noqa:E402,F401
    inputs as inputs,
    native as native,
    project,
)
from test_materials_aps_ner_canonical import isolated as isolated, run_case  # noqa:E402,F401


def assessment_inputs(source_inputs):
    proposal = project(source_inputs)
    now = datetime.now(timezone.utc)
    doi = proposal["source"]["doi"]
    title = proposal["proposed_rows"]["works"][0]["canonical_title"]
    captured = (now - timedelta(minutes=1)).isoformat()
    api = dict(
        doi=doi,
        records=[
            dict(
                service="crossref",
                http_status=200,
                metadata_projection=dict(
                    DOI=doi,
                    type="journal-article",
                    publisher="American Physical Society (APS)",
                    title=[title],
                    published={"date-parts": [[2025, 8, 11]]},
                    relation={},
                    **{"update-policy": "https://doi.org/10.1103/crossmark-policy"},
                ),
            )
        ],
    )
    page = dict(
        doi=doi,
        records=[
            dict(
                service="crossmark_status",
                http_status=200,
                url="https://crossmark.crossref.org/dialog-content?doi="
                + doi
                + "&domain=pdf",
                preview_truncated=False,
                sha256="a" * 64,
                completed_at=captured,
                visible_text_preview="\n".join(
                    [
                        "Document is current",
                        "https://doi.org/" + doi,
                        title,
                        "Published Online: 2025-08-11",
                        "https://doi.org/10.1103/crossmark-policy",
                    ]
                ),
            )
        ],
    )
    witness = dict(
        schema="aps-catalogue-registered-status-witness/1",
        catalogue_proposal=dict(report_sha256="b" * 64),
        doi=doi,
        crossmark_registered_signal="document_current",
        identity_accepted=False,
        work_publication_status_assigned=False,
        raw_crossmark_html_sha256="a" * 64,
    )
    return (
        proposal,
        witness,
        api,
        page,
        dict(
            proposal_report_sha256="b" * 64,
            witness_sha256=digest(witness),
            author=dict(
                name="Synthetic test administrator",
                kind="ai_assisted_administrative_review",
            ),
            decisions=deepcopy(review.DECISIONS),
            reviewed_at=now.isoformat(),
        ),
    )


def assessed(source_inputs):
    proposal, witness, api, page, arguments = assessment_inputs(source_inputs)
    return proposal, review.assess(proposal, witness, api, page, **arguments)


def test_admin_assessment_is_dated_source_identity_without_science_or_specimen_approval(
    inputs,
):
    proposal, assessment = assessed(inputs)
    original = deepcopy(proposal)
    plan = review.registration_plan(proposal, assessment, digest(assessment))
    assert (
        proposal == original
        and proposal["proposed_rows"]["works"][0]["publication_status"] == "unknown"
    )
    assert plan["rows"]["works"][0]["publication_status"] == "active"
    assert plan["rows"]["paper_work_map"][0]["review_status"] == "accepted"
    assert plan["rows"]["works"][0]["canonical_arxiv_id"] is None
    assert plan["rows"]["materials"][0]["status"] == "pending_review"
    assert plan["rows"]["materials"][0]["records"] == []
    assert plan["rows"]["evidence_artifacts"][0]["access"] == "restricted"
    assert (
        not assessment["scientific_acceptance"]
        and not assessment["independent_expert_review"]
    )
    assert (
        not assessment["cross_source_work_merge_accepted"]
        and not assessment["public_release_authorized"]
    )
    assert assessment["lifecycle"]["local_negative_holds_override"] is True
    assert (
        assessment["sample_assignments"][0]["physical_specimen_identity"]
        == "unresolved"
    )


@pytest.mark.parametrize(
    "case",
    [
        "missing_current",
        "wrong_doi",
        "wrong_title",
        "wrong_date",
        "updated",
        "stale",
        "future",
        "truncated",
        "pretend_expert",
        "unrequested_decision",
        "changed_material",
    ],
)
def test_registry_omissions_or_changed_facts_cannot_become_accepted_catalogue_review(
    inputs, case
):
    proposal, witness, api, page, arguments = assessment_inputs(inputs)
    if case == "missing_current":
        page["records"][0]["visible_text_preview"] = page["records"][0][
            "visible_text_preview"
        ].replace("Document is current", "No record found")
    elif case == "wrong_doi":
        api["records"][0]["metadata_projection"]["DOI"] = "10.1103/another-paper"
    elif case == "wrong_title":
        api["records"][0]["metadata_projection"]["title"] = ["Another work"]
    elif case == "wrong_date":
        api["records"][0]["metadata_projection"]["published"]["date-parts"] = [
            [2026, 1, 1]
        ]
    elif case == "updated":
        api["records"][0]["metadata_projection"]["update-to"] = [
            dict(type="retraction")
        ]
    elif case in {"stale", "future"}:
        page["records"][0]["completed_at"] = (
            datetime.now(timezone.utc) + timedelta(days=-2 if case == "stale" else 2)
        ).isoformat()
    elif case == "truncated":
        page["records"][0]["preview_truncated"] = True
    elif case == "pretend_expert":
        arguments["author"]["kind"] = "independent_expert"
    elif case == "unrequested_decision":
        arguments["decisions"]["identity"] = "model_ner_correct"
    else:
        proposal["proposed_rows"]["materials"][0]["formula"] = "FeSe"
    with pytest.raises(ValueError):
        review.assess(proposal, witness, api, page, **arguments)


async def seed_paper(factory, inputs):
    import sqlalchemy as sa
    from models.db import Base

    data = deepcopy(inputs)
    verified, metadata, source, observation = data
    doi = "10.1103/" + uuid4().hex
    native_row = verified["rows"][0]["native"]
    native_row["doi"] = doi
    native_row["graph"]["work_id"] = "aps:" + doi
    metadata["identifiers"]["doi"] = doi
    source.update(doi=doi, metadata_data_sha256=digest(metadata))
    observation["source_relation"]["doi"] = doi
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
                abstract="Synthetic owned catalogue test",
                status="published",
            )
        )
        row = dict(
            (await db.execute(sa.select(table).where(table.c.id == "aps:" + doi)))
            .mappings()
            .one()
        )
        observation["papers"] = [
            dict(
                id=row["id"],
                source="aps",
                id_scheme="doi",
                doi=doi,
                external_id=doi,
                paper_status="published",
                row_sha256=digest(row),
            )
        ]
        observation["fingerprint"] = await writer.target_identity(db)
    proposal, assessment = assessed(data)
    return (
        verified,
        proposal,
        review.registration_plan(proposal, assessment, digest(assessment)),
    )


def backup_database(url, root, target):
    # The isolated fixture has already authenticated the owned services. These
    # local client calls never receive production DSNs or passwords in argv.
    from test_safety import validate_test_environment

    validate_test_environment()
    folder = root / "backups"
    folder.mkdir(parents=True)
    archive, listing = folder / "before.dump", folder / "before.list"
    bins = SITE.parent / "runtime/postgresql-16.15/bin"
    dump = (
        str(bins / "pg_dump")
        if (bins / "pg_dump").is_file()
        else shutil.which("pg_dump")
    )
    restore = (
        str(bins / "pg_restore")
        if (bins / "pg_restore").is_file()
        else shutil.which("pg_restore")
    )
    assert dump and restore
    env = {
        k: v for k, v in os.environ.items() if k in {"PATH", "HOME", "LANG", "TMPDIR"}
    }
    env.update(
        PGHOST=url.host,
        PGPORT=str(url.port),
        PGUSER=url.username,
        PGPASSWORD=url.password,
        PGDATABASE=url.database,
    )
    result = subprocess.run(
        [dump, "--format=custom", "--compress=1", "--file", str(archive)],
        env=env,
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == 0
    result = subprocess.run(
        [restore, "--list", str(archive)], env=env, capture_output=True, timeout=30
    )
    assert result.returncode == 0
    listing.write_bytes(result.stdout)
    archive.chmod(0o600)
    listing.chmod(0o600)
    return dict(
        schema="aps-catalogue-pg-backup/1",
        target=target,
        created_at=datetime.now(timezone.utc).isoformat(),
        archive_path=str(archive),
        archive_sha256=registration.stream_sha(archive),
        archive_list_path=str(listing),
        archive_list_sha256=registration.stream_sha(listing),
        archive_readable=True,
    )


def test_postgres_real_backup_registration_commit_native_pending_intake_and_zero_insert_replay(
    isolated, inputs, monkeypatch, tmp_path
):
    import sqlalchemy as sa
    from models.db import Base
    from uuid import UUID

    async def scenario(factory):
        verified, proposal, plan = await seed_paper(factory, inputs)
        target = plan["observed_target"]
        backup = backup_database(isolated, tmp_path, target)
        saved = deepcopy(plan)
        monkeypatch.setattr(
            writer,
            "prepare",
            lambda root, request: canonical.prepare_rows(
                verified, request["bindings"], request["source_kinds"]
            ),
        )
        receipts = []
        for _ in range(2):
            async with factory() as db:
                await db.connection(
                    execution_options={"isolation_level": "SERIALIZABLE"}
                )
                result = await registration.apply(
                    db,
                    plan,
                    digest(plan),
                    target,
                    dry_run=False,
                    backup_root=tmp_path,
                    backup=backup,
                )
                key = verified["rows"][0]["native"]["assertion_key"]
                intake = await writer.apply(
                    db,
                    None,
                    dict(
                        staging_sha256=verified["staging_sha256"],
                        assertion_keys=[key],
                        bindings=result["pending_writer_bindings"],
                        source_kinds={key: "prose"},
                        target=target,
                    ),
                    dry_run=False,
                )
                await db.commit()
                receipts.append((result, intake))
        assert plan == saved
        assert receipts[0][0]["inserted"] == 5 and receipts[1][0]["inserted"] == 0
        assert receipts[1][1].get("inserted", 0) == 0
        assert (
            receipts[0][0]["pending_writer_bindings"]
            == receipts[1][0]["pending_writer_bindings"]
        )
        for _, intake in receipts:
            claim = intake["readback"]["material_claims"][0]
            assert (
                claim["validity_status"] == "pending"
                and "production_admission" not in claim["extraction_metadata"]
            )
            assert claim["value_kelvin"] == 37 and claim["magnetic_field_t"] is None
        async with factory() as db:
            occurrences = Base.metadata.tables["claim_source_occurrences"]
            states = (
                (
                    await db.execute(
                        sa.select(occurrences.c.binding_status).where(
                            occurrences.c.work_id
                            == UUID(plan["rows"]["works"][0]["id"])
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert states and set(states) == {"pending"}
        report, _ = await exporter.export(
            isolated.render_as_string(hide_password=False),
            tmp_path / "public-export-check",
        )
        assert report["rows"] == 0

    run_case(isolated, scenario)


@pytest.mark.parametrize(
    "case",
    [
        "dry_run",
        "no_backup",
        "changed_backup",
        "changed_target",
        "local_hold",
        "conflicting_material",
    ],
)
def test_postgres_catalogue_rejections_leave_no_partial_registration(
    isolated, inputs, monkeypatch, tmp_path, case
):
    import sqlalchemy as sa
    from models.db import Base

    async def scenario(factory):
        _, _, plan = await seed_paper(factory, inputs)
        target = deepcopy(plan["observed_target"])
        backup = (
            backup_database(isolated, tmp_path, target) if case != "no_backup" else None
        )
        if case == "changed_backup":
            with Path(backup["archive_path"]).open("ab") as stream:
                stream.write(b"changed")
        if case == "changed_target":
            target["identity_sha256"] = "0" * 64
        if case == "local_hold":

            async def held(db, ids):
                return {
                    ids[0]: dict(
                        status="published",
                        lifecycle_review_required=True,
                        lifecycle_revision="0" * 64,
                    )
                }

            monkeypatch.setattr(registration, "resolve_paper_lifecycle", held)
        async with factory() as db:
            await db.connection(execution_options={"isolation_level": "SERIALIZABLE"})
            if case == "conflicting_material":
                row = plan["rows"]["materials"][0]
                await db.execute(
                    sa.insert(Base.metadata.tables["materials"]).values(
                        id=row["id"], formula="FeSe", formula_normalized="FeSe"
                    )
                )
            if case == "dry_run":
                result = await registration.apply(db, plan, digest(plan), target)
                assert result["dry_run"] is True and result["inserted"] == 5
            else:
                with pytest.raises(ValueError):
                    await registration.apply(
                        db,
                        plan,
                        digest(plan),
                        target,
                        dry_run=False,
                        backup_root=tmp_path,
                        backup=backup,
                    )
            for name in (
                "works",
                "paper_work_map",
                "source_snapshots",
                "evidence_artifacts",
            ):
                table = Base.metadata.tables[name]
                key = "paper_id" if name == "paper_work_map" else "id"
                identifier = plan["rows"][name][0][key]
                if isinstance(table.c[key].type, sa.Uuid):
                    from uuid import UUID

                    identifier = UUID(identifier)
                assert (
                    await db.execute(
                        sa.select(sa.func.count())
                        .select_from(table)
                        .where(table.c[key] == identifier)
                    )
                ).scalar_one() == 0
            await db.rollback()

    run_case(isolated, scenario)
