"""Expose an already extracted, source-bound relative pressure qualification.

This opt-in proposal changes the review view only. It does not repair quantities,
infer absolute error bars, produce a verdict, or install a production policy.
The caller must replay the original archive, paid compilation and audit input.
"""

from copy import deepcopy
from hashlib import sha256

from .contract import digest

POLICY = "aps-retained-relative-pressure-review-proposal/1"
LITERAL = "The error bars of 5% in applied pressure are used for all the measurements."
LIMITATION = "Applied-pressure error bars are stated as 5%."
FIELD = "reported_pressure_uncertainty"
VALIDATION = (
    "Check the union of structured conditions, measurement_context_raw and "
    "reported_pressure_uncertainty against the original evidence. The last field "
    "exposes an existing extracted limitation, with its original bound source range; "
    "it is a claim to verify, not a verdict. A null uncertainty in the dimensional "
    "pressure quantity does not discard the explicitly retained relative percentage. "
    "Verify applicability to this sample and measurement. Do not infer absolute error "
    "bars, a confidence level, Tc uncertainty, a pressure distribution width, or "
    "uncertainty for computed or cited results. Missing, contradictory or inapplicable "
    "qualifications must still be incorrect or indeterminate. Do not fill absent "
    "candidate fields from source context. This contract changes no scientific requirement."
)


def require(ok, reason):
    if not ok:
        raise ValueError("aps_relative_pressure_" + reason)


def _core(graph):
    """The unchanged context-4 projection, used only to reject mismatched input."""
    sample, result = graph["samples"][0], graph["results"][0]
    state, protocol = graph["states"][0], graph["protocols"][0]
    definition = result["definition"]
    return dict(
        material=sample["formula_raw"],
        sample=sample["label"],
        tc=result["quantity"],
        origin=result["origin"],
        criterion=definition,
        method=protocol["method"],
        method_class=protocol["method_class"],
        pressure=state["pressure"],
        conditions=state["conditions"],
        measurement_context_raw=protocol["details_raw"],
        protocol_parameters=protocol["parameters"],
        sample_form=sample["target_kind"],
        substrate_raw=sample.get("substrate_raw"),
        criterion_classification_status=(
            "reported_literal_without_mapped_enum"
            if definition["criterion"] == "unspecified" and definition["criterion_raw"]
            else "mapped_enum"
            if definition["criterion"] != "unspecified"
            else "no_criterion_literal"
        ),
    )


