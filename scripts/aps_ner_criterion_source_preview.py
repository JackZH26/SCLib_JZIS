"""Verify APS criterion errors against the original paid source.

Zero API; no repair registration, queue change, new verdict, or runtime activation.
The proposed fact is compiled only in memory with the unchanged active compiler.
"""

from collections import Counter
from copy import deepcopy
import hashlib
import importlib.util
from pathlib import Path
import sqlite3

RELEASE = "387017535042ce7d49afbccdb1688350caabb90ae22cdb51e9e4e788049fc939"
BATCH = "4a0c0fc497959252f22fe4155f3ce8e26fd0ecc88b4bc5e436a2c07592a66810"
SHEET = "27e20816bc209931436eef2692e480e9814042cfa411f2d1b8876844d72254b5"
DECISION = "820d5a8834f5bbc13e0e8882f0c7827ff1508d042c03d13e6f90179ec0a94953"
ROW = "7f670ef9bd6b42c52eadf4566bded6ecf06ceac0a56ee7adc314f25e0a159a3e"
CANDIDATE = "aa748e658b7102a6de835367ea97e202021f325c337847e515670713573e1452"
BLOCK = "589c6f163700e352d64f3bccb231cbc2b59afe36b06af93fd32685ef00acc545"
INDETERMINATE = "2911625cc76fecb69bc4b9b1c8f3bd9dd1314a9522c060b4251995ac1f3c0303"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_criterion_preview_" + reason)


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
    from ingestion.materials_ner.contract import digest, canonical

    root = Path(root).resolve(strict=True)
    helper = load(
        "criterion_preview_helpers",
        Path(__file__).with_name("aps_ner_vp_repair_stage.py"),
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
            == [("settled", 3518, 5136959800)]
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
        == dict(correct=6, incorrect=1, indeterminate=1)
        and not evaluation["scientific_acceptance"],
        "current_audit_changed",
    )
    row = next(r for r in sheet["rows"] if r["row_id"] == ROW)
    verdict = next(r for r in decision["records"] if r["row_id"] == ROW)
    require(
        row["doi"] == "10.1103/bgbf-b39l"
        and row["result_id"] == "r2"
        and row["window"] == 0
        and row["candidate_sha256"] == CANDIDATE
        and verdict["verdict"] == "incorrect",
        "target_changed",
    )
    with sqlite3.connect(
        (root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        doi, path = db.execute(
            "SELECT doi,packet_path FROM papers WHERE ordinal=439"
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
    candidate = next(r for r in original["records"] if r["result_id"] == "r2")
    fact = output["results"][1]
    require(
        digest(candidate) == CANDIDATE
        and digest(fact)
        == row["source_result_sha256"]
        == candidate["source_result_sha256"],
        "original_fact_changed",
    )
    # The entire captured main-text bundle is inside this one paid scope.
    require(
        len(scope["passages"]) == len(bundle.blocks)
        and {p["block_id"]: (p["start_char"], p["end_char"]) for p in scope["passages"]}
        == {b.id: (0, len(b.text)) for b in bundle.blocks},
        "main_text_scope_incomplete",
    )
    module_path = (
        Path(__file__).resolve().parents[1]
        / "ingestion/ingestion/materials_ner/aps_tc_value_not_criterion.py"
    )
    proposal = load("ingestion.materials_ner._tc_value_criterion_preview", module_path)
    targets = {}
    proposed_output = deepcopy(output)
    pins = {
        "r1": (
            "40974d0d1d418e848c34578d48e1db486209ab6498135c6e4d82b07fa790c804",
            "c07a1279c2fdf9eed10bf08eb08c99a8d2dc02ad6c1af6e707bde9032032cd73",
            "correct",
            "main:b00010",
            586,
            682,
        ),
        "r2": (ROW, CANDIDATE, "incorrect", "main:b00013", 1351, 1410),
    }
    for index, rid in enumerate(("r1", "r2")):
        row_id, pin, previous, block_id, start, end = pins[rid]
        current_row = next(r for r in sheet["rows"] if r["row_id"] == row_id)
        current_verdict = next(r for r in decision["records"] if r["row_id"] == row_id)
        current = next(r for r in original["records"] if r["result_id"] == rid)
        provider_fact = output["results"][index]
        require(
            current_row["doi"] == row["doi"]
            and current_row["result_id"] == rid
            and current_row["packet_sha256"] == digest(packet)
            and digest(current) == pin == current_row["candidate_sha256"]
            and digest(provider_fact) == current_row["source_result_sha256"]
            and current_verdict["verdict"] == previous,
            "same_paper_source_or_verdict_changed",
        )
        typed_fact = core_tc.Fact.model_validate(provider_fact)
        views = core_tc.reading_view(bundle, scope)
        notes = []
        witnesses = core_tc.resolve_quotes(
            typed_fact,
            views,
            bundle,
            format_binding=True,
            notes=notes,
        )
        # Use the same optional-context binding as the already replayed compiler.
        # r1's named-device passage is in measurement_context_raw, rather than
        # its three direct provider quotes. This never widens the paid scope.
        witnesses = core_tc.supplement_optional_literals(
            typed_fact, witnesses, views, bundle, notes
        )
        revised, binding = proposal.propose(provider_fact, witnesses)
        block = next(b for b in bundle.blocks if b.id == block_id)
        require(
            binding["block_id"] == block_id
            and binding["start_char"] == start
            and binding["end_char"] == end
            and block.text[start:end] == binding["source_literal"],
            "original_value_statement_changed",
        )
        require(
            block.sha256
            == (
                BLOCK
                if rid == "r2"
                else "98664bd732d95ba61209e8043680abf3555e8baef7e32a6e576ca9d785676375"
            ),
            "original_statement_block_changed",
        )
        proposed_output["results"][index] = revised
        targets[rid] = dict(
            row_id=row_id,
            original_candidate_sha256=pin,
            original_fact_sha256=digest(provider_fact),
            original_fact=provider_fact,
            proposed_fact=revised,
            prior_verdict=current_verdict,
            original_source={**binding, "block_sha256": block.sha256},
            original_context_binding_notes=notes,
            changed_source_case_requires_new_review=True,
        )
    compiled = aps_ner.compile_candidates(canonical(proposed_output), bundle, scope)
    require(
        len(compiled["records"]) == len(original["records"]) == 2,
        "record_scope_changed",
    )
    for current in original["records"]:
        rid = current["result_id"]
        expected = deepcopy(current)
        expected["source_result_sha256"] = digest(targets[rid]["proposed_fact"])
        expected["graph"]["results"][0]["definition"]["criterion_raw"] = None
        changed = next(r for r in compiled["records"] if r["result_id"] == rid)
        require(changed == expected, "proposal_changed_other_candidate_fields")
        require(
            changed["status"] == "eligible_for_source_audit" and not changed["holds"],
            "existing_compiler_did_not_accept",
        )
        targets[rid].update(
            proposed_candidate=changed, proposed_candidate_sha256=digest(changed)
        )
    # The only operational midpoint definition in the main text refers to Hc2,
    # not either Tc; retain it as explicit disambiguation, not as a new Tc rule.
    block = next(b for b in bundle.blocks if b.id == "main:b00010")
    literal = "The upper critical magnetic field (Hc2) is determined from the midpoint of the resistance (Rxx) drop."
    require(block.text.count(literal) == 1, "hc2_definition_changed")
    start = block.text.index(literal)
    different_observable = dict(
        block_id=block.id,
        block_sha256=block.sha256,
        start_char=start,
        end_char=start + len(literal),
        quote=literal,
        quote_sha256=hashlib.sha256(literal.encode()).hexdigest(),
        observable="Hc2",
        transferred_to_tc=False,
    )
    replay_plan = reuse.build(root, sheet)
    replayed = reuse.verify(root, sheet, replay_plan)
    counts = Counter(v["verdict"] for v in replayed.values())
    require(
        counts == dict(correct=6, incorrect=1, indeterminate=1)
        and len(replayed) == 8
        and not replay_plan["fresh_row_ids"]
        and replayed[ROW]["verdict"] == "incorrect"
        and replayed[INDETERMINATE]["verdict"] == "indeterminate",
        "historical_verdicts_changed",
    )
    changed_ids = {t["row_id"] for t in targets.values()}
    other = [c for c in source["cases"] if c["row_id"] not in changed_ids]
    require(len(other) == 6, "other_case_scope_changed")
    require(helper.fingerprint(root) == before, "protected_state_changed")
    return dict(
        schema="aps-tc-value-criterion-source-proposal/1",
        runtime_release=RELEASE,
        proposal_module_sha256=hashlib.sha256(module_path.read_bytes()).hexdigest(),
        protected_state_sha256=digest(before),
        prior_audit=reference,
        prior_sheet_sha256=SHEET,
        prior_decision_sha256=DECISION,
        doi=row["doi"],
        original_packet_sha256=digest(packet),
        original_provider_return=packet["attempts"][0],
        original_compilation_sha256=digest(original),
        paid_scope_sha256=digest(scope),
        bundle_sha256=digest(bundle.model_dump()),
        member_sha256=row["member_sha256"],
        capture_id=row["capture_id"],
        bag_sha256=row["bag_sha256"],
        main_text_scope=dict(
            blocks=len(bundle.blocks),
            chars=sum(len(b.text) for b in bundle.blocks),
            all_blocks_in_paid_scope=True,
            supplemental_text_reviewed=False,
            global_criterion_absence_asserted=False,
        ),
        source_proposals=targets,
        different_observable_definition=different_observable,
        proposed_compilation_sha256=digest(compiled),
        unchanged_case_sha256={c["row_id"]: digest(c) for c in other},
        unchanged_sheet_replay=dict(cases=8, **counts, fresh_cases=0),
        prospective_changed_cases=2,
        prospective_unchanged_cases=6,
        prospective_unchanged_verdicts=dict(
            Counter(replayed[c["row_id"]]["verdict"] for c in other)
        ),
        old_correct_r1_requires_changed_case_review=True,
        retained_indeterminate=replayed[INDETERMINATE],
        prior_negative=verdict,
        original_compilation_replayed=True,
        only_criterion_raw_changed=True,
        tc_field_method_sample_and_evidence_preserved=True,
        active_compiler_accepts_proposed_facts=True,
        global_parser_changed=False,
        new_repair_policy_required=True,
        repair_registered=False,
        new_source_audit_required=True,
        provider_calls=0,
        scientific_acceptance=False,
        published=False,
    )
