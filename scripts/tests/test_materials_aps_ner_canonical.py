"""Synthetic APS row/SQL contracts; PostgreSQL only through private test services."""

import asyncio
from copy import deepcopy
from datetime import date
import hashlib
import os
from pathlib import Path
import sys
from uuid import uuid4

import pytest

SITE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SITE / "scripts"), str(SITE / "api"), str(SITE / "ingestion")]
import materials_aps_ner_projection as projection  # noqa: E402
import materials_aps_ner_canonical as writer  # noqa: E402
from ingestion.materials_ner import core_tc  # noqa: E402
from ingestion.materials_ner.sources import parse_local  # noqa: E402
from services.source_registry import provenance_sha256 as digest  # noqa: E402


def _anchors(graph, blocks):
    found = {}
    for group in ("samples", "states", "protocols", "results"):
        for obj in graph[group]:
            for ev in obj["evidence"]:
                block = blocks[ev["block_id"]]
                assert block.text[ev["start_char"] : ev["end_char"]] == ev["quote"]
                span = dict(
                    block_id=block.id,
                    locator=block.locator,
                    block_sha256=block.sha256,
                    start_char=ev["start_char"],
                    end_char=ev["end_char"],
                    quote=ev["quote"],
                )
                found[digest(span)] = span
    return found


@pytest.fixture
def native(tmp_path):
    text = "MgB2 has an onset Tc of 37 K. Magnetization was measured on a bulk sample."
    path = tmp_path / "synthetic.txt"
    path.write_text(text)
    doi = "10.1103/synthetic-writer-test"
    bundle = parse_local(
        path,
        work_id="aps:" + doi,
        title="Synthetic SQL fixture",
        source_uri="local:synthetic",
        processing_permission="allowed",
    )
    block = bundle.blocks[0]
    scope = dict(
        passages=[
            dict(
                block_id=block.id, start_char=0, end_char=len(block.text), role="target"
            )
        ]
    )
    views = core_tc.reading_view(bundle, scope)
    fact = dict(
        material_as_written="MgB2",
        sample_context=None,
        sample_form="bulk",
        substrate_raw=None,
        tc=dict(
            status="reported",
            raw="37 K",
            relation="exact",
            value=37.0,
            lower=None,
            upper=None,
            unit="K",
            approximate=False,
            uncertainty=None,
        ),
        tc_criterion="onset",
        criterion_raw="onset",
        measurement_method="magnetization",
        method_raw="Magnetization",
        pressure_regime="unknown",
        pressure=None,
        pressure_statement=None,
        measurement_context_raw=None,
        origin="measured",
        evidence=[dict(passage_id="p1", quote=views[0]["text"])],
        limitations=[],
    )
    compiled = core_tc.compile_fact(
        core_tc.Fact.model_validate(fact), 0, views, bundle, []
    )
    graph = compiled["graph"]
    row = dict(
        assertion_key=digest("synthetic assertion"),
        review_row_id=digest("synthetic review"),
        quality_status="accepted",
        source_class="aps",
        doi=doi,
        capture_id=digest("capture"),
        bag_sha256=digest("bag"),
        member_path="data/synthetic.xml",
        member_sha256=hashlib.sha256(text.encode()).hexdigest(),
        provider_revision=None,
        version_status="unresolved",
        representation="xml",
        bundle_sha256=digest(bundle.model_dump()),
        job_id=digest("job"),
        candidate_sha256=digest(compiled),
        graph=graph,
        evidence=_anchors(graph, {b.id: b for b in bundle.blocks}),
    )
    verified = dict(
        staging_sha256=digest("staging"),
        staging_path=str(tmp_path / "staging.json"),
        staging_bytes_sha256=digest("staging bytes"),
        staging=dict(
            handoff_sha256=digest("handoff"),
            review_sheet_sha256=digest("sheet"),
            review_decisions_sha256=digest("decisions"),
            evaluation_sha256=digest("evaluation"),
        ),
        rows=[
            dict(
                native=row,
                captured_at="2026-12-05T00:01:02+00:00",
                original_member=dict(
                    path=row["member_path"],
                    sha256=row["member_sha256"],
                    bytes=len(text.encode()),
                    kind="xml",
                ),
                images=[],
            )
        ],
    )

    def pin(key):
        return dict(id=key, row_sha256="0" * 64)

    binding = dict(
        purpose="pending_candidates",
        paper=pin("aps:" + doi),
        work=pin(str(uuid4())),
        paper_work_map=pin("aps:" + doi),
        snapshot=pin(str(uuid4())),
        samples={
            row["assertion_key"]: dict(
                material=pin("MgB2-fixture"),
                basis="explicit_source_scoped_catalogue_assignment",
                source_sample_id=graph["samples"][0]["id"],
                graph_sha256=digest(graph),
            )
        },
    )
    return verified, binding, {row["assertion_key"]: "prose"}


