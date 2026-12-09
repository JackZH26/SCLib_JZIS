"""A finite WN ownership proposal from two independently retained paid windows.

This module does not modify a provider Fact, graph, paid scope, review or queue.
The proposed core needs an explicit graph/capsule implementation and a fresh
source verdict. Neither a peer's old correct nor this proof grants acceptance.
"""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sqlite3

from .aps_control import read_object
from .contract import digest, canonical

POLICY = "aps-wn-cross-paid-window-ownership-proposal/1"
INSPECTION = "76bd491f1a6daa71c6042a96bd0d01b9f4eea238aae2ce8c295f534f8c83432e"
DOI = "10.1103/cjqb-59d6"
BATCH = "53b04197a34bd897df8fbd382e418c8fbd554d00ab57970126e9105c6f657594"
SHEET = "e705a3a6af191c698a60abf83ca99e9488774939ed2d6365adf0184dd642a1d2"
SOURCE = "d634a0176a3a5d81fd9fec59bc89914d3c4b0c91fbf738f4c1efb631aa287949"
DECISION = "c23291a1675a5a078ed466b104ac5485fb659b0fff8f4b2dec77a86cad7d269c"
PACKET = "aaebf4b901047dff77b9b4e3dad896b224afbafaed9e22fa56d86ee8de85c0fc"
TARGET = "097c6bcd219a177a82e2704e6693cb76d9b85fff8ec9a66dc31a954a08212269"
PEER = "6afc51377da0e47473cc8bb7bb8eb86ad4c3b33d207e8af89f7b33c210562d39"
JOBS = (
    "4c7a3205ba4e89fca700bda9ffe54cec2d7d2d14e287ab9e7e766309ed58fa66",
    "83b66dd62d592eca0bdf228f4c1fdb66b7c611692483eaf8751c4035f5a75da8",
)
SCOPES = (
    "981d169072b5c3f4cfabcf8b1b86921c0848710d7f682476b3f21bb4a34e53fb",
    "4927935428f3caf25cef1a08573cd7ab3d9b02d11098417b63475ae9ae6f9787",
)
CHARGES = (
    "510629f556bad971a876927f660b2222a21572f38822e0ef61564942c4935787",
    "66b4ec8f6febb8fb3b134eb86f6084ab314a2d5778905d82acff707823385073",
)
FACTS = {
    "1:r2": "cd554158c01d70e6fa90db2bc6b5d167861a70f97bbc9f7bcb848a159acc5d75",
    "0:r6": "eacc18e0c8ae724c11ba135bf3fa9bb735328d555234f3a3c1ed912fc370765c",
}
CHANGED_CORE_FIELDS = {
    "method",
    "method_class",
    "sample",
    "criterion",
    "criterion_classification_status",
}


def require(ok, reason):
    if not ok:
        raise ValueError("aps_wn_ownership_" + reason)


def checked(root, path):
    path = root / path
    require(
        path.resolve(strict=True) == path
        and path.is_relative_to(root)
        and path.is_file()
        and path.stat().st_size < 32 * 1024**2,
        "artifact_path",
    )
    return path


def validate_windows(inspection):
    parent, bundle = inspection["original_packet"], inspection["source_bundle"]
    require(
        inspection["doi"] == parent["doi"] == DOI
        and parent["batch_id"] == BATCH
        and digest(parent) == PACKET
        and not parent.get("offline_repair")
        and parent["synthetic_only"] is False
        and parent["total_windows"] == len(parent["attempts"]) == 2,
        "fixed_original_paper",
    )
    require(
        digest(bundle) == parent["bundle_sha256"]
        and bundle["work_id"] == "aps:" + DOI
        and len(bundle["documents"]) == 1
        and bundle["documents"][0]["source_sha256"] == parent["member"]["sha256"]
        and bundle["documents"][0]["source_kind"] == "original_text",
        "same_original_xml",
    )
    windows = inspection["windows"]
    require(len(windows) == 2, "exact_paid_pair")
    for i, window in enumerate(windows):
        attempt, charged = parent["attempts"][i], window["original_ledger_row"]
        require(type(window["window"]) is int and window["window"] == i, "window_order")
        require(
            window["job_id"] == attempt["job_id"] == charged["job_id"] == JOBS[i], "job_identity"
        )
        require(
            charged["state"] == "settled"
            and charged["doi"] == DOI
            and type(charged["assessed"]) is int
            and charged["assessed"] > 0
            and digest(charged) == CHARGES[i],
            "actual_retained_payment",
        )
        require(digest(window["paid_scope"]) == SCOPES[i], "unchanged_paid_scope")
        require(
            window["source_chars"] == parent["window_source_chars"][i]
            and window["source_chars"] <= 25000
            and digest(window["original_request"]) == attempt["http"]["request_body_sha256"]
            and digest(window["original_compilation"]) == attempt["candidates_sha256"],
            "original_paid_input",
        )
        records = window["original_compilation"]["records"]
        facts = window["original_output"]["results"]
        require(
            len(records) == len(facts)
            and all(
                digest(fact) == record["source_result_sha256"]
                for fact, record in zip(facts, records)
            ),
            "complete_original_fact_binding",
        )
        pins = window["artifact_byte_sha256"]
        require(
            set(pins)
            == {
                "candidates.json",
                "request.json",
                "dispatch-intent.json",
                "provider-response.json",
                "scope.json",
                "http-receipt.json",
                "job.json",
            }
            and pins["request.json"] == attempt["http"]["request_body_sha256"]
            and pins["provider-response.json"] == attempt["response_sha256"]
            and pins["candidates.json"] == attempt["candidates_sha256"]
            and pins["scope.json"] == SCOPES[i],
            "retained_artifact_pins",
        )
    return parent, bundle, windows


