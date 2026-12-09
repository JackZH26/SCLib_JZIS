"""Bind a zero-provider WN registration plan and probe its real queue gate.

This entry point does not register a decision or activate a runtime. A source
review that is complete in staging still needs a compatible, verified relation
to the retained partial-resolution record before its queue pointer may move.
"""

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import shutil
import sqlite3
from zoneinfo import ZoneInfo

import aps_ner_wn_reviewed_native_compatibility as native
from aps_ner_partial_transaction_prepare import protected_snapshot, rows

POLICY = "aps-wn-zero-provider-registration-preparation/1"
SOURCE = "a8bfbdb2691019d862c6c71372d3076ebc31d32ff2183338e151d3204249f34e"
CAPSULE = "17506bedb9542deb0102e049f8c9e8262f664189e6d6d0c4027b1b3218c35171"
BATCH = "53b04197a34bd897df8fbd382e418c8fbd554d00ab57970126e9105c6f657594"
DOI = "10.1103/cjqb-59d6"
PACKET = "e1d6fb1533440165301754b3c6993fcb8c02e38b6251384feed71f3dd0334e73"
OLD_PACKET = "aaebf4b901047dff77b9b4e3dad896b224afbafaed9e22fa56d86ee8de85c0fc"
RESOLUTION = "87e3d0b4f10015a9498ca347ccad2049d05951340cad2f180b81a5496e1a9b3c"
MISMATCH = "aps_partial_case_audit_resolved_packet_scope_changed"
checked, digest = native.checked, native.digest


def require(ok, reason):
    if not ok:
        raise ValueError("aps_wn_registration_" + reason)


def selectors(sheet):
    return {doi: c["receipts"][0] for doi, c in sheet["coverage"].items()}


def queue_plan(before, new_path):
    require(len(before) == 28307, "queue_size")
    matches = [r for r in before if r["doi"] == DOI]
    require(len(matches) == 1, "queue_target_count")
    old = matches[0]
    require(
        old["ordinal"] == 477
        and old["batch_id"] == BATCH
        and old["state"] == "awaiting_source_review"
        and Path(old["packet_path"]).name == "packet-" + OLD_PACKET + ".json"
        and Path(new_path).name == "packet-" + PACKET + ".json",
        "queue_target_scope",
    )
    new = {**old, "packet_path": new_path}
    proposed = [new if r["doi"] == DOI else r for r in before]
    require(
        sum(a != b for a, b in zip(before, proposed, strict=True)) == 1,
        "single_packet_change",
    )
    return dict(
        before=old,
        after=new,
        old_queue_sha256=digest(before),
        proposed_queue_sha256=digest(proposed),
        other_queue_rows_unchanged=28306,
    )


def zero_budget(ledger, funds, now):
    require(
        now.tzinfo is not None
        and datetime.fromisoformat(funds["period_start"])
        <= now
        < datetime.fromisoformat(funds["period_end"]),
        "budget_period",
    )
    expected = dict(
        full_cap_usd="400",
        phase_cap_usd="25",
        daily_cap_usd="40",
        daily_timezone="Asia/Singapore",
        automatic_key_switch=False,
        period_end="2027-01-01T00:00:00+00:00",
    )
    require(all(funds.get(k) == v for k, v in expected.items()), "budget_contract")
    require(
        len(ledger) == 3520
        and len({r["job_id"] for r in ledger}) == 3520
        and all(
            r["state"] == "settled"
            and type(r["assessed"]) is int
            and r["assessed"] >= 0
            for r in ledger
        )
        and digest(ledger) == native.LEDGER,
        "exact_settled_ledger",
    )
    total = sum(r["assessed"] for r in ledger)
    start = now.astimezone(ZoneInfo("Asia/Singapore")).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    require(
        all(datetime.fromisoformat(r["at"]).tzinfo is not None for r in ledger),
        "ledger_clock",
    )
    daily = sum(
        r["assessed"] for r in ledger if datetime.fromisoformat(r["at"]) >= start
    )
    require(
        total == 5143600275 and total <= 25 * 10**9 and daily <= 40 * 10**9,
        "budget_cap",
    )
    return dict(
        settled_nanodollars=total,
        today_settled_nanodollars=daily,
        proposed_cost_nanodollars=0,
        proposed_reserve_nanodollars=0,
        provider_calls=0,
        balance_claimed=False,
        checked_at=now.isoformat(),
        budget_config_sha256=digest(funds),
        ledger_sha256=digest(ledger),
    )