def test_source_native_plan_has_no_fake_revision_approval_or_ambient(native):
    verified, b, kinds = native
    original = deepcopy(native)
    plan = projection.prepare_rows(verified, b, kinds)
    assert native == original
    (claim,) = plan["rows"]["material_claims"]
    assert claim["value_kelvin"] == 37 and claim["paper_id"].startswith("aps:10.1103/")
    assert claim["validity_status"] == "pending" and claim["magnetic_field_t"] is None
    assert (
        plan["rows"]["material_states"][0]["conditions"]["pressure"]["regime"]
        == "unknown"
    )
    assert all(x["review_status"] == "pending" for x in plan["rows"]["research_events"])
    (revision,) = plan["source_registry"]["source_revisions"]
    assert (
        revision["provider_revision"] is None
        and revision["version_status"] == "unresolved"
    )
    assert (
        revision["source_version_public_at"] is None
        and revision["availability_status"] == "unknown"
    )
    assert (
        plan["source_registry"]["source_captures"][0]["captured_at"]
        == "2026-12-05T00:01:02+00:00"
    )
    assert all(
        x["binding_status"] == "pending"
        for x in plan["source_registry"]["claim_source_occurrences"]
    )
    assert not plan["scientific_acceptance"] and not plan["published"]
    assert projection.prepare_rows(*native) == plan


@pytest.mark.parametrize(
    "case",
    [
        "wrong_paper",
        "held",
        "fake_version",
        "unbound_material",
        "changed_graph",
        "figure_downgrade",
        "cited",
    ],
)
def test_unqualified_or_conflicting_sources_are_rejected(native, case):
    v, b, k = deepcopy(native)
    row = v["rows"][0]["native"]
    if case == "wrong_paper":
        b["paper"]["id"] = "arxiv:0000.00001"
    if case == "held":
        row["quality_status"] = "quarantined"
    if case == "fake_version":
        row["provider_revision"] = "v1"
    if case == "unbound_material":
        b["samples"][row["assertion_key"]]["basis"] = "same_formula"
    if case == "changed_graph":
        row["graph"]["results"][0]["quantity"]["value"] = 999
    if case == "figure_downgrade":
        row["figure_scope_qualification"] = {"unverified": "not a registered figure"}
    if case == "cited":
        row["graph"]["results"][0]["source_role"] = "cited"
    with pytest.raises(ValueError):
        projection.prepare_rows(v, b, k)


def test_missing_or_rehashed_staging_cannot_enter_public_prepare(native, tmp_path):
    v, b, k = native
    request = dict(
        staging_sha256="0" * 64,
        assertion_keys=[v["rows"][0]["native"]["assertion_key"]],
        bindings=b,
        source_kinds=k,
        target={},
    )
    with pytest.raises((ValueError, FileNotFoundError)):
        projection.prepare(tmp_path, request)


