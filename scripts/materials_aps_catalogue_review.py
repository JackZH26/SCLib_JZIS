"""Authored administrative catalogue assessment, separate from NER approval.

No network or SQL. A registered-current witness supports only a dated source
status assessment. It cannot reinstate a locally held source, resolve a provider
version, approve superconductivity or equate physical specimens.
"""

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from services.source_registry import provenance_sha256 as digest

VERSION = "aps-catalogue-assessment/1"
PROPOSAL_VERSION = "aps-source-catalogue-proposal/1"
DECISIONS = dict(
    identity="accept_exact_source_doi",
    lifecycle="accept_registered_current_at_capture",
    materials="accept_source_assertion_sample_bindings",
)
SCOPE = "Exact APS DOI and source-assertion/sample catalogue identity; publisher-registered status as of capture. No scientific acceptance, cross-source work merge, provider-version or specimen-independence claim."


def require(ok, reason):
    if not ok:
        raise ValueError("aps_catalogue_review_" + reason)


def instant(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(parsed.tzinfo is not None, "timezone_required")
    return parsed.astimezone(timezone.utc)


def assess(
    proposal,
    witness,
    api,
    page,
    *,
    proposal_report_sha256,
    witness_sha256,
    author,
    decisions,
    reviewed_at,
):
    """Validate explicit trusted-caller decisions against bounded captured facts."""
    require(
        proposal["schema"] == PROPOSAL_VERSION
        and proposal["database_writes"] == 0
        and proposal["usable_for_canonical_writer"] is False,
        "unmodified_pending_proposal_required",
    )
    require(
        decisions == DECISIONS
        and set(author) == {"name", "kind"}
        and author["kind"] == "ai_assisted_administrative_review"
        and isinstance(author["name"], str)
        and 0 < len(author["name"]) <= 120,
        "authored_administrative_decisions_required",
    )
    require(
        witness["schema"] == "aps-catalogue-registered-status-witness/1"
        and digest(witness) == witness_sha256
        and witness["catalogue_proposal"]["report_sha256"] == proposal_report_sha256,
        "proposal_witness_binding",
    )
    require(
        witness["crossmark_registered_signal"] == "document_current"
        and witness["identity_accepted"] is False
        and witness["work_publication_status_assigned"] is False,
        "registered_signal_required",
    )
    doi = proposal["source"]["doi"]
    api_record = next(x for x in api["records"] if x["service"] == "crossref")
    require(len(page["records"]) == 1, "one_status_capture_required")
    record = page["records"][0]
    data = api_record["metadata_projection"]
    work = proposal["proposed_rows"]["works"][0]
    source_date = work["identity_metadata"]["metadata_publication_date"]
    require(
        api["doi"] == page["doi"] == witness["doi"] == doi
        and api_record["http_status"] == record["http_status"] == 200
        and data["DOI"].lower() == doi
        and data["type"] == "journal-article"
        and data["publisher"] == "American Physical Society (APS)"
        and data["title"] == [work["canonical_title"]],
        "doi_title_publisher_mismatch",
    )
    require(
        data["published"]["date-parts"] == [[int(x) for x in source_date.split("-")]],
        "publication_date_mismatch",
    )
    require(
        not data.get("update-to") and not data.get("relation"),
        "additional_registry_relations_require_review",
    )
    require(
        record["url"]
        == "https://crossmark.crossref.org/dialog-content?doi=" + doi + "&domain=pdf"
        and record["service"] == "crossmark_status"
        and record["preview_truncated"] is False
        and record["sha256"] == witness["raw_crossmark_html_sha256"],
        "status_capture_changed",
    )
    text = record["visible_text_preview"].splitlines()
    require(
        "Document is current" in text
        and "https://doi.org/" + doi in text
        and work["canonical_title"] in text
        and "Published Online: " + source_date in text
        and data["update-policy"] in text,
        "explicit_registered_current_context_required",
    )
    reviewed = instant(reviewed_at)
    captured = instant(record["completed_at"])
    require(
        -300 <= (reviewed - captured).total_seconds() <= 24 * 3600,
        "status_witness_stale_or_future",
    )
    require(
        work["publication_status"] == "unknown"
        and work["canonical_arxiv_id"] is None
        and work["available_at"] is None,
        "proposal_status_must_remain_unmodified",
    )
    mapping = proposal["proposed_rows"]["paper_work_map"][0]
    require(
        mapping["review_status"] == "pending"
        and mapping["match_method"] == "exact_doi"
        and mapping["paper_id"] == "aps:" + doi
        and mapping["work_id"] == work["id"],
        "pending_source_map_required",
    )
    samples = proposal["source_sample_assignments"]
    materials = proposal["proposed_rows"]["materials"]
    require(
        len(samples) == len(materials)
        and 0 < len(samples) <= 64
        and len({s["assertion_key"] for s in samples}) == len(samples)
        and {m["id"] for m in materials} == {s["material_id"] for s in samples},
        "complete_sample_assignments_required",
    )
    by_id = {m["id"]: m for m in materials}
    for sample in samples:
        material = by_id[sample["material_id"]]
        require(
            sample["identity_basis"] == "source_assertion_and_source_sample_only"
            and sample["physical_specimen_identity"] == "unresolved"
            and sample["independently_replicated"] is False
            and sample["material_assignment_review_status"] == "pending"
            and material["formula"]
            == material["formula_normalized"]
            == sample["source_sample_fields"]["formula_raw"]
            and material["status"] == "pending_review"
            and material["composition_status"] is None
            and material["records"] == []
            and material["total_papers"] == 0,
            "source_scoped_material_assignment_changed",
        )
    return dict(
        schema=VERSION,
        proposal_report_sha256=proposal_report_sha256,
        proposal_sha256=digest(proposal),
        lifecycle_witness_sha256=witness_sha256,
        author=deepcopy(author),
        decisions=deepcopy(decisions),
        reviewed_at=reviewed.isoformat(),
        scope=SCOPE,
        doi=doi,
        work_id=work["id"],
        paper_anchor=deepcopy(proposal["existing_paper_anchor"]),
        lifecycle=dict(
            assessed_status="active",
            registered_signal="document_current",
            source_captured_at=captured.isoformat(),
            expires_at=datetime.fromtimestamp(
                captured.timestamp() + 86400, timezone.utc
            ).isoformat(),
            raw_html_sha256=record["sha256"],
            source_url=record["url"],
            local_negative_holds_override=True,
        ),
        sample_assignments=deepcopy(samples),
        source_provider_revision=None,
        cross_source_work_merge_accepted=False,
        independent_expert_review=False,
        scientific_acceptance=False,
        ml_training_approved=False,
        public_release_authorized=False,
        registration_preflight_and_backup_required=True,
        database_writes=0,
    )


def load_canonical(root, prefix, pin):
    from materials_aps_catalogue_proposal import checked

    require(
        isinstance(pin, str)
        and len(pin) == 64
        and all(c in "0123456789abcdef" for c in pin),
        "artifact_pin",
    )
    value = json.loads(checked(root, Path("reports") / (prefix + pin + ".json")))
    require(digest(value) == pin, "artifact_changed")
    return value


def load_raw_receipt(root, reference):
    from materials_aps_catalogue_proposal import checked

    path = Path(reference["report_path"])
    require(path.is_relative_to(root / "reports"), "receipt_path_outside_root")
    raw = checked(root, path.relative_to(root))
    require(
        hashlib.sha256(raw).hexdigest() == reference["bytes_sha256"],
        "metadata_receipt_changed",
    )
    return json.loads(raw)


def prepare(
    root, proposal_report_sha256, witness_sha256, *, author, decisions, reviewed_at
):
    from materials_aps_catalogue_proposal import checked, source_metadata, project

    root = Path(root).resolve(strict=True)
    receipt = load_canonical(
        root, "aps-real-catalogue-proposal-", proposal_report_sha256
    )
    proposal = receipt["proposal"]
    require(digest(proposal) == receipt["proposal_sha256"], "proposal_changed")
    # Reconstruct this exact proposal from its retained source graph/metadata.
    # This is catalogue identity review; it does not refresh NER admission or
    # substitute for the canonical writer's independent fresh source replay.
    stage_pin = proposal["source"]["staging_sha256"]
    stage = json.loads(
        checked(root, Path("imports/canonical-staging") / (stage_pin + ".json"))
    )
    require(digest(stage) == stage_pin, "staging_changed")
    verified = dict(
        staging=stage,
        staging_sha256=stage_pin,
        rows=[dict(native=n) for n in stage["rows"]],
    )
    metadata, source = source_metadata(root, verified)
    observation_pin = proposal["catalogue_observation_sha256"]
    observation = load_canonical(
        root, "catalogue-readonly-observation-", observation_pin
    )
    reconstructed = project(verified, metadata, source, observation, observation_pin)
    require(
        reconstructed == {k: v for k, v in proposal.items() if k != "source_verifier"},
        "retained_proposal_replay_mismatch",
    )
    witness = load_canonical(root, "catalogue-lifecycle-witness-", witness_sha256)
    api = load_raw_receipt(root, witness["crossref_api_observation"])
    page = load_raw_receipt(root, witness["crossmark_status_observation"])
    return assess(
        proposal,
        witness,
        api,
        page,
        proposal_report_sha256=proposal_report_sha256,
        witness_sha256=witness_sha256,
        author=author,
        decisions=decisions,
        reviewed_at=reviewed_at,
    )


def registration_plan(proposal, assessment, expected_assessment_sha256):
    """Bounded rows from an authored assessment, still not permission to commit."""
    require(
        digest(assessment) == expected_assessment_sha256
        and assessment["schema"] == VERSION
        and assessment["proposal_sha256"] == digest(proposal)
        and assessment["decisions"] == DECISIONS,
        "assessment_proposal_mismatch",
    )
    rows = deepcopy(proposal["proposed_rows"])
    artifact_id = str(uuid5(NAMESPACE_URL, VERSION + ":" + expected_assessment_sha256))
    body = deepcopy(assessment)
    raw = json.dumps(
        body, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()
    reference = dict(
        policy=VERSION,
        artifact_id=artifact_id,
        record_sha256=expected_assessment_sha256,
        author=assessment["author"],
        scope=SCOPE,
    )
    work = rows["works"][0]
    work["publication_status"] = assessment["lifecycle"]["assessed_status"]
    work["identity_metadata"].update(
        identity_review_status="accepted_exact_source_doi",
        lifecycle_assessment="publisher_registered_current_at_capture",
        lifecycle_source_captured_at=assessment["lifecycle"]["source_captured_at"],
        catalogue_assessment=reference,
    )
    rows["paper_work_map"][0]["review_status"] = "accepted"
    manifest = dict(
        schema="aps-catalogue-registration-manifest/1",
        original_proposal_sha256=digest(proposal),
        assessment_sha256=expected_assessment_sha256,
        source=proposal["source"],
        source_sample_assignments=assessment["sample_assignments"],
        scientific_acceptance=False,
    )
    snapshot = rows["source_snapshots"][0]
    pin = digest(manifest)
    snapshot.update(
        id=str(uuid5(NAMESPACE_URL, VERSION + ":snapshot:" + pin)),
        dataset_version="aps-catalogue-" + pin[:16],
        manifest_sha256=pin,
        metadata=dict(
            registration_manifest=manifest,
            catalogue_assessment=reference,
            scientific_acceptance=False,
            public_release=False,
        ),
    )
    rows["evidence_artifacts"] = [
        dict(
            id=artifact_id,
            kind="review",
            schema_version=VERSION,
            source="ai_assisted_catalogue_administration",
            source_version=None,
            record_sha256=expected_assessment_sha256,
            bytes_sha256=hashlib.sha256(raw).hexdigest(),
            hash_status="verified",
            access="restricted",
            uri="aps-catalogue-assessment:" + expected_assessment_sha256,
            metadata=body,
        )
    ]
    return dict(
        schema="aps-catalogue-registration-plan/1",
        source_proposal=deepcopy(proposal),
        source=proposal["source"],
        existing_paper_anchor=deepcopy(proposal["existing_paper_anchor"]),
        observed_target=deepcopy(proposal["observed_target"]),
        assessment=body,
        assessment_sha256=expected_assessment_sha256,
        source_sample_assignments=assessment["sample_assignments"],
        rows=rows,
        scientific_acceptance=False,
        published=False,
    )
