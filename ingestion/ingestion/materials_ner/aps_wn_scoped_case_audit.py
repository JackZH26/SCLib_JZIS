"""Disclosed, finite WN review composition; never a provider response or retry.

Fourteen exact historical cases keep their verdicts. The one revised candidate
is evaluated as a strictly proved subset of an already reviewed observation.
All bindings are reconstructed; no caller-supplied proof boolean grants entry.
"""

from copy import deepcopy
from pathlib import Path

from . import aps_wn_reviewed_overlay as overlay
from . import aps_review as review, aps_case_reuse as reuse
from .aps_control import read_object
from .contract import digest
from .sources import Bundle

POLICY = "responses_wn_scoped_claim_reuse/1"
o = overlay.o


def require(ok, reason):
    if not ok:
        raise ValueError("aps_wn_scoped_audit_" + reason)


def anchor_mapping(case, proof):
    mapped = {}
    for name, witness in proof["shared_source_witnesses"].items():
        q = witness["evidence"]
        found = [
            key
            for key, value in case["anchors"].items()
            if value["block_id"] == q["block_id"]
            and value["block_sha256"] == witness["block_sha256"]
            and (value["start_char"], value["end_char"], value["quote"])
            == (q["start_char"], q["end_char"], q["quote"])
        ]
        require(len(found) == 1, "target_anchor_not_bound")
        mapped[name] = dict(
            target_anchor_id=found[0],
            original_checked_peer_anchor_id=witness["checked_peer_anchor_id"],
            original_paid_window=witness["original_paid_window"],
            witness_sha256=digest(witness),
        )
    return mapped


def derived_record(case, proof, mapping):
    require(digest(proof) == overlay.SUBSET, "fixed_proof_required")
    require(
        case["doi"] == o.DOI
        and case["member_sha256"] == overlay.base.MEMBER
        and digest(case["core_to_verify"]) == proof["target_core_sha256"]
        and case["row_id"] not in {o.TARGET, o.PEER, overlay.subset.STAGED_TARGET},
        "new_target_binding_required",
    )
    require(mapping == anchor_mapping(case, proof), "derived_anchor_mapping_changed")
    # A new locally derived record, explicitly distinguished from the retained
    # provider answer. The finite proof has already withdrawn the unsupported
    # category, with every remaining core assertion exactly equal to the peer.
    return dict(
        row_id=case["row_id"],
        verdict="correct",
        disposition="accepted",
        source_checked=True,
        checked_evidence_ids=sorted({v["target_anchor_id"] for v in mapping.values()}),
        rationale="Derived scoped reuse of the retained model-assisted review, not a new provider verdict. "
        "The thirteen retained core fields exactly match the already reviewed powder-transport onset "
        "observation (3.83 K at 81 GPa), including the explicitly preserved Van der Pauw/DAC context. "
        "Only the unsupported bulk classification is withdrawn to unresolved. Target witnesses are "
        "contained in the original review's checked source anchors. No independent measurement "
        "identity, new independent vote, full-paper recall or image/SI acceptance is inferred.",
    )


