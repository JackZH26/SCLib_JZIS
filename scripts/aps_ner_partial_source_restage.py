"""Re-derive La/Ta sources for the frozen partial verifier without dispatch."""

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import sqlite3

from aps_ner_laniga_partial_preflight import (
    checked,
    digest,
    funds_preflight,
    historical_attempts,
    request_plan,
)
from aps_ner_vp_repair_stage import require_guard, runtime_pin, fingerprint, save

ACTIVE = "387017535042ce7d49afbccdb1688350caabb90ae22cdb51e9e4e788049fc939"
PARENT = "ef0cd5376173c3d9dac4c4df091822f20cb5c92bd61d4b07695497b6123f512c"
CANDIDATE = "e59b2c7cb86fcdbc4f7242ea1e89ff5e82e8522010172e6d5bf2e8df5982f2b9"
STAGE = "334f4a2c6c4bdd44fbb1a254f42b6e1fcc6f86a32bc5694f490f6a160668dcd6"
PREFLIGHT = "081c544c219b16808f4fb25774e4ee4fc8568ba397f7b96423f70b22e18c70c1"
INSPECTION = "7791be70c38e41275461e7afe995480c98a47ce84a8ad9ec2a21968c52407e3c"
DOIS = {"la": "10.1103/cbbg-r8ns", "ta": "10.1103/cbw7-hg35"}
POLICY = "aps-partial-source-verifier-restaging/1"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_partial_restage_" + reason)


def capsule_equivalence(old, new, old_compiler, new_compiler):
    require(
        old["compiler"] == old_compiler and new["compiler"] == new_compiler,
        "compiler_manifest_binding",
    )
    require(
        set(old_compiler) == set(new_compiler)
        and {k for k in old_compiler if old_compiler[k] != new_compiler[k]}
        == {"aps_review.py"},
        "compiler_change_scope",
    )
    require(
        {k: v for k, v in old.items() if k != "compiler"}
        == {k: v for k, v in new.items() if k != "compiler"},
        "capsule_source_semantics_changed",
    )


def packet_equivalence(old, new):
    require(
        old["offline_repair"] != new["offline_repair"]
        and {k: v for k, v in old.items() if k != "offline_repair"}
        == {k: v for k, v in new.items() if k != "offline_repair"},
        "packet_paid_source_changed",
    )


def sheet_equivalence(old, new, targets):
    require(set(targets) == set(DOIS.values()), "target_paper_scope")
    expected = deepcopy(old)
    counts = {doi: 0 for doi in targets}
    for row in expected["rows"]:
        if row["doi"] not in targets:
            continue
        t = targets[row["doi"]]
        require(
            row["packet_path"] == t["old_packet_path"]
            and row["packet_sha256"] == t["old_packet_sha256"]
            and row["candidate_path"]
            == "ner/campaign/repairs/"
            + t["old_capsule_sha256"]
            + f"/candidates-{row['window']}.json",
            "old_row_source_path",
        )
        row["packet_path"] = t["packet_path"]
        row["packet_sha256"] = t["packet_sha256"]
        row["candidate_path"] = (
            "ner/campaign/repairs/"
            + t["capsule_sha256"]
            + f"/candidates-{row['window']}.json"
        )
        counts[row["doi"]] += 1
    require(counts == {DOIS["la"]: 2, DOIS["ta"]: 7}, "source_row_scope")
    for doi, t in targets.items():
        require(
            expected["coverage"][doi]["receipts"] == [t["old_packet_sha256"]],
            "old_coverage_scope",
        )
        expected["coverage"][doi]["receipts"] = [t["packet_sha256"]]
    require(len(new["rows"]) == 98 and new == expected, "full_sheet_semantics_changed")


def source_equivalence(old, new, old_sheet, new_sheet):
    require(
        old["sheet_sha256"] == digest(old_sheet)
        and new["sheet_sha256"] == digest(new_sheet)
        and len(new["cases"]) == 15
        and new == {**old, "sheet_sha256": digest(new_sheet)},
        "full_source_cases_changed",
    )


def partition_equivalence(old, new, source):
    require(
        new == {**old, "target_input_sha256": digest(source)},
        "partial_history_partition_changed",
    )


def requests_equivalence(old, new):
    require(len(old) == len(new) == 2, "request_count")
    for previous, current in zip(old, new, strict=True):
        require(
            previous["job_id"] != current["job_id"]
            and {k: v for k, v in previous.items() if k != "job_id"}
            == {k: v for k, v in current.items() if k != "job_id"},
            "serialized_paid_scope_changed",
        )