@pytest.fixture(scope="module")
def isolated():
    if not os.environ.get("SCLIB_TEST_CAPABILITY"):
        pytest.skip(
            "Use scripts/run_disposable_tests.py for real PostgreSQL writer tests"
        )
    from test_safety import validate_test_environment, verify_postgres_identity

    capability = validate_test_environment()
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool
    from sqlalchemy.engine import make_url
    from sqlalchemy import text
    from models.db import Base

    url = make_url(capability.database_url).set(drivername="postgresql+asyncpg")

    async def schema(create):
        validate_test_environment(database_url=capability.database_url)
        engine = create_async_engine(url, poolclass=NullPool)
        try:
            async with engine.begin() as db:
                await db.run_sync(verify_postgres_identity, capability)
                await db.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto"))
                await db.run_sync(
                    Base.metadata.create_all if create else Base.metadata.drop_all
                )
        finally:
            await engine.dispose()

    asyncio.run(schema(True))
    yield url
    asyncio.run(schema(False))


async def seeded(db, native):
    import sqlalchemy as sa
    from models.db import Base

    v, b, k = deepcopy(native)
    material = "fixture-" + uuid4().hex
    work, snapshot = uuid4(), uuid4()
    # Each test uses a different DOI/paper while retaining the same synthetic source.
    doi = "10.1103/" + uuid4().hex
    v["rows"][0]["native"]["doi"] = doi
    v["rows"][0]["native"]["graph"]["work_id"] = "aps:" + doi
    v["rows"][0]["native"]["capture_id"] = digest(["capture", doi])
    v["rows"][0]["native"]["bag_sha256"] = digest(["bag", doi])
    v["staging_sha256"] = digest(["stage", doi])
    values = dict(
        works=dict(
            id=work,
            canonical_title="Synthetic APS writer fixture",
            canonical_doi=doi,
            publication_status="active",
        ),
        source_snapshots=dict(
            id=snapshot,
            dataset_version="synthetic-aps-writer",
            schema_version="test",
            status="building",
        ),
        materials=dict(id=material, formula="MgB2", formula_normalized="MgB2"),
        papers=dict(
            id="aps:" + doi,
            source="aps",
            id_scheme="doi",
            external_id=doi,
            doi=doi,
            title="Synthetic APS writer fixture",
            authors=[],
            abstract="Synthetic fixture,not a research finding.",
            date_published=date(2026, 1, 1),
        ),
        paper_work_map=dict(
            paper_id="aps:" + doi,
            work_id=work,
            relation_type="published_version",
            review_status="accepted",
            match_method="exact_doi",
        ),
    )
    for name in ("works", "source_snapshots", "materials", "papers", "paper_work_map"):
        await db.execute(sa.insert(Base.metadata.tables[name]).values(**values[name]))
    for table, field, key, value in [
        ("works", "work", "id", work),
        ("source_snapshots", "snapshot", "id", snapshot),
        ("papers", "paper", "id", "aps:" + doi),
        ("paper_work_map", "paper_work_map", "paper_id", "aps:" + doi),
    ]:
        t = Base.metadata.tables[table]
        row = dict(
            (await db.execute(sa.select(t).where(t.c[key] == value))).mappings().one()
        )
        b[field] = dict(id=str(value), row_sha256=digest(row))
    t = Base.metadata.tables["materials"]
    row = dict(
        (await db.execute(sa.select(t).where(t.c.id == material))).mappings().one()
    )
    assignment = b["samples"][v["rows"][0]["native"]["assertion_key"]]
    assignment.update(
        material=dict(id=material, row_sha256=digest(row)),
        graph_sha256=digest(v["rows"][0]["native"]["graph"]),
    )
    request = dict(
        staging_sha256=v["staging_sha256"],
        assertion_keys=[v["rows"][0]["native"]["assertion_key"]],
        bindings=b,
        source_kinds=k,
        target=await writer.target_identity(db),
    )
    return v, request