def decision(response, source):
    require(
        response["schema"] == "responses_wn_scoped_claim_reuse/1"
        and response["provider_generated"] is False,
        "explicit_derived_review_required",
    )
    p = response["scoped_claim_reuse"]
    require(
        p["new_provider_calls"] == p["new_independent_votes"] == 0
        and p["denominator"] == 15
        and p["exact_reused_cases"] == 14
        and p["derived_scoped_cases"] == 1
        and p["source_identity_merged"] is False
        and p["target_row_id"] == native.TARGET,
        "review_scope",
    )
    return dict(
        **deepcopy(response["audit"]),
        schema="aps-source-review/2",
        reviewer="Disclosed finite source-claim reuse of retained model-assisted audit",
        reviewer_kind="model_assisted",
        reviewer_provenance=dict(
            model="gpt-6-luna",
            version=response["model"],
            method=response["schema"],
            run_id=response["id"],
            input_sha256=digest(source),
            response_filename=digest(response) + ".json",
            response_sha256=digest(response),
        ),
    )


def probe_resolution(resolve, old_packets, new_packets):
    require(
        old_packets != new_packets
        and set(old_packets) == set(new_packets)
        and old_packets.get(DOI) == OLD_PACKET
        and new_packets.get(DOI) == PACKET
        and all(v == new_packets[k] for k, v in old_packets.items() if k != DOI),
        "one_revised_resolution_scope",
    )
    require(resolve(old_packets) is True, "historical_resolution_not_replayed")
    try:
        resolve(new_packets)
    except ValueError as exc:
        require(str(exc) == MISMATCH, "unexpected_resolution_failure")
        return dict(
            historical_resolution_verified=True,
            revised_packet_gate_passed=False,
            observed_error=str(exc),
            queue_activation_ready=False,
            original_resolution_must_remain=True,
        )
    raise ValueError("aps_wn_registration_unexpected_resolution_gate_change")


