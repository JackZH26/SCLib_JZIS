"""Bounded pending-only APS SQL intake with pinned target and full row readback.

No production CLI, catalogue creation, scientific approval or commit of the
caller's outer transaction. prepare() always verifies the real native handoff.
"""

from collections import Counter
import json
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from materials_aps_ner_projection import VERSION, TABLES, prepare, require
from models.db import Base
from services.source_registry import (
    import_source_provenance_bundle,
    provenance_sha256 as digest,
    _json,
)

CATALOGUE_TABLES = (
    "papers",
    "works",
    "paper_work_map",
    "source_snapshots",
    "materials",
)
REGISTRY_TABLES = ("source_revisions", "source_captures", "claim_source_occurrences")
TARGET_TABLES = (*CATALOGUE_TABLES, *TABLES, *REGISTRY_TABLES)


async def target_identity(db):
    """Private target fingerprint, not a DSN and never part of a public export."""
    identity = dict(
        (
            await db.execute(
                sa.text("""SELECT current_database() AS database_name,
        (SELECT oid::text FROM pg_database WHERE datname=current_database()) AS database_oid,
        current_user AS role_name,inet_server_addr()::text AS server_address,
        inet_server_port() AS server_port,current_setting('server_version_num') AS server_version,
        current_setting('search_path') AS search_path,
        system_identifier::text AS cluster_identifier,pg_postmaster_start_time() AS server_started_at
        FROM pg_control_system()""")
            )
        )
        .mappings()
        .one()
    )
    params = {"names": list(TARGET_TABLES)}
    columns = (
        (
            await db.execute(
                sa.text("""SELECT c.relname,a.attname,format_type(a.atttypid,a.atttypmod) AS data_type,
        a.attnotnull,pg_get_expr(d.adbin,d.adrelid) AS default_value,c.relrowsecurity
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped
        LEFT JOIN pg_attrdef d ON d.adrelid=c.oid AND d.adnum=a.attnum
        WHERE n.nspname='public' AND c.relname=ANY(CAST(:names AS text[]))
        ORDER BY c.relname,a.attnum"""),
                params,
            )
        )
        .mappings()
        .all()
    )
    require(
        {x["relname"] for x in columns} == set(TARGET_TABLES), "target_tables_missing"
    )
    constraints = (
        (
            await db.execute(
                sa.text("""SELECT c.relname,k.conname,pg_get_constraintdef(k.oid,true) AS definition
        FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='public' AND c.relname=ANY(CAST(:names AS text[])) ORDER BY c.relname,k.conname"""),
                params,
            )
        )
        .mappings()
        .all()
    )
    indexes = (
        (
            await db.execute(
                sa.text("""SELECT tablename,indexname,indexdef FROM pg_indexes
        WHERE schemaname='public' AND tablename=ANY(CAST(:names AS text[])) ORDER BY tablename,indexname"""),
                params,
            )
        )
        .mappings()
        .all()
    )
    triggers = (
        (
            await db.execute(
                sa.text("""SELECT c.relname,t.tgname,pg_get_triggerdef(t.oid,true) AS definition
        FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='public' AND NOT t.tgisinternal AND c.relname=ANY(CAST(:names AS text[]))
        ORDER BY c.relname,t.tgname"""),
                params,
            )
        )
        .mappings()
        .all()
    )
    functions = (
        (
            await db.execute(
                sa.text("""SELECT p.oid::regprocedure::text AS name,pg_get_functiondef(p.oid) AS definition
        FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='public'
        AND p.prokind='f' AND left(p.proname,6)='sclib_' ORDER BY p.oid::regprocedure::text""")
            )
        )
        .mappings()
        .all()
    )
    schema = {
        k: [dict(x) for x in v]
        for k, v in [
            ("columns", columns),
            ("constraints", constraints),
            ("indexes", indexes),
            ("triggers", triggers),
            ("functions", functions),
        ]
    }
    return {"identity_sha256": digest(identity), "schema_sha256": digest(schema)}


