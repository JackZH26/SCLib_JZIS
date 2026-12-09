"""A complete, source-replayed review can succeed one exact historical scope.

This does not extend the old partial resolution. Both immutable reviews and the
old resolution remain required, and a distinct record binds their relationship.
There is no provider dispatch or whole-campaign acceptance in this module.
"""

from pathlib import Path

from . import aps_incomplete_quarantine as incomplete
from . import aps_partial_case_audit as partial
from . import aps_review as review
from .aps_control import put_once, read_object
from .contract import canonical, digest

POLICY = "aps-wn-complete-review-successor/1"
BATCH = "53b04197a34bd897df8fbd382e418c8fbd554d00ab57970126e9105c6f657594"
DOI = "10.1103/cjqb-59d6"
OLD_PACKET = "aaebf4b901047dff77b9b4e3dad896b224afbafaed9e22fa56d86ee8de85c0fc"
PACKET = "e1d6fb1533440165301754b3c6993fcb8c02e38b6251384feed71f3dd0334e73"
OLD_SHEET = "e705a3a6af191c698a60abf83ca99e9488774939ed2d6365adf0184dd642a1d2"
SHEET = "c1b7c7cf7fc314fab314ced106ab0f062462d88e542574437ac2da0ca58ca6f6"
SOURCE = "55dac74de1b12027679563a75bc590137f80f1a8f3bf426a6e53f44b9c1309c4"
DECISION = "e44d41659c91199129c9934d3e80fdbcb556952b860dbbcba1fc5fd3cbd3cc86"
RESPONSE = "767faaf0a84b93b4ca819e0265972768272595d4308608f86bb605d8969232c5"
PROVENANCE = "d57b83a0084517a5c078c720c319191a201f363bacfac7ebbe202084203ca712"
RESOLUTION = "87e3d0b4f10015a9498ca347ccad2049d05951340cad2f180b81a5496e1a9b3c"
TARGET = "575b3a5c94496310e7101297ac43f877064d6fe26853c4affab5820b73b49454"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_wn_successor_" + reason)


def checked(root, relative, pin=None):
    path = root / relative
    require(
        path.is_relative_to(root)
        and path.resolve(strict=True) == path
        and path.is_file()
        and path.stat().st_size < 32 * 1024**2,
        "artifact_path",
    )
    value = read_object(path)
    require(pin is None or digest(value) == pin, "artifact_changed")
    return value


def packets(sheet):
    return {doi: c["receipts"][0] for doi, c in sheet["coverage"].items()}


def scope(old, new):
    require(
        set(old) == set(new)
        and old.get(DOI) == OLD_PACKET
        and new.get(DOI) == PACKET
        and all(v == new[k] for k, v in old.items() if k != DOI),
        "only_fixed_wn_packet_may_change",
    )


def validate_final(sheet, decision, evaluation, handoff):
    """Check the full recorded result; callers must separately replay its source."""
    require(digest(sheet) == SHEET and digest(decision) == DECISION, "final_input")
    require(
        evaluation["batch_id"] == BATCH
        and evaluation["sheet_sha256"] == SHEET
        and evaluation["decision_sha256"] == DECISION
        and evaluation["scientific_acceptance"] is True
        and evaluation["synthetic_only"] is False
        and evaluation["batch_disposition"] == "accepted"
        and evaluation["published"] is evaluation["database_committed"] is False
        and evaluation["full_paper_recall_measured"] is False
        and evaluation["independent_expert_gold"] is False,
        "finite_source_evaluation",
    )
    m = evaluation["metric"]
    require(
        {k: m[k] for k in ("correct", "incorrect", "indeterminate", "n")}
        == dict(correct=14, incorrect=0, indeterminate=1, n=15)
        and m["threshold_met"] is True,
        "complete_denominator",
    )
    provenance = evaluation["reviewer_provenance"]
    require(digest(provenance) == PROVENANCE, "derived_provenance")
    p = provenance["scoped_claim_reuse"]
    require(
        p["new_provider_calls"] == p["new_independent_votes"] == 0
        and p["denominator"] == 15
        and p["exact_reused_cases"] == 14
        and p["derived_scoped_cases"] == 1
        and p["source_identity_merged"] is False
        and p["target_row_id"] == TARGET,
        "disclosure",
    )
    states = evaluation["row_dispositions"]
    rows = {r["row_id"]: r for r in sheet["rows"]}
    require(
        len(rows) == len(states) == 98
        and set(rows) == set(states)
        and sum(v == "accepted" for v in states.values()) == 14
        and sum(v == "quarantined" for v in states.values()) == 84
        and states[TARGET] == "accepted",
        "row_dispositions",
    )
    expected = dict(
        schema="aps-private-reviewed-handoff/1", batch_id=BATCH,
        review_sheet_sha256=SHEET, decision_sha256=DECISION,
        evaluation_sha256=digest(evaluation), source_class="aps_harvest",
        destination="local_only", database_committed=False, published=False,
        rows=[{**rows[rid], "quality_status": status} for rid, status in states.items()
              if status != "quarantined"],
    )
    require(handoff == expected, "exact_handoff")


