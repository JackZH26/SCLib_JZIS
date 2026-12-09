"""Assess WN review scope and preserve source-reported measurement context.

This is an offline scientific-input proposal, not a new audit verdict, packet,
runtime compatibility proof, or permission to pay for the observation again.
"""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

from ingestion.materials_ner import aps_wn_source_overlay as overlay
from ingestion.materials_ner.contract import digest, parse_extraction
from ingestion.materials_ner.sources import Bundle
from ingestion.materials_ner.validation import validate_extraction

POLICY = "aps-wn-source-measurement-context-proposal/1"
RELEASE = "f8479821c5d2a6d02bed10ee6b28c2a538e6b05a12faf2896f348a3fa9274b23"
STAGE = "f8a25192b166adf386c37243493dfe14fdff1116a18a1eac75b22264e66c19c9"
SOURCE = "2203c68dd6127745dab7d768e6b14629e5201f2de60b127cd2b1ff1a83dc31aa"
TARGET = "9d5a74e6f16ed129cec055c4dbce614a551aff03740ce2dfebd3dfbfdd898541"
CONTEXT = "using the Van der Pauw method, based on a diamond anvil cell (DAC) made of nonmagnetic Be-Cu alloy"
BLOCK = "main:b00019"
START, END = 1520, 1618
LIMITATION = (
    "This separate projection preserves the reported Van der Pauw/DAC measurement "
    "context from original paid window 0. The earlier context 'at 81 GPa' remains "
    "represented by the unchanged structured pressure and pressure basis. No new "
    "sample category, measurement condition, audit verdict or source identity is inferred."
)
o = overlay.o
graph_tools = overlay.held.parent


def require(ok, reason):
    if not ok:
        raise ValueError("aps_wn_review_scope_" + reason)


def proposal(inspection, projection, source, paid, *, policy=POLICY):
    require(policy == POLICY, "unknown_policy")
    require(
        digest(inspection) == o.INSPECTION
        and digest(projection) == overlay.PROJECTION
        and digest(source) == SOURCE
        and digest(paid)
        == "38ec40c4a4cafee4028420b49438e1e9fd3809f517bd1258634d77228f85584e",
        "fixed_source_inputs_changed",
    )
    target = next(c for c in source["cases"] if c["row_id"] == TARGET)
    peer = next(c for c in source["cases"] if c["row_id"] == o.PEER)
    a, b = target["core_to_verify"], peer["core_to_verify"]
    require(
        len(source["cases"]) == 15
        and target["doi"] == peer["doi"] == o.DOI
        and target["member_sha256"] == peer["member_sha256"] == overlay.MEMBER
        and a == projection["core"]
        and set(a) == set(b)
        and {k for k in a if a[k] != b[k]} == {"measurement_context_raw", "sample_form"}
        and a["measurement_context_raw"] == "at 81 GPa"
        and b["measurement_context_raw"] == CONTEXT
        and (a["sample_form"], b["sample_form"]) == ("unresolved", "bulk"),
        "finite_core_difference_changed",
    )
    require(
        paid["peer_verdict"]["row_id"] == o.PEER
        and paid["peer_verdict"]["verdict"] == "correct"
        and paid["paid_case"]["core_to_verify"] == b
        and paid["paid_case"]["anchors"] == peer["anchors"]
        and paid["job_id"] == overlay.held.paid.PEER_JOB,
        "paid_review_scope_changed",
    )
    contract = target["extraction_field_contract"]["measurement_conditions"]
    require(
        target["extraction_field_contract"] == peer["extraction_field_contract"]
        and "Do not infer, repair or fill a missing condition from source anchors"
        in contract["validation"],
        "measurement_union_contract_changed",
    )
    blocks = {x["id"]: x for x in inspection["source_bundle"]["blocks"]}
    block = blocks[BLOCK]
    require(
        block["sha256"]
        == "b3183a88d45f60325f1c85800e72a14950a28d4f16ea6d6edb4a104fded4b19c"
        and sha256(block["text"].encode()).hexdigest() == block["sha256"]
        and block["text"][START:END] == CONTEXT,
        "literal_context_witness_changed",
    )
    # The paid review itself checked this original b19 anchor. No title, summary
    # or another specimen is used to supply the measurement geometry.
    anchors = [
        (k, v)
        for k, v in peer["anchors"].items()
        if v["block_id"] == BLOCK and v["start_char"] <= START < END <= v["end_char"]
    ]
    require(
        len(anchors) == 1
        and anchors[0][0] in paid["peer_verdict"]["checked_evidence_ids"],
        "paid_context_anchor_not_checked",
    )
    o.validate_windows(inspection)
    membership = inspection["paid_window_membership"][BLOCK]
    require(membership == [0], "context_outside_original_window_zero")
    graph = deepcopy(projection["graph"])
    before = deepcopy(graph)
    protocol = graph["protocols"][0]
    require(
        protocol["details_raw"] == a["measurement_context_raw"],
        "graph_core_disagreement",
    )
    witness = dict(
        block_id=BLOCK,
        field="/details_raw",
        start_char=START,
        end_char=END,
        quote=CONTEXT,
    )
    protocol["details_raw"] = CONTEXT
    protocol["evidence"].append(witness)
    graph["limitations"].append(LIMITATION)
    require(parse_extraction(graph).model_dump() == graph, "typed_projection_changed")
    changed = graph_tools.changed_paths(before, graph)
    require(
        set(changed)
        == {"/protocols/0/details_raw", "/protocols/0/evidence", "/limitations"},
        "unrelated_graph_change",
    )
    core = graph_tools.core(graph)
    require(
        core == {**a, "measurement_context_raw": CONTEXT}
        and {k for k in core if core[k] != b[k]} == {"sample_form"},
        "remaining_claim_scope_changed",
    )
    require(
        core["pressure"]["basis_raw"] == "at 81 GPa"
        and core["conditions"] == a["conditions"],
        "pressure_context_lost",
    )
    validation = validate_extraction(
        parse_extraction(graph), Bundle.model_validate(inspection["source_bundle"])
    )
    require(
        validation["valid"] is False
        and validation["issues"] == [dict(code="incomplete_extraction", path="/")],
        "coverage_hold_changed",
    )
    # Even with this proposed context repair, equality and a raw verdict copy
    # are not asserted. Any eventual reuse must prove and disclose the finite
    # withdrawal of the unsupported category while retaining both row IDs.
    return dict(
        schema=POLICY,
        original_target_row_id=o.TARGET,
        staged_target_row_id=TARGET,
        paid_peer_row_id=o.PEER,
        staged_source_sha256=SOURCE,
        original_projection_sha256=overlay.PROJECTION,
        original_graph_sha256=digest(before),
        staged_core_sha256=digest(a),
        paid_peer_core_sha256=digest(b),
        current_exact_case_reuse=False,
        current_context_difference_is_ignored=False,
        context_essentiality_new_claim=False,
        rationale="The current core differs in a reported measurement-context field. The existing contract forbids silently supplying conditions from anchors. Preserve the already reported and paid-reviewed wording explicitly before evaluating any restricted category-withdrawal reuse.",
        graph=graph,
        graph_sha256=digest(graph),
        core=core,
        changed_graph_paths=changed,
        context_witness=dict(
            **witness,
            block_sha256=block["sha256"],
            paid_window=0,
            paid_job_id=o.JOBS[0],
            paid_scope_sha256=o.SCOPES[0],
            checked_peer_anchor_id=anchors[0][0],
        ),
        original_context_preserved_in_structured_pressure=True,
        all_prior_evidence_retained=True,
        source_identity_merged=False,
        paid_scope_expanded=False,
        added_processed_blocks=[],
        validation=validation,
        paid_review=dict(
            job_id=paid["job_id"],
            request_sha256=paid["artifact_byte_sha256"]["request.json"],
            peer_verdict=deepcopy(paid["peer_verdict"]),
            charge_is_for_entire_chunk=True,
            assessed_nano=paid["chunk_assessed_nano"],
        ),
        remaining_peer_core_difference=dict(
            field="sample_form",
            peer="bulk",
            proposal="unresolved",
            operation="withdraw_unsupported_category_without_new_positive_claim",
        ),
        exact_case_reuse_after_projection=False,
        new_source_verdict=None,
        automatic_verdict_reuse_authorized=False,
        dispatch_authorized=False,
        installable=False,
        denominator=15,
        old_verdicts_changed=False,
        full_paper_recall_measured=False,
        scientific_acceptance=False,
        published=False,
    )


