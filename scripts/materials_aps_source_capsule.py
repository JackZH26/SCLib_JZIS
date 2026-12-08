"""Fresh Mac source envelope for an authenticated private VPS caller.

A hash is an integrity pin, not authentication. Only the direct, authorized SSH
administration transport may provide this capsule and its independently pinned
hash. No model output, public API, stored boolean or catalogue fixture is a
source-verification authority. The public prepare() always runs the frozen
source worker; it cannot load or renew a previously prepared capsule.
"""

import base64
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from services.source_registry import provenance_sha256 as digest

VERSION = "aps-fresh-private-source-capsule/1"
RELEASE = "ce799db48b3c3964458bb3bbd60ca1f04d469d953b6cd4b1b2711ab664ec0545"
WORKER = "fb24b5927c9499185b1c6a5047a909bfa6a5f033b3635ed03f5af756c05da24e"
# Keep the original identity valid; no caller-supplied release can extend this set.
RELEASE_WORKERS = {
    RELEASE: WORKER,
    "1ac1793e99d982cc6948689fcbd9607d880a59afcf243880217a6a0e873e51d9": WORKER,
    # Real source/figure/handoff and pressure replay: 470e2f4b26f8d790...b329a6.
    "d4e0643c8c446a1c28094f6f85d1a2adbb223236f7685efb281982e537b9073d": WORKER,
    # Ta/accepted VP/plain and revised clbr replay: e27d8063b94c56fc...8e41113d.
    "387017535042ce7d49afbccdb1688350caabb90ae22cdb51e9e4e788049fc939": WORKER,
    # Real Ta native figures, accepted VP/clbr and joint La/Ta: acdb0e3f...4e0d7a.
    "ef0cd5376173c3d9dac4c4df091822f20cb5c92bd61d4b07695497b6123f512c": WORKER,
    # Real native and partial-verifier source replay: f4ef0e6f...cf1c8222.
    "e59b2c7cb86fcdbc4f7242ea1e89ff5e82e8522010172e6d5bf2e8df5982f2b9": WORKER,
    # Actual native figures, VP/clbr and pending WN rejection: f7eb42fa...85add4c.
    "f8479821c5d2a6d02bed10ee6b28c2a538e6b05a12faf2896f348a3fa9274b23": WORKER,
    # Actual new worker/source and disclosed review provenance: a8bfbdb2...49f34e.
    "7298719f14335e95a8061a91547486f4280fed39f7b6e867b116599b5b019519": WORKER,
}
LIMIT = 32 * 1024**2
MAX_AGE_SECONDS = 900


def require(ok, reason):
    if not ok:
        raise ValueError("aps_source_capsule_" + reason)


