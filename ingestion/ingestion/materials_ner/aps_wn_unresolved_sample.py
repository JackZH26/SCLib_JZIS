"""Withdraw an unsupported WN category without replacing source history.

Unresolved is a limit of this projection, not a new physical claim. The change
cannot turn a previously paid observation into a new payment or verdict.
"""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from . import aps_wn_packet_history_route as held
from .aps_control import read_object
from .contract import digest, parse_extraction
from .evidence_policy import required
from .sources import Bundle
from .validation import validate_extraction

POLICY = "aps-wn-unsupported-sample-category-withdrawal/1"
PARENT_REPORT = "4fc47f0b287d4f61b9d2eb7c4404dacdc76f18f91286d9269f8f264f32bdd472"
PARENT_MODULE = "61b2318aed6bd546d05f8b5feb64640c584dc322152bde842c6863e8c0505316"
ENVELOPE = "a8d99fb8afdaecedd6e11e2747f0055273b6ebd17e1415594251fe4521fe4fa7"
LIMITATION = (
    "The retained field witnesses used in this projection do not establish the target-kind "
    "category of the high-pressure powder specimen. The previous bulk classification is "
    "preserved in original history but is not asserted by this projection; target_kind is unresolved."
)


def require(ok, reason):
    if not ok:
        raise ValueError("aps_wn_unresolved_sample_" + reason)


def project(report, inspection, *, policy=POLICY):
    require(policy == POLICY, "unknown_policy")
    require(
        digest(report) == PARENT_REPORT
        and digest(report["envelope"]) == ENVELOPE
        and sha256(Path(held.__file__).read_bytes()).hexdigest() == PARENT_MODULE
        and digest(inspection) == held.o.INSPECTION,
        "retained_parent_changed",
    )
    envelope = report["envelope"]
    before = envelope["proposed_target"]["graph"]
    sample = before["samples"][0]
    require(
        before["schema_version"] == "materials-ner/13"
        and len(before["samples"]) == 1
        and sample["target_kind"] == "bulk"
        and sample["form_raw"] is None
        and not any(e["field"] == "/target_kind" for e in sample["evidence"])
        and "/target_kind" in required("sample", sample)
        and envelope["proposed_target"]["native_validation"]["issues"] == held.fields.REMAINING,
        "unsupported_category_scope",
    )
    graph = deepcopy(before)
    graph["samples"][0]["target_kind"] = "unresolved"
    graph["limitations"].append(LIMITATION)
    require(
        parse_extraction(graph).model_dump() == graph
        and "/target_kind" not in required("sample", graph["samples"][0]),
        "explicit_unknown_contract",
    )
    changed = held.parent.changed_paths(before, graph)
    require(
        set(changed) == {"/samples/0/target_kind", "/limitations"},
        "withdrawal_only_delta",
    )
    original_core = held.parent.core(before)
    core = held.parent.core(graph)
    require(
        core == {**original_core, "sample_form": "unresolved"}
        and original_core == envelope["proposed_target"]["core"],
        "measurement_or_other_field_changed",
    )
    bundle = Bundle.model_validate(inspection["source_bundle"])
    baseline = validate_extraction(parse_extraction(before), bundle)
    validation = validate_extraction(parse_extraction(graph), bundle)
    require(
        baseline == envelope["proposed_target"]["native_validation"]
        and validation["issues"] == [dict(code="incomplete_extraction", path="/")]
        and validation["valid"] is False,
        "coverage_hold_must_remain",
    )
    require(
        validation["resolved_evidence"] == baseline["resolved_evidence"],
        "no_new_or_removed_witness",
    )
    # The original denial applies to the fixed original core. The explicit
    # single-field retraction above supplies the conservative extension; do
    # not pretend the changed core has the old fingerprint or a new verdict.
    denial = envelope["payment_denial"]
    require(
        denial["decision"] == "deny_new_payment_for_same_scientific_input"
        and denial["target_new_verdict"] is None
        and denial["old_correct_transferred"] is False,
        "retained_payment_denial",
    )
    return dict(
        schema=POLICY,
        parent_report_sha256=PARENT_REPORT,
        original_envelope_sha256=ENVELOPE,
        original_target_row_id=held.o.TARGET,
        graph=graph,
        graph_sha256=digest(graph),
        core=core,
        changed_graph_paths=changed,
        withdrawn_claim=dict(
            path="/samples/0/target_kind",
            old_value="bulk",
            new_value="unresolved",
            original_graph_sha256=digest(before),
            original_issue=dict(code="field_evidence_missing", path="/samples/0/target_kind"),
            reason=LIMITATION,
            source_claim_added=False,
            source_absence_outside_retained_witnesses_asserted=False,
        ),
        validation=validation,
        original_validation=baseline,
        payment_denial=dict(
            original_denial_sha256=digest(denial),
            paid_peer_job_id=denial["paid_peer"]["job_id"],
            original_core_sha256=digest(original_core),
            retracted_core_sha256=digest(core),
            core_fingerprint_unchanged=False,
            newly_asserted_measurement=False,
            changed_fields=["sample_form"],
            decision="deny_payment_for_category_retraction_of_retained_observation",
        ),
        retained_final_sha256=digest(envelope["history"]["final_decision"]),
        retained_partial_resolution_sha256=digest(envelope["history"]["partial_resolution"]),
        retained_candidate_pins={k: digest(v) for k, v in envelope["retained_candidates"].items()},
        denominator=15,
        rows_removed=0,
        new_source_verdict=None,
        original_paid_scopes_changed=False,
        original_provider_fact_changed=False,
        original_verdicts_changed=False,
        coverage_changed=False,
        full_paper_recall_measured=False,
        installable=False,
        dispatch_authorized=False,
        native_intake_authorized=False,
        scientific_acceptance=False,
        published=False,
    )


