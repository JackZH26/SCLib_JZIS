"""One-shot recovery of two exact new audit scopes in the held 500-paper cohort.

The retired failed scope is never retried. Preparation makes no provider call;
execution uses the frozen controller and shared budget ledger. A crash or failed
request remains held and cannot be automatically restarted through this entry.
"""

import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time

POLICY = "aps-bounded-audit-recovery/1"
PARENT = "ce799db48b3c3964458bb3bbd60ca1f04d469d953b6cd4b1b2711ab664ec0545"
CANDIDATE = "1ac1793e99d982cc6948689fcbd9607d880a59afcf243880217a6a0e873e51d9"
HELD = "source_audit_failed:campaign-1796578862795751000-audit.log"
FAILED = "53b04197a34bd897df8fbd382e418c8fbd554d00ab57970126e9105c6f657594"
FAILED_JOB = "a7ba74b4449aec346b588eb6a3ca392936a9a223c92ef79a76399c5cb4d538fe"
VP = "2f478ad9f2f1d4eb5dc02d8a24a2db703cdc0ac017fe646824f43920d44afe3a"
FRESH = "8de095d4949224f6c592e026837cbe3012349af01aa33210982d39c55381d770"
EXPECTED = {
    VP: (
        "28b709668caac2b2d7f3353e45f815d359b1308fea34bae5fb0cba5f891c1e77",
        "f4b3f0e572999ea15d58a29001c47cabb43b88c432027640a8d44983605df290",
        "7bc7183619ea3300543ed9c7ab1fb1106ac9ac668fdec94436f1604dd16a8097",
        18_589_750,
    ),
    FRESH: (
        "5534d9a216590738d17eaa74c5bb2f228a422f62e94c174848c23cfcce243f4f",
        "687c20e43535df107c92364528342cd58353b782f171b9305a775ad8d83d19f7",
        "d22a36ff2a3da2fcefd6b7837297a96750a3eddd60efe9372a91f03eff2270b6",
        14_312_250,
    ),
}


def require(ok, reason):
    if not ok:
        raise ValueError("aps_bounded_recovery_" + reason)