def compose(root, sheet):
    root = Path(root).resolve(strict=True)
    require(
        sheet.get("batch_id") == o.BATCH
        and sheet.get("synthetic_only") is False
        and sheet.get("review_context_policy") == "aps-source-review-context/4"
        and sheet["sampling"]["limit"] is None,
        "finite_real_sheet_required",
    )
    inspection, proposal, proof = overlay.retained_context(root)
    source = review._audit_input(root, sheet, digest(sheet))
    targets = [r for r in sheet["rows"] if overlay.FIELD in r]
    require(
        len(targets) == 1 and len(sheet["rows"]) == 98 and len(source["cases"]) == 15,
        "finite_partition_changed",
    )
    row = targets[0]
    packet_path = o.checked(root, row["packet_path"])
    packet = read_object(packet_path)
    require(digest(packet) == row["packet_sha256"], "packet_hash_changed")
    compilations = overlay.verify_packet(root, root / "ner/campaign", packet_path, packet)
    require(row["window"] == 1 and row["result_id"] == "r2", "target_window_changed")
    candidate_path, compilation = compilations[1]
    candidate = next(c for c in compilation["records"] if c["result_id"] == "r2")
    require(
        row["candidate_path"] == str(candidate_path.relative_to(root))
        and row["candidate_sha256"] == digest(candidate)
        and row["core"] == proposal["core"]
        and row[overlay.FIELD] == candidate[overlay.FIELD]
        and row["source_result_sha256"] == o.FACTS["1:r2"]
        and row["row_id"]
        == digest([row["capture_id"], row["member_sha256"], 1, "r2", digest(candidate)]),
        "actual_candidate_changed",
    )
    old_sheet = read_object(o.checked(root, "reviews/" + o.BATCH + "/" + o.SHEET + "/sheet.json"))
    require(digest(old_sheet) == o.SHEET, "original_sheet_changed")
    old_rows = {r["row_id"]: r for r in old_sheet["rows"]}
    rows = {r["row_id"]: r for r in sheet["rows"]}
    require(
        len(rows) == 98
        and set(rows) - set(old_rows) == {row["row_id"]}
        and set(old_rows) - set(rows) == {o.TARGET},
        "review_population_changed",
    )
    allowed_target = {
        "row_id",
        "packet_path",
        "packet_sha256",
        "candidate_path",
        "candidate_sha256",
        "core",
        "evidence",
        overlay.FIELD,
    }
    require(
        {k: v for k, v in old_rows[o.TARGET].items() if k not in allowed_target}
        == {k: v for k, v in row.items() if k not in allowed_target},
        "target_original_identity_changed",
    )
    bundle = Bundle.model_validate(inspection["source_bundle"])
    require(
        row["evidence"] == review._anchors(candidate["graph"], {b.id: b for b in bundle.blocks}),
        "target_evidence_inventory_changed",
    )
    for rid in set(old_rows) & set(rows):
        a, b = old_rows[rid], rows[rid]
        allowed = {"packet_path", "packet_sha256", "candidate_path"} if a["doi"] == o.DOI else set()
        require(
            {k: v for k, v in a.items() if k not in allowed}
            == {k: v for k, v in b.items() if k not in allowed},
            "other_review_row_changed",
        )
    coverage = deepcopy(old_sheet["coverage"])
    coverage[o.DOI]["receipts"] = [digest(packet)]
    require(sheet["coverage"] == coverage, "coverage_population_changed")
    plan = reuse.build(root, sheet, prior=inspection["prior_audit"])
    require(
        plan["fresh_row_ids"] == [row["row_id"]] and len(plan["reused_cases"]) == 14,
        "exact_history_partition_changed",
    )
    originals = {x["row_id"]: x["source_verdict"] for x in plan["reused_cases"]}
    require(
        sum(v["verdict"] == "correct" for v in originals.values()) == 13
        and sum(v["verdict"] == "indeterminate" for v in originals.values()) == 1,
        "historical_verdicts_changed",
    )
    case = next(c for c in source["cases"] if c["row_id"] == row["row_id"])
    require(
        case[overlay.FIELD] == overlay.case_contract(row[overlay.FIELD]),
        "explicit_contract_missing",
    )
    mapping = anchor_mapping(case, proof)
    derived = derived_record(case, proof, mapping)
    verdicts = {**deepcopy(originals), row["row_id"]: derived}
    records = [verdicts[c["row_id"]] for c in source["cases"]]
    counts = {
        v: sum(c["verdict"] == v for c in records)
        for v in ("correct", "incorrect", "indeterminate")
    }
    output = dict(
        sheet_sha256=digest(sheet),
        input_sha256=digest(source),
        records=records,
        extra_quarantines=[],
        batch_disposition="accepted" if review._metric(counts)["threshold_met"] else "quarantined",
    )
    response = dict(
        schema=POLICY,
        provider_generated=False,
        model="gpt-6-luna",
        sheet_sha256=digest(sheet),
        input_sha256=digest(source),
        audit=output,
        scoped_claim_reuse=dict(
            proof_sha256=overlay.SUBSET,
            proposal_sha256=overlay.subset.PROPOSAL,
            candidate_sha256=digest(candidate),
            packet_sha256=digest(packet),
            target_row_id=row["row_id"],
            target_case_sha256=digest(case),
            original_peer_row_id=o.PEER,
            original_target_row_id=o.TARGET,
            original_provider_review=deepcopy(proof["originating_review"]),
            target_anchor_mapping=mapping,
            exact_reuse_plan=plan,
            exact_reused_cases=14,
            derived_scoped_cases=1,
            denominator=15,
            new_provider_calls=0,
            new_independent_votes=0,
            original_negative_records_preserved=True,
            source_identity_merged=False,
            limitation="The two retained rows share prior model-review evidence. The descriptive fifteen-row metric is not fifteen independent reviews or an expert-gold estimate.",
        ),
    )
    return {**response, "id": "aps-wn-scoped-review:" + digest(response)}


def verify_response(root, sheet, response):
    require(
        response.get("schema") == POLICY and response.get("provider_generated") is False,
        "unsupported_manifest",
    )
    expected = compose(root, sheet)
    require(response == expected, "bound_review_or_verdict_changed")
    return expected["audit"]