async def inspect_target(db):
    require(not db.in_transaction(), "fresh_readonly_preflight_session_required")
    async with db.begin():
        await db.execute(
            sa.text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        )
        require(
            (await db.execute(sa.text("SHOW transaction_read_only"))).scalar_one()
            == "on",
            "readonly_preflight_required",
        )
        return await target_identity(db)


async def _catalogue(db, plan):
    b = plan["bindings"]
    selected = {}
    anchors = [
        (key, "id", b[field])
        for key, field in [
            ("papers", "paper"),
            ("works", "work"),
            ("source_snapshots", "snapshot"),
        ]
    ]
    anchors += [("paper_work_map", "paper_id", b["paper_work_map"])]
    anchors += [("materials", "id", x["material"]) for x in b["samples"].values()]
    for name, key, anchor in anchors:
        table = Base.metadata.tables[name]
        value = (
            UUID(anchor["id"])
            if isinstance(table.c[key].type, sa.Uuid)
            else anchor["id"]
        )
        actual = (
            (
                await db.execute(
                    sa.select(table)
                    .where(table.c[key] == value)
                    .with_for_update(read=True)
                )
            )
            .mappings()
            .one_or_none()
        )
        require(
            actual is not None and digest(dict(actual)) == anchor["row_sha256"],
            "catalogue_binding_changed:" + name,
        )
        selected.setdefault(name, []).append(actual)
    paper, work, mapping, snapshot = (
        selected[x][0]
        for x in ("papers", "works", "paper_work_map", "source_snapshots")
    )
    (doi,) = plan["source_dois"]
    require(
        paper["source"] == "aps"
        and paper["id_scheme"] == "doi"
        and paper["id"].lower() == "aps:" + doi
        and paper["doi"]
        and paper["doi"].lower() == doi
        and (not paper["external_id"] or paper["external_id"].lower() == doi),
        "aps_paper_identity_conflict",
    )
    require(
        str(mapping["work_id"]) == str(work["id"])
        and mapping["review_status"] == "accepted"
        and mapping["relation_type"] in {"published_version", "canonical_version"}
        and (not work["canonical_doi"] or work["canonical_doi"].lower() == doi),
        "accepted_aps_work_binding_required",
    )
    require(
        paper["status"] not in {"retracted", "withdrawn", "refuted"}
        and work["publication_status"] in {"active", "corrected"},
        "inactive_or_unknown_source_work",
    )
    from services.source_lifecycle import (
        resolve_paper_lifecycle,
        resolve_work_lifecycle,
    )
    from services.source_lifecycle_status import lifecycle_review_required

    paper_lifecycle = (await resolve_paper_lifecycle(db, [paper["id"]])).get(
        paper["id"]
    )
    work_lifecycle = (await resolve_work_lifecycle(db, [str(work["id"])])).get(
        str(work["id"])
    )
    require(
        paper_lifecycle is not None
        and work_lifecycle is not None
        and not lifecycle_review_required(paper_lifecycle)
        and not lifecycle_review_required(work_lifecycle),
        "source_lifecycle_review_hold",
    )
    require(snapshot["status"] == "building", "private_building_snapshot_required")