def run_case(url, scenario):
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
    from sqlalchemy.pool import NullPool

    async def run():
        engine = create_async_engine(
            url, poolclass=NullPool, isolation_level="SERIALIZABLE"
        )
        session = async_sessionmaker(engine, expire_on_commit=False)
        try:
            await scenario(session)
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_postgres_writer_rejects_read_committed_before_source_replay(
    isolated, monkeypatch
):
    def unexpected_prepare(*args):
        raise AssertionError("Source replay must follow the isolation check")

    monkeypatch.setattr(writer, "prepare", unexpected_prepare)

    async def scenario(factory):
        async with factory() as db:
            await db.connection(
                execution_options={"isolation_level": "READ COMMITTED"}
            )
            with pytest.raises(ValueError, match="serializable_required"):
                await writer.apply(
                    db,
                    None,
                    {"target": {"identity_sha256": "a" * 64, "schema_sha256": "b" * 64}},
                    dry_run=False,
                )

    run_case(isolated, scenario)


def test_postgres_commit_then_replay_adds_zero_and_registry_remains_unresolved(
    isolated, native, monkeypatch
):
    import sqlalchemy as sa

    async def scenario(factory):
        async with factory() as db, db.begin():
            v, request = await seeded(db, native)
            monkeypatch.setattr(
                writer,
                "prepare",
                lambda root, req: projection.prepare_rows(
                    v, req["bindings"], req["source_kinds"]
                ),
            )
            first = await writer.apply(db, None, request, dry_run=False)
            assert (
                first["inserted"] > 0 and first["outer_transaction_committed"] is False
            )
        # A new session after real outer commit; no rollback-only idempotence claim.
        async with factory() as db, db.begin():
            second = await writer.apply(db, None, request, dry_run=False)
            assert (
                second.get("inserted", 0) == 0
                and second["verified_existing"] == first["inserted"]
            )
            assert second["registry"]["inserted"] == 0
            assert second["readback"] == first["readback"]
            revisions = (
                await db.execute(
                    sa.text(
                        "SELECT provider_revision,version_status,availability_status FROM source_revisions"
                    )
                )
            ).all()
            assert revisions and all(
                r == (None, "unresolved", "unknown") for r in revisions
            )

    run_case(isolated, scenario)


def test_postgres_dry_run_and_middle_failure_leave_no_partial_rows(
    isolated, native, monkeypatch
):
    import sqlalchemy as sa
    from models.db import Base

    async def scenario(factory):
        async with factory() as db, db.begin():
            v, request = await seeded(db, native)
            monkeypatch.setattr(
                writer,
                "prepare",
                lambda root, req: projection.prepare_rows(
                    v, req["bindings"], req["source_kinds"]
                ),
            )
            before = await db.scalar(
                sa.select(sa.func.count()).select_from(
                    Base.metadata.tables["material_claims"]
                )
            )
            await writer.apply(db, None, request)
            assert (
                await db.scalar(
                    sa.select(sa.func.count()).select_from(
                        Base.metadata.tables["material_claims"]
                    )
                )
                == before
            )
            original = writer._put

            async def fail(db, name, row):
                if name == "material_claims":
                    raise ValueError("injected middle failure")
                return await original(db, name, row)

            monkeypatch.setattr(writer, "_put", fail)
            with pytest.raises(ValueError, match="middle failure"):
                await writer.apply(db, None, request, dry_run=False)
            assert (
                await db.scalar(
                    sa.select(sa.func.count()).select_from(
                        Base.metadata.tables["material_claims"]
                    )
                )
                == before
            )
            # Earlier artifacts/sample/state/event rows must also have rolled back.
            event_ids = [
                x["event_id"]
                for x in projection.prepare_rows(
                    v, request["bindings"], request["source_kinds"]
                )["results"]
            ]
            assert (
                await db.execute(
                    sa.select(Base.metadata.tables["research_events"]).where(
                        Base.metadata.tables["research_events"].c.id.in_(
                            [__import__("uuid").UUID(x) for x in event_ids]
                        )
                    )
                )
            ).first() is None

    run_case(isolated, scenario)