def raw(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def digest(value):
    return hashlib.sha256(raw(value)).hexdigest()


def read(path):
    return json.loads(Path(path).read_bytes())


def ledger(root):
    with sqlite3.connect(
        (root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        rows = [dict(r) for r in db.execute("SELECT * FROM attempts ORDER BY job_id")]
        holds = [dict(r) for r in db.execute("SELECT * FROM campaign_hold")]
    require(
        not holds
        and all(r["state"] == "settled" and r["assessed"] is not None for r in rows),
        "unsettled_ledger",
    )
    known = {r["job_id"] for r in rows}
    for path in (root / "ner/campaign/attempts").iterdir():
        require(
            path.is_dir() and not path.is_symlink() and path.name in known,
            "orphan_attempt",
        )
    return rows


def initial_gate(status, rows):
    require(
        status.get("state") == "held"
        and status.get("reason") == HELD
        and status.get("error_type") == "ValueError",
        "different_hold",
    )
    require(
        len(rows) == 3514 and sum(r["assessed"] for r in rows) == 5_126_117_975,
        "baseline_ledger_changed",
    )
    require(
        all(r["state"] == "settled" and r["assessed"] is not None for r in rows),
        "unsettled_ledger",
    )
    require(
        not {v[1] for v in EXPECTED.values()}.intersection(r["job_id"] for r in rows),
        "new_scope_already_attempted",
    )


def check_growth(before, after, expected_jobs):
    old = {r["job_id"]: r for r in before}
    new = {r["job_id"]: r for r in after}
    require(all(new.get(k) == v for k, v in old.items()), "historical_charge_changed")
    require(set(new) - set(old) == set(expected_jobs), "unexpected_new_attempt")
    require(
        all(
            new[j]["state"] == "settled" and new[j]["assessed"] is not None
            for j in expected_jobs
        ),
        "new_attempt_not_settled",
    )
    for batch, (_, job, _, maximum) in EXPECTED.items():
        if job in expected_jobs:
            require(
                0 <= new[job]["assessed"] <= maximum
                and new[job]["doi"] == "source-audit:" + batch,
                "new_charge_or_scope_changed",
            )


def protected(root):
    prefixes = [
        "control",
        "state/campaign/cohort500-measurement",
        "state/campaign/incomplete-audit-current",
        "state/campaign/staged-repair-current",
    ]
    paths = [root / "state/campaign/queue.sqlite3"]
    for prefix in prefixes:
        paths.extend(p for p in (root / prefix).rglob("*") if p.is_file())
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(paths)
    }


def context(root):
    from aps_ner_cohort500 import supervised
    from ingestion.materials_ner import aps_ner_audit

    supervised(root)
    release = Path(aps_ner_audit.__file__).resolve().parents[4]
    require(release.name == CANDIDATE, "explicit_candidate_required")
    manifest = (release / "manifest.json").read_bytes()
    require(hashlib.sha256(manifest).hexdigest() == CANDIDATE, "manifest_changed")
    for name, pin in json.loads(manifest)["files"].items():
        path = release / "site" / name
        require(
            path.resolve(strict=True) == path and path.is_relative_to(release / "site"),
            "release_path",
        )
        require(
            hashlib.sha256(path.read_bytes()).hexdigest() == pin, "release_file_changed"
        )
    with (root / "state/campaign/controller.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return release
        fcntl.flock(lock, fcntl.LOCK_UN)
    raise ValueError("aps_bounded_recovery_parent_lock_required")


def compatibility(root, pin):
    path = (
        root / "reports" / ("aps-native-source-runtime-compatibility-" + pin + ".json")
    )
    value = read(path)
    require(
        hashlib.sha256(path.read_bytes()).hexdigest() == pin,
        "compatibility_report_changed",
    )
    runs = value["runtime_replays"]
    require(
        value["schema"] == "aps-native-source-runtime-compatibility/1"
        and [r["release"] for r in runs] == [PARENT, CANDIDATE]
        and runs[0]["source_sha256"] == runs[1]["source_sha256"]
        and [r["rows"] for r in runs] == [2, 2],
        "source_compatibility_missing",
    )
    return pin


def prepare(root, compatibility_sha256):
    import aps_ner_campaign as campaign
    import aps_ner_cohort500 as cohort
    from ingestion.materials_ner import (
        aps_case_audit_v2 as composite,
        aps_case_reuse as reuse,
    )
    from ingestion.materials_ner import (
        aps_incomplete_quarantine as incomplete,
        aps_ner_audit as audit,
        aps_review as review,
        aps_local_cache as cache,
    )
    from ingestion.materials_ner.aps_audit_context_upgrade import required_context

    root = Path(root).resolve(strict=True)
    release = context(root)
    software = root.parent / "materials-aps-ner-software"
    require((software / "current").resolve().name == PARENT, "parent_not_active")
    before = protected(root)
    status = read(root / "state/campaign/status.json")
    rows = ledger(root)
    initial_gate(status, rows)
    cfg = campaign.admission(
        root
    )  # Existing key-03 only; credentials are never printed.
    cohort.active_scope(root, cfg)
    cohort.budget_contract(read(root / "control/campaign-budget.json"))
    papers = cohort.checkpoint.queue_rows(root)[400:500]
    require(
        len(papers) == 100
        and all(r["state"] == "awaiting_source_review" for r in papers),
        "extraction_changed",
    )

    def packets(batch):
        return {
            r["doi"]: digest(read(r["packet_path"]))
            for r in papers
            if r["batch_id"] == batch
        }

    quarantined = incomplete.replay_if_present(root, FAILED, packets(FAILED))
    require(
        quarantined is not None and quarantined["unresolved_selected_rows"] == 6,
        "retired_scope_not_quarantined",
    )
    compatibility(root, compatibility_sha256)
    # Fresh capacity only; no database operation or external source download.
    remote = subprocess.run(
        [
            "ssh",
            "-4",
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "ConnectTimeout=10",
            "jzis-vps2",
            "df -Pk /data/sclib/aps-ner-v1",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    vps_free = int(remote.stdout.splitlines()[-1].split()[3]) * 1024
    require(
        vps_free >= 64 * 1024**3
        and shutil.disk_usage(root).free >= 100 * 1024**3
        and len(cache.inventory(root)[1]) <= 200,
        "capacity",
    )
    reports, scopes = [], []
    funds = read(root / "control/campaign-budget.json")
    for batch in sorted({r["batch_id"] for r in papers}):
        if batch == FAILED:
            continue
        if batch not in EXPECTED:
            pointer = read(root / "state/campaign/audit-current" / (batch + ".json"))
            saved = read(pointer["report_path"])
            require(digest(saved) == pointer["report_sha256"], "prior_audit_changed")
            if saved.get("state") == "no_eligible_candidates_requires_coverage_review":
                prior = campaign.prepared_review(root, batch)
                sheet = review._sheet(
                    root,
                    batch,
                    packets(batch),
                    None,
                    None,
                    prior.get("audit_context_version", 2),
                )
                require(not sheet["sample_row_ids"], "empty_scope_changed")
            else:
                replay = campaign.completed_audit(
                    root,
                    batch,
                    packets(batch),
                    required_context_version=required_context(root, batch),
                )
                require(
                    replay is not None and digest(replay) == digest(saved),
                    "prior_audit_replay_changed",
                )
            reports.append(pointer)
            continue
        pointer_path = root / "state/campaign/review-current" / (batch + ".json")
        prior_pointer = read(pointer_path)
        prior = campaign.prepared_review(root, batch)
        sheet = read(prior["sheet_path"])
        require(
            campaign.same_review_packets(sheet, packets(batch)),
            "prepared_packets_changed",
        )
        prepared = review.prepare_review(
            root,
            batch,
            packet_ids=packets(batch),
            sample_limit=None,
            context_version=prior["audit_context_version"],
            **(
                {"retained_quarantines": sheet["retained_source_quarantines"]}
                if sheet.get("retained_source_quarantines")
                else {}
            ),
        )
        source = read(prepared["audit_input_path"])
        if batch == VP:
            require(
                prior["audit_request_policy"] == composite.POLICY, "vp_policy_changed"
            )
            target_sheet = read(prepared["sheet_path"])
            reuse_plan = read(
                Path(prepared["sheet_path"]).parent / "case-reuse-plan.json"
            )
            reuse.verify(root, target_sheet, reuse_plan)
            composite.prior_info(root, reuse_plan)
            source = reuse.fresh_input(source, reuse_plan)
            composite.preflight_attempts(root, source)
            request_policy = composite.POLICY
        else:
            require(
                not any(r["doi"] == "source-audit:" + batch for r in rows),
                "fresh_batch_already_attempted",
            )
            request_policy = audit.ROW_POLICY
        pieces = audit.chunks(source, policy=audit.ROW_POLICY)
        require(len(pieces) == 1 and len(source["cases"]) == 3, "request_scope_changed")
        piece = pieces[0]
        body = audit.request_body(piece, policy=audit.ROW_POLICY)
        maximum = audit.budget.maximum_cost(funds, len(raw(body)) + 1024, 12000)
        actual = (
            digest(source),
            audit.job_id(source, piece, policy=audit.ROW_POLICY),
            digest(body),
            maximum,
        )
        require(actual == EXPECTED[batch], "request_identity_changed")
        prepared.update(
            audit_context_version=prior["audit_context_version"],
            audit_request_policy=request_policy,
        )
        report_path = (
            root
            / "state/campaign/reviews"
            / batch
            / (prepared["sheet_sha256"] + "-bounded-v4.json")
        )
        scopes.append(
            dict(
                batch_id=batch,
                ordinal=min(r["ordinal"] for r in papers if r["batch_id"] == batch),
                prepared=prepared,
                report_path=str(report_path),
                prior_pointer=prior_pointer,
                job_id=actual[1],
                request_sha256=actual[2],
                worst_nanodollars=maximum,
            )
        )
    require({s["batch_id"] for s in scopes} == set(EXPECTED), "scope_not_exact")
    require(
        protected(root) == before
        and ledger(root) == rows
        and read(root / "state/campaign/status.json") == status,
        "preparation_changed_campaign",
    )
    return dict(
        schema=POLICY,
        prepared_at_epoch=time.time(),
        candidate_release=release.name,
        parent_release=PARENT,
        compatibility_sha256=compatibility_sha256,
        tool_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        source_status=status,
        protected=before,
        ledger=rows,
        prior_reports=reports,
        scopes=scopes,
        failed_batch=FAILED,
        failed_scope_new_requests=0,
        new_requests=2,
        worst_nanodollars=sum(s["worst_nanodollars"] for s in scopes),
        scientific_acceptance=False,
        published=False,
    )


def execute(root, plan):
    import aps_ner_campaign as campaign
    import aps_ner_cohort500 as cohort
    from ingestion.materials_ner import (
        aps_incomplete_quarantine as incomplete,
        aps_resources as resources,
    )
    from ingestion.materials_ner.aps_control import put_once, encoded

    root = Path(root).resolve(strict=True)
    release = context(root)
    require(
        plan["schema"] == POLICY
        and plan["tool_sha256"]
        == hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "plan_or_tool_changed",
    )
    require(0 <= time.time() - plan["prepared_at_epoch"] < 900, "fresh_plan_required")
    require(
        plan["new_requests"] == 2
        and plan["worst_nanodollars"] == 32_902_000
        and plan["failed_scope_new_requests"] == 0,
        "request_bound_changed",
    )
    require(
        protected(root) == plan["protected"]
        and ledger(root) == plan["ledger"]
        and read(root / "state/campaign/status.json") == plan["source_status"],
        "state_changed_after_plan",
    )
    # Rebuild immediately, before activation or requests. Ignore only its clock.
    fresh = prepare(root, plan["compatibility_sha256"])
    require(
        {k: v for k, v in fresh.items() if k != "prepared_at_epoch"}
        == {k: v for k, v in plan.items() if k != "prepared_at_epoch"},
        "fresh_preflight_changed",
    )
    journal = root / "state/campaign/bounded-audit-recovery" / digest(plan)
    require(not journal.exists(), "one_shot_already_started")
    journal.mkdir(parents=True, mode=0o700)
    put_once(journal / "intent.json", encoded(plan))
    software = root.parent / "materials-aps-ner-software"
    require((software / "current").resolve().name == PARENT, "parent_not_active")
    reports = [read(p["report_path"]) for p in plan["prior_reports"]]
    completed = []
    try:
        # The current link is the only software activation mutation. Frozen old
        # releases, scientific verdicts and all control policies stay intact.
        link = software / (".bounded-activation-" + digest(plan))
        require(not link.exists() and not link.is_symlink(), "activation_path_exists")
        link.symlink_to(release)
        os.replace(link, software / "current")
        put_once(journal / "activated.json", encoded(dict(release=CANDIDATE)))
        for scope in plan["scopes"]:
            batch = scope["batch_id"]
            require(
                read(root / "state/campaign/review-current" / (batch + ".json"))
                == scope["prior_pointer"],
                "review_pointer_changed",
            )
            put_once(Path(scope["report_path"]), encoded(scope["prepared"]))
            resources.write_state(
                root / "state/campaign/review-current" / (batch + ".json"),
                dict(
                    report_path=scope["report_path"],
                    report_sha256=digest(scope["prepared"]),
                ),
            )
            resources.write_state(
                root / "state/campaign/status.json",
                dict(
                    state="auditing",
                    action="audit",
                    batch_id=batch,
                    phase_papers=500,
                    at=campaign.stamp(),
                    pid=os.getpid(),
                    bounded_recovery_sha256=digest(plan),
                ),
            )
            campaign.worker(root, "audit", scope["ordinal"])
            completed.append(scope["job_id"])
            check_growth(plan["ledger"], ledger(root), completed)
            pointer = read(root / "state/campaign/audit-current" / (batch + ".json"))
            report = read(pointer["report_path"])
            require(digest(report) == pointer["report_sha256"], "audit_report_changed")
            reports.append(report)
            put_once(journal / (batch + "-complete.json"), encoded(pointer))
        cfg = campaign.policy(root)
        partial = incomplete.replay_if_present(
            root, FAILED, campaign.batch_packets(root, FAILED, 500)
        )
        require(partial is not None, "incomplete_scope_lost")
        cohort.active_scope(root, cfg)
        require(protected(root) == plan["protected"], "protected_state_changed")
        value = dict(
            incomplete.controller_result(root, reports, [partial]),
            at=campaign.stamp(),
            phase_papers=500,
            bounded_recovery_sha256=digest(plan),
        )
        resources.write_state(root / "state/campaign/status.json", value)
        resources.write_state(
            root / "state/campaign/notification-pending.json",
            {**value, "budget": campaign.status(root)["budget"]},
        )
        put_once(
            journal / "complete.json",
            encoded(
                dict(
                    new_jobs=completed,
                    state=value["state"],
                    scientific_acceptance=False,
                    complete_pipeline_papers_per_hour=None,
                )
            ),
        )
        return dict(
            state=value["state"],
            new_jobs=completed,
            journal_path=str(journal),
            source_review_complete=False,
            published=False,
        )
    except BaseException as error:
        value = dict(
            state="held",
            at=campaign.stamp(),
            reason="bounded_audit_recovery_failed",
            error_type=type(error).__name__,
            bounded_recovery_sha256=digest(plan),
        )
        resources.write_state(root / "state/campaign/status.json", value)
        resources.write_state(root / "state/campaign/notification-pending.json", value)
        put_once(journal / "failed.json", encoded(value))
        raise