def inputs(root):
    stage = json.loads(
        (root / "reports" / ("aps-wn-source-stage-" + STAGE + ".json")).read_bytes()
    )
    require(digest(stage) == STAGE, "staging_report_changed")
    source = json.loads(
        (root / stage["stage_path"] / "source-audit-input.json").read_bytes()
    )
    inspection, projection = overlay.retained_projection(root)
    paid_inputs = overlay.held.paid.retained_inputs(root)
    paid = overlay.held.paid.payment(*paid_inputs[2:])
    return inspection, projection, source, paid


def verify(values, result):
    require(result == proposal(*values), "proposal_changed")
    return True


def run(root):
    from aps_ner_vp_repair_stage import require_guard, runtime_pin, save

    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(RELEASE)
    stage = json.loads(
        (root / "reports" / ("aps-wn-source-stage-" + STAGE + ".json")).read_bytes()
    )
    require(digest(stage) == STAGE, "stage_changed")
    path = root / stage["packet_path"]
    packet = json.loads(path.read_bytes())
    replay = overlay.verify_packet(root, root / "ner/campaign", path, packet)
    values = inputs(root)
    old_target = next(c for c in replay[1][1]["records"] if c["result_id"] == "r2")
    require(
        old_target["graph"] == values[1]["graph"]
        and old_target["source_result_sha256"] == o.FACTS["1:r2"],
        "actual_packet_projection_changed",
    )
    result = proposal(*values)
    verify(values, result)
    report = dict(
        schema="aps-wn-review-scope-assessment/1",
        entrypoint_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        source_runtime_release=RELEASE,
        actual_original_paid_sources_and_final_replayed=True,
        staged_packet_sha256=digest(packet),
        original_all_eleven_candidates_preserved=True,
        proposal=result,
        proposal_sha256=digest(result),
        provider_calls=0,
        queue_changed=False,
        runtime_activated=False,
        scientific_acceptance=False,
        published=False,
    )
    path = root / "reports" / ("aps-wn-review-scope-" + digest(report) + ".json")
    save(root, path, report)
    path.chmod(0o600)
    return dict(
        report_path=str(path),
        report_sha256=digest(report),
        proposal_sha256=digest(result),
    )
