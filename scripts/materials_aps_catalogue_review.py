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
import re
from uuid import NAMESPACE_URL, uuid5

from services.source_registry import provenance_sha256 as digest

VERSION = "aps-catalogue-assessment/1"
PROPOSAL_VERSION = "aps-source-catalogue-proposal/1"
PROPOSAL_CANDIDATES_VERSION = "aps-source-catalogue-proposal/2"
CANDIDATES_VERSION = "aps-unmerged-catalogue-candidates/1"
ASSESSMENT_CANDIDATES_VERSION = "aps-catalogue-assessment/2"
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


def candidate_context(source, observation, observation_sha256):
    """Keep the full observation; select only the exact APS source anchor.

    Other papers remain unmerged catalogue candidates. Neither a DOI match nor
    a provider-declared arXiv relation grants a cross-source work assignment.
    """
    require(digest(observation) == observation_sha256, "candidate_observation_changed")
    require(
        observation["schema"] == "aps-catalogue-readonly-observation/1"
        and observation["read_only_transaction_verified"] is True
        and observation["database_writes"] == 0
        and observation["identity_or_material_assignments_applied"] is False
        and not observation["paper_work_maps"]
        and not observation["work_candidates"]
        and not observation["source_linked_material_candidates"],
        "unlinked_readonly_candidate_context_required",
    )
    doi = source["doi"]
    require(re.fullmatch(r"10\.1103/[^\s\\]+", doi) and doi == doi.lower(), "candidate_aps_doi")
    for key in ("metadata_sha256", "manifest_sha256", "staging_sha256", "original_capture_id", "bag_sha256"):
        require(re.fullmatch(r"[a-f0-9]{64}", source[key]) is not None, "candidate_source_pin")
    require(
        all(observation["source_relation"].get(k) == source[k] for k in (
            "doi", "arxiv_id", "provider_arxiv_literal", "provider_revision",
            "metadata_sha256", "manifest_sha256", "staging_sha256", "original_capture_id", "bag_sha256",
        )),
        "candidate_source_capture_changed",
    )
    literal = source["provider_arxiv_literal"]
    if literal is None:
        require(source["arxiv_id"] is None and source["provider_revision"] is None,
                "absent_provider_identity_changed")
    else:
        require(isinstance(literal, str), "candidate_provider_literal")
        match = re.fullmatch(r"(\d{4}\.\d{4,5}|[a-z.-]+/\d{7})(v[1-9]\d*)?", literal.removeprefix("arXiv:"))
        require(match is not None and match[1] == source["arxiv_id"]
                and match[2] == source["provider_revision"], "candidate_provider_identity_changed")
    fingerprint = observation["fingerprint"]
    require(set(fingerprint) == {"identity_sha256", "schema_sha256"}
            and all(re.fullmatch(r"[a-f0-9]{64}", x) for x in fingerprint.values()),
            "candidate_target_pin")
    papers = observation["papers"]
    require(isinstance(papers, list) and 0 < len(papers) <= 10
            and len({p["id"] for p in papers}) == len(papers)
            and papers == sorted(papers, key=lambda p: p["id"]), "bounded_unique_candidate_papers")
    fields = {"id", "row_sha256", "source", "id_scheme", "external_id", "doi", "paper_status"}
    require(all(set(p) == fields and re.fullmatch(r"[a-f0-9]{64}", p["row_sha256"])
                and p["paper_status"] == "published" for p in papers), "candidate_paper_fields_changed")
    anchors = [p for p in papers if p["id"] == "aps:" + doi]
    require(len(anchors) == 1, "one_exact_aps_candidate_anchor_required")
    anchor = anchors[0]
    require(anchor["source"] == "aps" and anchor["id_scheme"] == "doi"
            and isinstance(anchor["doi"], str) and anchor["doi"].lower() == doi
            and (anchor["external_id"] is None or anchor["external_id"].lower() == doi),
            "candidate_aps_anchor_changed")
    extras = []
    for paper in papers:
        if paper["id"] == anchor["id"]:
            continue
        arxiv = paper["external_id"]
        require(paper["source"] == "arxiv" and paper["id_scheme"] == "arxiv"
                and isinstance(arxiv, str)
                and re.fullmatch(r"\d{4}\.\d{4,5}|[a-z.-]+/\d{7}", arxiv)
                and paper["id"] == "arxiv:" + arxiv, "additional_candidate_identity_changed")
        require(paper["doi"] is None or (isinstance(paper["doi"], str) and paper["doi"].lower() == doi),
                "additional_candidate_doi_conflict")
        require((isinstance(paper["doi"], str) and paper["doi"].lower() == doi)
                or (source["arxiv_id"] is not None and arxiv == source["arxiv_id"]),
                "unrelated_additional_candidate")
        extras.append(deepcopy(paper))
    return dict(
        schema=CANDIDATES_VERSION, source_sha256=digest(source),
        observation_sha256=observation_sha256, full_observation=deepcopy(observation),
        observed_target=deepcopy(fingerprint),
        exact_aps_anchor=dict(id=anchor["id"], row_sha256=anchor["row_sha256"]),
        unmerged_paper_candidates=extras, cross_source_merge_accepted=False,
        provider_identity_modified=False, scientific_acceptance=False,
    )