def source_binding(bundle, windows, identity, start, end, *, window):
    require(type(window) is int and window in {0, 1}, "finite_window_index")
    blocks = [b for b in bundle["blocks"] if b["id"] == identity]
    require(len(blocks) == 1, "unique_source_block")
    block = blocks[0]
    require(
        sha256(block["text"].encode()).hexdigest() == block["sha256"]
        and type(start) is int
        and type(end) is int
        and 0 <= start < end <= len(block["text"]),
        "source_range",
    )
    membership = [
        i
        for i, w in enumerate(windows)
        if any(
            p["block_id"] == identity and p["start_char"] <= start and p["end_char"] >= end
            for p in w["paid_scope"]["passages"]
        )
    ]
    require(membership == [window], "actual_window_membership")
    return dict(
        block_id=identity,
        block_sha256=block["sha256"],
        locator=block["locator"],
        start_char=start,
        end_char=end,
        quote=block["text"][start:end],
        original_paid_window=window,
        original_job_id=JOBS[window],
        original_scope_sha256=SCOPES[window],
    )


def validate_delta(original, proposed):
    require(set(original) == set(proposed), "core_shape")
    require(
        {k for k in original if original[k] != proposed[k]} == CHANGED_CORE_FIELDS,
        "field_whitelist",
    )
    require(
        original["method_class"] == "unspecified"
        and original["criterion"]
        == {"criterion": "unspecified", "criterion_raw": None, "parameters": []}
        and proposed["method_class"] == "resistivity"
        and proposed["method"] == "high-P electrical transport measurements"
        and proposed["sample"]
        == "powdery sample synthesized with a short heating duration of 15 mins"
        and proposed["criterion"]
        == {"criterion": "onset", "criterion_raw": "Tconset", "parameters": []}
        and proposed["criterion_classification_status"] == "mapped_enum",
        "fixed_supported_reassignment",
    )