def prepare(root):
    from aps_ner_vp_repair_stage import require_guard, runtime_pin, save
    from ingestion.materials_ner import aps_review as review
    from ingestion.materials_ner import aps_wn_scoped_case_audit as scoped
    from ingestion.materials_ner import aps_partial_case_audit as partial
    from ingestion.materials_ner.aps_local_cache import inventory

    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(native.CANDIDATE)
    before = protected_snapshot(root)
    require(
        Path(before["fingerprint"]["active_release"]).name == native.ACTIVE
        and before["fingerprint"]["status"]["state"]
        == "awaiting_scientific_and_coverage_acceptance"
        and before["fingerprint"]["status"]["phase_papers"] == 500,
        "production_baseline",
    )
    source_proof = checked(
        root,
        "reports/aps-wn-reviewed-native-source-compatibility-" + SOURCE + ".json",
        SOURCE,
    )
    native.validate_source(source_proof, before["fingerprint"])
    capsule_proof = checked(
        root,
        "reports/aps-wn-reviewed-native-source-compatibility-" + CAPSULE + ".json",
        CAPSULE,
    )
    require(
        capsule_proof["source_replay_sha256"] == SOURCE
        and capsule_proof["candidate_release"] == native.CANDIDATE
        and capsule_proof["phase"] == "capsule"
        and capsule_proof["transferable_capsule_saved"] is False,
        "native_pair_proof",
    )
    stage, values = native.load_stage(root)
    sheet, source = values["sheet"], values["source-audit-input"]
    new_packets = selectors(sheet)
    replayed_sheet = review._sheet(root, BATCH, new_packets, sheet["coverage"], None, 4)
    require(
        replayed_sheet == sheet
        and review._audit_input(root, sheet, digest(sheet)) == source,
        "registration_source_replay",
    )
    response = scoped.compose(root, sheet)
    require(response == values["scoped-review-manifest"], "composed_manifest_changed")
    proposed = decision(response, source)
    require(proposed == values["staged-decision"], "reconstructed_decision_changed")
    kind, provenance = review._reviewer(
        root, root / stage["stage_path"], sheet, proposed
    )
    require(
        kind == "model_assisted"
        and provenance == values["verified-reviewer-provenance"],
        "real_reviewer_provenance",
    )
    old = checked(
        root, "reviews/" + BATCH + "/" + scoped.o.SHEET + "/sheet.json", scoped.o.SHEET
    )
    gate = probe_resolution(
        lambda packets: partial.resolved(root, BATCH, packets),
        selectors(old),
        new_packets,
    )
    resolution_pointer = checked(
        root, "state/campaign/incomplete-audit-resolved-current/" + BATCH + ".json"
    )
    require(
        resolution_pointer["report_sha256"] == RESOLUTION, "retained_resolution_pointer"
    )
    ledger = rows(root, "ner/campaign/budget.sqlite3", "attempts", "job_id")
    funds = checked(root, "control/campaign-budget.json")
    budget = zero_budget(ledger, funds, datetime.now(timezone.utc))
    with sqlite3.connect(
        (root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        require(
            db.execute("SELECT count(*) FROM campaign_hold").fetchone()[0] == 0,
            "campaign_hold",
        )
    free, papers = shutil.disk_usage(root).free, len(inventory(root)[1])
    require(free >= 100 * 1024**3 and papers <= 200, "mac_capacity")
    relative = "reviews/" + BATCH + "/" + digest(sheet)
    require(not (root / relative).exists(), "review_already_registered")
    require(
        protected_snapshot(root) == before
        and rows(root, "ner/campaign/budget.sqlite3", "attempts", "job_id") == ledger,
        "production_mutation",
    )
    result = dict(
        schema=POLICY,
        at=datetime.now(timezone.utc).isoformat(),
        entrypoint_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        candidate_release=native.CANDIDATE,
        active_release=native.ACTIVE,
        native_source_sha256=SOURCE,
        native_capsule_proof_sha256=CAPSULE,
        stage_sha256=native.STAGE,
        sheet_sha256=digest(sheet),
        source_sha256=digest(source),
        reconstructed_response_sha256=digest(response),
        reconstructed_decision_sha256=digest(proposed),
        verified_provenance_sha256=digest(provenance),
        proposed_queue_replacement=queue_plan(
            before["queue"], str(root / stage["packet_path"])
        ),
        original_resolution_pointer=resolution_pointer,
        resolution_gate=gate,
        registration_folder=relative,
        protected_snapshot_sha256=digest(before),
        protected_state_sha256=digest(before["fingerprint"]),
        budget=budget,
        mac_free_bytes=free,
        local_paper_count=papers,
        staged_counts=dict(correct=14, incorrect=0, indeterminate=1),
        original_final_preserved=True,
        prepared_registration_only=True,
        activation_ready=False,
        execution_authorized=False,
        production_changed=False,
        provider_calls=0,
        sql_connections=0,
        scientific_acceptance=False,
        published=False,
        next_required_component="append-only verified resolution succession for the exact revised WN packet",
        limitation="The historical resolution proves the old scope. Its packet guard must not be weakened, its pointer overwritten, or the staged decision treated as final.",
    )
    folder = root / "reports/wn-registration-preparation" / digest(result)
    save(root, folder / "protected-snapshot.json", before)
    save(root, folder / "ledger.json", ledger)
    save(root, folder / "reconstructed-decision.json", proposed)
    result_path = (
        root
        / "reports"
        / ("aps-wn-registration-preparation-" + digest(result) + ".json")
    )
    save(root, result_path, result)
    return dict(
        report_path=str(result_path),
        report_sha256=digest(result),
        activation_ready=False,
        provider_calls=0,
        production_changed=False,
    )