def propose(original, candidate, row, case, bundle, scope):
    """Return a distinct audit case and proof; leave every supplied object intact."""
    require(
        candidate["status"] == row["status"] == "eligible_for_source_audit",
        "eligible_original_required",
    )
    require(
        digest(original) == candidate["source_result_sha256"] == row["source_result_sha256"]
        and digest(candidate) == row["candidate_sha256"]
        and candidate["result_id"] == row["result_id"],
        "original_identity_changed",
    )
    require(
        row["row_id"]
        == digest(
            [
                row["capture_id"],
                row["member_sha256"],
                row["window"],
                row["result_id"],
                digest(candidate),
            ]
        ),
        "row_identity_changed",
    )
    graph = candidate["graph"]
    require(
        all(len(graph[k]) == 1 for k in ("samples", "states", "protocols", "results")),
        "single_measurement_required",
    )
    require(
        digest(bundle) == row["bundle_sha256"]
        and graph["work_id"] == bundle["work_id"] == "aps:" + row["doi"],
        "source_identity_changed",
    )
    require(
        original["origin"] == "measured" and graph["results"][0]["origin"] == "observed",
        "experimental_only",
    )
    require(
        original.get("limitations", []).count(LIMITATION) == 1
        and graph.get("limitations", []).count(LIMITATION) == 1,
        "already_retained_limitation_required",
    )
    conditions = graph["states"][0]["conditions"]
    require(
        len(conditions) == 1
        and conditions[0]["kind"] == "pressure"
        and conditions[0]["role"] == "measurement"
        and conditions[0]["quantity"] == original["pressure"]
        and original["pressure"]["status"] == "reported"
        and original["pressure"]["unit"] == "GPa"
        and original["pressure"]["uncertainty"] is None
        and graph["states"][0]["pressure"]["condition_id"] == conditions[0]["id"],
        "unchanged_measurement_pressure_required",
    )
    require(row["core"] == case["core_to_verify"] == _core(graph), "core_changed")
    require(
        case["row_id"] == row["row_id"]
        and case["doi"] == row["doi"]
        and case["source_member"] == row["member_path"]
        and case["member_sha256"] == row["member_sha256"]
        and case["anchors"] == row["evidence"],
        "case_identity_changed",
    )
    blocks = {b["id"]: b for b in bundle["blocks"]}
    require(len(blocks) == len(bundle["blocks"]), "duplicate_source_block")
    anchors = {}
    for group in ("samples", "states", "protocols", "results"):
        for ev in graph[group][0]["evidence"]:
            block = blocks[ev["block_id"]]
            start, end = ev["start_char"], ev["end_char"]
            require(
                type(start) is int
                and type(end) is int
                and 0 <= start < end <= len(block["text"])
                and block["text"][start:end] == ev["quote"]
                and sha256(block["text"].encode()).hexdigest() == block["sha256"],
                "original_anchor_changed",
            )
            span = dict(
                block_id=block["id"],
                locator=block["locator"],
                block_sha256=block["sha256"],
                start_char=start,
                end_char=end,
                quote=ev["quote"],
            )
            anchors[digest(span)] = span
    require(anchors == row["evidence"], "graph_anchors_changed")
    hits = [(key, a) for key, a in anchors.items() if a["quote"] == LITERAL]
    require(len(hits) == 1, "unique_existing_pressure_anchor_required")
    key, anchor = hits[0]
    # Provider quotes name reading-view passages, not source block IDs. Preserve
    # the compiler's one-based passage mapping into the original paid scope.
    passages = {
        f"p{index + 1}"
        for index, p in enumerate(scope["passages"])
        if (
            p["block_id"] == anchor["block_id"]
            and type(p["start_char"]) is int
            and type(p["end_char"]) is int
            and 0
            <= p["start_char"]
            <= anchor["start_char"]
            < anchor["end_char"]
            <= p["end_char"]
            <= len(blocks[anchor["block_id"]]["text"])
        )
    }
    require(bool(passages), "outside_paid_scope")
    require(
        sum(
            e.get("passage_id") in passages and e.get("quote") == LITERAL
            for e in original["evidence"]
        )
        == 1,
        "provider_anchor_required",
    )
    require(
        [b for b in case["original_context"] if b["id"] == anchor["block_id"]]
        == [blocks[anchor["block_id"]]],
        "original_context_changed",
    )
    contract = case["extraction_field_contract"]["measurement_conditions"]
    require(FIELD not in contract and FIELD not in case["core_to_verify"], "already_projected")
    qualification = dict(
        policy=POLICY,
        original_limitation=LIMITATION,
        relative_percent=5,
        reported_kind="error_bars_unspecified",
        raw=LITERAL,
        applies_to="experimental_applied_pressure",
        condition_id=conditions[0]["id"],
        pressure_quantity_sha256=digest(original["pressure"]),
        source_anchor_id=key,
        source_range=deepcopy(anchor),
        absolute_error_assigned=False,
        tc_error_assigned=False,
        confidence_level_assigned=False,
    )
    projected = deepcopy(case)
    projected["core_to_verify"][FIELD] = qualification
    projected["extraction_field_contract"]["measurement_conditions"].update(
        {
            FIELD: "An existing extracted relative pressure-error qualification with its original source anchor.",
            "validation": VALIDATION,
        }
    )
    proof = dict(
        schema=POLICY,
        original_fact_sha256=digest(original),
        candidate_sha256=digest(candidate),
        original_row_sha256=digest(row),
        original_case_sha256=digest(case),
        proposed_case_sha256=digest(projected),
        bundle_sha256=digest(bundle),
        paid_scope_sha256=digest(scope),
        qualification_sha256=digest(qualification),
        original_row_id=row["row_id"],
        candidate_identity_changed=False,
        audit_case_changed=True,
        requires_fresh_review=True,
        prior_verdict_reusable=False,
        source_added=False,
        quantity_changed=False,
        provider_fact_changed=False,
        dispatch_authorized=False,
        production_integrated=False,
        scientific_acceptance=False,
        published=False,
    )
    return projected, proof
