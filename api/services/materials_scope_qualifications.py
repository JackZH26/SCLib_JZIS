"""Public views of the finite reviewed APS scope metadata; no filesystem or network."""

import hashlib
import json

from models.materials_scope_qualifications import PriorSourceJudgment, TcSourceQualification

# These content identities are the original verified private-staging metadata.
# New qualifications require an explicit versioned contract; public callers cannot
# supply a policy string to authorize arbitrary metadata or private text output.
PINNED_METADATA = {
    "measurement_scope_qualification": (
        "aps-fese-field-scope-qualification/1",
        "unresolved_measurement_field",
        frozenset({"552101417750acd9d2f0b4aab7246590e99e0fb070e15d9647d546c85b4d30d5"}),
    ),
    "source_scope_correction": (
        "aps-snspd-operating-context-repair/1",
        "separate_operating_context",
        frozenset({"2a03c157cf9e189b8e95dcf8918106811ea105bafd4bd1f33e6c75188b0257fc"}),
    ),
    "supplement_scope_qualification": (
        "aps-sr-supplement-phase-qualification/1",
        "supplement_phase_assignment",
        frozenset({"5d900cb19bf2706df47449cefafe3409f3744d4beaf76aceb0345e3904f8526e"}),
    ),
    "figure_scope_qualification": (
        "aps-ta-original-figure-formal-tc-qualification/1",
        "approximate_figure_value",
        frozenset(
            {
                "25f967089b26332215c9e575e31b5aec712d7520b7c1cb164a0a799a141aac48",
                "e7c02af0823b11ad4a48f03c2aa5425b2318a1fff1cafad96d38e1526edb1d1c",
            }
        ),
    ),
}
SUMMARIES = {
    "unresolved_measurement_field": (
        "The magnetic-field setting of the Figure 1(b) Tc scan is unresolved in its bound passage. "
        "The 17 T magnet is instrumentation; 0.6 T and 2.1/4.2 K describe the separate Figure 1(c) current scans. "
        "They are not assigned to this Tc measurement. No zero-field or ambient-pressure condition is inferred."
    ),
    "separate_operating_context": (
        "The 2.2 K SNSPD operating temperature is separate from the measured NbN critical temperature of 9.4 K. "
        "The operating setup is not assigned as the Tc measurement context; that context remains unset."
    ),
    "supplement_phase_assignment": (
        "The original supplement assigns 2.2±0.25 K to the Sr11−xHg54+x phase within a multiphase sample, "
        "including FC and ZFC susceptibility conditions. The separate transition near 3 K belongs to SrHg8. "
        "No pure bulk specimen, numerical measurement-field setting, zero field or ambient pressure is inferred."
    ),
    "approximate_figure_value": (
        "This device's approximate formal Tc is supported by its point in original Figure 1(b), linked to the "
        "1%-of-Rn definition. It is not obtained by equating zero resistance with that criterion. "
        "The unchanged quantity raw wording comes from the original text extraction, not an individual numeric plot label. "
        "No numerical digitization, experimental uncertainty, zero field or ambient pressure is assigned. "
        "Earlier text-only and zero-resistance source judgments remain distinct historical records."
    ),
}


def metadata_digest(value):
    return hashlib.sha256(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def source_qualifications(metadata, *, source_kind):
    """Project an already-reviewed canonical envelope; this does not grant admission."""
    if not isinstance(metadata, dict):
        raise ValueError("Invalid canonical qualification envelope")
    if source_kind not in {"prose", "abstract", "table", "figure", "synthetic_fact", "legacy"}:
        raise ValueError("Unsupported canonical source kind")
    present = [key for key in PINNED_METADATA if key in metadata]
    unknown = [
        key
        for key in metadata
        if key.endswith("scope_qualification") and key not in PINNED_METADATA
    ]
    required = metadata.get("source_scope_preservation_required")
    if (source_kind == "figure") != ("figure_scope_qualification" in present):
        raise ValueError("Original figure source kind and qualification must agree")
    if unknown or (required is True and not present) or (present and required is not True):
        raise ValueError("Missing or unsupported source qualification")
    if not present:
        return []
    quantity = metadata.get("materials_outcome", {}).get("quantity")
    if not isinstance(quantity, dict):
        raise ValueError("Qualified quantity required")
    quantity_hash = metadata_digest(quantity)
    output = []
    for key in present:
        value = metadata[key]
        policy, kind, accepted_hashes = PINNED_METADATA[key]
        if (
            not isinstance(value, dict)
            or value.get("policy") != policy
            or metadata_digest(value) not in accepted_hashes
            or value.get("tc_quantity_sha256") != quantity_hash
        ):
            raise ValueError("Changed or unsupported source qualification")
        options = {}
        if kind == "approximate_figure_value":
            if quantity.get("approximate") is not True:
                raise ValueError("Original figure value must remain approximate")
            hashes = [
                value["original_pdf_member"]["sha256"],
                value["full_page"]["sha256"],
                value["detail"]["sha256"],
            ]
            options = dict(
                figure_panel=value["figure_panel"],
                page=value["full_page"]["page"],
                approximate_value_only=True,
                numerical_digitization_performed=False,
                experimental_uncertainty_assigned=False,
                field_value_assigned=False,
                pressure_value_assigned=False,
                prior_source_judgments=[
                    PriorSourceJudgment(
                        generation="original_text",
                        verdict=value["original_text_negative_verdict"]["verdict"],
                    ),
                    PriorSourceJudgment(
                        generation="superseded_zero",
                        verdict=value["prior_zero_source_negative"]["verdict"],
                    ),
                ],
            )
        elif kind == "supplement_phase_assignment":
            hashes = [value["pdf_sha256"], value["supplement_bundle_sha256"]]
            options = dict(field_value_assigned=False, pressure_value_assigned=False)
        elif kind == "unresolved_measurement_field":
            hashes = [x["quote_sha256"] for x in value["source_ranges"].values()]
            options = dict(field_value_assigned=False)
        else:
            hashes = [value["source_contrast"]["quote_sha256"]]
        output.append(
            TcSourceQualification(
                kind=kind,
                policy=policy,
                summary=SUMMARIES[kind],
                metadata_sha256=metadata_digest(value),
                quantity_sha256=quantity_hash,
                source_hashes=sorted(set(hashes)),
                **options,
            )
        )
    return output
