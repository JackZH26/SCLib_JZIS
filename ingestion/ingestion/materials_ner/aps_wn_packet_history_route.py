"""A held WN envelope with explicit original-history and no-payment routes.

This is not an ordinary APS packet. The original packet/candidates and final
verdicts remain separate from the proposed graph. Its only positive route is
inspection; payment, ordinary audit and native intake fail closed.
"""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json

from . import aps_wn_paid_peer_guard as paid
from .aps_control import read_object
from .contract import digest

POLICY = "aps-wn-held-packet-history-route/1"
PAID_REPORT = "c9a9995476361c2f2c9456a92c65cdec6469cacd4bf5d0a0930c2636ba225603"
PAID_MODULE = "9c20f7926bbe2068548cf846f6df9d0a3bdbc0054658c8daa10a09aa1ecabfb6"
fields = paid.fields
parent = fields.parent
o = parent.ownership


def require(ok, reason):
    if not ok:
        raise ValueError("aps_wn_packet_history_" + reason)


def build(inputs, graph_report, paid_report, resolution, *, policy=POLICY):
    require(policy == POLICY, "unknown_policy")
    field_report, inspection, source, decision = inputs[:4]
    require(
        digest(graph_report) == fields.PARENT_REPORT
        and digest(paid_report) == PAID_REPORT
        and sha256(Path(paid.__file__).read_bytes()).hexdigest() == PAID_MODULE
        and digest(resolution) == parent.RESOLUTION,
        "retained_reports_changed",
    )
    # Reconstruct the separate field projection, rather than trusting flags in
    # a saved report or treating the peer verdict as the target's verdict.
    projected = fields.project(graph_report, inspection)
    require(projected == field_report["projection"], "field_projection_changed")
    denial = paid.assess(*inputs)
    require(denial == paid_report["denial"], "paid_peer_proof_changed")
    original = inspection["original_packet"]
    candidates = inspection["all_paper_candidates"]
    require(
        digest(original) == o.PACKET
        and len(candidates) == 11
        and len(decision["records"]) == 15
        and projected["validation"]["issues"] == fields.REMAINING
        and projected["validation"]["valid"] is False,
        "finite_held_scope",
    )
    return dict(
        schema=POLICY,
        state="held_offline_projection",
        doi=o.DOI,
        source_runtime_release=parent.RELEASE,
        original_packet=deepcopy(original),
        retained_candidates=deepcopy(candidates),
        proposed_target=dict(
            original_row_id=o.TARGET,
            original_candidate_sha256=digest(candidates["1:r2"]["original_candidate"]),
            graph=deepcopy(projected["graph"]),
            core=deepcopy(projected["core"]),
            field_projection_sha256=digest(projected),
            native_validation=deepcopy(projected["validation"]),
            source_obligations=deepcopy(projected["remaining_obligations"]),
            new_source_verdict=None,
        ),
        history=dict(
            audit_source_sha256=digest(source),
            final_decision=deepcopy(decision),
            partial_resolution=deepcopy(resolution),
            original_paid_scopes=deepcopy(graph_report["capsule"]["original_paid_windows"]),
        ),
        payment_denial=denial,
        denominator=15,
        rows_removed=0,
        existing_verdicts_changed=False,
        provider_fact_rewritten=False,
        ordinary_packet=False,
        installable=False,
        dispatch_authorized=False,
        native_intake_authorized=False,
        scientific_acceptance=False,
        published=False,
    )


def verify(inputs, graph_report, paid_report, resolution, packet):
    require(packet == build(inputs, graph_report, paid_report, resolution), "envelope_changed")
    return True


def route(inputs, graph_report, paid_report, resolution, packet, *, action):
    """No provider/SQL callback is accepted or invoked by this limited router."""
    require(action in {"inspect", "payment", "ordinary_audit", "native_intake"}, "unknown_action")
    verify(inputs, graph_report, paid_report, resolution, packet)
    if action == "payment":
        paid.require_new_payment(inputs)
    if action == "ordinary_audit":
        raise ValueError("aps_wn_packet_history_held_envelope_not_ordinary_packet")
    if action == "native_intake":
        raise ValueError("aps_wn_packet_history_native_evidence_obligations_unresolved")
    return dict(
        action="inspect",
        envelope_sha256=digest(packet),
        original_packet_sha256=digest(packet["original_packet"]),
        original_candidate_count=len(packet["retained_candidates"]),
        denominator=packet["denominator"],
        retained_verdicts_sha256=digest(packet["history"]["final_decision"]),
        proposed_graph_sha256=digest(packet["proposed_target"]["graph"]),
        native_validation_valid=False,
        payment="denied_same_scientific_input_already_paid",
        new_source_verdict=None,
        provider_calls=0,
    )


