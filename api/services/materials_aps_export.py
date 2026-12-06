"""Bounded APS source fields shared by canonical downloads and training views.

The caller owns the current-admission SQL snapshot. This projection requires
valid review provenance but grants no identity, scientific or publication
approval. Original documents, evidence quotations and private envelopes stay
outside the returned record. As-written scientific quantities remain separate.
"""

import json
import re
from copy import deepcopy

from models.materials_scope_qualifications import TcSourceQualification
from models.materials_vnext import TcEvidenceLocation
from models.ml_foundation import ProductionAdmissionResponse
from services.materials_evidence import evidence_locations
from services.materials_scope_qualifications import (
    PINNED_METADATA,
    SUMMARIES,
    metadata_digest,
    source_qualifications,
)
from services.materials_source_url import source_url

VERSION = "aps-public-source-fields/1"
PRIVATE_PATH = re.compile(r"/(?:Users|var/folders|home|data)/|file://|sk-proj-", re.I)
PUBLIC_ROW_FIELDS = frozenset(
    {
        "id",
        "paper_id",
        "work_id",
        "result_key",
        "event_id",
        "value_kelvin",
        "value_lower_kelvin",
        "value_upper_kelvin",
        "value_relation",
        "tc_definition",
        "measurement_method",
        "magnetic_field_t",
        "pressure_state",
        "pressure_gpa",
        "validity_status",
        "paper_status",
        "publication_status",
        "state_id",
        "conditions",
        "pressure_status",
        "sample_id",
        "sample_label",
        "composition_context",
        "protocol_id",
        "method_raw",
        "details_raw",
        "compositions",
        "publication_versions",
        "normalized_conditions",
        "legacy_magnetic_field_t",
        "magnetic_field_t_source",
        "ambient",
        "split_group",
        "sample_group",
        "cross_paper_reused_sample_group",
        "missing_fields",
        "feature_scope",
        "source_kind",
        "quality",
        "quantity",
    }
)


def require(ok, message):
    if not ok:
        raise ValueError("aps_export_" + message)


def _limitations(values):
    require(isinstance(values, list) and len(values) <= 64, "bounded_scientific_limitations")
    require(
        all(
            isinstance(v, str) and 0 < len(v) <= 4096 and not PRIVATE_PATH.search(v) for v in values
        ),
        "private_or_invalid_scientific_limitation",
    )
    return deepcopy(values)


def project_source(row, locators, revisions):
    require(row.get("paper_source") == "aps", "aps_source_required")
    require(row.get("validity_status") in {"pending", "accepted"}, "claim_not_currently_usable")
    require(
        all(
            row.get(k) not in {"retracted", "withdrawn", "refuted"}
            for k in ["paper_status", "publication_status"]
        ),
        "source_not_currently_usable",
    )
    metadata = row["extraction_metadata"]
    review = ProductionAdmissionResponse.from_extraction_metadata(metadata)
    require(review is not None, "production_admission_required")
    qualifications = source_qualifications(metadata, source_kind=row["source_kind"])
    evidence = [e.model_dump(mode="json") for e in evidence_locations(row, locators)]
    require(evidence, "source_evidence_required")
    require(
        isinstance(revisions, list) and 0 < len(revisions) <= 8, "bounded_source_revisions_required"
    )
    states = []
    for revision in revisions:
        require(
            revision["paper_id"] == row["paper_id"]
            and str(revision["work_id"]) == str(row["work_id"]),
            "source_revision_identity_mismatch",
        )
        # The current APS writer intentionally supplies no publisher version or
        # public-time witness. A different state needs a new versioned policy.
        require(
            revision["provider_revision"] is None
            and revision["version_status"] == "unresolved"
            and revision["source_version_public_at"] is None
            and revision["availability_status"] == "unknown",
            "unsupported_provider_version_state",
        )
        state = {
            k: revision[k]
            for k in [
                "provider_revision",
                "version_status",
                "source_version_public_at",
                "availability_status",
            ]
        }
        if state not in states:
            states.append(state)
    output = dict(
        schema=VERSION,
        paper_id=row["paper_id"],
        source_kind=row["source_kind"],
        source_url=source_url(row, []),
        source_versions=[],
        source_revision_states=states,
        source_qualifications=[q.model_dump(mode="json") for q in qualifications],
        scientific_limitations=_limitations(
            metadata.get("aps_native_origin", {}).get("limitations", [])
        ),
        evidence=evidence,
        review=review.model_dump(mode="json"),
        evidence_quotes_included=False,
        original_documents_included=False,
        whole_paper_recall_established=False,
        independent_expert_review=False,
    )
    validate_public_source(output, metadata["materials_outcome"]["quantity"])
    return output