def propose(inspection, source, decision, *, policy=POLICY):
    """Build a non-installable proposal; callers must also replay its disk inputs."""
    require(policy == POLICY, "unknown_policy")
    parent, bundle, windows = validate_windows(inspection)
    require(
        digest(source) == SOURCE
        and source["sheet_sha256"] == SHEET
        and digest(decision) == DECISION
        and source["batch_id"] == BATCH
        and decision["sheet_sha256"] == SHEET
        and len(source["cases"]) == len(decision["records"]) == 15,
        "complete_original_audit",
    )
    candidates = inspection["all_paper_candidates"]
    require(
        set(candidates) == {f"0:r{i}" for i in range(1, 10)} | {"1:r1", "1:r2"},
        "all_original_candidates",
    )
    for i, window in enumerate(windows):
        for record, fact in zip(
            window["original_compilation"]["records"], window["original_output"]["results"]
        ):
            item = candidates[f"{i}:{record['result_id']}"]
            require(
                item["original_candidate"] == record
                and item["original_fact"] == fact
                and item["row"]["candidate_sha256"] == digest(record)
                and item["row"]["source_result_sha256"] == digest(fact)
                and item["row"]["packet_sha256"] == PACKET
                and item["row"]["window"] == i
                and item["row"]["result_id"] == record["result_id"]
                and item["row"]["doi"] == DOI,
                "complete_candidate_preservation",
            )
    for key, fact_pin in FACTS.items():
        item = candidates[key]
        i, rid = key.split(":")
        require(
            digest(item["original_fact"]) == fact_pin
            and item["original_candidate"]["source_result_sha256"] == fact_pin
            and digest(item["original_candidate"]) == item["row"]["candidate_sha256"]
            and item["row"]["packet_sha256"] == PACKET
            and item["row"]["doi"] == DOI
            and item["row"]["window"] == int(i)
            and item["row"]["result_id"] == rid,
            "original_fact_and_candidate",
        )
    target, peer = candidates["1:r2"], candidates["0:r6"]
    require(target["row"]["row_id"] == TARGET and peer["row"]["row_id"] == PEER, "target_and_peer")
    case = next(c for c in source["cases"] if c["row_id"] == TARGET)
    verdict = next(v for v in decision["records"] if v["row_id"] == TARGET)
    peer_verdict = next(v for v in decision["records"] if v["row_id"] == PEER)
    require(
        case == inspection["original_case"]
        and case["core_to_verify"] == target["row"]["core"]
        and verdict == inspection["original_negative"] == target["verdict"]
        and verdict["verdict"] == "indeterminate"
        and verdict["disposition"] == "quarantined"
        and peer_verdict == peer["verdict"]
        and peer_verdict["verdict"] == "correct",
        "original_verdicts_preserved",
    )
    bindings = {
        "method": source_binding(bundle, windows, "main:b00056", 241, 291, window=0),
        "sample": source_binding(bundle, windows, "main:b00056", 365, 444, window=0),
        "criterion_and_tc_pressure": source_binding(
            bundle, windows, "main:b00056", 774, 849, window=0
        ),
        "high_pressure_protocol": source_binding(
            bundle, windows, "main:b00019", 1437, 1619, window=0
        ),
        "old_summary_methods": source_binding(bundle, windows, "main:b00066", 402, 553, window=1),
    }
    require(
        "high-P electrical transport measurements" in bindings["method"]["quote"]
        and "powdery sample synthesized with a short heating duration of 15 mins"
        in bindings["sample"]["quote"]
        and "Tconset" in bindings["criterion_and_tc_pressure"]["quote"]
        and "3.83 K at 81 GPa" in bindings["criterion_and_tc_pressure"]["quote"]
        and "powdered cP6-WN" in bindings["high_pressure_protocol"]["quote"],
        "explicit_measured_ownership",
    )
    require(
        not {"main:b00019", "main:b00056"}.intersection(b["id"] for b in case["original_context"]),
        "genuinely_cross_window",
    )
    original = case["core_to_verify"]
    proposed = deepcopy(original)
    proposed.update(
        method="high-P electrical transport measurements",
        method_class="resistivity",
        sample="powdery sample synthesized with a short heating duration of 15 mins",
        criterion={"criterion": "onset", "criterion_raw": "Tconset", "parameters": []},
        criterion_classification_status="mapped_enum",
    )
    validate_delta(original, proposed)
    require(
        original["tc"] == peer["row"]["core"]["tc"]
        and original["conditions"] == peer["row"]["core"]["conditions"],
        "same_measured_quantity",
    )
    require(target["original_fact"]["limitations"], "historical_limitation_required")
    return dict(
        schema=POLICY,
        doi=DOI,
        packet_sha256=PACKET,
        bundle_sha256=parent["bundle_sha256"],
        bag_sha256=parent["bag_sha256"],
        member_sha256=parent["member"]["sha256"],
        prior_sheet_sha256=SHEET,
        prior_source_sha256=SOURCE,
        prior_decision_sha256=DECISION,
        target_row_id=TARGET,
        target_window=1,
        target_result_id="r2",
        peer_row_id=PEER,
        original_candidate_sha256=digest(target["original_candidate"]),
        original_fact_sha256=FACTS["1:r2"],
        original_graph_sha256=digest(target["original_candidate"]["graph"]),
        original_case_sha256=digest(case),
        original_core=deepcopy(original),
        proposed_core=proposed,
        changed_core_fields=sorted(CHANGED_CORE_FIELDS),
        bindings=bindings,
        additional_context=[
            deepcopy(b) for b in bundle["blocks"] if b["id"] in {"main:b00019", "main:b00056"}
        ],
        retained_paid_windows=[
            dict(
                window=i,
                job_id=JOBS[i],
                scope_sha256=SCOPES[i],
                ledger_row_sha256=CHARGES[i],
                artifacts=deepcopy(w["artifact_byte_sha256"]),
            )
            for i, w in enumerate(windows)
        ],
        original_scope_expanded=False,
        original_provider_fact_modified=False,
        original_graph_modified=False,
        prior_target_verdict=deepcopy(verdict),
        prior_peer_verdict=deepcopy(peer_verdict),
        historical_limitations=dict(
            original_fact_limitations=deepcopy(target["original_fact"]["limitations"]),
            original_graph_limitations=deepcopy(
                target["original_candidate"]["graph"]["limitations"]
            ),
            original_paid_window=1,
            immutable_history=True,
            new_source_resolution="Window 0 explicitly binds onset to the 81 GPa powder measurement; the old limitation describes the window-1-only extraction.",
            graph_representation_of_resolved_scope_required=True,
        ),
        all_original_candidate_pins={
            k: digest(v["original_candidate"]) for k, v in sorted(candidates.items())
        },
        unchanged_case_pins={
            c["row_id"]: digest(c) for c in source["cases"] if c["row_id"] != TARGET
        },
        denominator=15,
        original_rows_removed=0,
        prior_verdict_reusable_for_changed_case=False,
        new_source_review_required=True,
        provider_calls=0,
        installable=False,
        dispatch_authorized=False,
        graph_overlay_implemented=False,
        scientific_acceptance=False,
        published=False,
    )


