"""Verify an existing APS approximation error against original paid source.

Zero API; no repair registration, queue change, new verdict, or runtime activation.
The proposed fact is compiled only in memory with the unchanged active compiler.
"""

from collections import Counter
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3

RELEASE = "d4e0643c8c446a1c28094f6f85d1a2adbb223236f7685efb281982e537b9073d"
BATCH = "532b06b600dec40dfe20f85e6325af2adcd1ea8f1f541a506a270e0503bdd2fb"
SHEET = "1b6410a161a69659e9d95810d11076e7cb902a5893f65953c51d24545f8f9641"
DECISION = "3d90f2dd29a8da4945ec44c56b7c6934d6af0ae73a83308c786b06a0305d3219"
ROW = "db67c5b5e3e3be8e0bb1a7fa1323e545d77921689b233588be24fbce1448ec75"
CANDIDATE = "fc0840f4aa6a677fad90fa33b6cec69085724d04183d5c81fbc9e7ec516e9782"
BLOCK = "3c510e1ab782c097f7e9d49a8fbda0a744f49dff3f6e0f8a857fa4b3bc6564c3"
INDETERMINATE = "123407002a80814f1fc700f9e20cfbf54fe3e59066eb1b054860063438d58b50"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_around_preview_" + reason)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def preview(root):
    from ingestion.materials_ner import aps_case_reuse as reuse
    from ingestion.materials_ner import aps_candidate_repair as repair, aps_ner, core_tc
    from ingestion.materials_ner.aps_control import read_object
    from ingestion.materials_ner.aps_ner_source import build_bundle
    from ingestion.materials_ner.aps_transfer import read_local_manifest
    from ingestion.materials_ner.contract import digest, canonical, Quantity, Evidence
    from ingestion.materials_ner.quantities import quantity_source_issues

    root = Path(root).resolve(strict=True)
    helper = load(
        "around_preview_helpers", Path(__file__).with_name("aps_ner_vp_repair_stage.py")
    )
    helper.require_guard(root)
    helper.runtime_pin(RELEASE)
    before = helper.fingerprint(root)
    require(
        Path(before["active_release"]).name == RELEASE
        and before["status"]["state"] == "awaiting_incomplete_source_resolution"
        and before["status"]["phase_papers"] == 500,
        "production_baseline_changed",
    )
    with sqlite3.connect(
        (root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        require(
            db.execute(
                "SELECT state,count(*),sum(assessed) FROM attempts GROUP BY state"
            ).fetchall()
            == [("settled", 3517, 5135566625)]
            and db.execute("SELECT count(*) FROM campaign_hold").fetchone()[0] == 0,
            "ledger_baseline_changed",
        )
    manifest = read_local_manifest(root, BATCH)
    require(
        all((root / e["object_path"]).is_file() for e in manifest["entries"]),
        "original_archives_not_local",
    )
    reference = read_object(root / "state/campaign/audit-current" / (BATCH + ".json"))
    evaluation, sheet, source, decision = reuse.prior_source(root, BATCH, reference)
    require(
        evaluation["sheet_sha256"] == SHEET
        and digest(decision) == DECISION
        and {
            k: evaluation["metric"][k]
            for k in ("correct", "incorrect", "indeterminate")
        }
        == dict(correct=14, incorrect=1, indeterminate=1)
        and not evaluation["scientific_acceptance"],
        "current_audit_changed",
    )
    row = next(r for r in sheet["rows"] if r["row_id"] == ROW)
    verdict = next(r for r in decision["records"] if r["row_id"] == ROW)
    require(
        row["doi"] == "10.1103/clbr-64nf"
        and row["result_id"] == "r3"
        and row["window"] == 0
        and row["candidate_sha256"] == CANDIDATE
        and verdict["verdict"] == "incorrect",
        "target_changed",
    )
    with sqlite3.connect(
        (root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        doi, path = db.execute(
            "SELECT doi,packet_path FROM papers WHERE ordinal=481"
        ).fetchone()
        require(
            doi == row["doi"] and Path(path) == root / row["packet_path"],
            "queue_packet_changed",
        )
    packet = read_object(root / row["packet_path"])
    require(
        digest(packet) == row["packet_sha256"]
        and not packet.get("offline_repair")
        and not packet.get("offline_addition")
        and packet["total_windows"] == 1,
        "plain_packet_required",
    )
    entry = next(e for e in manifest["entries"] if e["doi"] == row["doi"])
    require(packet["member"] in entry["members"], "member_not_in_capture")
    bundle = build_bundle(root, entry, packet["member"])
    require(
        digest(bundle.model_dump()) == row["bundle_sha256"]
        and read_object(root / row["bundle_path"]) == bundle.model_dump(),
        "original_source_bundle_changed",
    )
    original, output, scope = repair._sources(
        root / "ner/campaign", packet["attempts"][0], row["bundle_sha256"]
    )
    require(
        aps_ner.compile_candidates(canonical(output), bundle, scope) == original,
        "original_compiler_replay_changed",
    )
    candidate = next(r for r in original["records"] if r["result_id"] == "r3")
    fact = output["results"][2]
    require(
        digest(candidate) == CANDIDATE
        and digest(fact)
        == row["source_result_sha256"]
        == candidate["source_result_sha256"],
        "original_fact_changed",
    )
    witnesses = core_tc.resolve_quotes(
        core_tc.Fact.model_validate(fact),
        core_tc.reading_view(bundle, scope),
        bundle,
        format_binding=True,
        notes=[],
    )
    module_path = (
        Path(__file__).resolve().parents[1]
        / "ingestion/ingestion/materials_ner/aps_pressure_approximation.py"
    )
    around = load("ingestion.materials_ner._pressure_around_preview", module_path)
    revised, binding = around.propose(fact, witnesses)
    block = next(b for b in bundle.blocks if b.id == binding["block_id"])
    require(
        block.id == "main:b00016"
        and block.sha256 == BLOCK
        and block.text[binding["start_char"] : binding["end_char"]]
        == binding["source_literal"],
        "original_literal_changed",
    )
    sentence = next(
        e
        for e in row["evidence"].values()
        if e["block_id"] == block.id
        and e["start_char"] <= binding["start_char"]
        and e["end_char"] >= binding["end_char"]
    )
    require(
        sentence["start_char"] == 822
        and sentence["end_char"] == 981
        and sentence["quote"] == block.text[822:981]
        and "maximum of ∼5.1K around 28.0 GPa" in sentence["quote"]
        and "minimum of ∼3.5K around 34.4 GPa" in sentence["quote"]
        and fact["tc"]["value"] == 5.1
        and fact["tc"]["approximate"] is True,
        "tc_pressure_attribution_changed",
    )
    evidence = [
        Evidence(block_id=e["block_id"], quote=e["quote"], field="/quantity")
        for e in witnesses
    ]
    original_issues = quantity_source_issues(
        "pressure", Quantity.model_validate(fact["pressure"]), evidence, "/quantity"
    )
    incomplete = Quantity.model_validate({**revised["pressure"], "approximate": False})
    lost_issues = quantity_source_issues("pressure", incomplete, evidence, "/quantity")
    require(
        original_issues == [] and lost_issues == ["approximation_marker_lost"],
        "parser_semantics_changed",
    )
    proposed_output = deepcopy(output)
    proposed_output["results"][2] = revised
    compiled = aps_ner.compile_candidates(canonical(proposed_output), bundle, scope)
    target = next(r for r in compiled["records"] if r["result_id"] == "r3")
    expected = deepcopy(candidate)
    expected["source_result_sha256"] = digest(revised)
    expected["graph"]["states"][0]["conditions"][0]["quantity"] = revised["pressure"]
    require(target == expected, "proposal_changed_other_candidate_fields")
    require(
        [r for r in original["records"] if r["result_id"] != "r3"]
        == [r for r in compiled["records"] if r["result_id"] != "r3"],
        "sibling_candidates_changed",
    )
    # This plan is for the UNCHANGED current sheet. It must retain the negative
    # and indeterminate verdicts. It is not a new 15+1 repair/audit partition.
    replay_plan = reuse.build(root, sheet)
    replayed = reuse.verify(root, sheet, replay_plan)
    counts = Counter(v["verdict"] for v in replayed.values())
    require(
        counts == dict(correct=14, incorrect=1, indeterminate=1)
        and len(replayed) == 16
        and not replay_plan["fresh_row_ids"]
        and replayed[ROW]["verdict"] == "incorrect"
        and replayed[INDETERMINATE]["verdict"] == "indeterminate",
        "prior_verdicts_changed",
    )
    other = [c for c in source["cases"] if c["row_id"] != ROW]
    require(len(other) == 15, "other_case_scope_changed")
    require(helper.fingerprint(root) == before, "protected_state_changed")
    return dict(
        schema="aps-around-pressure-source-proposal/1",
        runtime_release=RELEASE,
        proposal_module_sha256=hashlib.sha256(module_path.read_bytes()).hexdigest(),
        protected_state_sha256=digest(before),
        prior_audit=reference,
        prior_sheet_sha256=SHEET,
        prior_decision_sha256=DECISION,
        doi=row["doi"],
        row_id=ROW,
        result_id="r3",
        original_packet_sha256=digest(packet),
        original_candidate_sha256=CANDIDATE,
        original_fact_sha256=digest(fact),
        original_fact=fact,
        original_provider_return=packet["attempts"][0],
        paid_scope_sha256=digest(scope),
        bundle_sha256=digest(bundle.model_dump()),
        original_source=dict(
            **binding,
            block_sha256=block.sha256,
            member_sha256=row["member_sha256"],
            capture_id=row["capture_id"],
            bag_sha256=row["bag_sha256"],
        ),
        source_measurement_sentence=sentence,
        proposed_fact=revised,
        proposed_candidate=target,
        proposed_candidate_sha256=digest(target),
        proposed_compilation_sha256=digest(compiled),
        original_numeric_raw_issues=original_issues,
        qualifier_without_flag_issues=lost_issues,
        unchanged_case_sha256={c["row_id"]: digest(c) for c in other},
        unchanged_sibling_candidate_sha256={
            r["result_id"]: digest(r)
            for r in original["records"]
            if r["result_id"] != "r3"
        },
        unchanged_sheet_replay=dict(cases=16, **counts, fresh_cases=0),
        retained_indeterminate=replayed[INDETERMINATE],
        prior_negative=verdict,
        original_compilation_replayed=True,
        only_pressure_raw_and_approximation_changed=True,
        active_compiler_accepts_proposed_fact=True,
        global_parser_changed=False,
        new_repair_policy_required=True,
        repair_registered=False,
        new_source_audit_required=True,
        provider_calls=0,
        scientific_acceptance=False,
        published=False,
    )


if __name__ == "__main__":
    import argparse
    from ingestion.materials_ner.aps_control import put_once
    from ingestion.materials_ner.contract import canonical, digest

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    root = parser.parse_args().root
    report = preview(root)
    path = (
        root
        / "reports"
        / ("aps-around-pressure-source-proposal-" + digest(report) + ".json")
    )
    put_once(path, canonical(report).encode())
    print(
        json.dumps(
            dict(
                report_path=str(path),
                report_sha256=digest(report),
                provider_calls=0,
                repair_registered=False,
            )
        )
    )