def validate_public_source(value, quantity):
    """Reject lost scope and accidental mutation when consuming an owned export.

    Integrity against the canonical database is still established by the fresh
    exporter/publisher snapshot comparison, not by this JSON shape validation.
    """
    expected = {
        "schema",
        "paper_id",
        "source_kind",
        "source_url",
        "source_versions",
        "source_revision_states",
        "source_qualifications",
        "scientific_limitations",
        "evidence",
        "review",
        "evidence_quotes_included",
        "original_documents_included",
        "whole_paper_recall_established",
        "independent_expert_review",
    }
    require(
        isinstance(value, dict) and set(value) == expected and value["schema"] == VERSION,
        "public_source_shape",
    )
    require(
        value["paper_id"].startswith("aps:")
        and value["source_kind"] in {"prose", "abstract", "table", "figure"},
        "source_identity",
    )
    identity = dict(
        paper_source="aps",
        paper_id=value["paper_id"],
        id_scheme="doi",
        doi=value["paper_id"][4:],
        external_id=None,
    )
    require(value["source_url"] == source_url(identity, []), "source_url_changed")
    require(
        value["source_versions"] == []
        and value["source_revision_states"]
        == [
            dict(
                provider_revision=None,
                version_status="unresolved",
                source_version_public_at=None,
                availability_status="unknown",
            )
        ],
        "version_state_changed",
    )
    require(
        all(
            value[k] is False
            for k in [
                "evidence_quotes_included",
                "original_documents_included",
                "whole_paper_recall_established",
                "independent_expert_review",
            ]
        ),
        "unearned_scope_claim",
    )
    ProductionAdmissionResponse.model_validate(value["review"])
    _limitations(value["scientific_limitations"])
    views = value["source_qualifications"]
    require(isinstance(views, list) and len(views) <= 4, "bounded_qualifications")
    registered = {kind: (policy, pins) for policy, kind, pins in PINNED_METADATA.values()}
    parsed = []
    for raw in views:
        view = TcSourceQualification.model_validate(raw)
        policy, pins = registered[view.kind]
        require(
            view.policy == policy
            and view.metadata_sha256 in pins
            and view.quantity_sha256 == metadata_digest(quantity)
            and view.summary == SUMMARIES[view.kind],
            "qualification_changed",
        )
        parsed.append(view)
    require(
        (value["source_kind"] == "figure")
        == any(x.kind == "approximate_figure_value" for x in parsed),
        "figure_qualification_lost",
    )
    evidence = [TcEvidenceLocation.model_validate(e) for e in value["evidence"]]
    require(evidence, "source_evidence_required")
    if value["source_kind"] == "figure":
        qualification = next(x for x in parsed if x.kind == "approximate_figure_value")
        require(
            {e.image_role for e in evidence if e.evidence_kind == "figure"}
            == {"full_page", "detail"},
            "original_figure_views_incomplete",
        )
        for e in evidence:
            if e.evidence_kind == "figure":
                require(
                    e.document_sha256 in qualification.source_hashes
                    and e.image_sha256 in qualification.source_hashes
                    and e.qualification_sha256 == qualification.metadata_sha256
                    and e.page == qualification.page
                    and e.figure_panel == qualification.figure_panel,
                    "figure_coordinates_changed",
                )
    else:
        require(all(e.evidence_kind == "text" for e in evidence), "graphical_scope_mismatch")
    return deepcopy(value)


def strip_private_envelope(row, projection):
    """Return the exported canonical row without licensed evidence or NER paths."""
    require(
        set(row) <= PUBLIC_ROW_FIELDS | {"raw_record", "extraction_metadata", "evidence"},
        "unsupported_public_row_fields",
    )
    result = {key: deepcopy(row[key]) for key in PUBLIC_ROW_FIELDS if key in row}
    metadata = row["extraction_metadata"]
    quantity = metadata["materials_outcome"]["quantity"]
    validate_public_source(projection, quantity)
    # Explicit public scientific fields only; the native envelope contains raw
    # evidence, local bindings, staging paths and retained provider provenance.
    result["extraction_metadata"] = {
        key: deepcopy(metadata[key])
        for key in ["materials_outcome", "result_semantics", "state_semantics"]
        if key in metadata
    }
    result["extraction_metadata"]["production_admission"] = {
        **projection["review"],
        "reviewer_kind": projection["review"]["review_kind"],
    }
    result["raw_record"] = {key: row["raw_record"][key] for key in ["origin", "source_role"]}
    result["source_projection"] = deepcopy(projection)
    result["evidence"] = deepcopy(projection["evidence"])
    result["source_url"] = projection["source_url"]
    result["quality"] = {
        **projection["review"],
        "reviewer_kind": projection["review"]["review_kind"],
    }
    require(
        not PRIVATE_PATH.search(json.dumps(result, ensure_ascii=False)),
        "private_path_in_public_row",
    )
    validate_public_row(result)
    return result


def validate_public_row(row):
    """Keep every repeated public source/review field tied to one projection."""
    projection = validate_public_source(row.get("source_projection"), row["quantity"])
    review = {**projection["review"], "reviewer_kind": projection["review"]["review_kind"]}
    require(
        row["paper_id"] == projection["paper_id"]
        and row["source_kind"] == projection["source_kind"]
        and row["source_url"] == projection["source_url"]
        and row["publication_versions"] == projection["source_versions"]
        and row["evidence"] == projection["evidence"]
        and row["quality"] == review
        and row["extraction_metadata"]["production_admission"] == review
        and row["quantity"] == row["extraction_metadata"]["materials_outcome"]["quantity"],
        "public_row_projection_changed",
    )
    require(
        not PRIVATE_PATH.search(json.dumps(row, ensure_ascii=False)), "private_path_in_public_row"
    )
    return projection
