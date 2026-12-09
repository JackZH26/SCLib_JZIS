"""Rebind the current VP negative audit to an original inclusive pressure phrase.

No queue, packet, review, verdict or runtime is changed. The proposal still needs
a versioned compiler/capsule path and a genuinely new source audit before use.
"""

import hashlib
import importlib.util
import json
from pathlib import Path

RELEASE = "1ac1793e99d982cc6948689fcbd9607d880a59afcf243880217a6a0e873e51d9"
BATCH = "2f478ad9f2f1d4eb5dc02d8a24a2db703cdc0ac017fe646824f43920d44afe3a"
SHEET = "988a04cd2cf636fe9a302d7e3496e4106749a50d308762a9a6d73e6a575f7341"
ROW = "ff35f580ef69222dad15376bd8090a35ab83b1bd14d03aac54b78910aedfde3c"
BLOCK = "a5506ec3d24c9092ab2db6c1fc8a89eadad4671513059a94087068ca3f8ef721"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_vp_pressure_preview_" + reason)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def preview(root):
    from ingestion.materials_ner import core_tc, aps_case_reuse as reuse
    from ingestion.materials_ner import aps_case_audit_v2 as composite
    from ingestion.materials_ner.aps_control import read_object
    from ingestion.materials_ner.contract import digest, Quantity, Evidence
    from ingestion.materials_ner.quantities import quantity_source_issues
    from ingestion.materials_ner.sources import Bundle

    root = Path(root).resolve(strict=True)
    helper = load(
        "vp_stage_helpers", Path(__file__).with_name("aps_ner_vp_repair_stage.py")
    )
    helper.require_guard(root)
    helper.runtime_pin(RELEASE)
    before = helper.fingerprint(root)
    require(
        Path(before["active_release"]).name == RELEASE
        and before["status"]["state"] == "awaiting_incomplete_source_resolution",
        "runtime_state_changed",
    )
    reference = read_object(root / "state/campaign/audit-current" / (BATCH + ".json"))
    evaluation, sheet, source, decision = reuse.prior_source(root, BATCH, reference)
    require(
        evaluation["sheet_sha256"] == SHEET
        and evaluation["metric"]["correct"] == 8
        and evaluation["metric"]["incorrect"] == 1
        and not evaluation["scientific_acceptance"],
        "current_negative_scope_changed",
    )
    row = next(r for r in sheet["rows"] if r["row_id"] == ROW)
    verdict = next(r for r in decision["records"] if r["row_id"] == ROW)
    require(
        row["doi"] == "10.1103/9xpr-52xx"
        and row["result_id"] == "r3"
        and verdict["verdict"] == "incorrect",
        "wrong_target",
    )
    packet = read_object(root / row["packet_path"])
    require(digest(packet) == row["packet_sha256"], "packet_changed")
    capsule = read_object(
        root / "ner/campaign/repairs" / packet["offline_repair"] / "repair.json"
    )
    require(digest(capsule) == packet["offline_repair"], "capsule_changed")
    candidates = read_object(root / row["candidate_path"])
    target = next(r for r in candidates["records"] if r["result_id"] == "r3")
    require(digest(target) == row["candidate_sha256"], "candidate_changed")
    window = str(row["window"])
    effective_fact = capsule["windows"][window]["changes"]["r3"]["fact"]
    bundle_data = read_object(root / row["bundle_path"])
    require(digest(bundle_data) == row["bundle_sha256"], "bundle_changed")
    bundle = Bundle.model_validate(bundle_data)
    scope = read_object(
        root
        / "ner/campaign/attempts"
        / packet["attempts"][row["window"]]["job_id"]
        / "scope.json"
    )
    views = core_tc.reading_view(bundle, scope)
    witnesses = core_tc.resolve_quotes(
        core_tc.Fact.model_validate(effective_fact),
        views,
        bundle,
        format_binding=True,
        notes=[],
    )
    module_path = (
        Path(__file__).resolve().parents[1]
        / "ingestion/ingestion/materials_ner/aps_pressure_suffix_bound.py"
    )
    suffix = load("ingestion.materials_ner._pressure_suffix_preview", module_path)
    revised, binding = suffix.propose(effective_fact, witnesses)
    block = next(b for b in bundle.blocks if b.id == binding["block_id"])
    require(
        block.id == "main:b00025"
        and block.sha256 == BLOCK
        and block.text[binding["start_char"] : binding["end_char"]]
        == binding["source_literal"],
        "original_pressure_range_changed",
    )
    whole = next(
        e
        for e in row["evidence"].values()
        if e["block_id"] == block.id
        and e["start_char"] <= binding["start_char"]
        and e["end_char"] >= binding["end_char"]
    )
    require(
        whole["quote"] == block.text[whole["start_char"] : whole["end_char"]]
        and "Tc jumps to 9.4" in whole["quote"]
        and "C structure" in whole["quote"],
        "measurement_binding_missing",
    )
    require(
        {k: v for k, v in revised.items() if k != "pressure"}
        == {k: v for k, v in effective_fact.items() if k != "pressure"},
        "nonpressure_fact_changed",
    )
    pressure = Quantity.model_validate(revised["pressure"])
    issues = quantity_source_issues(
        "pressure",
        pressure,
        [
            Evidence(block_id=e["block_id"], quote=e["quote"], field="/quantity")
            for e in witnesses
        ],
        "/quantity",
    )
    require(issues == ["numeric_raw_requires_review"], "legacy_parser_behavior_changed")
    # Verify that composite/2 is a replayable prior. This unchanged-sheet plan
    # deliberately retains the incorrect verdict; it is not a new repair plan.
    replay_plan = reuse.build(root, sheet)
    replayed = reuse.verify(root, sheet, replay_plan)
    versions, response_ids = composite.prior_info(root, replay_plan)
    require(
        len(replayed) == 9
        and not replay_plan["fresh_row_ids"]
        and replayed[ROW]["verdict"] == "incorrect",
        "composite_prior_replay_changed",
    )
    other = [c for c in source["cases"] if c["row_id"] != ROW]
    require(
        len(other) == 8
        and all(replayed[c["row_id"]]["verdict"] == "correct" for c in other),
        "other_cases_changed",
    )
    report = dict(
        schema="aps-vp-pressure-suffix-proposal/1",
        runtime_release=RELEASE,
        proposal_module_sha256=hashlib.sha256(module_path.read_bytes()).hexdigest(),
        prior_audit=reference,
        prior_sheet_sha256=SHEET,
        prior_decision_sha256=digest(decision),
        doi=row["doi"],
        row_id=ROW,
        result_id="r3",
        current_packet_sha256=digest(packet),
        current_candidate_sha256=digest(target),
        original_source=dict(
            **binding,
            block_sha256=block.sha256,
            member_sha256=row["member_sha256"],
            capture_id=row["capture_id"],
        ),
        source_measurement_sentence=whole,
        proposed_fact=revised,
        proposed_pressure=pressure.model_dump(),
        current_pressure=effective_fact["pressure"],
        only_pressure_quantity_changed=True,
        unchanged_case_sha256={c["row_id"]: digest(c) for c in other},
        untouched_sibling_candidate_sha256={
            r["result_id"]: digest(r)
            for r in candidates["records"]
            if r["result_id"] != "r3"
        },
        composite_v2_prior_replayed=dict(
            cases=9,
            correct=8,
            incorrect=1,
            model_versions=sorted(versions),
            provider_response_ids=sorted(response_ids),
        ),
        prior_negative=verdict,
        active_compiler_rejects_proposed_literal=issues,
        semantic_repair_requires_new_policy=True,
        no_upper_pressure_inferred=True,
        constant_tc_at_all_higher_pressures_claimed=False,
        compiler_support_installed=False,
        repair_registered=False,
        new_source_audit_required=True,
        provider_calls=0,
        scientific_acceptance=False,
        published=False,
    )
    require(helper.fingerprint(root) == before, "active_state_changed")
    return report


if __name__ == "__main__":
    import argparse
    from ingestion.materials_ner.aps_control import put_once
    from ingestion.materials_ner.contract import canonical, digest

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    root = parser.parse_args().root
    result = preview(root)
    path = (
        root
        / "reports"
        / ("aps-vp-pressure-suffix-proposal-" + digest(result) + ".json")
    )
    put_once(path, canonical(result).encode())
    print(
        json.dumps(
            dict(
                report_path=str(path),
                report_sha256=digest(result),
                provider_calls=0,
                repair_registered=False,
            )
        )
    )
