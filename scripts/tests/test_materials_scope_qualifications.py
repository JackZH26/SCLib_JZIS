"""Public projection boundaries; synthetic hashes do not authorize real source claims."""

import json
from copy import deepcopy

import pytest
from services.materials_scope_qualifications import (
    PINNED_METADATA,
    metadata_digest,
    source_qualifications,
)


def project(metadata):
    return source_qualifications(
        metadata,
        source_kind="figure" if "figure_scope_qualification" in metadata else "prose",
    )


@pytest.fixture(params=list(PINNED_METADATA))
def qualified(request, monkeypatch):
    key = request.param
    policy, kind, _ = PINNED_METADATA[key]
    quantity = dict(status="reported", value=3.8, unit="K", approximate=True)
    private = dict(
        policy=policy,
        tc_quantity_sha256=metadata_digest(quantity),
        qualification="PRIVATE ORIGINAL WORDING",
        cache_path="/Users/private/raw.pdf",
        provider_response_id="private-provider-id",
        api_key="PRIVATE-SECRET-SENTINEL",
    )
    if kind == "approximate_figure_value":
        private.update(
            original_pdf_member={"sha256": "1" * 64},
            full_page={"sha256": "2" * 64, "page": 2},
            detail={"sha256": "3" * 64},
            figure_panel="Figure1(b)",
            original_text_negative_verdict={"verdict": "indeterminate"},
            prior_zero_source_negative={"verdict": "incorrect"},
        )
    elif kind == "supplement_phase_assignment":
        private.update(pdf_sha256="1" * 64, supplement_bundle_sha256="2" * 64)
    elif kind == "unresolved_measurement_field":
        private.update(source_ranges={"tc_scan": {"quote_sha256": "1" * 64}})
    else:
        private.update(source_contrast={"quote_sha256": "1" * 64})
    # Only a test-local registry entry accepts this synthetic envelope.
    monkeypatch.setitem(
        PINNED_METADATA, key, (policy, kind, frozenset({metadata_digest(private)}))
    )
    return key, {
        key: private,
        "source_scope_preservation_required": True,
        "materials_outcome": {"quantity": quantity},
    }


def test_public_projection_preserves_scope_without_private_envelope(qualified):
    key, metadata = qualified
    original = deepcopy(metadata)
    (view,) = project(metadata)
    assert metadata == original
    assert view.policy == metadata[key]["policy"]
    assert view.quantity_sha256 == metadata_digest(
        metadata["materials_outcome"]["quantity"]
    )
    assert view.scope == "bound_source_assertion_not_whole_paper"
    public = view.model_dump_json()
    for forbidden in (
        "PRIVATE",
        "/Users/",
        "provider_response",
        "api_key",
        "cache_path",
    ):
        assert forbidden not in public
    if view.kind == "approximate_figure_value":
        assert view.approximate_value_only is True
        assert view.numerical_digitization_performed is False
        assert view.experimental_uncertainty_assigned is False
        assert (
            view.field_value_assigned is False and view.pressure_value_assigned is False
        )
        assert [(v.generation, v.verdict) for v in view.prior_source_judgments] == [
            ("original_text", "indeterminate"),
            ("superseded_zero", "incorrect"),
        ]
        assert "1%-of-Rn" in view.summary and "numeric plot label" in view.summary
    if view.kind == "supplement_phase_assignment":
        assert (
            "multiphase" in view.summary
            and "FC and ZFC" in view.summary
            and "SrHg8" in view.summary
        )
    if view.kind == "unresolved_measurement_field":
        assert "17 T" in view.summary and "0.6 T" in view.summary
    if view.kind == "separate_operating_context":
        assert "2.2 K" in view.summary and "9.4 K" in view.summary


def test_qualification_tampering_is_rejected(qualified):
    key, metadata = qualified
    metadata[key]["qualification"] = "unqualified bulk/zero field"
    with pytest.raises(ValueError, match="Changed or unsupported"):
        project(metadata)


def test_quantity_cannot_be_swapped_under_unchanged_qualification(qualified):
    _, metadata = qualified
    metadata["materials_outcome"]["quantity"]["value"] = 99
    with pytest.raises(ValueError, match="Changed or unsupported"):
        project(metadata)


def test_qualified_record_cannot_drop_preservation_marker(qualified):
    _, metadata = qualified
    del metadata["source_scope_preservation_required"]
    with pytest.raises(ValueError, match="Missing or unsupported"):
        project(metadata)


def test_legacy_metadata_retains_empty_default():
    assert project({"production_admission": {}}) == []


@pytest.mark.parametrize(
    "metadata",
    [
        {"source_scope_preservation_required": True},
        {"future_scope_qualification": {}, "source_scope_preservation_required": True},
        {
            "figure_scope_qualification": {"policy": "arbitrary"},
            "source_scope_preservation_required": True,
        },
        {
            "figure_scope_qualification": None,
            "source_scope_preservation_required": True,
        },
    ],
)
def test_missing_and_unregistered_qualifications_are_not_silently_omitted(metadata):
    with pytest.raises(ValueError):
        project(metadata)


def test_arbitrary_new_metadata_is_not_authorized_by_a_known_policy():
    metadata = dict(
        source_scope_preservation_required=True,
        materials_outcome={"quantity": {}},
        figure_scope_qualification={
            "policy": "aps-ta-original-figure-formal-tc-qualification/1"
        },
    )
    with pytest.raises(ValueError, match="Changed or unsupported"):
        project(metadata)


def test_all_public_fields_are_typed_and_reject_unbounded_extras(qualified):
    from models.materials_scope_qualifications import TcSourceQualification

    (view,) = project(qualified[1])
    parsed = json.loads(view.model_dump_json())
    parsed["private_provenance"] = "/data/raw.pdf"
    with pytest.raises(ValueError, match="Extra inputs"):
        TcSourceQualification.model_validate(parsed)


def test_figure_kind_cannot_drop_both_metadata_and_preservation_flag():
    with pytest.raises(ValueError, match="must agree"):
        source_qualifications({}, source_kind="figure")


def test_figure_qualification_cannot_be_relabelled_as_prose(qualified):
    key, metadata = qualified
    if key == "figure_scope_qualification":
        with pytest.raises(ValueError, match="must agree"):
            source_qualifications(metadata, source_kind="prose")
    else:
        assert source_qualifications(metadata, source_kind="prose")
