"""Source-native APS canonical rows; pending candidates, never publication.

No ArXiv packet, amendment, provider revision or independent specimen identity
is manufactured. The public entry point re-verifies the real APS handoff.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
from pathlib import Path
import re
import sys
from uuid import NAMESPACE_URL, UUID, uuid5

SITE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SITE / "api"), str(SITE / "ingestion")]

from ingestion.materials_ner.contract import parse_extraction  # noqa: E402
from ingestion.materials_ner.quantities import normalize  # noqa: E402
from aps_ner_verified_source import verify_staging  # noqa: E402
from services.materials_evidence import evidence_locations  # noqa: E402
from services.materials_scope_qualifications import source_qualifications  # noqa: E402
from services.source_registry import (  # noqa: E402
    SOURCE_REGISTRY_VERSION,
    normalize_source_provenance_bundle,
    provenance_sha256 as digest,
)
from materials_aps_mainline_intake_bridge import assertion_binding  # noqa: E402

VERSION = "aps-native-canonical/1"
TABLES = (
    "evidence_artifacts",
    "research_samples",
    "sample_compositions",
    "material_states",
    "research_protocols",
    "research_events",
    "material_claims",
    "event_evidence",
)
QUALIFICATIONS = (
    "measurement_scope_qualification",
    "source_scope_correction",
    "supplement_scope_qualification",
    "figure_scope_qualification",
)


def require(ok, message):
    if not ok:
        raise ValueError("aps_canonical_" + message)


def uid(*parts):
    return str(uuid5(NAMESPACE_URL, digest([VERSION, *parts])))


def anchor(value):
    require(
        isinstance(value, dict)
        and set(value) == {"id", "row_sha256"}
        and isinstance(value["id"], str)
        and value["id"]
        and re.fullmatch("[a-f0-9]{64}", value["row_sha256"]),
        "catalogue_pin_required",
    )


def _artifact(rows, artifact_id, *, schema, source, sha, uri, metadata):
    rows["evidence_artifacts"].append(
        dict(
            id=artifact_id,
            kind="literature_locator",
            schema_version=schema,
            source=source,
            source_version=None,
            bytes_sha256=sha,
            record_sha256=digest(metadata),
            hash_status="verified",
            access="restricted",
            uri=uri,
            metadata=metadata,
        )
    )


def _original(rows, registry, native, member, captured_at, bindings):
    source = dict(
        doi=native["doi"].lower(),
        aps_capture_id=native["capture_id"],
        bag_sha256=native["bag_sha256"],
        member=member,
    )
    revision = uid(
        "revision", bindings["paper"]["id"], native["capture_id"], member["sha256"]
    )
    capture = uid("capture", revision, native["capture_id"], member["sha256"])
    artifact = uid("original-member", native["capture_id"], member["sha256"])
    registry["source_revisions"].append(
        dict(
            id=revision,
            paper_id=bindings["paper"]["id"],
            work_id=bindings["work"]["id"],
            revision_key="aps:" + digest(source),
            provider_revision=None,
            version_status="unresolved",
            source_version_public_at=None,
            availability_status="unknown",
            availability_basis="unknown",
            metadata_sha256=digest(source),
        )
    )
    registry["source_captures"].append(
        dict(
            id=capture,
            source_revision_id=revision,
            capture_key=native["capture_id"] + ":" + member["sha256"],
            captured_at=captured_at,
            bytes_sha256=member["sha256"],
            representation=member["kind"],
        )
    )
    _artifact(
        rows,
        artifact,
        schema="aps-original-member/1",
        source="aps:" + source["doi"],
        sha=member["sha256"],
        uri=f"aps-bagit:{native['bag_sha256']}!/{member['path']}",
        metadata={
            **source,
            "provider_revision": None,
            "version_status": "unresolved",
            "redistribution_permission": "restricted",
        },
    )
    return revision, capture, artifact


def _deduplicate(values):
    unique = {}
    for row in values:
        require(
            row["id"] not in unique or unique[row["id"]] == row,
            "planned_identity_conflict",
        )
        unique[row["id"]] = row
    return list(unique.values())


def prepare_rows(verified, bindings, source_kinds):
    """Internal pure projection of already verified source objects; does no SQL."""
    require(
        set(bindings)
        == {"purpose", "paper", "work", "paper_work_map", "snapshot", "samples"}
        and bindings["purpose"] == "pending_candidates",
        "pending_bindings_required",
    )
    for key in ("paper", "work", "paper_work_map", "snapshot"):
        anchor(bindings[key])
    UUID(bindings["work"]["id"])
    UUID(bindings["snapshot"]["id"])
    selected = verified["rows"]
    dois = {x["native"]["doi"].lower() for x in selected}
    require(
        len(dois) == 1
        and bindings["paper"]["id"].lower() == "aps:" + next(iter(dois))
        and bindings["paper_work_map"]["id"] == bindings["paper"]["id"],
        "one_exact_aps_paper_required",
    )
    keys = {x["native"]["assertion_key"] for x in selected}
    require(
        0 < len(keys) == len(selected) <= 64
        and set(bindings["samples"]) == keys
        and set(source_kinds) == keys,
        "explicit_assertion_bindings_required",
    )
    rows = {name: [] for name in TABLES}
    registry = dict(
        version=SOURCE_REGISTRY_VERSION,
        source_revisions=[],
        source_captures=[],
        claim_source_occurrences=[],
    )
    stage = verified["staging"]
    stage_id = uid("staging", verified["staging_sha256"])
    _artifact(
        rows,
        stage_id,
        schema="aps-private-canonical-staging/1",
        source="aps_native_reviewed_projection",
        sha=verified["staging_bytes_sha256"],
        uri=verified["staging_path"],
        metadata={
            "staging_sha256": verified["staging_sha256"],
            "handoff_sha256": stage["handoff_sha256"],
            "review_sheet_sha256": stage["review_sheet_sha256"],
            "review_decisions_sha256": stage["review_decisions_sha256"],
            "evaluation_sha256": stage["evaluation_sha256"],
            "independent_expert_review": False,
            "is_original_paper": False,
        },
    )
    results = []
    for item in selected:
        native = item["native"]
        graph = parse_extraction(native["graph"]).model_dump()
        require(
            native["source_class"] == "aps"
            and native["provider_revision"] is None
            and native["version_status"] == "unresolved"
            and native["quality_status"] == "accepted"
            and graph["work_id"].lower() == "aps:" + native["doi"].lower()
            and all(
                len(graph[group]) == 1
                for group in ("samples", "states", "protocols", "results")
            ),
            "source_scoped_native_tc_required",
        )
        sample, state, protocol, result = (
            graph[g][0] for g in ("samples", "states", "protocols", "results")
        )
        require(
            result["quantity_kind"] == "tc"
            and result["quantity"]["status"] == "reported"
            and result["origin"] == "observed"
            and result["source_role"] == "primary"
            and not result["dependencies"]
            and sample["identity_resolution"] == "source_scoped"
            and sample["formula_raw"] is not None
            and not sample["additional_formula_assertions"]
            and not graph["sample_relations"]
            and not graph["condition_supports"],
            "unsupported_source_semantics_requires_separate_mapping",
        )
        require(
            result["sample_id"] == sample["id"] == state["sample_id"]
            and result["state_id"] == state["id"]
            and result["protocol_id"] == protocol["id"],
            "graph_owners_changed",
        )
        b = bindings["samples"][native["assertion_key"]]
        require(
            set(b) == {"material", "basis", "source_sample_id", "graph_sha256"}
            and b["basis"] == "explicit_source_scoped_catalogue_assignment"
            and b["source_sample_id"] == sample["id"]
            and b["graph_sha256"] == digest(graph),
            "source_sample_assignment_required",
        )
        anchor(b["material"])
        material = b["material"]["id"]
        kind = source_kinds[native["assertion_key"]]
        require(
            kind in {"prose", "abstract", "table", "figure"}, "source_kind_required"
        )
        require(
            (kind == "figure") == bool(native.get("figure_scope_qualification")),
            "figure_kind_mismatch",
        )
        mainline_binding = assertion_binding(verified, native, kind)
        q = result["quantity"]
        meta = dict(
            materials_outcome=dict(
                version="materials-claim-outcome/1", kind="tc", quantity=q
            ),
            result_semantics=dict(
                version="materials-result-semantics/1",
                definition=result["definition"],
                qualifiers=result["qualifiers"],
            ),
            state_semantics=dict(version="materials-state-link/1"),
        )
        require(
            all(x["kind"] == "transition_stage" for x in result["qualifiers"]),
            "unmapped_qualifier",
        )
        for name in (*QUALIFICATIONS, "source_scope_preservation_required"):
            if name in native:
                meta[name] = deepcopy(native[name])
        source_qualifications(meta, source_kind=kind)
        scope = [
            native["assertion_key"],
            verified["staging_sha256"],
            bindings["paper"]["id"],
            bindings["work"]["id"],
            bindings["snapshot"]["id"],
            material,
        ]

        def target(group):
            return uid(scope, group)

        sid, stid, pid, composition, event, claim = (
            target(g)
            for g in ("sample", "state", "protocol", "composition", "event", "claim")
        )
        origin = dict(
            assertion_key=native["assertion_key"],
            review_row_id=native["review_row_id"],
            candidate_sha256=native["candidate_sha256"],
            graph_sha256=digest(graph),
            bundle_sha256=native["bundle_sha256"],
            staging_sha256=verified["staging_sha256"],
            job_id=native["job_id"],
            physical_event_identity="unresolved",
            independent_measurement_count=None,
            source_review_kind="model_assisted",
            independent_expert_review=False,
            scientific_acceptance=False,
            source_sample_binding=b,
            limitations=graph["limitations"],
            original_evidence=native["evidence"],
        )
        if mainline_binding is not None:
            origin["mainline_source_binding"] = mainline_binding
        meta["aps_native_origin"] = origin
        rows["research_samples"].append(
            dict(
                id=sid,
                material_id=material,
                work_id=bindings["work"]["id"],
                sample_label=sample["label"],
                preparation={},
                composition_context={
                    k: deepcopy(sample[k])
                    for k in (
                        "identity_resolution",
                        "target_kind",
                        "form_raw",
                        "substrate_raw",
                        "additional_formula_assertions",
                        "formula_unavailability",
                    )
                },
                source_artifact_id=stage_id,
            )
        )
        rows["sample_compositions"].append(
            dict(
                id=composition,
                sample_id=sid,
                formula_raw=sample["formula_raw"],
                composition_basis=sample["composition_basis"],
                composition_schema_version="materials-composition/1",
                composition_payload=dict(
                    variables=sample["variables"], isotopes=sample["isotopes"]
                ),
                source_artifact_id=stage_id,
                record_sha256="0" * 64,
            )
        )
        rows["material_states"].append(
            dict(
                id=stid,
                material_id=material,
                sample_id=sid,
                resolution="source_scoped",
                condition_schema_version="materials-conditions/2",
                pressure_status="not_reported",
                temperature_role="unknown",
                context_sha256="0" * 64,
                conditions=dict(
                    items=state["conditions"],
                    pressure=state["pressure"],
                    temperature_condition_id=None,
                ),
                source_artifact_id=stage_id,
            )
        )
        # A classified method must have its retained source wording; no synthetic
        # literal is inserted to satisfy a canonical required-text constraint.
        require(
            protocol["method_class"] == "unspecified" or protocol["method"] is not None,
            "method_literal_missing",
        )
        rows["research_protocols"].append(
            dict(
                id=pid,
                work_id=bindings["work"]["id"],
                method_class=protocol["method_class"],
                method_raw=protocol["method"],
                observable=protocol["observable"],
                details_raw=protocol["details_raw"],
                parameters=protocol["parameters"],
                protocol_schema_version="materials-protocol/1",
                source_artifact_id=stage_id,
                record_sha256="0" * 64,
            )
        )
        context = dict(
            materials_context=dict(
                version="materials-context/1",
                composition_ids=[composition],
                protocol_id=pid,
                relation_ids=[],
            ),
            aps_native_origin={
                **origin,
                "state_label": state["label"],
                "preparation_raw": state["preparation_raw"],
                "protocol_context_uses": protocol["context_uses"],
            },
        )
        rows["research_events"].append(
            dict(
                id=event,
                material_id=material,
                state_id=stid,
                event_type="measurement",
                knowledge_origin="Observed",
                record_sha256=digest(context),
                review_status="pending",
                validity_status="pending",
                decision_artifact_id=None,
                context=context,
            )
        )
        normalized = normalize("tc", parse_extraction(graph).results[0].quantity)[
            "normalized"
        ]
        raw = {k: deepcopy(v) for k, v in result.items() if k != "evidence"}
        rows["material_claims"].append(
            dict(
                id=claim,
                event_id=event,
                result_key=result["id"],
                interpretation_revision=1,
                material_id=material,
                paper_id=bindings["paper"]["id"],
                work_id=bindings["work"]["id"],
                source_snapshot_id=bindings["snapshot"]["id"],
                property_type="tc",
                result_status="observed",
                evidence_role="primary_experimental",
                value_relation=normalized["relation"],
                value_kelvin=normalized.get("value"),
                value_lower_kelvin=normalized.get("lower"),
                value_upper_kelvin=normalized.get("upper"),
                tc_definition=result["definition"]["criterion"],
                measurement_method=None
                if protocol["method_class"] == "unspecified"
                else protocol["method_class"],
                validity_status="pending",
                magnetic_field_t=None,
                minimum_temperature_k=None,
                source_kind=kind,
                source_locator=dict(
                    assertion_key=native["assertion_key"],
                    staging_sha256=verified["staging_sha256"],
                    result_pointer="/results/0",
                ),
                raw_record=raw,
                extraction_metadata=meta,
                source_record_hash=digest(raw),
                extractor_version=VERSION,
            )
        )
        revision, capture, artifact = _original(
            rows,
            registry,
            native,
            item["original_member"],
            item["captured_at"],
            bindings,
        )
        locators = []
        for group in ("samples", "states", "protocols", "results"):
            for index, obj in enumerate(graph[group]):
                for evidence in obj["evidence"]:
                    span = {
                        k: evidence[k]
                        for k in ("block_id", "start_char", "end_char", "quote")
                    }
                    matches = [
                        x
                        for x in native["evidence"].values()
                        if all(x[k] == v for k, v in span.items())
                    ]
                    require(len(matches) == 1, "text_evidence_not_source_bound")
                    source = matches[0]
                    anchor_key = digest(source)
                    field = f"/{group}/{index}" + evidence["field"]
                    # Original text quantity anchors remain in the immutable
                    # staging/origin. They cannot witness a new formal plot value.
                    if kind == "figure" and field.startswith("/results/0/quantity"):
                        continue
                    coordinate = dict(
                        section_path=f"parsed-block:{native['bundle_sha256']}#{source['block_id']}",
                        char_start=source["start_char"],
                        char_end=source["end_char"],
                    )
                    page = re.search(r"pdf_page:(\d+)", source["locator"])
                    if page:
                        coordinate["page"] = int(page.group(1))
                    locator = dict(
                        **coordinate,
                        block_sha256=source["block_sha256"],
                        quote_sha256=hashlib.sha256(
                            source["quote"].encode()
                        ).hexdigest(),
                        original_locator=source["locator"],
                        field_paths=[field],
                        evidence_kind="text",
                    )
                    primary_quantity = True
                    if mainline_binding is not None:
                        assessed = mainline_binding["quantity_source_assessment"]
                        primary_quantity = (
                            anchor_key in assessed["primary_quantity_anchors"]
                        )
                        locator.update(
                            original_anchor_sha256=anchor_key,
                            xml_section=assessed["complete_anchor_sections"][
                                anchor_key
                            ]["section"],
                            quantity_evidence_role="primary"
                            if primary_quantity
                            else "supporting",
                        )
                    locators.append((artifact, locator))
                    if (
                        kind != "figure"
                        and group == "results"
                        and evidence["field"].startswith("/quantity")
                        and primary_quantity
                    ):
                        registry["claim_source_occurrences"].append(
                            dict(
                                id=uid(
                                    scope, "occurrence", capture, digest(coordinate)
                                ),
                                claim_id=claim,
                                work_id=bindings["work"]["id"],
                                source_revision_id=revision,
                                capture_id=capture,
                                occurrence_key=digest(coordinate),
                                locator=coordinate,
                                binding_status="pending",
                                review_artifact_id=None,
                                review_artifact_sha256=None,
                            )
                        )
        if kind == "figure":
            qualification = native["figure_scope_qualification"]
            revision, capture, pdf_artifact = _original(
                rows,
                registry,
                native,
                qualification["original_pdf_member"],
                item["captured_at"],
                bindings,
            )
            for role in ("full_page", "detail"):
                spec = qualification[role]
                matches = [
                    x
                    for x in item["images"]
                    if x["image_id"] == spec["image_id"]
                    and x["sha256"] == spec["sha256"]
                ]
                require(len(matches) == 1, "verified_source_image_required")
                image = matches[0]
                image_id = uid("original-image", image["sha256"])
                _artifact(
                    rows,
                    image_id,
                    schema="aps-original-figure-image/1",
                    source="aps:" + native["doi"].lower(),
                    sha=image["sha256"],
                    uri=str(image["path"]),
                    metadata=dict(
                        original_pdf_sha256=qualification["original_pdf_member"][
                            "sha256"
                        ],
                        original_archive_sha256=qualification[
                            "original_archive_sha256"
                        ],
                        image_role=role,
                        figure_panel=qualification["figure_panel"],
                        source_image_metadata=image["sha256"],
                    ),
                )
                locators.append(
                    (
                        image_id,
                        dict(
                            evidence_kind="figure",
                            figure=qualification["figure_panel"],
                            page=qualification["full_page"]["page"],
                            document_sha256=qualification["original_pdf_member"][
                                "sha256"
                            ],
                            image_sha256=image["sha256"],
                            qualification_sha256=digest(qualification),
                            field_paths=[
                                "/results/0/quantity/value",
                                "/results/0/quantity/approximate",
                            ],
                        ),
                    )
                )
            coordinate = dict(
                figure=qualification["figure_panel"],
                page=qualification["full_page"]["page"],
            )
            registry["claim_source_occurrences"].append(
                dict(
                    id=uid(scope, "figure-occurrence", capture, digest(coordinate)),
                    claim_id=claim,
                    work_id=bindings["work"]["id"],
                    source_revision_id=revision,
                    capture_id=capture,
                    occurrence_key=digest(coordinate),
                    locator=coordinate,
                    binding_status="pending",
                    review_artifact_id=None,
                    review_artifact_sha256=None,
                )
            )
            literal = qualification["source_literal_bindings"][
                "formal_tc_definition_and_figure_link"
            ]
            locators.append(
                (
                    pdf_artifact,
                    dict(
                        evidence_kind="text",
                        page=literal["page"],
                        section_path="pdf-page-text:" + literal["page_text_sha256"],
                        char_start=literal["start_char"],
                        char_end=literal["end_char"],
                        quote_sha256=literal["quote_sha256"],
                        original_locator="pdf_page:" + str(literal["page"]),
                        field_paths=["/results/0/definition/criterion_raw"],
                    ),
                )
            )
        require(
            any(x["claim_id"] == claim for x in registry["claim_source_occurrences"]),
            "quantity_source_occurrence_required",
        )
        evidence_locations(
            dict(
                source_kind=kind,
                paper_source="aps",
                paper_id=bindings["paper"]["id"],
                extraction_metadata=meta,
            ),
            [x for _, x in locators],
        )
        for artifact, locator in locators:
            rows["event_evidence"].append(
                dict(
                    id=uid(scope, "evidence", artifact, digest(locator)),
                    event_id=event,
                    artifact_id=artifact,
                    link_type="source",
                    locator=locator,
                )
            )
        results.append(
            dict(
                assertion_key=native["assertion_key"],
                source_result_id=result["id"],
                claim_id=claim,
                event_id=event,
                scientific_acceptance=False,
                ml_training_eligible=False,
            )
        )
    rows = {k: _deduplicate(v) for k, v in rows.items()}
    for key in ("source_revisions", "source_captures", "claim_source_occurrences"):
        registry[key] = _deduplicate(registry[key])
    normalize_source_provenance_bundle(registry)
    return dict(
        version=VERSION,
        staging_sha256=verified["staging_sha256"],
        bindings=deepcopy(bindings),
        rows=rows,
        source_registry=registry,
        results=results,
        source_dois=sorted({x["native"]["doi"].lower() for x in selected}),
        scientific_acceptance=False,
        ml_training_eligible=False,
        published=False,
    )


def prepare(root, request):
    require(
        set(request)
        == {"staging_sha256", "assertion_keys", "bindings", "source_kinds", "target"},
        "request_shape",
    )
    verified = verify_staging(root, request["staging_sha256"])
    keys = request["assertion_keys"]
    require(
        isinstance(keys, list)
        and 0 < len(keys) == len(set(keys)) <= 64
        and set(keys).issubset(
            {x["native"]["assertion_key"] for x in verified["rows"]}
        ),
        "explicit_assertion_slice_required",
    )
    verified["rows"] = [
        x for x in verified["rows"] if x["native"]["assertion_key"] in keys
    ]
    return prepare_rows(verified, request["bindings"], request["source_kinds"])
