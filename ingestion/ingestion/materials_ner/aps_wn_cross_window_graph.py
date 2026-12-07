"""Offline, source-bound WN graph capsule; no packet, dispatch or acceptance route.

The provider Fact and both paid inputs remain immutable. The separate graph
records its additional processed blocks and scopes the superseded limitation
to the original window. Its validation retains every outstanding native hold.
"""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from . import aps_wn_cross_window_ownership as ownership
from .aps_control import read_object
from .contract import digest, parse_extraction
from .sources import Bundle
from .validation import validate_extraction

POLICY = "aps-wn-cross-paid-window-graph-capsule/1"
PROPOSAL_REPORT = "b5a3bd6e212c28877d606739aaaa94e0be4140d2c60db3f13708b1ab3f9ea0b7"
PROPOSAL = "d2a8b4b5db4c20dfd3286675e323134af6309a512dc2f9f3474c7515d614a300"
RESOLUTION = "87e3d0b4f10015a9498ca347ccad2049d05951340cad2f180b81a5496e1a9b3c"
RELEASE = "e59b2c7cb86fcdbc4f7242ea1e89ff5e82e8522010172e6d5bf2e8df5982f2b9"
ADDED_BLOCKS = ("main:b00019", "main:b00056")
CORE_PATHS = {
    "/samples/0/label",
    "/protocols/0/method",
    "/protocols/0/method_class",
    "/results/0/definition/criterion",
    "/results/0/definition/criterion_raw",
}
EVIDENCE_PATHS = {f"/{g}/0/evidence" for g in ("samples", "states", "protocols", "results")}
SCOPE_PATHS = {"/processed_block_ids", "/unread_block_ids", "/limitations"}


def require(ok, reason):
    if not ok:
        raise ValueError("aps_wn_graph_" + reason)


def core(graph):
    """The existing context-4 core projection, without a new parser policy."""
    s, st, p, r = (graph[k][0] for k in ("samples", "states", "protocols", "results"))
    definition = r["definition"]
    return dict(
        material=s["formula_raw"],
        sample=s["label"],
        tc=r["quantity"],
        origin=r["origin"],
        criterion=definition,
        method=p["method"],
        method_class=p["method_class"],
        pressure=st["pressure"],
        conditions=st["conditions"],
        measurement_context_raw=p["details_raw"],
        protocol_parameters=p["parameters"],
        sample_form=s["target_kind"],
        substrate_raw=s["substrate_raw"],
        criterion_classification_status=(
            "mapped_enum"
            if definition["criterion"] != "unspecified"
            else "reported_literal_without_mapped_enum"
            if definition["criterion_raw"]
            else "no_criterion_literal"
        ),
    )


def changed_paths(before, after, path=""):
    if before == after:
        return []
    if isinstance(before, dict) and isinstance(after, dict) and set(before) == set(after):
        return [
            p for k in sorted(before) for p in changed_paths(before[k], after[k], path + "/" + k)
        ]
    # Evidence and scope arrays are atomic; object identity arrays recurse.
    if (
        isinstance(before, list)
        and isinstance(after, list)
        and path in {"/samples", "/states", "/protocols", "/results"}
        and len(before) == len(after)
    ):
        return [
            p
            for i, (a, b) in enumerate(zip(before, after))
            for p in changed_paths(a, b, path + "/" + str(i))
        ]
    return [path]


def evidence(binding, field):
    return {
        **{k: binding[k] for k in ("block_id", "quote", "start_char", "end_char")},
        "field": field,
    }


