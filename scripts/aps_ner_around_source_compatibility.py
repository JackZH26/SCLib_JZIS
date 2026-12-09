"""Offline, pinned source replay for the approximation-overlay runtime candidate.

The first pass establishes compatibility before extending the native capsule
allowlist. A later --capsule pass verifies that exact addition with fresh source
workers. Neither pass activates a runtime, dispatches an audit, or writes SQL.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

PARENT = "d4e0643c8c446a1c28094f6f85d1a2adbb223236f7685efb281982e537b9073d"
CANDIDATE = "387017535042ce7d49afbccdb1688350caabb90ae22cdb51e9e4e788049fc939"
STAGE = "59bf4236b4f4b2b66c4a254595d2fde4f304d3ea224f8263f5ae879ad3b541b6"
TA_SEMANTIC = "abca9554faa9dfcb7476d191fb64c82c979205559b59e01cdc29340bedf42dbe"
VP_HANDOFF = "3c8ee243181b66439dfa6d7ebb6312e2fae489034b4b11415e0120075f2e1f9b"
VP_BATCH = "2f478ad9f2f1d4eb5dc02d8a24a2db703cdc0ac017fe646824f43920d44afe3a"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_around_compatibility_" + reason)


def digest(value):
    return hashlib.sha256(
        json.dumps(
            value,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    ).hexdigest()


def checked(root, relative, pin=None):
    path = root / relative
    require(path.resolve(strict=True) == path and path.is_relative_to(root), "path")
    require(path.stat().st_size <= 32 * 1024**2, "file_size")
    value = json.loads(path.read_bytes())
    if pin is not None:
        require(digest(value) == pin, "artifact_changed")
    return value


def check_imports(imported, manifest):
    require(isinstance(imported, dict) and bool(imported), "empty_imports")
    require(
        all(manifest["files"].get(k) == v for k, v in imported.items()),
        "imported_identity_changed",
    )


def replay_identity(root, replay):
    # verify_packet returns Path objects alongside complete compilations.
    # Bind their archive-relative locations explicitly rather than using a
    # permissive JSON default=str conversion for arbitrary objects.
    return digest(
        {
            str(index): dict(
                candidate_path=str(path.relative_to(root)), compilation=compiled
            )
            for index, (path, compiled) in replay.items()
        }
    )


def pressure_replay(root):
    from ingestion.materials_ner import (
        aps_candidate_repair as repair,
        aps_review as review,
    )
    from ingestion.materials_ner import aps_ner
    from ingestion.materials_ner.aps_transfer import read_local_manifest
    from ingestion.materials_ner.aps_ner_source import build_bundle
    from ingestion.materials_ner.contract import canonical

    root = Path(root).resolve(strict=True)
    stage = checked(root, f"reports/aps-around-pressure-staging-{STAGE}.json", STAGE)
    release = Path(repair.__file__).resolve().parents[4]
    require(release.name in {PARENT, CANDIDATE}, "source_release")
    # VP is the already accepted 9/9 pressure repair, not its older 8/9 parent.
    handoff = review.verify_reviewed_handoff(root, VP_HANDOFF)
    require(
        digest(handoff) == VP_HANDOFF
        and handoff["batch_id"] == VP_BATCH
        and len(handoff["rows"]) == 9,
        "accepted_vp_handoff_changed",
    )
    vp_row = next(
        r
        for r in handoff["rows"]
        if r["doi"] == "10.1103/9xpr-52xx" and r["result_id"] == "r3"
    )
    vp_packet = checked(root, vp_row["packet_path"], vp_row["packet_sha256"])
    vp_replay = repair.verify_packet(
        root, root / "ner/campaign", root / vp_row["packet_path"], vp_packet
    )
    vp = dict(
        handoff_sha256=digest(handoff),
        packet_sha256=digest(vp_packet),
        replay_sha256=replay_identity(root, vp_replay),
    )
    # The clbr parent is plain, so it must be replayed from its own paid source,
    # not passed to a repair verifier or assumed to have the VP parent overlay.
    parent = checked(root, stage["parent_packet_path"])
    require(
        not parent.get("offline_repair") and not parent.get("offline_addition"),
        "plain_clbr_parent_required",
    )
    manifest = read_local_manifest(root, parent["batch_id"])
    entry = next(
        e for e in manifest["entries"] if e["capture_id"] == parent["capture_id"]
    )
    require(
        entry["doi"] == parent["doi"]
        and entry["sha256"] == parent["bag_sha256"]
        and parent["member"] in entry["members"],
        "parent_capture_changed",
    )
    bundle = build_bundle(root, entry, parent["member"])
    require(
        digest(bundle.model_dump()) == parent["bundle_sha256"], "parent_bundle_changed"
    )
    original = {}
    for index, attempt in enumerate(parent["attempts"]):
        compiled, output, scope = repair._sources(
            root / "ner/campaign", attempt, parent["bundle_sha256"]
        )
        require(
            aps_ner.compile_candidates(canonical(output), bundle, scope) == compiled,
            "original_paid_compilation_changed",
        )
        original[index] = (
            root / "ner/campaign/attempts" / attempt["job_id"] / "candidates.json",
            compiled,
        )
    replays = [
        dict(
            packet_sha256=digest(parent), replay_sha256=replay_identity(root, original)
        )
    ]
    if release.name == CANDIDATE:
        relative = stage["staged_packet_path"]
        packet = checked(root, relative, stage["staged_packet_sha256"])
        value = repair.verify_packet(
            root, root / "ner/campaign", root / relative, packet
        )
        sheet = checked(
            root,
            f"reports/around-pressure-staging/{STAGE}/sheet.json",
            stage["artifact_sha256"]["sheet.json"],
        )
        row = next(r for r in sheet["rows"] if r["row_id"] == stage["new_row_id"])
        candidate = next(
            r
            for r in value[row["window"]][1]["records"]
            if r["result_id"] == row["result_id"]
        )
        require(
            digest(candidate) == row["candidate_sha256"]
            and candidate["source_semantic_overlay"]["scientific_acceptance"] is False,
            "approximation_candidate_changed",
        )
        replays.append(
            dict(
                packet_sha256=digest(packet), replay_sha256=replay_identity(root, value)
            )
        )
    imported = {}
    for name, module in tuple(sys.modules.items()):
        if name.startswith("ingestion.") and getattr(module, "__file__", None):
            path = Path(module.__file__).resolve()
            require(path.is_relative_to(release / "site"), "module_outside_release")
            imported[str(path.relative_to(release / "site"))] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
    return dict(
        release=release.name,
        vp_accepted=vp,
        packets=replays,
        imported_source_files=imported,
    )


def compare_replays(replays):
    require(
        len(replays) == 2 and [r["release"] for r in replays] == [PARENT, CANDIDATE],
        "paired_releases_required",
    )
    require(
        len(replays[0]["packets"]) == 1 and len(replays[1]["packets"]) == 2,
        "packet_scope_changed",
    )
    require(
        replays[0]["vp_accepted"] == replays[1]["vp_accepted"]
        and replays[0]["vp_accepted"]["handoff_sha256"] == VP_HANDOFF,
        "accepted_vp_source_changed",
    )
    require(
        replays[0]["packets"][0] == replays[1]["packets"][0],
        "plain_parent_replay_changed",
    )


def validate_prior(proof, source_replay, before):
    require(
        isinstance(source_replay, str)
        and len(source_replay) == 64
        and all(c in "0123456789abcdef" for c in source_replay),
        "prior_replay_identity",
    )
    require(
        digest(proof) == source_replay
        and proof["phase"] == "source-replay"
        and proof["active_release"] == PARENT
        and proof["candidate_release"] == CANDIDATE
        and proof["pressure_stage_sha256"] == STAGE
        and proof["before_state_sha256"] == digest(before)
        and proof["protected_state_unchanged"] is True,
        "prior_source_replay_changed",
    )
    compare_replays(proof["pressure_replays"])


def cache_state(root):
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (root / "state/local-cache").rglob("*.json")
    }


def ledger_check(root, stage):
    with sqlite3.connect(
        (root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        require(
            db.execute(
                "SELECT state,COUNT(*),SUM(assessed) FROM attempts GROUP BY state"
            ).fetchall()
            == [("settled", 3517, 5135566625)],
            "ledger_baseline_changed",
        )
        require(
            db.execute("SELECT COUNT(*) FROM campaign_hold").fetchone()[0] == 0,
            "ledger_hold",
        )
        require(
            not db.execute(
                "SELECT 1 FROM attempts WHERE job_id=?",
                (stage["requests"][0]["job_id"],),
            ).fetchone(),
            "request_already_attempted",
        )


def check(root, capsule_pass=False, source_replay=None):
    import aps_ner_source_compatibility as common
    import materials_aps_source_capsule as capsule
    from aps_ner_vp_repair_stage import fingerprint, require_guard, runtime_pin, save
    from aps_ner_vps_admin import load_plan

    root = root.resolve(strict=True)
    require_guard(root)
    runtime_pin(PARENT)
    before, cache = fingerprint(root), cache_state(root)
    require(
        Path(before["active_release"]).name == PARENT
        and before["status"]["state"] == "awaiting_incomplete_source_resolution"
        and before["status"]["phase_papers"] == 500,
        "active_state_changed",
    )
    stage = checked(root, f"reports/aps-around-pressure-staging-{STAGE}.json", STAGE)
    ledger_check(root, stage)
    if capsule_pass:
        proof = checked(
            root,
            f"reports/aps-around-native-source-compatibility-{source_replay}.json",
            source_replay,
        )
        validate_prior(proof, source_replay, before)

    require(
        stage["runtime_release"] == CANDIDATE and stage["active_release"] == PARENT,
        "stage_runtime_changed",
    )
    software = root.parent / "materials-aps-ner-software/releases"
    releases = [software / p for p in (PARENT, CANDIDATE)]
    manifests = {r.name: common.manifest(r) for r in releases}
    worker = common.WORKER
    worker_pin = hashlib.sha256(common.bounded_bytes(worker)).hexdigest()
    require(worker_pin == capsule.WORKER, "independent_worker_changed")
    require(
        (CANDIDATE in capsule.RELEASE_WORKERS) == capsule_pass,
        "allowlist_phase_changed",
    )
    reference, plan = load_plan(root)
    require(plan["source"]["staging_sha256"] == common.STAGE, "ta_plan_changed")
    raw_stage = common.bounded_bytes(
        root / "imports/canonical-staging" / (common.STAGE + ".json")
    )
    ta = json.loads(raw_stage)
    require(digest(ta) == common.STAGE, "ta_staging_changed")
    # Require already retained originals. This component never makes cache room
    # or authorizes a fresh transfer as a side effect of a compatibility probe.
    for batch in {ta["batch_id"], stage["batch_id"], VP_BATCH}:
        manifest = checked(root, f"manifests/{batch}.json", batch)
        require(
            all((root / e["object_path"]).is_file() for e in manifest["entries"]),
            "retained_batch_missing",
        )
    native, pressure = [], []
    for release in releases:
        verified = common.child(root, release, [str(worker), str(root), common.STAGE])
        check_imports(
            verified["imported_source_files"], json.loads(manifests[release.name])
        )
        require(
            verified["staging"] == ta
            and verified["staging_bytes_sha256"]
            == hashlib.sha256(raw_stage).hexdigest(),
            "ta_source_changed",
        )
        semantic = {k: v for k, v in verified.items() if k != "imported_source_files"}
        require(digest(semantic) == TA_SEMANTIC, "native_semantics_changed")
        require(
            all(
                r["native"].get("figure_scope_qualification") and r["images"]
                for r in verified["rows"]
            ),
            "figure_evidence_missing",
        )
        envelope_checked = release.name in capsule.RELEASE_WORKERS
        if envelope_checked:
            verified["source_verifier"] = dict(
                frozen_release_sha256=release.name, worker_sha256=worker_pin
            )
            kinds = {r["native"]["assertion_key"]: "figure" for r in verified["rows"]}
            value = capsule.build(
                verified,
                plan,
                kinds,
                manifests[release.name],
                raw_stage,
                datetime.now(timezone.utc).isoformat(),
            )
            require(
                capsule.validate(value, digest(value), plan, datetime.now(timezone.utc))
                == verified,
                "native_capsule_changed",
            )
        native.append(
            dict(
                release=release.name,
                imported_files=len(verified["imported_source_files"]),
                source_sha256=digest(semantic),
                rows=len(verified["rows"]),
                fresh_capsule_roundtrip=envelope_checked,
            )
        )
        if not capsule_pass:
            replay = common.child(
                root,
                release,
                [
                    str(Path(__file__).resolve()),
                    "--root",
                    str(root),
                    "--pressure-worker",
                ],
            )
            check_imports(
                replay["imported_source_files"], json.loads(manifests[release.name])
            )
            pressure.append(replay)
        require(
            common.manifest(release) == manifests[release.name],
            "runtime_changed_during_replay",
        )
    if not capsule_pass:
        compare_replays(pressure)
    require(
        hashlib.sha256(common.bounded_bytes(worker)).hexdigest() == worker_pin,
        "worker_changed",
    )
    require(
        fingerprint(root) == before and cache_state(root) == cache,
        "protected_state_changed",
    )
    report = dict(
        schema="aps-around-native-source-compatibility/1",
        at=datetime.now(timezone.utc).isoformat(),
        phase="capsule" if capsule_pass else "source-replay",
        active_release=PARENT,
        candidate_release=CANDIDATE,
        source_worker_sha256=worker_pin,
        catalogue_plan_sha256=reference["report_sha256"],
        source_replay_sha256=source_replay if capsule_pass else None,
        ta_stage_sha256=common.STAGE,
        pressure_stage_sha256=STAGE,
        native_replays=native,
        pressure_replays=pressure,
        before_state_sha256=digest(before),
        protected_state_unchanged=True,
        cache_journal_unchanged=True,
        provider_calls=0,
        sql_connections=0,
        source_transfers=0,
        source_deletions=0,
        runtime_activated=False,
        scientific_acceptance=False,
        published=False,
        transferable_capsule_saved=False,
    )
    path = (
        root
        / "reports"
        / ("aps-around-native-source-compatibility-" + digest(report) + ".json")
    )
    save(root, path, report)
    return dict(
        report_path=str(path), report_sha256=digest(report), phase=report["phase"]
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--capsule", action="store_true")
    parser.add_argument("--pressure-worker", action="store_true")
    parser.add_argument("--source-replay")
    args = parser.parse_args()
    print(
        json.dumps(
            pressure_replay(args.root)
            if args.pressure_worker
            else check(args.root, args.capsule, args.source_replay)
        )
    )
