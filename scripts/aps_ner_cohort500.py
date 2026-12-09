"""Admit and measure only the next 100 APS papers, retaining all prior holds.

This component does not raise budgets, change scientific dispositions, switch
keys, delete VPS originals, or admit data to production. Its write operations
run as supervised children of the existing, locked campaign controller.
"""

from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import time

import aps_ner_cohort_checkpoint as checkpoint

CHECKPOINT = "4d399a2185a00ebf72111c5c535bee95519d64a20e56a47064d06cda4e67021b"
PACKING = "aps-coverage-source-packing/1"
SCHEMA = "aps-phase500-transition/1"
PRIOR, TARGET = 400, 500
NANO_WORST_REQUEST = 27_500_000
GIB = 1024**3
read, digest, canonical = checkpoint.read, checkpoint.digest, checkpoint.canonical


def require(ok, reason):
    if not ok:
        raise ValueError("aps_cohort500_" + reason)


def runtime_release():
    release = Path(__file__).resolve().parents[2]
    raw = (release / "manifest.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == release.name, "runtime_manifest_changed")
    manifest = json.loads(raw)
    for name in ("aps_ner_cohort500.py", "aps_ner_cohort_checkpoint.py"):
        require(
            hashlib.sha256((release / "site/scripts" / name).read_bytes()).hexdigest()
            == manifest["files"]["scripts/" + name],
            "runtime_entrypoint_changed",
        )
    return release.name


def reference(root, name):
    return checkpoint.reference(root, name)


def budget_contract(funds):
    require(
        funds["schema"] == "aps-ner-campaign-budget/1"
        and funds["full_cap_usd"] == "400"
        and funds["phase_cap_usd"] == "25"
        and funds["daily_cap_usd"] == "40"
        and funds["daily_timezone"] == "Asia/Singapore"
        and funds["period_end"] == "2027-01-01T00:00:00+00:00"
        and funds["automatic_key_switch"] is False,
        "budget_contract_changed",
    )


def next_config(config, funds, money):
    budget_contract(funds)
    require(
        config["phase_papers"] == PRIOR
        and config["papers"] == 28307
        and config["key_slot"] == "key-03"
        and config["automatic_deletion"] is False
        and config["automatic_key_switch"] is False
        and config["source_scope"] == "full_text",
        "control_contract_changed",
    )
    require(
        money["hold"] is None
        and money["reserved_nanodollars"] == 0
        and money["committed_nanodollars"] == money["settled_nanodollars"]
        and money["committed_nanodollars"] + NANO_WORST_REQUEST < 25 * 10**9,
        "unsettled_or_exhausted_budget",
    )
    return {
        **config,
        "phase_papers": TARGET,
        "cohort_checkpoint_sha256": CHECKPOINT,
        "coverage_packing_policy": PACKING,
    }


def validate_active_config(root, config):
    ref, report = reference(root, "phase500-current.json")
    proof = checkpoint.read_reference(root, report["checkpoint"])
    prior = checkpoint.read_reference(root, proof["unchanged_prior200_admission"])
    funds = read(root / "control/campaign-budget.json")
    require(
        report["schema"] == SCHEMA
        and report["phase500_ready"] is True
        and report["checkpoint"]["report_sha256"] == CHECKPOINT
        and report["before_config"] == prior["after_config"]
        and funds == report["before_funds"] == report["after_funds"]
        and report["after_config"]
        == next_config(report["before_config"], funds, report["budget"])
        and config == report["after_config"]
        and config["phase_papers"] == TARGET
        and config["cohort_checkpoint_sha256"] == CHECKPOINT
        and config["coverage_packing_policy"] == PACKING,
        "active_scope_changed",
    )
    return ref, report


def prior_unchanged(root, report, config):
    """Rebind retained decisions, without restoring or billing old source.

    New queue rows, costs and lifecycle timestamps may advance. The preceding
    400 papers, their packets, review decisions and policy controls may not.
    """
    require(
        report["schema"] == SCHEMA
        and report["phase500_ready"] is True
        and config == report["after_config"]
        and config["phase_papers"] == TARGET
        and config["cohort_checkpoint_sha256"] == CHECKPOINT
        and config["coverage_packing_policy"] == PACKING,
        "active_scope_changed",
    )
    proof = checkpoint.read_reference(root, report["checkpoint"])
    require(report["checkpoint"]["report_sha256"] == CHECKPOINT, "checkpoint_changed")
    rows = checkpoint.queue_rows(root)
    require(
        len(rows) == 28307
        and len(report["prior_queue_rows"]) == PRIOR
        and rows[:PRIOR] == report["prior_queue_rows"],
        "prior_queue_changed",
    )
    require(
        {r["doi"]: digest(read(r["packet_path"])) for r in rows[:PRIOR]}
        == proof["snapshot"]["packets"],
        "prior_packets_changed",
    )
    for relative, pin in proof["snapshot"]["controls_and_pointers"].items():
        if relative in {"control/campaign.json", "state/campaign/status.json"}:
            continue
        require(
            hashlib.sha256((root / relative).read_bytes()).hexdigest() == pin,
            "prior_control_or_review_changed",
        )
    return rows


def active_scope(root, config):
    ref, report = validate_active_config(root, config)
    prior_unchanged(root, report, config)
    return ref, report


def review_floor(config):
    return PRIOR if config["phase_papers"] == TARGET else 0


def worker_scope(root, config, action, ordinal):
    if config["phase_papers"] != TARGET:
        return
    supervised(root)
    active_scope(root, config)
    if action in {"collect", "ner", "review", "audit"}:
        require(PRIOR <= ordinal < TARGET, "worker_outside_new_cohort")


def coverage_scope(root):
    from aps_ner_campaign import policy

    config = policy(root)
    ref, report = active_scope(root, config)
    rows = checkpoint.queue_rows(root)[:TARGET]
    require(
        len(rows) == TARGET
        and [r["ordinal"] for r in rows] == list(range(TARGET))
        and all(
            r["state"] in {"awaiting_source_review", "reused_awaiting_review"}
            for r in rows
        ),
        "coverage_extraction_incomplete",
    )
    old_batches = {r["batch_id"] for r in rows[:PRIOR]}
    new_batches = {r["batch_id"] for r in rows[PRIOR:]}
    require(
        None not in old_batches | new_batches and not old_batches & new_batches,
        "coverage_batch_boundary_changed",
    )
    return dict(
        phase400_transition=ref,
        checkpoint=report["checkpoint"],
        batch_ids=sorted(new_batches),
        new_papers={r["doi"]: digest(read(r["packet_path"])) for r in rows[PRIOR:]},
        prior_papers=PRIOR,
        new_paper_count=TARGET - PRIOR,
        selection="Every empty window and held candidate in new papers 400..499; "
        "all preceding source decisions and unresolved windows remain retained.",
    )


def live_capacity(root):
    from ingestion.materials_ner import aps_capacity, aps_local_cache, aps_resources

    cache = aps_local_cache.policy(root)
    require(
        cache is not None and cache["max_local_papers"] == 200, "cache_policy_required"
    )
    _, present = aps_local_cache.inventory(root)
    require(len(present) <= 200, "local_cache_exceeded")
    rows = checkpoint.queue_rows(root)
    require(
        {r["doi"].lower() for r in rows[PRIOR : PRIOR + 20]} <= present,
        "prefetch_missing",
    )
    local_bytes = aps_capacity.project_bytes(root)
    code = (
        "import json,shutil,socket; "
        "assert socket.gethostname().split('.')[0]=='srv1554116'; "
        "print(json.dumps({'free':shutil.disk_usage('/data/sclib/aps-ner-v1').free}))"
    )
    proc = subprocess.run(
        [
            "ssh",
            "-4",
            "-T",
            "-oBatchMode=yes",
            "-oStrictHostKeyChecking=yes",
            "-oConnectTimeout=15",
            "jzis-vps2",
            shlex.join(["python3", "-B", "-c", code]),
        ],
        capture_output=True,
        text=True,
        timeout=45,
        check=True,
    )
    remote = json.loads(proc.stdout)
    additional = max(4 * GIB, 2 * local_bytes)
    value = dict(
        observed_at_epoch=time.time(),
        mac_free=shutil.disk_usage(root).free,
        vps_free=remote["free"],
        local_project_bytes=local_bytes,
        additional_bytes_each_host=additional,
        local_dois=len(present),
        max_local_dois=200,
        mac_floor=100 * GIB,
        vps_floor=64 * GIB,
        method="Only 100 new papers: two times current whole retained Mac footprint, "
        "minimum 4 GiB per host; existing per-write byte and 200-DOI guards remain mandatory.",
    )
    validate_capacity(value)
    sample = read(root / "state/campaign/resources.json")
    require(
        0 <= time.time() - sample["observed_at_epoch"] < 20
        and aps_resources.permits(sample)
        and not sample.get("memory_soft_hold")
        and not sample.get("emergency_hold"),
        "host_resource_gate",
    )
    return value, sample


def validate_capacity(value):
    require(
        value["local_dois"] <= value["max_local_dois"] == 200
        and value["mac_floor"] == 100 * GIB
        and value["vps_floor"] == 64 * GIB
        and value["additional_bytes_each_host"] >= 4 * GIB
        and value["mac_free"] - value["additional_bytes_each_host"]
        >= value["mac_floor"]
        and value["vps_free"] - value["additional_bytes_each_host"]
        >= value["vps_floor"]
        and value["local_project_bytes"] + value["additional_bytes_each_host"]
        <= 128 * GIB,
        "capacity_forecast_failed",
    )


def money(root, funds):
    from ingestion.materials_ner import aps_ner_budget as budget

    budget_contract(funds)
    with closing(budget.open_ledger(root / "ner/campaign")) as db:
        budget.campaign_admission(db, funds, NANO_WORST_REQUEST)
        return budget.totals(db)


def supervised(root):
    from ingestion.materials_ner import aps_resources

    require(
        os.environ.get("SCLIB_APS_RESOURCE_ROOT") == str(root), "supervisor_required"
    )
    aps_resources.before_dispatch()


def prepare(root):
    from aps_ner_campaign import admission
    from ingestion.materials_ner import aps_resources

    supervised(root)
    before = checkpoint.snapshot(root)
    ref, proof = reference(root, "cohort-checkpoint-current.json")
    require(
        ref["report_sha256"] == CHECKPOINT and proof["snapshot"] == before,
        "stale_checkpoint",
    )
    require(
        proof["fresh_replay_papers"] == 200
        and proof["candidate_count"] == 533
        and proof["disposition_counts"] == {"accepted": 107, "quarantined": 426}
        and proof["all_prior_publication_holds_retained"] is True,
        "scientific_checkpoint_changed",
    )
    config = admission(root)
    funds = read(root / "control/campaign-budget.json")
    cost = money(root, funds)
    after = next_config(config, funds, cost)
    capacity, resource = live_capacity(root)
    require(checkpoint.snapshot(root) == before, "checkpoint_changed_during_admission")
    value = dict(
        schema=SCHEMA,
        phase500_ready=True,
        prepared_at_epoch=time.time(),
        before_config=config,
        after_config=after,
        before_funds=funds,
        after_funds=funds,
        budget=cost,
        checkpoint=ref,
        prior_queue_rows=checkpoint.queue_rows(root)[:PRIOR],
        capacity=capacity,
        host_resources=resource,
        runtime_release=runtime_release(),
        additional_papers=100,
        prior_papers=PRIOR,
        target_papers=TARGET,
        budget_reset=False,
        budget_increase=False,
        automatic_key_switch=False,
        all_prior_publication_holds_retained=True,
        provider_calls=0,
        scientific_acceptance=False,
        published=False,
    )
    ref = checkpoint.publish(root, "aps-phase500-transition", value)
    aps_resources.write_state(root / "state/campaign/phase500-current.json", ref)
    return ref


def apply(root):
    from ingestion.materials_ner import aps_resources

    supervised(root)
    ref, report = reference(root, "phase500-current.json")
    require(
        report["schema"] == SCHEMA
        and report["phase500_ready"] is True
        and 0 <= time.time() - report["prepared_at_epoch"] <= 3600
        and report["runtime_release"] == runtime_release(),
        "transition_expired_or_runtime_changed",
    )
    funds = read(root / "control/campaign-budget.json")
    require(funds == report["before_funds"] == report["after_funds"], "budget_changed")
    require(money(root, funds) == report["budget"], "ledger_changed_before_apply")
    require(
        next_config(report["before_config"], funds, report["budget"])
        == report["after_config"],
        "transition_control_changed",
    )
    config = read(root / "control/campaign.json")
    proof = checkpoint.read_reference(root, report["checkpoint"])
    if config == report["before_config"]:
        require(
            checkpoint.snapshot(root) == proof["snapshot"],
            "checkpoint_changed_before_apply",
        )
    else:
        active_scope(root, config)
    # Recheck both free-space floors immediately before opening the bounded scope.
    live_capacity(root)
    aps_resources.write_state(root / "control/campaign.json", report["after_config"])
    aps_resources.write_state(
        root / "state/campaign/status.json",
        dict(
            state="ready_to_run",
            at=datetime.now(timezone.utc).isoformat(),
            phase_papers=TARGET,
            transition=ref,
            scientific_acceptance=False,
            published=False,
        ),
    )


def advance(root):
    import fcntl
    from aps_ner_campaign import PROJECT
    from ingestion.materials_ner import aps_resources

    with (root / "state/campaign/controller.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        config = read(root / "control/campaign.json")
        state = read(root / "state/campaign/status.json")
        if config["phase_papers"] == TARGET:
            active_scope(root, config)
            require(
                state["state"] == "ready_to_run", "already_started_use_normal_resume"
            )
            return
        require(state["state"] == "awaiting_phase_calibration", "prior_phase_not_ready")
        for operation in ("prepare", "apply"):
            output = root / "reports" / f"cohort500-{time.time_ns()}-{operation}.log"
            result = aps_resources.guarded_process(
                root,
                [
                    sys.executable,
                    "-B",
                    str(Path(__file__).resolve()),
                    operation,
                    "--root",
                    str(root),
                ],
                output=output,
                env={"SCLIB_APS_PROJECT_DIR": str(PROJECT)},
            )
            require(result["exit_code"] == 0, operation + "_failed:" + output.name)


MILESTONES = (
    "started",
    "extraction_completed",
    "review_preparation_completed",
    "source_audit_completed",
    "coverage_diagnostic_completed",
)


def milestone(root, name):
    from aps_ner_campaign import policy
    from ingestion.materials_ner import aps_ner_budget as budget, aps_resources

    config = policy(root)
    if config["phase_papers"] != TARGET:
        return
    require(name in MILESTONES, "unknown_milestone")
    folder = root / "state/campaign/cohort500-measurement"
    pointer = folder / (name + ".json")
    if pointer.exists():
        prior = checkpoint.read_reference(root, read(pointer))
        require(
            prior["milestone"] == name and prior["checkpoint_sha256"] == CHECKPOINT,
            "milestone_changed",
        )
        return
    position = MILESTONES.index(name)
    require(
        all((folder / (s + ".json")).exists() for s in MILESTONES[:position]),
        "milestone_out_of_order",
    )
    with closing(budget.open_ledger(root / "ner/campaign")) as db:
        cost = budget.totals(db)
    require(
        cost["hold"] is None and cost["reserved_nanodollars"] == 0,
        "milestone_unsettled_cost",
    )
    ref, _ = reference(root, "phase500-current.json")
    rows = checkpoint.queue_rows(root)[PRIOR:TARGET]
    if name != "started":
        require(
            all(r["state"] == "awaiting_source_review" for r in rows),
            "milestone_extraction_incomplete",
        )
    value = dict(
        schema="aps-cohort-throughput-milestone/1",
        milestone=name,
        at=datetime.now(timezone.utc).isoformat(),
        at_epoch=time.time(),
        checkpoint_sha256=CHECKPOINT,
        transition=ref,
        prior_papers=PRIOR,
        new_papers=TARGET - PRIOR,
        budget=cost,
        queue_sha256=digest(rows),
        scientific_acceptance=False,
        published=False,
    )
    if name == "coverage_diagnostic_completed":
        ref, coverage = reference(root, "coverage-phase500-current.json")
        value.update(
            coverage=ref, unresolved_diagnostic_cases=len(coverage["requires_followup"])
        )
    if position:
        start = checkpoint.read_reference(root, read(folder / "started.json"))
        elapsed = value["at_epoch"] - start["at_epoch"]
        require(elapsed > 0, "clock_moved_backwards")
        value.update(
            elapsed_seconds=elapsed,
            papers_per_hour=(TARGET - PRIOR) * 3600 / elapsed,
            settled_cost_since_start=cost["settled_nanodollars"]
            - start["budget"]["settled_nanodollars"],
        )
    new_ref = checkpoint.publish(root, "aps-cohort500-" + name, value)
    aps_resources.write_state(pointer, new_ref)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["prepare", "apply"])
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    (prepare if args.operation == "prepare" else apply)(args.root)
