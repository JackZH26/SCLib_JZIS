"""Trusted private composite: reviewed catalogue and native pending NER rows.

No public API, model call or outer commit. A fresh Mac source capsule arrives
only through authenticated administrative transport, with an explicit hash pin.
Actual catalogue bindings are read inside this transaction before computing
canonical rows. Every mode requires a genuine target-bound retained backup.
"""

from datetime import timezone
from uuid import UUID

import sqlalchemy as sa

import materials_aps_catalogue_registration as catalogue
import materials_aps_ner_canonical as canonical
from materials_aps_ner_projection import prepare_rows
from materials_aps_source_capsule import validate
from models.db import Base
from services.source_registry import (
    provenance_sha256 as digest,
    _json,
    normalize_source_provenance_bundle,
)


def require(ok, reason):
    if not ok:
        raise ValueError("aps_native_intake_" + reason)


async def readback_rows(db, expected):
    """Full row comparison, also usable in a new session after outer commit."""
    readback = {}
    for name, rows in expected.items():
        table = Base.metadata.tables[name]
        key = "paper_id" if name == "paper_work_map" else "id"
        readback[name] = []
        for row in rows:
            value = (
                UUID(str(row[key]))
                if isinstance(table.c[key].type, sa.Uuid)
                else row[key]
            )
            actual = dict(
                (await db.execute(sa.select(table).where(table.c[key] == value)))
                .mappings()
                .one()
            )
            require(
                all(_json(actual[k]) == _json(v) for k, v in row.items()),
                "full_row_readback_changed:" + name,
            )
            readback[name].append(_json(actual))
    return readback


async def apply(
    db,
    catalogue_plan,
    catalogue_plan_sha256,
    capsule,
    capsule_sha256,
    target,
    *,
    dry_run=True,
    backup_root=None,
    backup=None,
):
    require(
        type(dry_run) is bool
        and db.in_transaction()
        and not db.new
        and not db.dirty
        and not db.deleted,
        "clean_explicit_outer_transaction_required",
    )
    require(
        digest(catalogue_plan) == catalogue_plan_sha256
        and target == catalogue_plan["observed_target"],
        "pinned_catalogue_and_target_required",
    )
    require(
        (await db.execute(sa.text("SHOW transaction_isolation"))).scalar_one()
        == "serializable",
        "serializable_required",
    )
    now = (
        (await db.execute(sa.text("SELECT clock_timestamp()")))
        .scalar_one()
        .astimezone(timezone.utc)
    )
    verified = validate(capsule, capsule_sha256, catalogue_plan, now)
    # Inner helpers retain their rows until this composite savepoint decides
    # rollback or release. A dry-run still makes temporary SQL writes, so it
    # has the same genuine-backup requirement as a pending write.
    savepoint = await db.begin_nested()
    try:
        registered = await catalogue.apply(
            db,
            catalogue_plan,
            catalogue_plan_sha256,
            target,
            dry_run=False,
            backup_root=backup_root,
            backup=backup,
        )
        plan = prepare_rows(
            verified, registered["pending_writer_bindings"], capsule["source_kinds"]
        )
        result = await canonical._apply_prepared_plan(db, plan, target, dry_run=False)
        result_pin = digest(plan)
        require(result["plan_sha256"] == result_pin, "canonical_readback_plan_changed")
        expected = {name: list(rows) for name, rows in registered["readback"].items()}
        for name, rows in result["readback"].items():
            expected.setdefault(name, []).extend(rows)
        expected.update(normalize_source_provenance_bundle(plan["source_registry"]))
        expected["papers"] = registered["readback"].get("papers", [
            {"id": registered["pending_writer_bindings"]["paper"]["id"]}
        ])
        full_readback = await readback_rows(db, expected)
        require(
            digest(full_readback["papers"][0])
            == registered["pending_writer_bindings"]["paper"]["row_sha256"],
            "paper_anchor_readback_changed",
        )
        receipt = dict(
            schema="aps-native-pending-intake-receipt/1",
            catalogue_plan_sha256=catalogue_plan_sha256,
            source_capsule_sha256=capsule_sha256,
            canonical_plan_sha256=result_pin,
            dry_run=dry_run,
            catalogue=registered,
            canonical=result,
            catalogue_inserted=registered["inserted"],
            native_inserted=result.get("inserted", 0),
            registry_inserted=result["registry"]["inserted"],
            readback=full_readback,
            readback_sha256=digest(full_readback),
            readback_transient_until_outer_commit=True,
            source_verification_kind="fresh_frozen_mac_child_via_authenticated_private_transport",
            caller_must_commit_outer_transaction=True,
            outer_transaction_committed=False,
            scientific_acceptance=False,
            ml_training_eligible=False,
            public_release_authorized=False,
        )
        if "mainline_source_verification_receipt" in verified:
            from copy import deepcopy

            receipt["mainline_source_verification"] = deepcopy(
                verified["mainline_source_verification_receipt"]
            )
        if dry_run:
            await savepoint.rollback()
        else:
            await savepoint.commit()
        return receipt
    except BaseException:
        if savepoint.is_active:
            await savepoint.rollback()
        raise