PROPOSAL_RELATED_VERSION = "aps-source-catalogue-proposal/3"
CANDIDATES_RELATED_VERSION = "aps-unmerged-catalogue-candidates/2"
ASSESSMENT_RELATED_VERSION = "aps-catalogue-assessment/3"


def related_candidate_context(source, observation, observation_sha256,
                              related_observation, related_observation_sha256):
    """Retain one observed APS-to-candidate pointer without accepting identity."""
    context = candidate_context(source, observation, observation_sha256)
    require(isinstance(related_observation, dict)
            and digest(related_observation) == related_observation_sha256,
            "related_observation_changed")
    value = related_observation
    false_fields = {
        "credentials_exported", "cross_source_identity_accepted", "existing_links_modified",
        "identity_or_material_assignments_applied", "published", "scientific_acceptance",
        "source_kind_approval", "source_verification_refreshed", "target_designated_for_import",
        "related_target_rows_fetched",
    }
    fields = false_fields | {
        "base_observation_sha256", "database_writes", "fingerprint", "observed_at",
        "paper_work_maps", "papers", "probe_source_sha256", "provider_calls",
        "read_only_transaction_verified", "related_paper_ids_observed", "schema",
        "source_linked_material_candidates", "source_plan_sha256", "source_relation",
        "work_candidates",
    }
    require(set(value) == fields
            and value["schema"] == "aps-catalogue-related-readonly-observation/1"
            and all(value[k] is False for k in false_fields)
            and value["read_only_transaction_verified"] is True
            and value["related_paper_ids_observed"] is True
            and type(value["database_writes"]) is int and value["database_writes"] == 0
            and type(value["provider_calls"]) is int and value["provider_calls"] == 0
            and value["base_observation_sha256"] == observation_sha256
            and value["fingerprint"] == context["observed_target"]
            and value["source_relation"] == observation["source_relation"]
            and value["source_relation"].get("identity_accepted", False) is False
            and not value["paper_work_maps"] and not value["work_candidates"]
            and not value["source_linked_material_candidates"],
            "related_readonly_context_required")
    require(all(isinstance(value[k], str) and re.fullmatch(r"[a-f0-9]{64}", value[k])
                for k in ("source_plan_sha256", "probe_source_sha256")),
            "related_observation_source_pin")
    require(instant(value["observed_at"]) >= instant(observation["observed_at"]),
            "related_observation_predates_base")
    papers = value["papers"]
    require(isinstance(papers, list) and len(papers) == len(observation["papers"])
            and all(isinstance(p, dict) and "related_paper_id" in p for p in papers)
            and [{k: v for k, v in p.items() if k != "related_paper_id"} for p in papers]
            == observation["papers"], "related_whole_paper_set_changed")
    anchor = context["exact_aps_anchor"]["id"]
    extras = {p["id"] for p in context["unmerged_paper_candidates"]}
    # This protocol preserves only the bounded shape actually observed.
    # It neither traverses arbitrary pointers nor accepts a cross-source work map.
    require(any(p["id"] == anchor and isinstance(p["related_paper_id"], str)
                and p["related_paper_id"] in extras for p in papers)
            and all(p["related_paper_id"] is None for p in papers if p["id"] != anchor),
            "related_single_anchor_pointer_required")
    context.update(
        schema=CANDIDATES_RELATED_VERSION,
        full_related_observation=deepcopy(value),
        related_observation_sha256=related_observation_sha256,
        retained_paper_links=[
            dict(paper_id=p["id"], related_paper_id=p["related_paper_id"],
                 row_sha256=p["row_sha256"]) for p in papers
        ],
        existing_links_modified=False,
        related_links_are_metadata_only=True,
    )
    return context


def context_protocol_version(context):
    if context is None:
        return "1"
    if context["schema"] == CANDIDATES_VERSION:
        return "2"
    require(context["schema"] == CANDIDATES_RELATED_VERSION, "candidate_protocol_version")
    return "3"


def assessment_version(context):
    return "aps-catalogue-assessment/" + context_protocol_version(context)