@pytest.mark.parametrize("case", ["target", "catalogue", "work_mapping"])
def test_postgres_preflight_or_identity_change_writes_nothing(
    isolated, native, monkeypatch, case
):
    import sqlalchemy as sa
    from models.db import Base

    async def scenario(factory):
        async with factory() as db, db.begin():
            v, request = await seeded(db, native)
            monkeypatch.setattr(
                writer,
                "prepare",
                lambda root, req: projection.prepare_rows(
                    v, req["bindings"], req["source_kinds"]
                ),
            )
            if case == "target":
                request["target"]["schema_sha256"] = "0" * 64
            if case == "catalogue":
                request["bindings"]["paper"]["row_sha256"] = "0" * 64
            if case == "work_mapping":
                t = Base.metadata.tables["paper_work_map"]
                await db.execute(
                    t.update()
                    .where(t.c.paper_id == request["bindings"]["paper"]["id"])
                    .values(review_status="rejected")
                )
            before = await db.scalar(
                sa.select(sa.func.count()).select_from(
                    Base.metadata.tables["material_claims"]
                )
            )
            with pytest.raises(ValueError):
                await writer.apply(db, None, request, dry_run=False)
            assert (
                await db.scalar(
                    sa.select(sa.func.count()).select_from(
                        Base.metadata.tables["material_claims"]
                    )
                )
                == before
            )

    run_case(isolated, scenario)