def verify_proposal(inspection, source, decision, proposal):
    require(propose(inspection, source, decision) == proposal, "proposal_changed")
    return True


def replay(root):
    """Rebind both real paid attempts and finalized audit, without executing either."""
    from . import aps_case_reuse as reuse, aps_candidate_repair as repair, aps_ner
    from .aps_ner_source import build_bundle
    from .aps_transfer import read_local_manifest

    root = Path(root).resolve(strict=True)
    inspection = read_object(
        checked(root, "reports/aps-wn-method-source-inspection-" + INSPECTION + ".json")
    )
    require(digest(inspection) == INSPECTION, "inspection_changed")
    parent = inspection["original_packet"]
    entry = next(e for e in read_local_manifest(root, BATCH)["entries"] if e["doi"] == DOI)
    require(
        entry["sha256"] == parent["bag_sha256"]
        and entry["capture_id"] == parent["capture_id"]
        and parent["member"] in entry["members"],
        "original_archive_identity",
    )
    bundle = build_bundle(root, entry, parent["member"])
    require(bundle.model_dump() == inspection["source_bundle"], "original_bundle_replay")
    with sqlite3.connect(
        checked(root, "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        charges = {
            r["job_id"]: dict(r)
            for r in db.execute("SELECT * FROM attempts WHERE job_id IN (?,?)", JOBS)
        }
    for i, window in enumerate(inspection["windows"]):
        require(charges.get(JOBS[i]) == window["original_ledger_row"], "actual_payment_replay")
        directory = root / "ner/campaign/attempts" / JOBS[i]
        for name, pin in window["artifact_byte_sha256"].items():
            require(
                sha256(checked(root, directory / name).read_bytes()).hexdigest() == pin,
                "actual_artifact_replay",
            )
        original, output, scope = repair._sources(
            root / "ner/campaign", parent["attempts"][i], parent["bundle_sha256"]
        )
        require(
            (original, output, scope)
            == (window["original_compilation"], window["original_output"], window["paid_scope"])
            and aps_ner.compile_candidates(canonical(output), bundle, scope) == original,
            "complete_original_compilation_replay",
        )
    evaluation, sheet, source, decision = reuse.prior_source(root, BATCH, inspection["prior_audit"])
    require(
        digest(sheet) == SHEET
        and digest(source) == SOURCE
        and digest(decision) == DECISION
        and evaluation["metric"]["correct"] == 13
        and evaluation["metric"]["indeterminate"] == 2,
        "finalized_audit_replay",
    )
    row = next(r for r in sheet["rows"] if r["row_id"] == TARGET)
    require(read_object(checked(root, row["packet_path"])) == parent, "original_packet_replay")
    proposal = propose(inspection, source, decision)
    verify_proposal(inspection, source, decision, proposal)
    return dict(
        schema="aps-wn-cross-window-ownership-replay/1",
        inspection_sha256=INSPECTION,
        module_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        proposal=proposal,
        proposal_sha256=digest(proposal),
        actual_original_paid_sources_replayed=True,
        source_scope="Retained original XML and two original paid windows; no SI or image review.",
        provider_calls=0,
        production_changed=False,
        scientific_acceptance=False,
        published=False,
    )