def proposal_candidate_context(proposal):
    """Reject context grafts and preserve exact bindings through assessment."""
    context = proposal.get("unmerged_candidate_context")
    works = proposal["proposed_rows"]["works"]
    if proposal["schema"] == PROPOSAL_VERSION:
        require(context is None and "unmerged_candidate_context" not in proposal
                and "unmerged_candidate_context" not in proposal.get("source_manifest", {})
                and all("unmerged_candidate_context" not in w.get("identity_metadata", {}) for w in works),
                "legacy_candidate_context_graft")
        return None
    require(proposal["schema"] in {PROPOSAL_CANDIDATES_VERSION, PROPOSAL_RELATED_VERSION} and isinstance(context, dict),
            "explicit_candidate_protocol_required")
    manifest = proposal["source_manifest"]
    expected_context = (
        related_candidate_context(proposal["source"], context["full_observation"],
                                  proposal["catalogue_observation_sha256"],
                                  context["full_related_observation"], context["related_observation_sha256"])
        if proposal["schema"] == PROPOSAL_RELATED_VERSION else
        candidate_context(proposal["source"], context["full_observation"], proposal["catalogue_observation_sha256"])
    )
    require(context == expected_context, "candidate_context_changed")
    require(proposal["existing_paper_anchor"] == context["exact_aps_anchor"]
            and proposal["observed_target"] == context["observed_target"]
            and manifest["schema"] == proposal["schema"]
            and manifest["unmerged_candidate_context"] == context
            and digest(manifest) == proposal["source_manifest_sha256"]
            and len(works) == 1 and works[0]["canonical_arxiv_id"] is None
            and works[0]["identity_metadata"]["unmerged_candidate_context"] == context
            and len(proposal["proposed_rows"]["paper_work_map"]) == 1
            and proposal["proposed_rows"]["paper_work_map"][0]["paper_id"] == context["exact_aps_anchor"]["id"],
            "candidate_proposal_bindings_changed")
    return deepcopy(context)


def plan_candidate_context(plan):
    context = proposal_candidate_context(plan["source_proposal"])
    if context is None:
        require(plan["schema"] == "aps-catalogue-registration-plan/1"
                and "unmerged_candidate_context" not in plan
                and "unmerged_candidate_context" not in plan["assessment"], "legacy_plan_context_graft")
        return None
    require(plan["schema"] == "aps-catalogue-registration-plan/" + context_protocol_version(context)
            and plan["unmerged_candidate_context"] == context
            and plan["assessment"]["unmerged_candidate_context"] == context
            and plan["existing_paper_anchor"] == context["exact_aps_anchor"]
            and plan["observed_target"] == context["observed_target"], "candidate_plan_context_changed")
    return context


def paper_anchor_link_matches(plan, paper):
    """Only the explicit retained-link protocol accepts its pinned anchor pointer."""
    context = plan_candidate_context(plan)
    if context is not None and context["schema"] == CANDIDATES_RELATED_VERSION:
        expected = [item for item in context["retained_paper_links"]
                    if item["paper_id"] == plan["existing_paper_anchor"]["id"]]
        return (len(expected) == 1
                and paper["id"] == expected[0]["paper_id"]
                and digest(dict(paper)) == expected[0]["row_sha256"]
                and paper["related_paper_id"] == expected[0]["related_paper_id"])
    return paper["related_paper_id"] is None


