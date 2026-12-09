"""Private read-only APS target identity, shared by SQL and VPS administration."""

import sqlalchemy as sa
from services.source_registry import provenance_sha256 as digest

TARGET_TABLES = (
    "papers",
    "works",
    "paper_work_map",
    "source_snapshots",
    "materials",
    "evidence_artifacts",
    "research_samples",
    "sample_compositions",
    "material_states",
    "research_protocols",
    "research_events",
    "material_claims",
    "event_evidence",
    "source_revisions",
    "source_captures",
    "claim_source_occurrences",
)


def require(ok, message):
    if not ok:
        raise ValueError("aps_canonical_" + message)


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
