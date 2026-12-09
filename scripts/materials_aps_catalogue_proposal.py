"""Private source-scoped catalogue proposals; no SQL, approval or registration.

Public prepare() freshly replays the frozen APS handoff and verifies the saved
metadata/capture plus a sealed read-only catalogue observation. Proposed rows
retain pending identity and unknown lifecycle states. They cannot be used as
accepted writer anchors or public/ML admission.
"""

from copy import deepcopy
from datetime import date
import hashlib
import json
from pathlib import Path
import re
from uuid import NAMESPACE_URL, uuid5

from aps_ner_verified_source import bounded_bytes, verify_staging
from ingestion.materials_ner.contract import parse_extraction
from services.source_registry import provenance_sha256 as digest

VERSION = "aps-source-catalogue-proposal/1"
SHA = re.compile(r"[0-9a-f]{64}")


def require(value, reason):
    if not value:
        raise ValueError("aps_catalogue_proposal_" + reason)


def uid(*values):
    return str(uuid5(NAMESPACE_URL, digest([VERSION, *values])))


def checked(root, relative):
    path = root / relative
    require(
        path.resolve(strict=True) == path and path.is_relative_to(root),
        "source_path_changed",
    )
    return bounded_bytes(path)


def source_metadata(root, verified):
    require(bool(verified["rows"]), "source_rows_required")
    identities = {
        (
            r["native"]["doi"].lower(),
            r["native"]["capture_id"],
            r["native"]["bag_sha256"],
        )
        for r in verified["rows"]
    }
    require(len(identities) == 1, "one_exact_capture_required")
    doi, capture, bag = identities.pop()
    batch = verified["staging"]["batch_id"]
    require(SHA.fullmatch(batch), "manifest_pin")
    manifest_bytes = checked(root, Path("manifests") / (batch + ".json"))
    require(hashlib.sha256(manifest_bytes).hexdigest() == batch, "manifest_changed")
    entries = [
        e
        for e in json.loads(manifest_bytes)["entries"]
        if (e["doi"].lower(), e["capture_id"], e["sha256"]) == (doi, capture, bag)
    ]
    require(len(entries) == 1, "capture_metadata_identity")
    entry = entries[0]
    raw = checked(root, Path(entry["metadata_path"]))
    require(
        hashlib.sha256(raw).hexdigest() == entry["metadata_sha256"], "metadata_changed"
    )
    data = json.loads(raw)["data"]
    require(data["identifiers"]["doi"].lower() == doi, "metadata_doi_mismatch")
    literal = data["identifiers"].get("arxiv")
    arxiv = None
    revision = None
    if literal is not None:
        require(isinstance(literal, str), "provider_arxiv_literal")
        match = re.fullmatch(
            r"(\d{4}\.\d{4,5}|[a-z.-]+/\d{7})(v[1-9]\d*)?",
            literal.removeprefix("arXiv:"),
        )
        require(match is not None, "provider_arxiv_literal")
        arxiv, revision = match[1], match[2]
    return data, dict(
        doi=doi,
        arxiv_id=arxiv,
        provider_arxiv_literal=literal,
        provider_revision=revision,
        metadata_sha256=entry["metadata_sha256"],
        metadata_data_sha256=digest(data),
        manifest_sha256=batch,
        staging_sha256=verified["staging_sha256"],
        original_capture_id=capture,
        bag_sha256=bag,
    )