def history_runtime(root):
    """Pin actual loaded historical compilers; never relabel a new compiler."""
    from . import aps_candidate_repair as repair, aps_review as review
    from . import aps_partial_case_audit as partial, aps_ner

    folder = Path(root).parent / "materials-aps-ner-software/releases" / parent.RELEASE
    raw = (folder / "manifest.json").read_bytes()
    require(sha256(raw).hexdigest() == parent.RELEASE, "frozen_manifest_changed")
    manifest = json.loads(raw)
    for name, pin in manifest["files"].items():
        path = folder / "site" / name
        require(
            path.resolve(strict=True) == path
            and path.is_relative_to(folder / "site")
            and sha256(path.read_bytes()).hexdigest() == pin,
            "frozen_file_changed",
        )
    loaded = {}
    for module in (repair, review, partial, aps_ner):
        path = Path(module.__file__).resolve(strict=True)
        require(path.is_relative_to(folder / "site"), "wrong_history_runtime")
        name = str(path.relative_to(folder / "site"))
        pin = sha256(path.read_bytes()).hexdigest()
        require(manifest["files"].get(name) == pin, "loaded_compiler_changed")
        loaded[name] = pin
    return dict(release=parent.RELEASE, manifest_file_count=len(manifest["files"]), loaded=loaded)


def retained_inputs(root):
    root = Path(root).resolve(strict=True)
    inputs = paid.retained_inputs(root)

    def read(path):
        return read_object(o.checked(root, path))

    return (
        inputs,
        read("reports/aps-wn-cross-window-graph-" + fields.PARENT_REPORT + ".json"),
        read("reports/aps-wn-paid-peer-" + PAID_REPORT + ".json"),
        read(
            "state/campaign/incomplete-audit-resolutions/"
            + o.BATCH
            + "/"
            + parent.RESOLUTION
            + ".json"
        ),
    )


def replay(root):
    """Exercise the held route against real frozen sources and final history."""
    from . import aps_partial_case_audit as partial

    root = Path(root).resolve(strict=True)
    runtime = history_runtime(root)
    inputs, graph_report, paid_report, resolution = retained_inputs(root)
    actual = paid.replay(root)
    require(
        actual["denial"] == paid_report["denial"]
        and actual["denial_sha256"] == paid_report["denial_sha256"],
        "real_paid_peer_replay",
    )
    require(
        partial.resolution_record(
            root, root / resolution["sheet_path"], root / resolution["response_path"]
        )
        == resolution,
        "real_partial_history_replay",
    )
    inspection, source, decision = inputs[1:4]
    proposal = graph_report["capsule"]["projected"]
    # The saved capsule's graph is independently derived from the original
    # proposal; this is a new integrated route check, not a rewritten receipt.
    original_proposal = o.propose(inspection, source, decision)
    parent.verify_capsule(
        inspection, source, decision, original_proposal, resolution, graph_report["capsule"]
    )
    require(proposal["core"] == original_proposal["proposed_core"], "original_graph_core")
    args = (inputs, graph_report, paid_report, resolution)
    packet = build(*args)
    inspected = route(*args, packet, action="inspect")
    refusals = {}
    for action, error in (
        ("payment", "aps_wn_paid_peer_same_scientific_input_already_paid"),
        ("ordinary_audit", "aps_wn_packet_history_held_envelope_not_ordinary_packet"),
        ("native_intake", "aps_wn_packet_history_native_evidence_obligations_unresolved"),
    ):
        try:
            route(*args, packet, action=action)
        except ValueError as exc:
            require(str(exc) == error, "unexpected_route_failure")
            refusals[action] = error
        else:
            raise ValueError("aps_wn_packet_history_forbidden_route_accepted")
    return dict(
        schema="aps-wn-held-packet-history-replay/1",
        envelope=packet,
        envelope_sha256=digest(packet),
        inspection=inspected,
        refused_routes=refusals,
        history_runtime=runtime,
        module_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        original_paid_source_and_peer_verified=True,
        original_final_and_partial_history_verified=True,
        limited_router_payment_denial_enforced=True,
        production_dispatch_integrated=False,
        future_runtime_compatibility_verified=False,
        provider_calls=0,
        production_changed=False,
        scientific_acceptance=False,
        published=False,
    )