def record(root):
    """Require existing final files before any evaluator can write a new file."""
    root = Path(root).resolve(strict=True)
    old = checked(root, f"reviews/{BATCH}/{OLD_SHEET}/sheet.json", OLD_SHEET)
    folder = f"reviews/{BATCH}/{SHEET}/"
    sheet = checked(root, folder + "sheet.json", SHEET)
    checked(root, folder + "source-audit-input.json", SOURCE)
    decision = checked(root, folder + f"decision-{DECISION}.json", DECISION)
    response = checked(root, folder + f"audit-runs/{RESPONSE}.json", RESPONSE)
    require(response["provider_generated"] is False, "not_a_provider_return")
    final = checked(root, folder + "final-decision.json")
    require(final == dict(sheet_sha256=SHEET, decision_sha256=DECISION), "final_pointer")
    saved = checked(root, folder + f"evaluation-{DECISION}.json")
    scope(packets(old), packets(sheet))
    reference = checked(root, f"state/campaign/incomplete-audit-resolved-current/{BATCH}.json")
    require(reference == dict(
        report_path=f"state/campaign/incomplete-audit-resolutions/{BATCH}/{RESOLUTION}.json",
        report_sha256=RESOLUTION), "historical_resolution_pointer")
    require(partial.resolved(root, BATCH, packets(old)) is True, "historical_resolution_replay")
    replay = review.evaluate_review(root, BATCH, decision)
    evaluation = {k: v for k, v in replay.items() if k != "private_handoff"}
    require(saved == evaluation, "evaluation_replay")
    handoff_path = Path(replay["private_handoff"])
    require(handoff_path.parent == root / "imports/reviewed-handoffs", "handoff_path")
    handoff = checked(root, handoff_path, handoff_path.stem)
    validate_final(sheet, decision, evaluation, handoff)
    return dict(
        schema=POLICY, batch_id=BATCH, historical_resolution=reference,
        historical_sheet_sha256=OLD_SHEET, old_packets=packets(old), new_packets=packets(sheet),
        sheet_sha256=SHEET, source_sha256=SOURCE, decision_sha256=DECISION,
        response_sha256=RESPONSE, evaluation_sha256=digest(evaluation),
        audit_report_sha256=digest(replay), handoff_sha256=digest(handoff),
        reviewer_provenance_sha256=PROVENANCE, denominator=15,
        provider_generated=False, new_provider_calls=0, new_independent_votes=0,
        original_partial_resolution_preserved=True, whole_campaign_accepted=False,
        full_paper_recall_measured=False, independent_expert_gold=False, published=False,
    )


def register(root):
    from aps_ner_vp_repair_stage import require_guard

    root = Path(root).resolve(strict=True)
    require_guard(root)
    status = checked(root, "state/campaign/status.json")
    require(
        status.get("state") == "registering_source_review"
        and status.get("action") == "wn_zero_provider_registration"
        and status.get("batch_id") == BATCH and status.get("phase_papers") == 500,
        "registration_controller_scope",
    )
    value = record(root)
    relative = f"state/campaign/complete-review-successions/{BATCH}/{digest(value)}.json"
    put_once(root / relative, canonical(value).encode())
    pointer = dict(report_path=relative, report_sha256=digest(value))
    put_once(root / f"state/campaign/complete-review-successor-current/{BATCH}.json",
             canonical(pointer).encode())
    return value


def replay_if_present(root, batch, selected):
    """Only this finalized new scope has a distinct complete-review route."""
    if batch != BATCH or selected.get(DOI) == OLD_PACKET:
        return incomplete.replay_if_present(root, batch, selected)
    root = Path(root).resolve(strict=True)
    require(selected.get(DOI) == PACKET, "unknown_revised_scope")
    pointer = checked(root, f"state/campaign/complete-review-successor-current/{BATCH}.json")
    expected = f"state/campaign/complete-review-successions/{BATCH}/{pointer['report_sha256']}.json"
    require(pointer["report_path"] == expected, "successor_record_path")
    saved = checked(root, expected, pointer["report_sha256"])
    require(selected == saved["new_packets"], "exact_packet_map")
    require(record(root) == saved, "successor_source_replay")
    audit_pointer = checked(root, f"state/campaign/audit-current/{BATCH}.json")
    report_path = root / f"state/campaign/audits/{BATCH}/{SHEET}.json"
    require(audit_pointer == dict(report_path=str(report_path),
                                 report_sha256=saved["audit_report_sha256"]), "current_full_audit")
    checked(root, report_path, saved["audit_report_sha256"])
    return None
