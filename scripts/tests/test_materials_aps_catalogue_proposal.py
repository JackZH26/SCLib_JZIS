"""Synthetic pending catalogue proposals cannot manufacture accepted anchors."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

import pytest

SITE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SITE / p) for p in ("scripts", "api", "ingestion")]
import materials_aps_catalogue_proposal as proposal  # noqa:E402
from services.source_registry import provenance_sha256 as digest  # noqa:E402
from test_materials_aps_ner_canonical import native as native  # noqa:E402,F401


@pytest.fixture
def inputs(native):
    verified = deepcopy(native[0])
    native_row = verified["rows"][0]["native"]
    doi = native_row["doi"]
    metadata = dict(
        identifiers=dict(doi=doi, arxiv="arXiv:2505.22274"),
        title=dict(value="Synthetic catalogue identity fixture", format="text"),
        date="2025-08-11",
        journal=dict(id="PRL"),
    )
    source = dict(
        doi=doi,
        arxiv_id="2505.22274",
        provider_arxiv_literal="arXiv:2505.22274",
        provider_revision=None,
        metadata_sha256="a" * 64,
        metadata_data_sha256=digest(metadata),
        manifest_sha256="b" * 64,
        staging_sha256=verified["staging_sha256"],
        original_capture_id=native_row["capture_id"],
        bag_sha256=native_row["bag_sha256"],
    )
    observation = dict(
        schema="aps-catalogue-readonly-observation/1",
        source_relation={
            k: source[k]
            for k in (
                "doi",
                "arxiv_id",
                "provider_revision",
                "metadata_sha256",
                "staging_sha256",
                "original_capture_id",
            )
        },
        observed_at="2026-12-06T09:35:07+00:00",
        fingerprint=dict(identity_sha256="c" * 64, schema_sha256="d" * 64),
        papers=[
            dict(
                id="aps:" + doi,
                source="aps",
                id_scheme="doi",
                doi=doi,
                external_id=doi,
                paper_status="published",
                row_sha256="e" * 64,
            )
        ],
        paper_work_maps=[],
        work_candidates=[],
        source_linked_material_candidates=[],
        read_only_transaction_verified=True,
        database_writes=0,
        identity_or_material_assignments_applied=False,
    )
    return verified, metadata, source, observation


def project(inputs):
    return proposal.project(*inputs, digest(inputs[-1]))


def test_pending_proposal_has_no_fake_identity_lifecycle_normalization_or_writer_anchors(
    inputs,
):
    before = deepcopy(inputs)
    value = project(inputs)
    assert inputs == before and value == project(inputs)
    work = value["proposed_rows"]["works"][0]
    mapping = value["proposed_rows"]["paper_work_map"][0]
    material = value["proposed_rows"]["materials"][0]
    snapshot = value["proposed_rows"]["source_snapshots"][0]
    assert (
        work["canonical_arxiv_id"] is None
        and work["publication_status"] == "unknown"
        and work["available_at"] is None
    )
    assert (
        work["identity_metadata"]["source"]["provider_arxiv_literal"]
        == "arXiv:2505.22274"
    )
    assert work["identity_metadata"]["metadata_publication_date"] == "2025-08-11"
    assert (
        work["identity_metadata"]["identity_review_status"]
        == mapping["review_status"]
        == "pending"
    )
    assert mapping["match_method"] == "exact_doi" and mapping["match_score"] is None
    assert material["formula_normalized"] == material["formula"] == "MgB2"
    assert (
        material["composition_status"] is None and material["composition_data"] is None
    )
    assert (
        material["status"] == "pending_review"
        and material["records"] == []
        and material["total_papers"] == 0
    )
    assert (
        "tc_max" not in material
        and snapshot["status"] == "building"
        and snapshot["chunk_count"] == 0
    )
    assert snapshot["manifest_sha256"] == digest(value["source_manifest"])
    assert (
        value["usable_for_canonical_writer"] is False
        and value["ready_for_catalogue_registration"] is False
    )
    assert value["database_writes"] == value["provider_calls"] == 0
    assert (
        not value["source_work_identity_accepted"]
        and not value["scientific_acceptance"]
        and not value["published"]
    )
    assert "source_work_lifecycle_unknown" in value["holds"]


def test_same_formula_and_local_sample_id_do_not_merge_source_assertions(inputs):
    verified = inputs[0]
    second = deepcopy(verified["rows"][0])
    second["native"]["assertion_key"] = digest("another assertion from the same source")
    verified["rows"].append(second)
    value = project(inputs)
    assignments = value["source_sample_assignments"]
    assert len({m["id"] for m in value["proposed_rows"]["materials"]}) == 2
    assert {a["source_sample_id"] for a in assignments} == {"s1"}
    assert all(
        a["physical_specimen_identity"] == "unresolved"
        and a["independently_replicated"] is False
        for a in assignments
    )
    assert value["proposed_rows"]["source_snapshots"][0]["material_count"] == 2


@pytest.mark.parametrize(
    "case",
    [
        "paper_doi",
        "existing_work",
        "existing_map",
        "existing_material",
        "retracted",
        "source_relation",
        "write_observation",
        "held_source",
        "fake_version",
        "wrong_owner",
        "unbound_formula",
    ],
)
def test_conflicts_and_held_sources_do_not_produce_ready_catalogue_rows(inputs, case):
    verified, metadata, source, observed = inputs
    native_row = verified["rows"][0]["native"]
    if case == "paper_doi":
        observed["papers"][0]["doi"] = "10.1103/another-paper"
    elif case == "existing_work":
        observed["work_candidates"] = [dict(id="another-work")]
    elif case == "existing_map":
        observed["paper_work_maps"] = [dict(work_id="another-work")]
    elif case == "existing_material":
        observed["source_linked_material_candidates"] = [
            dict(material_id="same-formula")
        ]
    elif case == "retracted":
        observed["papers"][0]["paper_status"] = "retracted"
    elif case == "source_relation":
        observed["source_relation"]["metadata_sha256"] = "f" * 64
    elif case == "write_observation":
        observed["database_writes"] = 1
    elif case == "held_source":
        native_row["quality_status"] = "quarantined"
    elif case == "fake_version":
        native_row["provider_revision"] = "v1"
    elif case == "wrong_owner":
        native_row["graph"]["results"][0]["sample_id"] = "s2"
    else:
        native_row["graph"]["samples"][0]["identity_resolution"] = "unresolved"
    with pytest.raises(ValueError):
        project(inputs)


def test_changed_metadata_or_observation_cannot_reuse_previous_hash(inputs):
    verified, metadata, source, observed = inputs
    old_hash = digest(observed)
    observed["fingerprint"]["identity_sha256"] = "f" * 64
    with pytest.raises(ValueError, match="catalogue_observation_changed"):
        proposal.project(*inputs, old_hash)
    metadata["title"]["value"] = "Different source"
    with pytest.raises(ValueError, match="metadata_fields_changed"):
        project(inputs)


def local_source(tmp_path, inputs):
    verified, metadata, _, _ = inputs
    row = verified["rows"][0]["native"]
    (tmp_path / "metadata").mkdir()
    raw = json.dumps(dict(data=metadata)).encode()
    path = tmp_path / "metadata/source.json"
    path.write_bytes(raw)
    manifest = dict(
        entries=[
            dict(
                doi=row["doi"],
                capture_id=row["capture_id"],
                sha256=row["bag_sha256"],
                metadata_path="metadata/source.json",
                metadata_sha256=hashlib.sha256(raw).hexdigest(),
            )
        ]
    )
    raw = json.dumps(manifest).encode()
    pin = hashlib.sha256(raw).hexdigest()
    (tmp_path / "manifests").mkdir()
    (tmp_path / "manifests" / (pin + ".json")).write_bytes(raw)
    verified["staging"]["batch_id"] = pin
    return path


def test_metadata_is_bound_to_the_exact_original_capture_manifest_and_bytes(
    inputs, tmp_path
):
    path = local_source(tmp_path, inputs)
    metadata, source = proposal.source_metadata(tmp_path, inputs[0])
    assert (
        metadata == inputs[1]
        and source["arxiv_id"] == "2505.22274"
        and source["provider_revision"] is None
    )
    path.write_text(json.dumps(dict(data={**metadata, "date": "2026-01-01"})))
    with pytest.raises(ValueError, match="metadata_changed"):
        proposal.source_metadata(tmp_path, inputs[0])


def test_source_metadata_cannot_follow_a_symlink(inputs, tmp_path):
    path = local_source(tmp_path, inputs)
    other = tmp_path / "other.json"
    path.rename(other)
    path.symlink_to(other)
    with pytest.raises(ValueError, match="source_path_changed"):
        proposal.source_metadata(tmp_path, inputs[0])


def test_public_prepare_requires_fresh_verified_source_and_the_exact_observation(
    inputs, tmp_path, monkeypatch
):
    local_source(tmp_path, inputs)
    verified, metadata, source, observation = inputs
    _, actual_source = proposal.source_metadata(tmp_path, verified)
    observation["source_relation"].update(
        {k: actual_source[k] for k in observation["source_relation"]}
    )
    pin = digest(observation)
    (tmp_path / "reports").mkdir()
    (
        tmp_path / "reports" / ("catalogue-readonly-observation-" + pin + ".json")
    ).write_text(json.dumps(observation))
    calls = []

    def fresh(root, stage):
        calls.append((root, stage))
        return {
            **deepcopy(verified),
            "source_verifier": {"frozen_release_sha256": "a" * 64},
        }

    monkeypatch.setattr(proposal, "verify_staging", fresh)
    one = proposal.prepare(tmp_path, verified["staging_sha256"], pin)
    two = proposal.prepare(tmp_path, verified["staging_sha256"], pin)
    assert one == two and len(calls) == 2
    assert (
        one["source_verifier"]["frozen_release_sha256"] == "a" * 64
        and not one["usable_for_canonical_writer"]
    )