def test_postgres_real_retained_ta_figure_uses_pdf_occurrences_and_keeps_qualifications(
    isolated,
):
    """Real private source slice, synthetic target catalogue, no production import."""
    import sqlalchemy as sa
    from models.db import Base
    from services.materials_evidence import evidence_locations

    root = SITE.parent / "runtime/materials-aps-ner-v1"
    pin = "25bb8bec085bf74f3178e97012ce564252af09055f837c59f0f087713807e62f"
    if not (root / "imports/canonical-staging" / f"{pin}.json").is_file():
        pytest.skip("Requires the explicitly retained real APS source fixture")

    async def scenario(factory):
        cache_before = {
            str(x.relative_to(root)) for x in (root / "objects/bagit").rglob("*.zip")
        }
        ledger_before = hashlib.sha256(
            (root / "ner/campaign/budget.sqlite3").read_bytes()
        ).hexdigest()
        verified = projection.verify_staging(root, pin)
        assert len(verified["rows"]) == 2
        assert verified["source_verifier"]["frozen_release_sha256"] == (
            "7d1caa6610ccd0b396633c588d87ce508f4e6099136b4956c54baef1fd9fb531"
        )
        (doi,) = {x["native"]["doi"] for x in verified["rows"]}
        work, snapshot = uuid4(), uuid4()
        async with factory() as db, db.begin():
            await db.execute(
                sa.insert(Base.metadata.tables["works"]).values(
                    id=work,
                    canonical_title="Disposable fixture for retained APS source",
                    canonical_doi=doi,
                    publication_status="active",
                )
            )
            await db.execute(
                sa.insert(Base.metadata.tables["source_snapshots"]).values(
                    id=snapshot,
                    dataset_version="synthetic-target-real-aps-source",
                    schema_version="test",
                    status="building",
                )
            )
            await db.execute(
                sa.insert(Base.metadata.tables["papers"]).values(
                    id="aps:" + doi,
                    source="aps",
                    id_scheme="doi",
                    external_id=doi,
                    doi=doi,
                    title="Disposable source identity fixture",
                    authors=[],
                    abstract="Synthetic catalogue fixture.",
                )
            )
            await db.execute(
                sa.insert(Base.metadata.tables["paper_work_map"]).values(
                    paper_id="aps:" + doi,
                    work_id=work,
                    relation_type="published_version",
                    review_status="accepted",
                    match_method="exact_doi",
                )
            )
            bindings = {"purpose": "pending_candidates", "samples": {}}
            for name, field, key, value in [
                ("works", "work", "id", work),
                ("source_snapshots", "snapshot", "id", snapshot),
                ("papers", "paper", "id", "aps:" + doi),
                ("paper_work_map", "paper_work_map", "paper_id", "aps:" + doi),
            ]:
                table = Base.metadata.tables[name]
                row = dict(
                    (await db.execute(sa.select(table).where(table.c[key] == value)))
                    .mappings()
                    .one()
                )
                bindings[field] = dict(id=str(value), row_sha256=digest(row))
            for index, item in enumerate(verified["rows"]):
                native = item["native"]
                material = "synthetic-device-" + str(index) + "-" + uuid4().hex
                sample = native["graph"]["samples"][0]
                table = Base.metadata.tables["materials"]
                await db.execute(
                    sa.insert(table).values(
                        id=material,
                        formula=sample["formula_raw"],
                        formula_normalized=sample["formula_raw"],
                    )
                )
                row = dict(
                    (await db.execute(sa.select(table).where(table.c.id == material)))
                    .mappings()
                    .one()
                )
                bindings["samples"][native["assertion_key"]] = dict(
                    material=dict(id=material, row_sha256=digest(row)),
                    basis="explicit_source_scoped_catalogue_assignment",
                    source_sample_id=sample["id"],
                    graph_sha256=digest(native["graph"]),
                )
            request = dict(
                staging_sha256=pin,
                assertion_keys=list(bindings["samples"]),
                bindings=bindings,
                source_kinds={key: "figure" for key in bindings["samples"]},
                target=await writer.target_identity(db),
            )
            first = await writer.apply(db, root, request, dry_run=False)
            assert len(first["readback"]["material_claims"]) == 2
            for claim in first["readback"]["material_claims"]:
                assert claim["value_kelvin"] == 3.8 and claim["source_kind"] == "figure"
                assert (
                    claim["magnetic_field_t"] is None and claim["pressure_gpa"] is None
                )
                original = next(
                    x["native"]
                    for x in verified["rows"]
                    if x["native"]["assertion_key"]
                    == claim["extraction_metadata"]["aps_native_origin"][
                        "assertion_key"
                    ]
                )
                assert (
                    claim["extraction_metadata"]["figure_scope_qualification"]
                    == original["figure_scope_qualification"]
                )
                locators = [
                    x["locator"]
                    for x in first["readback"]["event_evidence"]
                    if x["event_id"] == claim["event_id"]
                ]
                views = evidence_locations({**claim, "paper_source": "aps"}, locators)
                figures = [x for x in views if x.evidence_kind == "figure"]
                assert len(figures) == 2 and all(
                    x.quote_sha256 is None for x in figures
                )
                assert {x.image_role for x in figures} == {"full_page", "detail"}
                witnesses = (
                    await db.execute(
                        sa.text("""SELECT c.representation,c.bytes_sha256,o.locator
                    FROM claim_source_occurrences o JOIN source_captures c ON c.id=o.capture_id
                    WHERE o.claim_id=:id"""),
                        {"id": __import__("uuid").UUID(claim["id"])},
                    )
                ).all()
                assert len(witnesses) == 1 and witnesses[0][0] == "pdf"
                assert (
                    witnesses[0][1]
                    == original["figure_scope_qualification"]["original_pdf_member"][
                        "sha256"
                    ]
                )
                assert witnesses[0][2] == dict(figure="Figure1(b)", page=2)
        async with factory() as db, db.begin():
            second = await writer.apply(db, root, request, dry_run=False)
            assert (
                second.get("inserted", 0) == 0
                and second["readback"] == first["readback"]
            )
            assert second["registry"]["inserted"] == 0
        assert {
            str(x.relative_to(root)) for x in (root / "objects/bagit").rglob("*.zip")
        } == cache_before
        assert (
            hashlib.sha256(
                (root / "ner/campaign/budget.sqlite3").read_bytes()
            ).hexdigest()
            == ledger_before
        )

    run_case(isolated, scenario)


def test_postgres_inspect_target_requires_fresh_readonly_transaction(isolated):
    async def scenario(factory):
        async with factory() as db:
            pin = await writer.inspect_target(db)
            assert set(pin) == {"identity_sha256", "schema_sha256"}
            assert all(len(x) == 64 for x in pin.values())
            assert not db.in_transaction()
            async with db.begin():
                with pytest.raises(ValueError, match="fresh_readonly"):
                    await writer.inspect_target(db)

    run_case(isolated, scenario)
