"""Bind unchanged WN graph fields to retained measured-source passages.

No new scientific value or sample-form claim is inferred. In particular, the
bulk-WC comparison and single-crystal summary cannot establish the powder's
target_kind. That missing witness and incomplete coverage remain explicit.
"""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from . import aps_wn_cross_window_graph as parent
from .aps_control import read_object
from .contract import digest, parse_extraction
from .sources import Bundle
from .validation import validate_extraction

POLICY = "aps-wn-retained-field-evidence/1"
PARENT_REPORT = "fde751969fe4cec27c9b3292e3a2fc2d9678bd5608aa5c1310671a596b38614b"
PARENT_CAPSULE = "59d8c316e6794a3e18dc39a7d2c4077a8ee1d726beced4c58ef10a4c545bd697"
PARENT_MODULE = "d07d2f02c57f3282069597255adf37cf260e7794b18077a1106386a6eaa09a1c"
BINDINGS = (
    ("states", "/conditions/0", 774, 849),
    ("states", "/pressure/basis_raw", 774, 849),
    ("protocols", "/details_raw", 774, 849),
    ("results", "/quantity_kind", 774, 849),
    ("results", "/state_id", 215, 900),
    ("results", "/protocol_id", 215, 900),
    ("results", "/origin", 215, 900),
    ("results", "/source_role", 215, 900),
)
REMAINING = [
    dict(code="incomplete_extraction", path="/"),
    dict(code="field_evidence_missing", path="/samples/0/target_kind"),
]


def require(ok, reason):
    if not ok:
        raise ValueError("aps_wn_field_evidence_" + reason)


def project(report, inspection, *, policy=POLICY):
    require(policy == POLICY, "unknown_policy")
    require(
        digest(report) == PARENT_REPORT
        and digest(report["capsule"]) == PARENT_CAPSULE
        and sha256(Path(parent.__file__).read_bytes()).hexdigest() == PARENT_MODULE,
        "fixed_parent_required",
    )
    require(digest(inspection) == parent.ownership.INSPECTION, "original_sources_changed")
    parent.ownership.validate_windows(inspection)
    before = report["capsule"]["projected"]["graph"]
    graph = deepcopy(before)
    proofs = []
    for group, field, start, end in BINDINGS:
        bound = parent.ownership.source_binding(
            inspection["source_bundle"],
            inspection["windows"],
            "main:b00056",
            start,
            end,
            window=0,
        )
        require(
            "3.83 K at 81 GPa" in bound["quote"]
            and (
                start == 774
                or (
                    "we perform" in bound["quote"]
                    and "powdery sample" in bound["quote"]
                    and "measured resistance" in bound["quote"]
                )
            ),
            "same_primary_measurement_required",
        )
        entity = graph[group][0]
        require(not any(e["field"] == field for e in entity["evidence"]), "already_bound_field")
        entity["evidence"].append(parent.evidence(bound, field))
        proofs.append(dict(path="/" + group + "/0" + field, source=bound))
    require(parse_extraction(graph).model_dump() == graph, "typed_graph")
    require(
        set(parent.changed_paths(before, graph))
        == {"/states/0/evidence", "/protocols/0/evidence", "/results/0/evidence"}
        and parent.core(graph) == parent.core(before),
        "evidence_only_delta",
    )
    validation = validate_extraction(
        parse_extraction(graph), Bundle.model_validate(inspection["source_bundle"])
    )
    require(
        validation["issues"] == REMAINING and validation["valid"] is False,
        "unresolved_claims_must_remain",
    )
    resolved = {
        digest({k: x[k] for k in ("path", "block_id", "start_char", "end_char")}): x
        for x in validation["resolved_evidence"]
    }
    for proof in proofs:
        key = dict(
            path=proof["path"],
            **{k: proof["source"][k] for k in ("block_id", "start_char", "end_char")},
        )
        require(digest(key) in resolved, "new_witness_not_resolved")
    return dict(
        schema=POLICY,
        parent_report_sha256=PARENT_REPORT,
        parent_capsule_sha256=PARENT_CAPSULE,
        parent_graph_sha256=digest(before),
        graph=graph,
        graph_sha256=digest(graph),
        core=parent.core(graph),
        added_field_witnesses=proofs,
        validation=validation,
        original_native_issues=deepcopy(report["capsule"]["projected"]["validation"]["issues"]),
        remaining_obligations=[
            dict(
                path="/samples/0/target_kind",
                value="bulk",
                status="unchanged_without_new_support",
                reason="Do not transfer bulk WC or the single-crystal summary to the high-pressure powder specimen.",
            ),
            dict(
                path="/",
                status="incomplete_coverage_retained",
                unread_block_count=56,
                reason="The finite ownership graph does not establish full-paper recall.",
            ),
        ],
        original_paid_scopes_changed=False,
        original_provider_fact_changed=False,
        scientific_fields_changed=False,
        prior_verdict_reused=False,
        same_input_new_payment_authorized=False,
        installable=False,
        native_compatibility_verified=False,
        scientific_acceptance=False,
        published=False,
    )


def verify(report, inspection, projection):
    require(projection == project(report, inspection), "projection_changed")
    return True


def replay(root):
    """Verify the new bindings against real retained inputs without old helper runs."""
    root = Path(root).resolve(strict=True)

    def read(path):
        return read_object(parent.ownership.checked(root, path))

    report = read("reports/aps-wn-cross-window-graph-" + PARENT_REPORT + ".json")
    inspection = read(
        "reports/aps-wn-method-source-inspection-" + parent.ownership.INSPECTION + ".json"
    )
    actual = parent.ownership.replay(root)
    require(actual["proposal_sha256"] == parent.PROPOSAL, "actual_paid_source_replay")
    folder = "reviews/" + parent.ownership.BATCH + "/" + parent.ownership.SHEET + "/"
    source = read(folder + "source-audit-input.json")
    decision = read(folder + "decision-" + parent.ownership.DECISION + ".json")
    resolution = read(
        "state/campaign/incomplete-audit-resolutions/"
        + parent.ownership.BATCH
        + "/"
        + parent.RESOLUTION
        + ".json"
    )
    parent.verify_capsule(
        inspection, source, decision, actual["proposal"], resolution, report["capsule"]
    )
    projected = project(report, inspection)
    verify(report, inspection, projected)
    return dict(
        schema="aps-wn-retained-field-evidence-replay/1",
        projection=projected,
        projection_sha256=digest(projected),
        module_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        actual_paid_sources_and_final_replayed=True,
        retained_partial_resolution_sha256=digest(resolution),
        partial_resolution_execution_proof=PARENT_REPORT,
        source_runtime_release=parent.RELEASE,
        future_runtime_history_route_verified=False,
        provider_calls=0,
        production_changed=False,
        scientific_acceptance=False,
        published=False,
    )
