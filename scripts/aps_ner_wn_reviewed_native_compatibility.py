"""Verify revised WN context and disclosed review provenance at native gates.

This offline proof neither accepts the WN revision nor persists a source capsule.
The original source worker is exercised with the real retained Ta figure slice.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys

# runpy children deliberately have only frozen software on PYTHONPATH. Load
# the unchanged utility file explicitly without shadowing that source runtime.
_path = Path(__file__).with_name("aps_ner_partial_native_compatibility.py")
if (
    hashlib.sha256(_path.read_bytes()).hexdigest()
    != "03cc708003e6116daf1d8471d96d56f859262b9e126bd653389bcfc6ac198e27"
):
    raise ValueError("aps_wn_reviewed_native_history_utility_changed")
_spec = importlib.util.spec_from_file_location("wn_native_retained_utilities", _path)
_prior = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_prior)
HANDOFFS, TA_SEMANTIC = _prior.HANDOFFS, _prior.TA_SEMANTIC
checked, child, digest, replay_identity = (
    _prior.checked,
    _prior.child,
    _prior.digest,
    _prior.replay_identity,
)

ACTIVE = "e59b2c7cb86fcdbc4f7242ea1e89ff5e82e8522010172e6d5bf2e8df5982f2b9"
CANDIDATE = "7298719f14335e95a8061a91547486f4280fed39f7b6e867b116599b5b019519"
STAGE = "eb058882cbc9ac2f8bf667bef10aed84e5607934dd955bcfc2915335b9139558"
PRIOR = "f4ef0e6f214c9b190bb4dd72889058f213842ddca72a010d9da27338cf1c8222"
TARGET = "575b3a5c94496310e7101297ac43f877064d6fe26853c4affab5820b73b49454"
LEDGER = "09d2869361d869a741d35b44504110459e401f7e0683f1f04828d0774a27e688"
QUEUE = "cc377a197588355329f9f625a2d3339a49232abf494b793b5e77fa0407c6978d"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_wn_reviewed_native_" + reason)


def load_stage(root):
    stage = checked(root, "reports/aps-wn-reviewed-stage-" + STAGE + ".json", STAGE)
    require(
        stage["candidate_release"] == CANDIDATE
        and stage["new_target_row_id"] == TARGET
        and stage["source_case_count"] == 15
        and stage["all_review_rows"] == 98
        and stage["exact_reused_cases"] == 14
        and stage["unregistered_scoped_cases"] == 1
        and stage["actual_reviewer_route_verified"] is True
        and stage["provider_generated"] is False
        and stage["final_evaluation_registered"] is False
        and stage["staged_verdict_counts"]
        == dict(correct=14, incorrect=0, indeterminate=1)
        and stage["new_source_verdict"] is None
        and stage["same_source_payment_denied_at_real_dispatch"] is True
        and all(
            stage[k] is False
            for k in (
                "installed",
                "queue_changed",
                "published",
                "scientific_acceptance",
            )
        ),
        "staged_scope_changed",
    )
    folder = stage["stage_path"] + "/"
    values = {}
    for name, key in (
        ("sheet", "sheet_sha256"),
        ("source-audit-input", "source_sha256"),
        ("case-reuse-plan", "reuse_plan_sha256"),
        ("scoped-review-manifest", "scoped_response_sha256"),
        ("staged-decision", "staged_decision_sha256"),
    ):
        values[name] = checked(root, folder + name + ".json", stage["inventory"][key])
    values["verified-reviewer-provenance"] = checked(
        root,
        folder + "verified-reviewer-provenance.json",
        "d57b83a0084517a5c078c720c319191a201f363bacfac7ebbe202084203ca712",
    )
    return stage, values


def history(root):
    paths = []
    for prefix in (
        "reviews",
        "imports",
        "state/local-cache",
        "state/campaign/incomplete-audits",
        "state/campaign/incomplete-audit-resolutions",
        "state/campaign/incomplete-audit-resolved-current",
    ):
        paths.extend((root / prefix).rglob("*.json"))
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(paths)
    }


def missing_reference(call, expected_path):
    """An actual absent handoff is not promoted from an unrelated artifact hash."""
    from ingestion.materials_ner.aps_control import WorkflowHold

    require(not expected_path.exists(), "pending_reference_already_exists")
    try:
        call()
    except FileNotFoundError as exc:
        require(Path(exc.filename) == expected_path, "wrong_missing_reference")
        return {"error": type(exc).__name__, "missing_reference": str(expected_path)}
    except WorkflowHold as exc:
        # read_object deliberately wraps its missing-file hold as invalid config.
        # Accept only that exact causal chain for the previously absent reference.
        require(
            str(exc) == "invalid config: " + expected_path.name
            and isinstance(exc.__cause__, WorkflowHold)
            and str(exc.__cause__) == "missing regular file: " + expected_path.name
            and not expected_path.exists(),
            "wrong_missing_reference",
        )
        return {
            "error": type(exc).__name__,
            "cause": str(exc.__cause__),
            "missing_reference": str(expected_path),
        }
    raise ValueError("aps_wn_reviewed_native_pending_reference_accepted")


def source_replay(root):
    from ingestion.materials_ner import (
        aps_review as review,
        aps_candidate_repair as repair,
        aps_ner_staging as staging,
    )
    from ingestion.materials_ner.aps_transfer import read_local_manifest

    root = Path(root).resolve(strict=True)
    release = Path(repair.__file__).resolve().parents[4]
    require(release.name == CANDIDATE, "candidate_source_required")
    stage, values = load_stage(root)
    prior = checked(
        root,
        "reports/aps-partial-native-source-compatibility-" + PRIOR + ".json",
        PRIOR,
    )
    accepted = {}
    for name, (pin, count, doi) in HANDOFFS.items():
        handoff = review.verify_reviewed_handoff(root, pin)
        require(
            digest(handoff) == pin and len(handoff["rows"]) == count,
            "accepted_handoff_changed",
        )
        rows = [
            r for r in handoff["rows"] if r["doi"] == doi and r["result_id"] == "r3"
        ]
        require(len(rows) == 1, "accepted_repaired_row_missing")
        row = rows[0]
        packet = checked(root, row["packet_path"], row["packet_sha256"])
        replay = repair.verify_packet(
            root, root / "ner/campaign", root / row["packet_path"], packet
        )
        accepted[name] = dict(
            handoff_sha256=pin,
            row_count=count,
            packet_sha256=digest(packet),
            replay_sha256=replay_identity(root, replay),
        )
    require(
        accepted == prior["source_replays"][1]["accepted"],
        "retained_accepted_semantics_changed",
    )

    packet = checked(root, stage["packet_path"], stage["packet_sha256"])
    entries = [
        e
        for e in read_local_manifest(root, packet["batch_id"])["entries"]
        if e["capture_id"] == packet["capture_id"] and e["doi"] == packet["doi"]
    ]
    require(len(entries) == 1, "wn_capture_missing")
    # Actual new repair and review entry points, including the original La/Ta
    # history route and the full paid WN evidence bound by the overlay verifier.
    rows = review._read_candidates(
        root, root / "ner/campaign", entries[0], root / stage["packet_path"], packet, 4
    )
    require(
        rows == [r for r in values["sheet"]["rows"] if r["doi"] == packet["doi"]]
        and len(rows) == 11,
        "wn_review_projection_changed",
    )
    plan = values["case-reuse-plan"]
    require(
        plan["fresh_row_ids"] == [TARGET] and len(plan["reused_cases"]) == 14,
        "wn_pending_partition_changed",
    )
    counts = {
        v: sum(r["source_verdict"]["verdict"] == v for r in plan["reused_cases"])
        for v in ("correct", "incorrect", "indeterminate")
    }
    require(
        counts == dict(correct=13, incorrect=0, indeterminate=1),
        "retained_verdicts_changed",
    )
    # Re-enter the actual new reviewer with the retained staged manifest. Its
    # dedicated verifier reconstructs the complete finite proof, never a flag.
    decision = values["staged-decision"]
    response = values["scoped-review-manifest"]
    kind, provenance = review._reviewer(
        root, root / stage["stage_path"], values["sheet"], decision
    )
    require(kind == "model_assisted", "reviewer_kind_changed")
    require(provenance == values["verified-reviewer-provenance"], "provenance_changed")
    require(
        provenance["scoped_claim_reuse"] == response["scoped_claim_reuse"],
        "disclosed_reuse_lost",
    )
    require(response["provider_generated"] is False, "new_provider_vote_fabricated")
    scoped = provenance["scoped_claim_reuse"]
    require(
        scoped["new_provider_calls"] == scoped["new_independent_votes"] == 0
        and scoped["source_identity_merged"] is False
        and scoped["target_row_id"] == TARGET
        and scoped["denominator"] == 15
        and scoped["exact_reused_cases"] == 14
        and scoped["derived_scoped_cases"] == 1,
        "scoped_provenance_changed",
    )
    staged_counts = {
        v: sum(r["verdict"] == v for r in decision["records"])
        for v in ("correct", "incorrect", "indeterminate")
    }
    require(
        staged_counts == dict(correct=14, incorrect=0, indeterminate=1),
        "staged_verdicts_changed",
    )
    for item in plan["reused_cases"]:
        require(
            next(x for x in decision["records"] if x["row_id"] == item["row_id"])
            == item["source_verdict"],
            "historical_verdict_overwritten",
        )
    # No genuine accepted handoff names this revised packet or new source row.
    handoffs = list((root / "imports/reviewed-handoffs").glob("*.json"))
    require(0 < len(handoffs) <= 10000, "handoff_inventory_bound")
    for path in handoffs:
        value = checked(root, str(path.relative_to(root)), path.stem)
        require(
            not any(
                r["packet_sha256"] == stage["packet_sha256"] or r["row_id"] == TARGET
                for r in value["rows"]
            ),
            "unexpected_wn_accepted_handoff",
        )
    pin = stage["inventory"]["sheet_sha256"]
    denied = missing_reference(
        lambda: staging.stage_handoff(root, pin),
        root / "imports/reviewed-handoffs" / (pin + ".json"),
    )
    # Exercise the actual unchanged native worker as a library, not a simulated
    # SQL path. Its genuine staging lookup must reject this source-only packet.
    worker_path = Path(__file__).with_name("aps_ner_verified_source_worker.py")
    spec = importlib.util.spec_from_file_location("wn_real_native_worker", worker_path)
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    native_denied = missing_reference(
        lambda: worker.verify_staging(root, stage["packet_sha256"]),
        root / "imports/canonical-staging" / (stage["packet_sha256"] + ".json"),
    )
    imported = {}
    for name, module in tuple(sys.modules.items()):
        if (name == "ingestion" or name.startswith("ingestion.")) and getattr(
            module, "__file__", None
        ):
            path = Path(module.__file__).resolve(strict=True)
            require(path.is_relative_to(release / "site"), "mixed_source_runtime")
            imported[str(path.relative_to(release / "site"))] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
    return dict(
        release=release.name,
        accepted=accepted,
        wn_packet_sha256=stage["packet_sha256"],
        wn_row=TARGET,
        wn_rows=len(rows),
        denominator=15,
        reused_verdicts=counts,
        new_verdict=None,
        staged_verdicts=staged_counts,
        staged_decision_sha256=digest(decision),
        reviewer_provenance_sha256=digest(provenance),
        provider_generated=False,
        new_independent_votes=0,
        final_evaluation_registered=False,
        accepted_handoff_present=False,
        handoffs_inspected=len(handoffs),
        staging_refusal=denied,
        native_refusal=native_denied,
        imported_source_files=imported,
    )


def validate_source(proof, before):
    require(
        proof["schema"] == "aps-wn-reviewed-native-source-compatibility/1"
        and proof["phase"] == "source-replay"
        and proof["entrypoint_sha256"]
        == hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "prior_proof_identity",
    )
    require(
        (
            proof["active_release"],
            proof["candidate_release"],
            proof["wn_stage_sha256"],
            proof["before_state_sha256"],
        )
        == (ACTIVE, CANDIDATE, STAGE, digest(before)),
        "prior_proof_scope",
    )
    source = proof["source_replay"]
    require(
        source["release"] == CANDIDATE
        and source["wn_row"] == TARGET
        and source["denominator"] == 15
        and source["wn_rows"] == 11
        and source["new_verdict"] is None
        and source["accepted_handoff_present"] is False
        and source["reused_verdicts"] == dict(correct=13, incorrect=0, indeterminate=1),
        "prior_pending_scope",
    )
    require(
        source["staged_verdicts"] == dict(correct=14, incorrect=0, indeterminate=1)
        and source["staged_decision_sha256"]
        == "e44d41659c91199129c9934d3e80fdbcb556952b860dbbcba1fc5fd3cbd3cc86"
        and source["reviewer_provenance_sha256"]
        == "d57b83a0084517a5c078c720c319191a201f363bacfac7ebbe202084203ca712"
        and source["provider_generated"] is False
        and source["new_independent_votes"] == 0
        and source["final_evaluation_registered"] is False,
        "prior_scoped_review_provenance",
    )
    require(
        set(source["accepted"]) == set(HANDOFFS)
        and all(
            source["accepted"][k]["handoff_sha256"] == p
            and source["accepted"][k]["row_count"] == n
            for k, (p, n, _) in HANDOFFS.items()
        ),
        "prior_accepted_scope",
    )
    require(
        [v["release"] for v in proof["native_replays"]] == [CANDIDATE]
        and all(
            v["source_sha256"] == TA_SEMANTIC
            and v["rows"] == 2
            and v["imported_files"] > 0
            for v in proof["native_replays"]
        ),
        "prior_native_semantics",
    )
    require(
        proof["protected_state_unchanged"] is True
        and proof["history_unchanged"] is True
        and proof["transferable_capsule_saved"] is False
        and proof["provider_calls"] == proof["sql_connections"] == 0,
        "prior_effects",
    )


def check(root, source_pin=None):
    import aps_ner_source_compatibility as common
    import materials_aps_source_capsule as capsule
    from aps_ner_around_source_compatibility import check_imports
    from aps_ner_vp_repair_stage import require_guard, runtime_pin, fingerprint, save
    from aps_ner_vps_admin import load_plan

    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(ACTIVE)
    before, old_history = fingerprint(root), history(root)
    require(
        Path(before["active_release"]).name == ACTIVE
        and before["rows"]["ner/campaign/budget.sqlite3"] == LEDGER
        and before["rows"]["state/campaign/queue.sqlite3"] == QUEUE
        and before["status"]["phase_papers"] == 500
        and before["status"]["state"] == "awaiting_scientific_and_coverage_acceptance",
        "production_baseline_changed",
    )
    with sqlite3.connect(
        (root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        require(
            db.execute(
                "SELECT state,count(*),sum(assessed) FROM attempts GROUP BY state"
            ).fetchall()
            == [("settled", 3520, 5143600275)]
            and db.execute("SELECT count(*) FROM campaign_hold").fetchone()[0] == 0,
            "ledger_state_changed",
        )
    stage, _ = load_stage(root)
    capsule_pass = source_pin is not None
    require(
        (CANDIDATE in capsule.RELEASE_WORKERS) == capsule_pass,
        "allowlist_phase_changed",
    )
    proof = None
    if capsule_pass:
        proof = checked(
            root,
            "reports/aps-wn-reviewed-native-source-compatibility-"
            + source_pin
            + ".json",
            source_pin,
        )
        validate_source(proof, before)
    releases = [
        root.parent / "materials-aps-ner-software/releases" / p
        for p in (ACTIVE, CANDIDATE)
    ]
    manifests = {r.name: common.manifest(r) for r in releases}
    worker = common.WORKER
    worker_pin = hashlib.sha256(common.bounded_bytes(worker)).hexdigest()
    require(worker_pin == capsule.WORKER, "source_worker_changed")
    reference, plan = load_plan(root)
    require(plan["source"]["staging_sha256"] == common.STAGE, "native_plan_changed")
    raw_stage = common.bounded_bytes(
        root / "imports/canonical-staging" / (common.STAGE + ".json")
    )
    ta = json.loads(raw_stage)
    require(digest(ta) == common.STAGE, "native_stage_changed")
    # No source retrieval or cache restoration: network is disabled in children.
    native = []
    # The unchanged e59 baseline is bound to its retained actual proof; only
    # this new candidate needs another native worker execution.
    prior_native = checked(
        root,
        "reports/aps-partial-native-source-compatibility-" + PRIOR + ".json",
        PRIOR,
    )
    require(prior_native["candidate_release"] == ACTIVE, "native_baseline_changed")
    require(
        any(
            v["release"] == ACTIVE
            and v["source_sha256"] == TA_SEMANTIC
            and v["rows"] == 2
            for v in prior_native["native_replays"]
        ),
        "native_baseline_semantics_changed",
    )
    for release in releases[-1:]:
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
            and len(verified["rows"]) == 2
            and all(
                r["native"].get("figure_scope_qualification") and r["images"]
                for r in verified["rows"]
            ),
            "figure_semantics_changed",
        )
        if capsule_pass:
            verified["source_verifier"] = dict(
                frozen_release_sha256=release.name, worker_sha256=worker_pin
            )
            kinds = {r["native"]["assertion_key"]: "figure" for r in verified["rows"]}
            now = datetime.now(timezone.utc)
            value = capsule.build(
                verified,
                plan,
                kinds,
                manifests[release.name],
                raw_stage,
                now.isoformat(),
            )
            require(
                capsule.validate(value, digest(value), plan, now) == verified,
                "fresh_capsule_roundtrip_changed",
            )
        native.append(
            dict(
                release=release.name,
                source_sha256=digest(semantic),
                rows=2,
                imported_files=len(verified["imported_source_files"]),
                fresh_capsule_roundtrip=capsule_pass,
            )
        )
    source = None
    if not capsule_pass:
        source = child(
            root,
            releases[-1],
            Path(__file__).resolve(),
            ["--root", str(root), "--source-worker"],
        )
        check_imports(source["imported_source_files"], json.loads(manifests[CANDIDATE]))
    for release in releases:
        require(common.manifest(release) == manifests[release.name], "runtime_changed")
    require(
        hashlib.sha256(common.bounded_bytes(worker)).hexdigest() == worker_pin
        and fingerprint(root) == before
        and history(root) == old_history,
        "protected_state_changed",
    )
    report = dict(
        schema="aps-wn-reviewed-native-source-compatibility/1",
        at=datetime.now(timezone.utc).isoformat(),
        phase="capsule" if capsule_pass else "source-replay",
        entrypoint_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        active_release=ACTIVE,
        candidate_release=CANDIDATE,
        wn_stage_sha256=STAGE,
        prior_native_source_sha256=PRIOR,
        source_worker_sha256=worker_pin,
        catalogue_plan_sha256=reference["report_sha256"],
        source_replay_sha256=source_pin,
        source_replay=source,
        native_replays=native,
        before_state_sha256=digest(before),
        history_sha256=digest(old_history),
        protected_state_unchanged=True,
        history_unchanged=True,
        provider_calls=0,
        sql_connections=0,
        runtime_activated=False,
        queue_changed=False,
        source_transfers=0,
        source_deletions=0,
        scientific_acceptance=False,
        published=False,
        transferable_capsule_saved=False,
    )
    if not capsule_pass:
        validate_source(report, before)
    path = (
        root
        / "reports"
        / ("aps-wn-reviewed-native-source-compatibility-" + digest(report) + ".json")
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
    parser.add_argument("--source-replay")
    args = parser.parse_args()
    print(
        json.dumps(
            source_replay(args.root)
            if args.source_worker
            else check(args.root, args.source_replay)
        )
    )