def instant(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(parsed.tzinfo is not None, "timezone_required")
    return parsed.astimezone(timezone.utc)


def decode(value):
    require(isinstance(value, str) and len(value) <= LIMIT, "encoded_size")
    raw = base64.b64decode(value, validate=True)
    require(len(raw) <= 16 * 1024**2, "decoded_size")
    return raw


def validate(capsule, expected_sha256, catalogue_plan, now):
    """Validate a trusted transport pin, scope and freshness; never make SQL."""
    if (
        isinstance(capsule, dict)
        and capsule.get("schema") == "aps-private-mainline-source-capsule/1"
    ):
        from materials_aps_mainline_intake_bridge import validate_for_intake

        return validate_for_intake(capsule, expected_sha256, catalogue_plan, now)
    require(
        set(capsule)
        == {
            "schema",
            "catalogue_plan_sha256",
            "completed_at",
            "manifest_base64",
            "staging_bytes_base64",
            "verified",
            "source_kinds",
        }
        and capsule["schema"] == VERSION
        and digest(capsule) == expected_sha256
        and capsule["catalogue_plan_sha256"] == digest(catalogue_plan),
        "pinned_catalogue_scope_required",
    )
    require(
        0
        <= (now - instant(capsule["completed_at"])).total_seconds()
        <= MAX_AGE_SECONDS,
        "fresh_source_verification_required",
    )
    manifest_raw = decode(capsule["manifest_base64"])
    release = hashlib.sha256(manifest_raw).hexdigest()
    require(release in RELEASE_WORKERS, "frozen_manifest_changed")
    manifest = json.loads(manifest_raw)
    verified = capsule["verified"]
    require(
        verified["source_verifier"]
        == dict(frozen_release_sha256=release, worker_sha256=RELEASE_WORKERS[release]),
        "source_worker_identity_changed",
    )
    imported = verified["imported_source_files"]
    require(
        isinstance(imported, dict)
        and imported
        and all(manifest["files"].get(name) == pin for name, pin in imported.items()),
        "imported_source_changed",
    )
    raw = decode(capsule["staging_bytes_base64"])
    stage = json.loads(raw)
    source = catalogue_plan["source"]
    require(
        stage == verified["staging"]
        and hashlib.sha256(raw).hexdigest() == verified["staging_bytes_sha256"]
        and digest(stage) == verified["staging_sha256"] == source["staging_sha256"]
        and stage["schema"] == "aps-private-canonical-staging/1"
        and stage["access"] == "restricted"
        and stage["canonical_database_committed"] is False
        and stage["published"] is False,
        "verified_staging_changed",
    )
    assignments = catalogue_plan["source_sample_assignments"]
    by_key = {row["assertion_key"]: row for row in assignments}
    items = verified["rows"]
    require(
        0 < len(items) == len(assignments) <= 64 and len(by_key) == len(assignments),
        "bounded_complete_source_scope_required",
    )
    stage_rows = {row["assertion_key"]: row for row in stage["rows"]}
    require(
        set(stage_rows) == set(by_key) == set(capsule["source_kinds"]),
        "explicit_complete_assertion_scope_required",
    )
    require(
        {item["native"]["assertion_key"] for item in items} == set(by_key),
        "source_rows_changed",
    )
    for item in items:
        native = item["native"]
        assignment = by_key[native["assertion_key"]]
        require(
            native == stage_rows[native["assertion_key"]]
            and native["source_class"] == "aps"
            and native["quality_status"] == "accepted",
            "native_source_changed",
        )
        require(
            native["doi"].lower() == source["doi"]
            and native["capture_id"] == source["original_capture_id"]
            and native["bag_sha256"] == source["bag_sha256"]
            and native["provider_revision"] is None
            and native["version_status"] == "unresolved"
            and digest(native["graph"]) == assignment["graph_sha256"],
            "source_capture_or_graph_changed",
        )
        kind = capsule["source_kinds"][native["assertion_key"]]
        require(
            kind in {"prose", "abstract", "table", "figure"}
            and (kind == "figure") == bool(native.get("figure_scope_qualification")),
            "source_kind_changed",
        )
        member = item["original_member"]
        require(
            member["path"] == native["member_path"]
            and member["sha256"] == native["member_sha256"]
            and type(member["bytes"]) is int
            and member["bytes"] > 0,
            "original_member_changed",
        )
        instant(item["captured_at"])
    require(
        len(json.dumps(capsule, ensure_ascii=False, allow_nan=False).encode()) <= LIMIT,
        "capsule_size",
    )
    return verified


def build(
    verified, catalogue_plan, source_kinds, manifest_raw, staging_raw, completed_at
):
    """Internal envelope of already verified inputs; grants no source authority."""
    value = dict(
        schema=VERSION,
        catalogue_plan_sha256=digest(catalogue_plan),
        completed_at=completed_at,
        manifest_base64=base64.b64encode(manifest_raw).decode(),
        staging_bytes_base64=base64.b64encode(staging_raw).decode(),
        verified=deepcopy(verified),
        source_kinds=deepcopy(source_kinds),
    )
    validate(value, digest(value), catalogue_plan, instant(completed_at))
    return value


def prepare(root, catalogue_plan, source_kinds):
    from aps_ner_verified_source import bounded_bytes, verify_staging

    root = Path(root).resolve(strict=True)
    verified = verify_staging(root, catalogue_plan["source"]["staging_sha256"])
    release = root.parent / "materials-aps-ner-software" / "current"
    require(
        release.resolve(strict=True).name in RELEASE_WORKERS, "active_release_changed"
    )
    manifest = bounded_bytes(release / "manifest.json")
    stage_path = Path(verified["staging_path"])
    require(
        stage_path.is_relative_to(root / "imports/canonical-staging")
        and stage_path.resolve(strict=True) == stage_path,
        "staging_path_changed",
    )
    stage = bounded_bytes(stage_path)
    return build(
        verified,
        catalogue_plan,
        source_kinds,
        manifest,
        stage,
        datetime.now(timezone.utc).isoformat(),
    )