def project(verified, metadata, source, observation, observation_sha256, *, retain_unmerged_candidates=False,
            related_observation=None, related_observation_sha256=None):
    """Internal pure projection of already verified private inputs; no authority."""
    require(digest(observation) == observation_sha256, "catalogue_observation_changed")
    require(
        digest(metadata) == source["metadata_data_sha256"], "metadata_fields_changed"
    )
    require(
        source["staging_sha256"] == verified["staging_sha256"], "source_staging_changed"
    )
    doi = source["doi"]
    require(
        re.fullmatch(r"10\.1103/[^\s\\]+", doi)
        and metadata["identifiers"]["doi"].lower() == doi,
        "aps_doi_required",
    )
    require(0 < len(verified["rows"]) <= 64, "bounded_source_slice")
    require(
        observation["read_only_transaction_verified"] is True
        and observation["database_writes"] == 0
        and observation["identity_or_material_assignments_applied"] is False,
        "readonly_catalogue_observation_required",
    )
    prior = observation["source_relation"]
    require(
        all(
            prior.get(k) == source.get(k)
            for k in (
                "doi",
                "arxiv_id",
                "provider_revision",
                "metadata_sha256",
                "staging_sha256",
                "original_capture_id",
            )
        ),
        "catalogue_source_mismatch",
    )
    require(
        not observation["paper_work_maps"]
        and not observation["work_candidates"]
        and not observation["source_linked_material_candidates"],
        "existing_identity_requires_explicit_review",
    )
    require(type(retain_unmerged_candidates) is bool, "explicit_candidate_policy_required")
    require((related_observation is None and related_observation_sha256 is None)
            or (retain_unmerged_candidates and isinstance(related_observation, dict)
                and isinstance(related_observation_sha256, str)),
            "explicit_related_observation_policy_required")
    context = None
    version = VERSION
    if retain_unmerged_candidates:
        from materials_aps_catalogue_review import candidate_context, PROPOSAL_CANDIDATES_VERSION
        require(metadata["identifiers"].get("arxiv") == source["provider_arxiv_literal"],
                "provider_declaration_changed")
        if related_observation is not None:
            from materials_aps_catalogue_review import related_candidate_context, PROPOSAL_RELATED_VERSION
            context = related_candidate_context(source, observation, observation_sha256,
                                                related_observation, related_observation_sha256)
            version = PROPOSAL_RELATED_VERSION
        else:
            context = candidate_context(source, observation, observation_sha256)
            version = PROPOSAL_CANDIDATES_VERSION
        paper = next(p for p in observation["papers"] if p["id"] == context["exact_aps_anchor"]["id"])
    else:
        require(len(observation["papers"]) == 1, "one_existing_aps_paper_required")
        paper = observation["papers"][0]
    paper_id = "aps:" + doi
    require(
        paper["id"] == paper_id
        and paper["source"] == "aps"
        and paper["id_scheme"] == "doi"
        and paper["doi"].lower() == doi
        and (paper["external_id"] is None or paper["external_id"].lower() == doi)
        and SHA.fullmatch(paper["row_sha256"]),
        "existing_aps_paper_changed",
    )
    require(
        paper["paper_status"] == "published", "source_paper_requires_lifecycle_review"
    )
    title = metadata["title"]
    require(
        isinstance(title, dict)
        and isinstance(title.get("value"), str)
        and 0 < len(title["value"]) <= 2000
        and title.get("format") in {"html", "text"},
        "bounded_source_title",
    )
    publication_date = metadata.get("date")
    if publication_date is not None:
        require(
            isinstance(publication_date, str)
            and date.fromisoformat(publication_date).isoformat() == publication_date,
            "source_publication_date",
        )
    work_id = uid("work", doi)
    assignments = []
    materials = []
    seen = set()
    for item in verified["rows"]:
        native = item["native"]
        require(
            native["source_class"] == "aps"
            and native["quality_status"] == "accepted"
            and native["doi"].lower() == doi
            and native["capture_id"] == source["original_capture_id"]
            and native["bag_sha256"] == source["bag_sha256"]
            and native["provider_revision"] is None
            and native["version_status"] == "unresolved",
            "native_source_scope_changed",
        )
        key = native["assertion_key"]
        require(
            SHA.fullmatch(key) and key not in seen, "unique_source_assertions_required"
        )
        seen.add(key)
        graph = parse_extraction(native["graph"]).model_dump()
        require(
            graph["work_id"].lower() == paper_id
            and all(
                len(graph[group]) == 1
                for group in ("samples", "states", "protocols", "results")
            ),
            "single_source_sample_graph_required",
        )
        sample, state, result = (
            graph["samples"][0],
            graph["states"][0],
            graph["results"][0],
        )
        require(
            sample["identity_resolution"] == "source_scoped"
            and isinstance(sample["formula_raw"], str)
            and 0 < len(sample["formula_raw"]) <= 200
            and not sample["additional_formula_assertions"]
            and not graph["sample_relations"]
            and not graph["condition_supports"],
            "explicit_source_sample_scope_required",
        )
        require(
            result["sample_id"] == sample["id"] == state["sample_id"]
            and result["state_id"] == state["id"]
            and result["protocol_id"] == graph["protocols"][0]["id"]
            and result["quantity_kind"] == "tc"
            and result["quantity"]["status"] == "reported"
            and result["origin"] == "observed"
            and result["source_role"] == "primary"
            and not result["dependencies"],
            "primary_source_owner_required",
        )
        # This identifies one source assertion/sample, not a scientific material
        # equivalence class or an independently replicated physical specimen.
        material_id = "aps-src-" + digest([VERSION, doi, key, sample["id"]])
        materials.append(
            dict(
                id=material_id,
                formula=sample["formula_raw"],
                formula_normalized=sample["formula_raw"],
                composition_status=None,
                composition_data=None,
                family=None,
                status="pending_review",
                records=[],
                total_papers=0,
            )
        )
        assignments.append(
            dict(
                assertion_key=key,
                material_id=material_id,
                source_sample_id=sample["id"],
                graph_sha256=digest(graph),
                sample_sha256=digest(sample),
                source_sample_fields={
                    k: deepcopy(sample[k])
                    for k in (
                        "label",
                        "formula_raw",
                        "target_kind",
                        "form_raw",
                        "substrate_raw",
                        "composition_basis",
                        "variables",
                        "isotopes",
                    )
                },
                qualification_metadata_sha256={
                    k: digest(v)
                    for k, v in native.items()
                    if k.endswith("scope_qualification")
                    or k == "source_scope_correction"
                },
                identity_basis="source_assertion_and_source_sample_only",
                physical_specimen_identity="unresolved",
                independently_replicated=False,
                material_assignment_review_status="pending",
            )
        )
    source_manifest = dict(
        schema=version,
        source=deepcopy(source),
        source_sample_assignments=deepcopy(assignments),
        target_observation_sha256=observation_sha256,
        scientific_acceptance=False,
    )
    if context is not None:
        source_manifest["unmerged_candidate_context"] = deepcopy(context)
    snapshot_hash = digest(source_manifest)
    snapshot_id = uid("snapshot", snapshot_hash)
    value = dict(
        schema=version,
        access="restricted",
        source=deepcopy(source),
        source_manifest=source_manifest,
        source_manifest_sha256=snapshot_hash,
        observed_target=deepcopy(observation["fingerprint"]),
        catalogue_observation_sha256=observation_sha256,
        observed_at=observation["observed_at"],
        existing_paper_anchor=dict(id=paper_id, row_sha256=paper["row_sha256"]),
        proposed_rows=dict(
            works=[
                dict(
                    id=work_id,
                    canonical_title=title["value"],
                    canonical_doi=doi,
                    canonical_arxiv_id=None,
                    publication_status="unknown",
                    available_at=None,
                    identity_metadata=dict(
                        policy=version,
                        source=deepcopy(source),
                        title_format=title["format"],
                        metadata_publication_date=publication_date,
                        provider_relation_is_not_an_accepted_work_merge=True,
                        lifecycle_assessment="not_established",
                        identity_review_status="pending",
                    ),
                )
            ],
            paper_work_map=[
                dict(
                    paper_id=paper_id,
                    work_id=work_id,
                    relation_type="published_version",
                    match_method="exact_doi",
                    match_score=None,
                    review_status="pending",
                )
            ],
            materials=materials,
            source_snapshots=[
                dict(
                    id=snapshot_id,
                    dataset_version="aps-catalogue-" + snapshot_hash[:16],
                    schema_version="aps-catalogue/1",
                    status="building",
                    manifest_sha256=snapshot_hash,
                    paper_count=1,
                    material_count=len(materials),
                    chunk_count=0,
                    metadata=dict(
                        source_manifest_sha256=snapshot_hash,
                        source_manifest=source_manifest,
                        scientific_acceptance=False,
                        public_release=False,
                    ),
                )
            ],
        ),
        source_sample_assignments=assignments,
        formula_normalized_policy="unchanged_source_literal_pending_composition_processing_not_an_identity_key",
        new_catalogue_rows_existence_recheck_required=True,
        current_target_preflight_required=True,
        source_work_identity_accepted=False,
        source_work_lifecycle_established=False,
        ready_for_catalogue_registration=False,
        usable_for_canonical_writer=False,
        holds=[
            "work_identity_review_pending",
            "source_work_lifecycle_unknown",
            "source_sample_material_assignment_review_pending",
            "fresh_target_row_conflict_and_backup_preflight_required",
        ],
        database_writes=0,
        provider_calls=0,
        scientific_acceptance=False,
        ml_training_approved=False,
        published=False,
    )
    if context is not None:
        value["unmerged_candidate_context"] = deepcopy(context)
        value["proposed_rows"]["works"][0]["identity_metadata"]["unmerged_candidate_context"] = deepcopy(context)
    return value


def prepare(root, staging_sha256, observation_sha256):
    require(
        isinstance(observation_sha256, str) and SHA.fullmatch(observation_sha256),
        "catalogue_observation_pin",
    )
    root = Path(root).resolve(strict=True)
    verified = verify_staging(root, staging_sha256)
    metadata, source = source_metadata(root, verified)
    path = Path("reports") / (
        "catalogue-readonly-observation-" + observation_sha256 + ".json"
    )
    observation = json.loads(checked(root, path))
    proposal = project(verified, metadata, source, observation, observation_sha256)
    proposal["source_verifier"] = verified["source_verifier"]
    return proposal