async def _put(db, name, values):
    table = Base.metadata.tables[name]
    typed = {
        k: UUID(v) if v is not None and isinstance(table.c[k].type, sa.Uuid) else v
        for k, v in values.items()
    }
    inserted = (
        await db.execute(
            insert(table)
            .values(**typed)
            .on_conflict_do_nothing(index_elements=["id"])
            .returning(table.c.id)
        )
    ).scalar_one_or_none() is not None
    actual = dict(
        (
            await db.execute(
                sa.select(table)
                .where(table.c.id == typed["id"])
                .with_for_update(read=True)
            )
        )
        .mappings()
        .one()
    )
    derived = {
        "material_states": {"context_sha256", "pressure_status", "temperature_role"},
        "sample_compositions": {"record_sha256"},
        "research_protocols": {"record_sha256"},
    }.get(name, set())
    require(
        all(
            _json(actual[k]) == _json(v) for k, v in values.items() if k not in derived
        ),
        "insert_or_verify_mismatch:" + name,
    )
    if name in {"sample_compositions", "research_protocols"}:
        expected = (
            await db.execute(
                sa.text(
                    "SELECT public.sclib_scientific_adjudication_record_hash_v1(CAST(:row AS jsonb))"
                ),
                {"row": json.dumps(_json(actual))},
            )
        ).scalar_one()
        require(expected == actual["record_sha256"], "stored_context_checksum_mismatch")
    if name == "material_states":
        expected = (
            await db.execute(
                sa.text("""SELECT public.sclib_scientific_adjudication_text_hash_v1(
            public.sclib_scientific_adjudication_canonical_v1(jsonb_build_object(
                'material_id',s.material_id,'sample_id',s.sample_id,'resolution',s.resolution,
                'version',s.condition_schema_version,'conditions',s.conditions,'source_artifact_id',s.source_artifact_id)))
            FROM material_states s WHERE id=:id"""),
                {"id": actual["id"]},
            )
        ).scalar_one()
        require(expected == actual["context_sha256"], "stored_state_checksum_mismatch")
    return inserted, _json(actual)


async def apply(db, root, request, *, dry_run=True):
    """Atomic savepoint; a successful write still needs the caller's outer commit."""
    require(
        type(dry_run) is bool and db.in_transaction(),
        "explicit_outer_transaction_required",
    )
    require(
        set(request["target"]) == {"identity_sha256", "schema_sha256"},
        "pinned_target_preflight_required",
    )
    require(
        (await db.execute(sa.text("SHOW transaction_isolation"))).scalar_one()
        == "serializable",
        "serializable_required",
    )
    plan = prepare(root, request)
    transaction = await db.begin_nested()
    try:
        # Match catalogue/source-governance lock order before the APS lock.
        for name in ("research_integrity", "research_publication", "source_lifecycle"):
            await db.execute(sa.text(f"SELECT public.sclib_{name}_lock_v1()"))
        await db.execute(sa.text("SELECT pg_advisory_xact_lock(1002402)"))
        # Static identifiers only. Stabilize the schema before comparing the
        # frozen fingerprint and acquiring the exact existing catalogue rows.
        await db.execute(
            sa.text(
                "LOCK TABLE "
                + ",".join("public." + x for x in TARGET_TABLES)
                + " IN ROW SHARE MODE"
            )
        )
        require(
            await target_identity(db) == request["target"],
            "target_identity_or_schema_changed",
        )
        await _catalogue(db, plan)
        counts = Counter()
        readback = {}
        for name in TABLES:
            readback[name] = []
            for row in plan["rows"][name]:
                inserted, actual = await _put(db, name, row)
                counts["inserted" if inserted else "verified_existing"] += 1
                readback[name].append(actual)
        registry = await import_source_provenance_bundle(
            db, plan["source_registry"], dry_run=False
        )
        # Validate the real stored locators,not only the pre-insert projection.
        from services.materials_evidence import evidence_locations

        for claim in readback["material_claims"]:
            locators = [
                x["locator"]
                for x in readback["event_evidence"]
                if x["event_id"] == claim["event_id"]
            ]
            evidence_locations({**claim, "paper_source": "aps"}, locators)
        report = dict(
            version=VERSION,
            plan_sha256=digest(plan),
            dry_run=dry_run,
            caller_must_commit_outer_transaction=True,
            outer_transaction_committed=False,
            **counts,
            readback=readback,
            registry=registry,
            results=plan["results"],
            scientific_acceptance=False,
            ml_training_eligible=False,
            published=False,
        )
        if dry_run:
            await transaction.rollback()
        else:
            await transaction.commit()
        return report
    except BaseException:
        if transaction.is_active:
            await transaction.rollback()
        raise
