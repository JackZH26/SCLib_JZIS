"""Private, read-only catalogue preflight inside the deployed API container.

The host strips the private backup connection context before returning a result
over SSH. There is no SQL mutation, source request, model call or registration.
"""

from datetime import timezone
import json
import os
import re
import socket
import sys
from uuid import UUID

import sqlalchemy as sa

from materials_aps_catalogue_review import instant, registration_plan, verify_candidate_context, paper_anchor_link_matches
from materials_aps_ner_target import target_identity
from models.db import Base, get_session_factory
from services.source_lifecycle import resolve_paper_lifecycle, resolve_work_lifecycle
from services.source_lifecycle_status import lifecycle_review_required
from services.source_registry import _json, provenance_sha256 as digest

TABLES = (
    "evidence_artifacts",
    "works",
    "materials",
    "source_snapshots",
    "paper_work_map",
)
BINDING_SQL = """SELECT system_identifier::text AS cluster_identifier,
 (SELECT oid::text FROM pg_database WHERE datname=current_database()) AS database_oid,
 current_database() AS database_name,current_setting('server_version_num') AS server_version,
 current_setting('port')::integer AS server_port FROM pg_control_system()"""


def require(ok, reason):
    if not ok:
        raise ValueError("aps_vps_admin_" + reason)


def safe_preflight_error(error):
    """Return bounded guard codes or fixed categories, never private details."""
    try:
        reason = str(error)
    except Exception:
        reason = ""
    if re.fullmatch(r"aps_vps_admin_[a-z0-9_:]{1,160}", reason):
        return reason
    if re.fullmatch(r"aps_(?:catalogue_review|canonical)_[a-z0-9_:]{1,120}", reason):
        return "aps_vps_admin_checked_guard:" + reason
    kind = type(error).__name__
    if kind not in {
        "ValueError", "TypeError", "KeyError", "RuntimeError", "AttributeError",
        "NameError", "AssertionError", "ProgrammingError", "OperationalError",
        "IntegrityError", "InvalidRequestError", "StatementError", "DBAPIError",
        "TimeoutError", "ConnectionError", "PermissionError",
    }:
        kind = "Unclassified"
    code = "aps_vps_admin_private_exception:" + kind.lower()
    if isinstance(error, sa.exc.DBAPIError):
        try:
            state = getattr(error.orig, "sqlstate", None)
        except Exception:
            state = None
        if isinstance(state, str) and state in {
            "42P01", "42703", "42883", "42501", "40001", "40P01", "25006", "22P02",
        }:
            code += ":" + state.lower()
    return code


