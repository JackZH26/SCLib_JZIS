"""Native source proof for the frozen partial verifier and re-derived La/Ta packets."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

ACTIVE = "387017535042ce7d49afbccdb1688350caabb90ae22cdb51e9e4e788049fc939"
CANDIDATE = "e59b2c7cb86fcdbc4f7242ea1e89ff5e82e8522010172e6d5bf2e8df5982f2b9"
STAGE = "dd5540fee52de56bdb8edb61c563090ccf8e03e6322e722bd729c813a56ae5e6"
TA_SEMANTIC = "abca9554faa9dfcb7476d191fb64c82c979205559b59e01cdc29340bedf42dbe"
HANDOFFS = {
    "vp": (
        "3c8ee243181b66439dfa6d7ebb6312e2fae489034b4b11415e0120075f2e1f9b",
        9,
        "10.1103/9xpr-52xx",
    ),
    "clbr": (
        "301cfcd1660de99b4778c58b4ec8d162d60d8954cde9baebb2050106ad080335",
        15,
        "10.1103/clbr-64nf",
    ),
}


def require(ok, reason):
    if not ok:
        raise ValueError("aps_partial_native_" + reason)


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
    require(
        path.resolve(strict=True) == path
        and path.is_relative_to(root)
        and path.stat().st_size <= 32 * 1024**2,
        "artifact_path",
    )
    value = json.loads(path.read_bytes())
    require(pin is None or digest(value) == pin, "artifact_changed")
    return value


PRIOR_SOURCE = "acdb0e3fbdcd66c5a905de77c6c8a4e7ba3fc7000cd92cc3f2a9ce774c4e0d7a"
PARENT = "ef0cd5376173c3d9dac4c4df091822f20cb5c92bd61d4b07695497b6123f512c"
DOIS = {"la": "10.1103/cbbg-r8ns", "ta": "10.1103/cbw7-hg35"}


def validate_stage(stage):
    require(
        stage["schema"] == "aps-partial-source-verifier-restaging/1"
        and stage["runtime_release"] == CANDIDATE
        and stage["parent_candidate_release"] == PARENT
        and stage["active_release"] == ACTIVE
        and set(stage["targets"]) == set(DOIS.values())
        and (
            stage["reused_cases"],
            stage["changed_cases"],
            stage["unattempted_cases"],
            stage["denominator"],
            stage["request_count"],
        )
        == (6, 5, 4, 15, 2),
        "restage_identity",
    )
    require(
        all(
            stage.get(k) is True
            for k in (
                "whole_compilations_unchanged",
                "all_fifteen_source_cases_unchanged",
                "complete_ninety_eight_rows_verified",
                "request_bodies_unchanged",
                "old_negative_and_retired_history_preserved",
                "unpaid_completion_rejected",
            )
        )
        and all(
            stage.get(k) is False
            for k in (
                "production_changed",
                "native_compatibility_verified",
                "dispatch_authorized",
                "scientific_acceptance",
                "published",
            )
        )
        and stage["provider_calls"] == 0,
        "restage_boundaries",
    )
    for target in stage["targets"].values():
        require(
            target["packet_sha256"] != target["old_packet_sha256"]
            and target["capsule_sha256"] != target["old_capsule_sha256"],
            "rederived_packet_required",
        )


def load_stage(root):
    stage = checked(
        root, "reports/aps-partial-source-verifier-restaging-" + STAGE + ".json", STAGE
    )
    validate_stage(stage)
    folder = "reports/partial-source-restaging/" + STAGE + "/"
    for filename, key in (
        ("sheet.json", "sheet_sha256"),
        ("source-audit-input.json", "source_input_sha256"),
        ("partition.json", "partial_partition_sha256"),
        ("partial-reuse-plan.json", "partial_reuse_plan_sha256"),
        ("fresh-input.json", "fresh_input_sha256"),
        ("request-plan.json", "request_plan_sha256"),
        ("historical-attempts.json", "historical_attempts_sha256"),
    ):
        checked(root, folder + filename, stage[key])
    # This in-memory view is not a replacement of the old 334f stage or its pins.
    view = dict(stage)
    for kind, doi in DOIS.items():
        target = stage["targets"][doi]
        view[kind + "_packet_path"] = target["packet_path"]
        view[kind + "_packet_sha256"] = target["packet_sha256"]
    return view


def replay_identity(root, replay):
    return digest(
        {
            str(i): dict(candidate_path=str(p.relative_to(root)), compilation=c)
            for i, (p, c) in replay.items()
        }
    )


def source_replay(root):
    from ingestion.materials_ner import (
        aps_review as review,
        aps_candidate_repair as repair,
        aps_ner,
    )
    from ingestion.materials_ner.aps_transfer import read_local_manifest
    from ingestion.materials_ner.aps_ner_source import build_bundle
    from ingestion.materials_ner.contract import canonical

    root = Path(root).resolve(strict=True)
    workdir = root / "ner/campaign"
    release = Path(repair.__file__).resolve().parents[4]
    require(release.name in {ACTIVE, CANDIDATE}, "source_release")
    stage = load_stage(root)
    accepted = {}
    for name, (pin, count, doi) in HANDOFFS.items():
        handoff = review.verify_reviewed_handoff(root, pin)
        require(
            digest(handoff) == pin and len(handoff["rows"]) == count,
            "accepted_handoff_changed",
        )
        matches = [
            r for r in handoff["rows"] if r["result_id"] == "r3" and r["doi"] == doi
        ]
        require(len(matches) == 1, "accepted_repaired_row_required")
        row = matches[0]
        packet = checked(root, row["packet_path"], row["packet_sha256"])
        replay = repair.verify_packet(root, workdir, root / row["packet_path"], packet)
        accepted[name] = dict(
            handoff_sha256=pin,
            row_count=count,
            packet_sha256=digest(packet),
            replay_sha256=replay_identity(root, replay),
        )
    parents = {}
    revised = {}
    source_rows = []
    sheet = checked(
        root,
        "reports/partial-source-restaging/" + STAGE + "/sheet.json",
        stage["sheet_sha256"],
    )
    for kind in ("la", "ta"):
        new_path = stage[kind + "_packet_path"]
        new_packet = checked(root, new_path, stage[kind + "_packet_sha256"])
        cap = checked(
            root,
            "ner/campaign/repairs/" + new_packet["offline_repair"] + "/repair.json",
            new_packet["offline_repair"],
        )
        parent_path = cap["parent_packet_path"]
        parent = checked(root, parent_path, cap["parent_packet_sha256"])
        require(
            not parent.get("offline_repair") and not parent.get("offline_addition"),
            "plain_parent_required",
        )
        entries = [
            e
            for e in read_local_manifest(root, parent["batch_id"])["entries"]
            if e["capture_id"] == parent["capture_id"] and e["doi"] == parent["doi"]
        ]
        require(
            len(entries) == 1
            and entries[0]["sha256"] == parent["bag_sha256"]
            and parent["member"] in entries[0]["members"],
            "parent_capture_changed",
        )
        bundle = build_bundle(root, entries[0], parent["member"])
        require(
            digest(bundle.model_dump()) == parent["bundle_sha256"],
            "parent_bundle_changed",
        )
        values = {}
        scopes = []
        for i, attempt in enumerate(parent["attempts"]):
            compiled, output, scope = repair._sources(
                workdir, attempt, parent["bundle_sha256"]
            )
            require(
                aps_ner.compile_candidates(canonical(output), bundle, scope)
                == compiled,
                "paid_compilation_changed",
            )
            values[i] = (
                workdir / "attempts" / attempt["job_id"] / "candidates.json",
                compiled,
            )
            scopes.append(scope)
        review._verify_window_coverage(bundle, parent, scopes)
        require(
            len(values) == (2 if kind == "la" else 1)
            and (kind != "la" or not values[1][1]["records"]),
            "paid_window_scope_changed",
        )
        parents[kind] = dict(
            packet_sha256=digest(parent),
            replay_sha256=replay_identity(root, values),
            windows=len(values),
        )
        if release.name == CANDIDATE:
            value = repair.verify_packet(root, workdir, root / new_path, new_packet)
            rows = review._read_candidates(
                root, workdir, entries[0], root / new_path, new_packet, 4
            )
            require(
                rows == [r for r in sheet["rows"] if r["doi"] == parent["doi"]],
                "staged_source_rows_changed",
            )
            source_rows.extend(rows)
            revised[kind] = dict(
                packet_sha256=digest(new_packet),
                replay_sha256=replay_identity(root, value),
                windows=len(value),
            )
    source_pin = None
    if release.name == CANDIDATE:
        from ingestion.materials_ner import aps_partial_case_audit as partial

        source = partial.source_view(root, sheet)
        reuse = partial.build_plan(root, sheet, stage["historical_partial"])
        require(
            digest(reuse) == stage["partial_reuse_plan_sha256"],
            "independent_partial_plan_changed",
        )
        require(
            digest(source) == stage["source_input_sha256"]
            and len(source["cases"]) == 15,
            "staged_source_input_changed",
        )
        source_pin = digest(source)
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
        accepted=accepted,
        parents=parents,
        revised=revised,
        staged_source_input_sha256=source_pin,
        replayed_staged_rows=len(source_rows),
        partial_reuse_plan_sha256=stage["partial_reuse_plan_sha256"]
        if release.name == CANDIDATE
        else None,
        imported_source_files=imported,
    )


def compare_replays(values, stage):
    require(
        len(values) == 2 and [x["release"] for x in values] == [ACTIVE, CANDIDATE],
        "paired_releases_required",
    )
    a, b = values
    require(
        set(a["accepted"]) == set(b["accepted"]) == set(HANDOFFS)
        and a["accepted"] == b["accepted"],
        "accepted_source_changed",
    )
    for name, (pin, count, _) in HANDOFFS.items():
        require(
            a["accepted"][name]["handoff_sha256"] == pin
            and a["accepted"][name]["row_count"] == count,
            "accepted_scope_changed",
        )
    require(
        set(a["parents"]) == set(b["parents"]) == {"la", "ta"}
        and a["parents"] == b["parents"]
        and a["parents"]["la"]["windows"] == 2
        and a["parents"]["ta"]["windows"] == 1,
        "plain_source_changed",
    )
    require(
        not a["revised"]
        and a["staged_source_input_sha256"] is None
        and a["replayed_staged_rows"] == 0
        and set(b["revised"]) == {"la", "ta"}
        and b["revised"]["la"]["windows"] == 2
        and b["revised"]["ta"]["windows"] == 1
        and a["partial_reuse_plan_sha256"] is None
        and b["partial_reuse_plan_sha256"] == stage["partial_reuse_plan_sha256"]
        and b["replayed_staged_rows"] == 9
        and b["staged_source_input_sha256"] == stage["source_input_sha256"]
        and all(
            b["revised"][k]["packet_sha256"] == stage[k + "_packet_sha256"]
            for k in ("la", "ta")
        ),
        "revised_scope_changed",
    )


def validate_prior(proof, pin, before, stage):
    require(
        digest(proof) == pin
        and proof["schema"] == "aps-partial-native-source-compatibility/1"
        and proof["entrypoint_sha256"]
        == hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        and proof["phase"] == "source-replay"
        and proof["active_release"] == ACTIVE
        and proof["candidate_release"] == CANDIDATE
        and proof["joint_stage_sha256"] == STAGE
        and proof["before_state_sha256"] == digest(before)
        and proof["protected_state_unchanged"] is True,
        "prior_source_proof_changed",
    )
    compare_replays(proof["source_replays"], stage)
    native = proof["native_replays"]
    require(
        len(native) == 2
        and [r["release"] for r in native] == [ACTIVE, CANDIDATE]
        and all(
            r["source_sha256"] == TA_SEMANTIC
            and r["rows"] == 2
            and r["imported_files"] > 0
            for r in native
        )
        and [r["fresh_capsule_roundtrip"] for r in native] == [True, False],
        "prior_native_scope_changed",
    )


def child(root, release, script, args):
    import aps_ner_source_compatibility as common

    # runpy keeps W/scripts from shadowing the selected frozen script path.
    code = (
        "import runpy,sys;"
        "sys.addaudithook(lambda e,a: (_ for _ in ()).throw(RuntimeError('offline_source_only')) "
        "if e in {'socket.connect','socket.getaddrinfo','subprocess.Popen'} else None);"
        f"sys.argv={[str(script), *args]!r};runpy.run_path({str(script)!r},run_name='__main__')"
    )
    return common.child(root, release, ["-c", code])


def check(root, capsule_pass=False, source_replay_pin=None):
    import aps_ner_source_compatibility as common
    import materials_aps_source_capsule as capsule
    from aps_ner_around_source_compatibility import cache_state, check_imports
    from aps_ner_vp_repair_stage import require_guard, runtime_pin, fingerprint, save
    from aps_ner_vps_admin import load_plan

    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(ACTIVE)
    before, cache = fingerprint(root), cache_state(root)
    require(
        Path(before["active_release"]).name == ACTIVE
        and before["status"]["phase_papers"] == 500
        and before["status"]["state"] == "awaiting_incomplete_source_resolution",
        "active_baseline_changed",
    )
    with sqlite3.connect(
        (root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        require(
            db.execute(
                "SELECT state,count(*),sum(assessed) FROM attempts GROUP BY state"
            ).fetchall()
            == [("settled", 3518, 5136959800)]
            and db.execute("SELECT count(*) FROM campaign_hold").fetchone()[0] == 0,
            "ledger_baseline_changed",
        )
    stage = load_stage(root)
    require(
        stage["active_release"] == ACTIVE
        and stage["runtime_release"] == CANDIDATE
        and stage["dispatch_authorized"] is False
        and stage["production_changed"] is False,
        "stage_scope_changed",
    )
    if capsule_pass:
        proof = checked(
            root,
            "reports/aps-partial-native-source-compatibility-"
            + str(source_replay_pin)
            + ".json",
            source_replay_pin,
        )
        validate_prior(proof, source_replay_pin, before, stage)
    require(
        (CANDIDATE in capsule.RELEASE_WORKERS) == capsule_pass,
        "allowlist_phase_changed",
    )
    releases = [
        root.parent / "materials-aps-ner-software/releases" / p
        for p in (ACTIVE, CANDIDATE)
    ]
    manifests = {r.name: common.manifest(r) for r in releases}
    worker = common.WORKER
    worker_pin = hashlib.sha256(common.bounded_bytes(worker)).hexdigest()
    require(worker_pin == capsule.WORKER, "independent_worker_changed")
    reference, plan = load_plan(root)
    require(plan["source"]["staging_sha256"] == common.STAGE, "native_plan_changed")
    raw_stage = common.bounded_bytes(
        root / "imports/canonical-staging" / (common.STAGE + ".json")
    )
    ta = json.loads(raw_stage)
    require(digest(ta) == common.STAGE, "native_stage_changed")
    # No restoration is attempted as part of compatibility verification.
    batches = {ta["batch_id"]}
    for pin, _, _ in HANDOFFS.values():
        batches.add(
            checked(root, "imports/reviewed-handoffs/" + pin + ".json", pin)["batch_id"]
        )
    batches.add(
        checked(root, stage["la_packet_path"], stage["la_packet_sha256"])["batch_id"]
    )
    for batch in batches:
        manifest = checked(root, "manifests/" + batch + ".json", batch)
        require(
            all((root / e["object_path"]).is_file() for e in manifest["entries"]),
            "retained_source_missing",
        )
    native = []
    replays = []
    for release in releases:
        verified = child(root, release, worker, [str(root), common.STAGE])
        check_imports(
            verified["imported_source_files"], json.loads(manifests[release.name])
        )
        require(
            verified["staging"] == ta
            and verified["staging_bytes_sha256"]
            == hashlib.sha256(raw_stage).hexdigest(),
            "native_source_changed",
        )
        semantic = {k: v for k, v in verified.items() if k != "imported_source_files"}
        require(
            digest(semantic) == TA_SEMANTIC
            and all(
                r["native"].get("figure_scope_qualification") and r["images"]
                for r in verified["rows"]
            ),
            "native_semantics_changed",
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
            replay = child(
                root,
                release,
                Path(__file__).resolve(),
                ["--root", str(root), "--source-worker"],
            )
            check_imports(
                replay["imported_source_files"], json.loads(manifests[release.name])
            )
            replays.append(replay)
        require(
            common.manifest(release) == manifests[release.name],
            "runtime_changed_during_replay",
        )
    if not capsule_pass:
        compare_replays(replays, stage)
        previous = checked(
            root,
            "reports/aps-laniga-native-source-compatibility-" + PRIOR_SOURCE + ".json",
            PRIOR_SOURCE,
        )
        require(
            all(
                value["accepted"] == previous["source_replays"][0]["accepted"]
                and value["parents"] == previous["source_replays"][0]["parents"]
                for value in replays
            ),
            "prior_accepted_or_parent_source_changed",
        )
    require(
        hashlib.sha256(common.bounded_bytes(worker)).hexdigest() == worker_pin,
        "worker_changed",
    )
    require(
        fingerprint(root) == before and cache_state(root) == cache,
        "protected_state_changed",
    )
    report = dict(
        schema="aps-partial-native-source-compatibility/1",
        at=datetime.now(timezone.utc).isoformat(),
        entrypoint_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        prior_source_proof_sha256=PRIOR_SOURCE,
        phase="capsule" if capsule_pass else "source-replay",
        active_release=ACTIVE,
        candidate_release=CANDIDATE,
        joint_stage_sha256=STAGE,
        source_worker_sha256=worker_pin,
        catalogue_plan_sha256=reference["report_sha256"],
        source_replay_sha256=source_replay_pin if capsule_pass else None,
        ta_stage_sha256=common.STAGE,
        native_replays=native,
        source_replays=replays,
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
        / ("aps-partial-native-source-compatibility-" + digest(report) + ".json")
    )
    save(root, path, report)
    path.chmod(0o600)
    return dict(
        report_path=str(path), report_sha256=digest(report), phase=report["phase"]
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--source-worker", action="store_true")
    parser.add_argument("--capsule", action="store_true")
    parser.add_argument("--source-replay")
    args = parser.parse_args()
    print(
        json.dumps(
            source_replay(args.root)
            if args.source_worker
            else check(args.root, args.capsule, args.source_replay)
        )
    )