def project(inspection, source, decision, proposal, *, policy=POLICY):
    require(policy == POLICY, "unknown_policy")
    require(digest(inspection) == ownership.INSPECTION, "original_inspection_changed")
    ownership.verify_proposal(inspection, source, decision, proposal)
    require(digest(proposal) == PROPOSAL, "fixed_verified_proposal")
    original = inspection["all_paper_candidates"]["1:r2"]["original_candidate"]["graph"]
    require(core(original) == proposal["original_core"], "original_core_projection")
    graph = deepcopy(original)
    sample, state, protocol, result = (
        graph[k][0] for k in ("samples", "states", "protocols", "results")
    )
    proposed = proposal["proposed_core"]
    sample["label"] = proposed["sample"]
    protocol.update(method=proposed["method"], method_class=proposed["method_class"])
    result["definition"] = deepcopy(proposed["criterion"])
    b = proposal["bindings"]
    # Retain formula/quantity witnesses; replace the broad summary as evidence
    # for reassigned measurement ownership. Original arrays remain in capsule.
    sample["evidence"].append(evidence(b["sample"], "/label"))
    protocol["evidence"] = [
        evidence(b[name], field)
        for name in ("method", "high_pressure_protocol")
        for field in ("/method", "/method_class")
    ]
    for obj in (state, result):
        obj["evidence"] = [e for e in obj["evidence"] if e["field"] != "/sample_id"]
        obj["evidence"] += [
            evidence(b[name], "/sample_id") for name in ("sample", "high_pressure_protocol")
        ]
    result["evidence"] += [
        evidence(b["criterion_and_tc_pressure"], field)
        for field in ("/quantity", "/definition/criterion", "/definition/criterion_raw")
    ]
    require(
        set(ADDED_BLOCKS).issubset(original["unread_block_ids"]), "additional_source_must_be_unread"
    )
    graph["processed_block_ids"] += list(ADDED_BLOCKS)
    graph["unread_block_ids"] = [x for x in original["unread_block_ids"] if x not in ADDED_BLOCKS]
    history = proposal["historical_limitations"]
    old = history["original_fact_limitations"]
    require(
        len(old) == 1 and original["limitations"].count(old[0]) == 1, "single_scoped_limitation"
    )
    scoped = (
        "Historical limitation of the original paid window 1 extraction: "
        + old[0]
        + " "
        + history["new_source_resolution"]
        + " This separate graph projection has not received a fresh source verdict."
    )
    graph["limitations"] = [scoped if x == old[0] else x for x in original["limitations"]]
    require(parse_extraction(graph).model_dump() == graph, "typed_graph_shape")
    require(core(graph) == proposed, "exact_five_field_projection")
    ownership.validate_delta(core(original), core(graph))
    changes = changed_paths(original, graph)
    require(set(changes) == CORE_PATHS | EVIDENCE_PATHS | SCOPE_PATHS, "graph_delta_whitelist")

    bundle = Bundle.model_validate(inspection["source_bundle"])
    baseline = validate_extraction(parse_extraction(original), bundle)
    validation = validate_extraction(parse_extraction(graph), bundle)
    require(
        {digest(x) for x in validation["issues"]}.issubset({digest(x) for x in baseline["issues"]}),
        "new_native_validation_issue",
    )
    required_paths = {
        "/samples/0/label",
        "/protocols/0/method",
        "/protocols/0/method_class",
        "/states/0/sample_id",
        "/results/0/sample_id",
        "/results/0/definition/criterion",
        "/results/0/definition/criterion_raw",
    }
    resolved = [x for x in validation["resolved_evidence"] if x["block_id"] in ADDED_BLOCKS]
    require(required_paths.issubset(x["path"] for x in resolved), "required_new_field_witnesses")
    source_witnesses = []
    for item in resolved:
        bound = ownership.source_binding(
            inspection["source_bundle"],
            inspection["windows"],
            item["block_id"],
            item["start_char"],
            item["end_char"],
            window=0,
        )
        require(bound["block_sha256"] == item["block_sha256"], "resolved_source_changed")
        source_witnesses.append(dict(path=item["path"], binding=bound))
    return dict(
        graph=graph,
        core=core(graph),
        graph_sha256=digest(graph),
        changed_graph_paths=changes,
        new_field_witnesses=source_witnesses,
        validation=validation,
        original_native_validation=baseline,
        historical_limitation=dict(
            original=deepcopy(history),
            projected_graph_limitation=scoped,
            original_graph_sha256=digest(original),
            original_provider_fact_changed=False,
        ),
        processing_scope=dict(
            original_paid_window=1,
            original_processed_blocks=deepcopy(original["processed_block_ids"]),
            original_unread_blocks=deepcopy(original["unread_block_ids"]),
            additional_processed_blocks=list(ADDED_BLOCKS),
            additional_processing_kind="offline_ownership_projection_from_retained_paid_window_0",
            additional_context_sha256=digest(proposal["additional_context"]),
            original_paid_scopes_changed=False,
            full_paper_recall_measured=False,
            images_reviewed=False,
            supplement_reviewed=False,
        ),
    )