async def preflight(db, plan, pin, target):
    require(
        db.in_transaction()
        and (await db.execute(sa.text("SHOW transaction_read_only"))).scalar_one()
        == "on",
        "readonly_transaction_required",
    )
    require(
        digest(plan) == pin
        and plan
        == registration_plan(
            plan["source_proposal"], plan["assessment"], plan["assessment_sha256"]
        )
        and set(target) == {"identity_sha256", "schema_sha256"}
        and target == plan["observed_target"],
        "pinned_reviewed_plan_required",
    )
    now = (
        (await db.execute(sa.text("SELECT CURRENT_TIMESTAMP")))
        .scalar_one()
        .astimezone(timezone.utc)
    )
    require(
        instant(plan["assessment"]["lifecycle"]["source_captured_at"])
        <= now
        <= instant(plan["assessment"]["lifecycle"]["expires_at"]),
        "source_status_assessment_expired",
    )
    require(await target_identity(db) == target, "target_or_schema_changed")
    candidate_verification = await verify_candidate_context(db, plan)
    anchor = plan["existing_paper_anchor"]
    table = Base.metadata.tables["papers"]
    paper = (
        (await db.execute(sa.select(table).where(table.c.id == anchor["id"])))
        .mappings()
        .one()
    )
    require(
        digest(dict(paper)) == anchor["row_sha256"]
        and paper["source"] == "aps"
        and paper["id_scheme"] == "doi"
        and paper["doi"].lower() == plan["source"]["doi"]
        and paper["status"] == "published"
        and paper_anchor_link_matches(plan, paper),
        "paper_anchor_changed",
    )
    status = (await resolve_paper_lifecycle(db, [paper["id"]])).get(paper["id"])
    require(
        status == "published" and not lifecycle_review_required(status),
        "local_paper_hold",
    )
    work_id = plan["rows"]["works"][0]["id"]
    table = Base.metadata.tables["works"]
    conditions = [sa.func.lower(table.c.canonical_doi) == plan["source"]["doi"]]
    if plan["source"].get("arxiv_id"):
        conditions.append(table.c.canonical_arxiv_id == plan["source"]["arxiv_id"])
    candidates = (
        (await db.execute(sa.select(table.c.id).where(sa.or_(*conditions))))
        .scalars()
        .all()
    )
    require(
        all(str(value) == work_id for value in candidates), "competing_work_identity"
    )
    matches = {}
    for name in TABLES:
        matches[name] = []
        table = Base.metadata.tables[name]
        key = "paper_id" if name == "paper_work_map" else "id"
        for row in plan["rows"][name]:
            value = (
                UUID(row[key]) if isinstance(table.c[key].type, sa.Uuid) else row[key]
            )
            actual = (
                (await db.execute(sa.select(table).where(table.c[key] == value)))
                .mappings()
                .one_or_none()
            )
            if actual is not None:
                require(
                    all(_json(actual[k]) == _json(v) for k, v in row.items()),
                    "immutable_row_conflict:" + name,
                )
                matches[name].append(dict(id=row[key], row_sha256=digest(dict(actual))))
    statuses = await resolve_work_lifecycle(db, [work_id])
    if work_id in statuses:
        require(
            statuses[work_id] == "active"
            and not lifecycle_review_required(statuses[work_id]),
            "local_work_hold",
        )
    binding = dict((await db.execute(sa.text(BINDING_SQL))).mappings().one())
    result = dict(
        schema="aps-vps-catalogue-preflight/1",
        observed_at=now.isoformat(),
        plan_sha256=pin,
        target=target,
        paper_anchor=anchor,
        existing_rows=matches,
        planned_rows={name: len(plan["rows"][name]) for name in TABLES},
        backup_binding_sha256=digest(binding),
        database_size_bytes=(
            await db.execute(sa.text("SELECT pg_database_size(current_database())"))
        ).scalar_one(),
        local_negative_lifecycle_checked=True,
        read_only_transaction_verified=True,
        database_writes=0,
        target_designated_for_import=False,
        production_registration_executed=False,
        scientific_acceptance=False,
        public_release_authorized=False,
    )
    if candidate_verification is not None:
        result["unmerged_candidate_context_sha256"] = candidate_verification["context_sha256"]
        result["unmerged_paper_ids"] = candidate_verification["unmerged_paper_ids"]
    return result


async def run(request):
    require(set(request) == {"mode", "plan", "plan_sha256", "target"}, "request_shape")
    require(
        request["mode"] in {"preflight", "backup_context"}, "readonly_mode_required"
    )
    async with get_session_factory()() as db, db.begin():
        await db.execute(
            sa.text("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE READ ONLY")
        )
        await db.execute(sa.text("SET LOCAL statement_timeout='20s'"))
        public = await preflight(
            db, request["plan"], request["plan_sha256"], request["target"]
        )
        private = None
        if request["mode"] == "backup_context":
            from config import get_settings
            from sqlalchemy.engine import make_url

            url = make_url(get_settings().database_url)
            require(
                url.drivername.startswith("postgresql") and url.host,
                "postgresql_endpoint_required",
            )
            require(
                all(
                    re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", x or "")
                    for x in (url.username, url.database)
                ),
                "bounded_database_identity_required",
            )
            private = dict(
                database_name=url.database,
                user=url.username,
                password=url.password or "",
                port=url.port or 5432,
                resolved_ips=sorted(
                    {
                        item[4][0]
                        for item in socket.getaddrinfo(url.host, url.port or 5432)
                    }
                ),
            )
        return dict(public=public, private_backup=private)


if __name__ == "__main__":
    import asyncio

    try:
        os.nice(19)
        raw = sys.stdin.buffer.read(8 * 1024**2 + 1)
        require(len(raw) <= 8 * 1024**2, "request_size")
        print(json.dumps(asyncio.run(run(json.loads(raw))), ensure_ascii=False))
    except Exception as error:
        # SQL exceptions can contain connection details, parameters or source
        # metadata. Only a finite stage and exception type cross the boundary.
        print(
            json.dumps(
                dict(
                    public=dict(
                        state="preflight_held",
                        error_type=type(error).__name__,
                        database_writes=0,
                    )
                )
            )
        )
        raise SystemExit(2)