def verify(report, inspection, projection):
    require(projection == project(report, inspection), "projection_changed")
    return True


def require_new_payment(report, inspection, projection):
    verify(report, inspection, projection)
    raise ValueError("aps_wn_unresolved_sample_retraction_does_not_authorize_new_payment")


def retained_inputs(root):
    root = Path(root).resolve(strict=True)
    return tuple(
        read_object(held.o.checked(root, name))
        for name in (
            "reports/aps-wn-packet-history-" + PARENT_REPORT + ".json",
            "reports/aps-wn-method-source-inspection-" + held.o.INSPECTION + ".json",
        )
    )


def replay(root):
    from . import aps_partial_case_audit as partial

    root = Path(root).resolve(strict=True)
    runtime = held.history_runtime(root)
    report, inspection = retained_inputs(root)
    inputs, graph_report, paid_report, resolution = held.retained_inputs(root)
    actual = held.paid.replay(root)
    require(actual["denial"] == paid_report["denial"], "actual_paid_peer_changed")
    require(
        partial.resolution_record(
            root, root / resolution["sheet_path"], root / resolution["response_path"]
        )
        == resolution,
        "actual_partial_history_changed",
    )
    proposal = held.o.propose(inspection, inputs[2], inputs[3])
    held.parent.verify_capsule(
        inspection, inputs[2], inputs[3], proposal, resolution, graph_report["capsule"]
    )
    held.verify(inputs, graph_report, paid_report, resolution, report["envelope"])
    projected = project(report, inspection)
    verify(report, inspection, projected)
    try:
        require_new_payment(report, inspection, projected)
    except ValueError as exc:
        require(
            str(exc) == "aps_wn_unresolved_sample_retraction_does_not_authorize_new_payment",
            "payment_refusal_changed",
        )
    else:
        raise ValueError("aps_wn_unresolved_sample_payment_accepted")
    return dict(
        schema="aps-wn-unresolved-sample-replay/1",
        projection=projected,
        projection_sha256=digest(projected),
        history_runtime=runtime,
        module_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        original_paid_sources_and_peer_verified=True,
        original_final_and_partial_history_verified=True,
        parent_envelope_rebuilt=True,
        retraction_payment_refusal_verified=True,
        production_dispatch_integrated=False,
        future_runtime_compatibility_verified=False,
        provider_calls=0,
        production_changed=False,
        scientific_acceptance=False,
        published=False,
    )