def build_capsule(inspection, source, decision, proposal, resolution):
    require(digest(resolution) == RESOLUTION, "original_partial_resolution")
    projected = project(inspection, source, decision, proposal)
    target = inspection["all_paper_candidates"]["1:r2"]
    return dict(
        schema=POLICY,
        source_runtime_release=RELEASE,
        compiler={
            "graph_module_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
            "proposal_module_sha256": sha256(Path(ownership.__file__).read_bytes()).hexdigest(),
        },
        proposal_sha256=PROPOSAL,
        original_packet_sha256=ownership.PACKET,
        original_bundle_sha256=proposal["bundle_sha256"],
        original_target_row_id=ownership.TARGET,
        original_target_fact=deepcopy(target["original_fact"]),
        original_target_candidate=deepcopy(target["original_candidate"]),
        original_paid_windows=deepcopy(proposal["retained_paid_windows"]),
        original_partial_resolution=deepcopy(resolution),
        original_final_decision=deepcopy(decision),
        original_audit_source_sha256=digest(source),
        unchanged_candidate_pins={
            k: v for k, v in proposal["all_original_candidate_pins"].items() if k != "1:r2"
        },
        unchanged_case_pins=deepcopy(proposal["unchanged_case_pins"]),
        projected=projected,
        denominator=15,
        original_rows_removed=0,
        provider_fact_rewritten=False,
        prior_verdict_reusable=False,
        installable=False,
        runtime_integrated=False,
        native_compatibility_verified=False,
        dispatch_authorized=False,
        scientific_acceptance=False,
        published=False,
    )


def verify_capsule(inspection, source, decision, proposal, resolution, capsule):
    require(
        capsule == build_capsule(inspection, source, decision, proposal, resolution),
        "capsule_changed",
    )
    return True


def replay(root):
    """Real paid/source/final/partial replay in the original frozen runtime.

    No verification result here authorizes installing the graph or changes the
    old resolution. A future runtime needs its own historical routing evidence.
    """
    from . import aps_partial_case_audit as partial

    root = Path(root).resolve(strict=True)
    require(
        Path(partial.__file__).resolve().parents[4].name == RELEASE, "historical_runtime_required"
    )
    def read(path):
        return read_object(ownership.checked(root, path))
    retained = read("reports/aps-wn-cross-window-ownership-proposal-" + PROPOSAL_REPORT + ".json")
    require(digest(retained) == PROPOSAL_REPORT, "proposal_report_changed")
    actual = ownership.replay(root)
    require(actual["proposal"] == retained["proposal"], "real_source_proposal_replay")
    inspection = read("reports/aps-wn-method-source-inspection-" + ownership.INSPECTION + ".json")
    folder = "reviews/" + ownership.BATCH + "/" + ownership.SHEET + "/"
    source = read(folder + "source-audit-input.json")
    decision = read(folder + "decision-" + ownership.DECISION + ".json")
    resolution = read(
        "state/campaign/incomplete-audit-resolutions/"
        + ownership.BATCH
        + "/"
        + RESOLUTION
        + ".json"
    )
    require(
        partial.resolution_record(
            root, root / resolution["sheet_path"], root / resolution["response_path"]
        )
        == resolution,
        "real_historical_resolution_replay",
    )
    proposal = retained["proposal"]
    capsule = build_capsule(inspection, source, decision, proposal, resolution)
    verify_capsule(inspection, source, decision, proposal, resolution, capsule)
    return dict(
        schema="aps-wn-cross-window-graph-replay/1",
        capsule=capsule,
        capsule_sha256=digest(capsule),
        original_paid_sources_replayed=True,
        original_final_audit_replayed=True,
        original_partial_resolution_replayed=True,
        source_runtime_release=RELEASE,
        future_runtime_history_route_verified=False,
        provider_calls=0,
        production_changed=False,
        scientific_acceptance=False,
        published=False,
    )