async def verify_candidate_context(db, plan, *, for_update=False):
    """Recheck all matching papers, conflicts and unmerged links in this session."""
    context = plan_candidate_context(plan)
    if context is None:
        return None
    import sqlalchemy as sa
    from models.db import Base
    from materials_aps_ner_target import target_identity
    from services.source_registry import _json
    from services.source_lifecycle import resolve_paper_lifecycle
    from services.source_lifecycle_status import lifecycle_review_required

    require(type(for_update) is bool and db.in_transaction(), "candidate_explicit_transaction_required")
    isolation = (await db.execute(sa.text("SHOW transaction_isolation"))).scalar_one()
    readonly = (await db.execute(sa.text("SHOW transaction_read_only"))).scalar_one()
    require((for_update and isolation == "serializable")
            or (not for_update and readonly == "on" and isolation in {"serializable", "repeatable read"}),
            "candidate_consistent_transaction_required")
    require(await target_identity(db) == plan["observed_target"], "candidate_target_or_schema_changed")
    table = Base.metadata.tables["papers"]
    expected = context["full_observation"]["papers"]
    ids = [p["id"] for p in expected]
    source = plan["source"]
    terms = [sa.func.lower(table.c.doi) == source["doi"], table.c.id.in_(ids)]
    if source["arxiv_id"] is not None:
        terms.append(sa.and_(table.c.source == "arxiv", table.c.external_id == source["arxiv_id"]))
    query = sa.select(table).where(sa.or_(*terms)).order_by(table.c.id).limit(11)
    if for_update:
        query = query.with_for_update(read=True)
    rows = [dict(row) for row in (await db.execute(query)).mappings().all()]
    require([(p["id"], digest(p)) for p in rows] == [(p["id"], p["row_sha256"]) for p in expected],
            "candidate_rows_or_matching_set_changed")
    if context["schema"] == CANDIDATES_RELATED_VERSION:
        require([(p["id"], p["related_paper_id"], digest(p)) for p in rows]
                == [(p["paper_id"], p["related_paper_id"], p["row_sha256"])
                    for p in context["retained_paper_links"]], "retained_paper_links_changed")
    else:
        require(all(p["related_paper_id"] is None for p in rows), "existing_cross_source_paper_link")
    statuses = await resolve_paper_lifecycle(db, ids)
    require(all(statuses.get(i) == "published" and not lifecycle_review_required(statuses.get(i)) for i in ids),
            "candidate_local_lifecycle_hold")
    extras = [p["id"] for p in context["unmerged_paper_candidates"]]
    if extras:
        for name in ("paper_work_map", "material_claims"):
            table = Base.metadata.tables[name]
            require((await db.execute(sa.select(table.c.paper_id).where(table.c.paper_id.in_(extras)).limit(1))).first() is None,
                    "additional_candidate_gained_links:" + name)
    table = Base.metadata.tables["works"]
    terms = [sa.func.lower(table.c.canonical_doi) == source["doi"]]
    if source["arxiv_id"] is not None:
        terms.append(table.c.canonical_arxiv_id == source["arxiv_id"])
    works = (await db.execute(sa.select(table.c.id).where(sa.or_(*terms)).limit(21))).scalars().all()
    require(all(str(i) == plan["rows"]["works"][0]["id"] for i in works), "candidate_competing_work_identity")
    return dict(context_sha256=digest(context), paper_rows=_json(rows),
                unmerged_paper_ids=extras, cross_source_merge_accepted=False)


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
    context = proposal_candidate_context(proposal)
    require(
        proposal["database_writes"] == 0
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
    value = dict(
        schema=assessment_version(context),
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
    if context is not None:
        value["unmerged_candidate_context"] = deepcopy(context)
    return value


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
    related = None
    related_pin = None
    if proposal["schema"] == PROPOSAL_RELATED_VERSION:
        related_pin = proposal["unmerged_candidate_context"]["related_observation_sha256"]
        related = load_canonical(root, "catalogue-related-readonly-observation-", related_pin)
    reconstructed = project(
        verified, metadata, source, observation, observation_pin,
        retain_unmerged_candidates=proposal["schema"] in {PROPOSAL_CANDIDATES_VERSION, PROPOSAL_RELATED_VERSION},
        related_observation=related, related_observation_sha256=related_pin,
    )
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
    context = proposal_candidate_context(proposal)
    version = assessment_version(context)
    require(
        digest(assessment) == expected_assessment_sha256
        and assessment["schema"] == version
        and assessment["proposal_sha256"] == digest(proposal)
        and assessment["decisions"] == DECISIONS,
        "assessment_proposal_mismatch",
    )
    require(
        (context is None and "unmerged_candidate_context" not in assessment)
        or (context is not None and assessment.get("unmerged_candidate_context") == context),
        "assessment_candidate_context_changed",
    )
    rows = deepcopy(proposal["proposed_rows"])
    artifact_id = str(uuid5(NAMESPACE_URL, version + ":" + expected_assessment_sha256))
    body = deepcopy(assessment)
    raw = json.dumps(
        body, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()
    reference = dict(
        policy=version,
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
        schema="aps-catalogue-registration-manifest/" + context_protocol_version(context),
        original_proposal_sha256=digest(proposal),
        assessment_sha256=expected_assessment_sha256,
        source=proposal["source"],
        source_sample_assignments=assessment["sample_assignments"],
        scientific_acceptance=False,
    )
    if context is not None:
        manifest["unmerged_candidate_context"] = deepcopy(context)
    snapshot = rows["source_snapshots"][0]
    pin = digest(manifest)
    snapshot.update(
        id=str(uuid5(NAMESPACE_URL, version + ":snapshot:" + pin)),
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
            schema_version=version,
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
    value = dict(
        schema="aps-catalogue-registration-plan/" + context_protocol_version(context),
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
    if context is not None:
        value["unmerged_candidate_context"] = deepcopy(context)
    return value