def release_manifest(root, release):
    folder = root.parent / "materials-aps-ner-software/releases" / release
    raw = (folder / "manifest.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == release, "release_identity")
    import json

    manifest = json.loads(raw)
    for name, pin in manifest["files"].items():
        path = folder / "site" / name
        require(
            path.resolve(strict=True) == path
            and path.is_relative_to(folder / "site")
            and hashlib.sha256(path.read_bytes()).hexdigest() == pin,
            "release_file_changed",
        )
    return manifest["files"]


def stage(root):
    from ingestion.materials_ner import aps_laniga_context_overlay as la
    from ingestion.materials_ner import aps_relative_pressure_overlay as ta
    from ingestion.materials_ner import aps_candidate_repair as repair
    from ingestion.materials_ner import aps_partial_case_audit as partial
    from ingestion.materials_ner import aps_review as review
    from aps_ner_around_source_compatibility import cache_state

    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(CANDIDATE)
    before, cache = fingerprint(root), cache_state(root)
    require(
        Path(before["active_release"]).name == ACTIVE
        and before["status"]["phase_papers"] == 500
        and before["status"]["state"] == "awaiting_incomplete_source_resolution",
        "production_baseline",
    )
    manifests = {r: release_manifest(root, r) for r in (PARENT, CANDIDATE)}
    original = checked(
        root, "reports/aps-laniga-context-overlay-staging-" + STAGE + ".json", STAGE
    )
    pre = checked(
        root,
        "reports/aps-laniga-partial-request-preflight-" + PREFLIGHT + ".json",
        PREFLIGHT,
    )
    inspection = checked(
        root,
        "reports/aps-partial-source-verifier-inspection-" + INSPECTION + ".json",
        INSPECTION,
    )
    require(
        original["runtime_release"]
        == pre["runtime_release"]
        == inspection["runtime_release"]
        == PARENT
        and pre["joint_stage_sha256"] == inspection["stage_sha256"] == STAGE
        and inspection["preflight_sha256"] == PREFLIGHT
        and inspection["protected_state_sha256"] == digest(before),
        "prior_binding",
    )
    old_folder = "reports/laniga-context-staging/" + STAGE + "/"
    old_sheet = checked(root, old_folder + "sheet.json", original["sheet_sha256"])
    old_source = checked(
        root, old_folder + "source-audit-input.json", original["source_input_sha256"]
    )
    old_partition = checked(
        root,
        old_folder + "partial-case-partition.json",
        original["partial_partition_sha256"],
    )
    with sqlite3.connect(
        (root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        rows = [dict(r) for r in db.execute("SELECT * FROM attempts ORDER BY job_id")]
        require(
            db.execute("SELECT count(*) FROM campaign_hold").fetchone()[0] == 0,
            "campaign_hold",
        )
    require(
        digest(rows) == pre["old_ledger_sha256"]
        and len(rows) == 3518
        and all(r["state"] == "settled" for r in rows),
        "ledger_changed",
    )
    with sqlite3.connect(
        (root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        queued = db.execute(
            "SELECT doi,packet_path,state FROM papers WHERE batch_id=? ORDER BY ordinal",
            (partial.BATCH,),
        ).fetchall()
    require(
        queued and all(state == "awaiting_source_review" for _, _, state in queued),
        "queue_changed",
    )
    selected = {doi: digest(checked(root, path)) for doi, path, _ in queued}
    targets = {}
    workdir = root / "ner/campaign"
    for kind, overlay in (("la", la), ("ta", ta)):
        old_packet = checked(
            root, original[kind + "_packet_path"], original[kind + "_packet_sha256"]
        )
        old_cap = checked(
            root,
            "ner/campaign/repairs/" + old_packet["offline_repair"] + "/repair.json",
            old_packet["offline_repair"],
        )
        require(
            old_packet["doi"] == DOIS[kind]
            and selected[DOIS[kind]] == old_cap["parent_packet_sha256"]
            and old_cap["historical_audit_basis"] == original["historical_partial"],
            "queued_original_changed",
        )
        # Re-derive from the original provider results and paid scope in the new runtime.
        path = overlay.build_packet(
            root,
            workdir,
            root / old_cap["parent_packet_path"],
            historical_basis=original["historical_partial"],
        )
        packet = checked(root, str(path))
        cap = checked(
            root,
            "ner/campaign/repairs/" + packet["offline_repair"] + "/repair.json",
            packet["offline_repair"],
        )
        compiler = {
            r: {
                name: manifests[r]["ingestion/ingestion/materials_ner/" + name]
                for name in old_cap["compiler"]
            }
            for r in manifests
        }
        capsule_equivalence(old_cap, cap, compiler[PARENT], compiler[CANDIDATE])
        packet_equivalence(old_packet, packet)
        compilations = repair.verify_packet(root, workdir, path, packet)
        require(
            set(compilations) == ({0, 1} if kind == "la" else {0}),
            "all_paid_windows_required",
        )
        for window, (_, compilation) in compilations.items():
            prior = checked(
                root,
                "ner/campaign/repairs/"
                + old_packet["offline_repair"]
                + f"/candidates-{window}.json",
            )
            require(
                compilation == prior
                and digest(prior)
                == old_packet["attempts"][window]["candidates_sha256"],
                "whole_compilation_changed",
            )
        if kind == "la":
            require(not compilations[1][1]["records"], "empty_window_changed")
        targets[packet["doi"]] = dict(
            old_packet_path=original[kind + "_packet_path"],
            old_packet_sha256=digest(old_packet),
            old_capsule_sha256=old_packet["offline_repair"],
            packet_path=str(path.relative_to(root)),
            packet_sha256=digest(packet),
            capsule_sha256=packet["offline_repair"],
            parent_packet_sha256=cap["parent_packet_sha256"],
        )
        selected[packet["doi"]] = digest(packet)
    sheet = review._sheet(root, partial.BATCH, selected, None, None, 4)
    source = partial.source_view(root, sheet)
    sheet_equivalence(old_sheet, sheet, targets)
    source_equivalence(old_source, source, old_sheet, sheet)
    plan = partial.build_plan(root, sheet, original["historical_partial"])
    partition_equivalence(old_partition, plan["partition"], source)
    old_plan = checked(
        root,
        "reports/partial-source-verifier-inspection/"
        + INSPECTION
        + "/partial-reuse-plan.json",
        inspection["plan_sha256"],
    )
    require(
        plan
        == {
            **old_plan,
            "target_sheet_sha256": digest(sheet),
            "target_input_sha256": digest(source),
            "partition": plan["partition"],
        },
        "verifier_plan_semantics_changed",
    )
    fresh = partial.fresh_input(source, plan["partition"])
    funds = checked(root, "control/campaign-budget.json")
    requests = request_plan(fresh, funds)
    old_requests = checked(
        root,
        "reports/laniga-partial-preflight/" + PREFLIGHT + "/request-plan.json",
        pre["request_plan_sha256"],
    )
    requests_equivalence(old_requests, requests)
    history = historical_attempts(root, rows, fresh, requests)
    money = funds_preflight(
        rows,
        funds,
        sum(r["worst_nanodollars"] for r in requests),
        datetime.now(timezone.utc),
    )
    try:
        partial.compose(root, sheet, plan, [])
    except ValueError as exc:
        require(
            str(exc) == "aps_partial_case_audit_fresh_parts_incomplete",
            "unexpected_completion_rejection",
        )
    else:
        raise ValueError("aps_partial_restage_unpaid_completion_accepted")
    require(
        fingerprint(root) == before and cache_state(root) == cache,
        "protected_state_changed",
    )
    report = dict(
        schema=POLICY,
        runtime_release=CANDIDATE,
        active_release=ACTIVE,
        parent_candidate_release=PARENT,
        original_stage_sha256=STAGE,
        original_preflight_sha256=PREFLIGHT,
        verifier_inspection_sha256=INSPECTION,
        historical_partial=original["historical_partial"],
        batch_id=partial.BATCH,
        targets=targets,
        sheet_sha256=digest(sheet),
        source_input_sha256=digest(source),
        partial_partition_sha256=digest(plan["partition"]),
        partial_reuse_plan_sha256=digest(plan),
        fresh_input_sha256=digest(fresh),
        request_plan_sha256=digest(requests),
        historical_attempts_sha256=digest(history),
        old_ledger_sha256=digest(rows),
        budget=money,
        whole_compilations_unchanged=True,
        all_fifteen_source_cases_unchanged=True,
        complete_ninety_eight_rows_verified=True,
        request_bodies_unchanged=True,
        old_negative_and_retired_history_preserved=True,
        unpaid_completion_rejected=True,
        reused_cases=6,
        changed_cases=5,
        unattempted_cases=4,
        denominator=15,
        request_count=2,
        protected_state_sha256=digest(before),
        production_changed=False,
        provider_calls=0,
        native_compatibility_verified=False,
        dispatch_authorized=False,
        scientific_acceptance=False,
        published=False,
    )
    pin = digest(report)
    folder = root / "reports/partial-source-restaging" / pin
    for name, value in {
        "sheet.json": sheet,
        "source-audit-input.json": source,
        "partition.json": plan["partition"],
        "partial-reuse-plan.json": plan,
        "fresh-input.json": fresh,
        "request-plan.json": requests,
        "historical-attempts.json": history,
    }.items():
        save(root, folder / name, value)
    output = (
        root / "reports" / ("aps-partial-source-verifier-restaging-" + pin + ".json")
    )
    save(root, output, report)
    require(
        fingerprint(root) == before and cache_state(root) == cache,
        "protected_state_changed_after_save",
    )
    return dict(
        report_path=str(output),
        report_sha256=pin,
        request_count=2,
        worst_nanodollars=money["proposed_total_worst_nanodollars"],
        dispatch_authorized=False,
    )
