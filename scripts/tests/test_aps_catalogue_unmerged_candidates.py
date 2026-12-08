"""Explicit pending catalogue context and owned PostgreSQL conflict boundaries."""
from copy import deepcopy
from datetime import datetime, timezone
from itertools import count
from pathlib import Path
import sys
import json
from uuid import uuid4

import pytest

SITE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SITE / p) for p in ("scripts", "api", "ingestion")]
import materials_aps_catalogue_proposal as proposal
import materials_aps_catalogue_review as review
import materials_aps_catalogue_registration as registration
import materials_aps_native_intake as intake
import aps_ner_native_worker as native_worker
import aps_ner_vps_admin_worker as admin_worker
from services.source_registry import provenance_sha256 as digest
from test_materials_aps_catalogue_proposal import inputs as inputs, native as native
from test_materials_aps_catalogue_registration import assessment_inputs, seed_paper, backup_database
from test_materials_aps_ner_canonical import isolated as isolated, run_case
from test_aps_native_intake import complete_verified, build


_OWNED_ARXIV_IDS = count(61000)


def candidate_data(inputs, *, declared=True):
    verified, metadata, source, observation = deepcopy(inputs)
    if not declared:
        metadata["identifiers"].pop("arxiv", None)
        source.update(arxiv_id=None, provider_arxiv_literal=None, provider_revision=None,
                      metadata_data_sha256=digest(metadata))
    observation["source_relation"].update({k: source[k] for k in (
        "doi", "arxiv_id", "provider_arxiv_literal", "provider_revision", "metadata_sha256",
        "manifest_sha256", "staging_sha256", "original_capture_id", "bag_sha256",
    )})
    arxiv = source["arxiv_id"] or "2601.04712"
    observation["papers"].append(dict(id="arxiv:" + arxiv, source="arxiv", id_scheme="arxiv",
        external_id=arxiv, doi=None if declared else source["doi"], paper_status="published", row_sha256="f" * 64))
    observation["papers"].sort(key=lambda p: p["id"])
    return verified, metadata, source, observation


def project(data):
    return proposal.project(*data, digest(data[-1]), retain_unmerged_candidates=True)


def assessment_for(value, inputs):
    _, witness, api, page, arguments = assessment_inputs(inputs)
    old, doi = api["doi"], value["source"]["doi"]
    api["doi"] = page["doi"] = witness["doi"] = doi
    api["records"][0]["metadata_projection"]["DOI"] = doi
    record = page["records"][0]
    record["url"] = record["url"].replace(old, doi)
    record["visible_text_preview"] = record["visible_text_preview"].replace(old, doi)
    arguments["witness_sha256"] = digest(witness)
    assessed = review.assess(value, witness, api, page, **arguments)
    return assessed, review.registration_plan(value, assessed, digest(assessed))


@pytest.mark.parametrize("declared", [True, False], ids=["provider-declared-arxiv", "doi-only-provider"])
def test_explicit_pending_proposal_retains_complete_unmerged_observation(inputs, declared):
    data = candidate_data(inputs, declared=declared)
    before = deepcopy(data)
    value = project(data)
    assert data == before
    context = review.proposal_candidate_context(value)
    assert context["full_observation"] == data[-1]
    assert context["observation_sha256"] == digest(data[-1])
    assert context["unmerged_paper_candidates"] == [data[-1]["papers"][1]]
    assert value["source"]["provider_arxiv_literal"] == ("arXiv:2505.22274" if declared else None)
    legacy = proposal.project(*inputs, digest(inputs[-1]))
    assert value["proposed_rows"]["works"][0]["id"] == legacy["proposed_rows"]["works"][0]["id"]
    assert value["proposed_rows"]["materials"][0]["id"] == legacy["proposed_rows"]["materials"][0]["id"]
    assert value["proposed_rows"]["works"][0]["canonical_arxiv_id"] is None
    assert len(value["proposed_rows"]["paper_work_map"]) == 1
    assert value["proposed_rows"]["paper_work_map"][0]["paper_id"].startswith("aps:")
    assert value["scientific_acceptance"] is value["published"] is value["usable_for_canonical_writer"] is False
    assessed, plan = assessment_for(value, inputs)
    assert assessed["schema"] == review.ASSESSMENT_CANDIDATES_VERSION
    assert assessed["unmerged_candidate_context"] == plan["unmerged_candidate_context"] == context
    assert review.plan_candidate_context(plan) == context
    assert plan["rows"]["works"][0]["canonical_arxiv_id"] is None
    assert assessed["cross_source_work_merge_accepted"] is assessed["scientific_acceptance"] is False
    assert all(x["physical_specimen_identity"] == "unresolved" for x in assessed["sample_assignments"])


def test_legacy_protocol_still_rejects_multiple_papers(inputs):
    data = candidate_data(inputs)
    with pytest.raises(ValueError, match="one_existing_aps_paper_required"):
        proposal.project(*data, digest(data[-1]))


def test_v2_plan_requires_explicit_pinned_transport_and_paired_source_context(inputs, tmp_path):
    import aps_ner_native_transport as transport
    value=project(candidate_data(inputs)); _,plan=assessment_for(value,inputs)
    root=tmp_path.resolve();(root/"reports").mkdir();pin=digest(plan)
    path=root/"reports"/("aps-catalogue-registration-plan-"+pin+".json")
    path.write_text(json.dumps(plan))
    assert transport.selected_plan(root,pin)[1]==plan
    with pytest.raises(ValueError,match="mainline_context_and_explicit_plan_required"):
        transport.worker("verify",catalogue_plan_sha256=pin)
    plan["published"]=True;path.write_text(json.dumps(plan))
    with pytest.raises(ValueError,match="explicit_plan_changed"):
        transport.selected_plan(root,pin)


def test_v2_native_capsule_preserves_source_scope_without_granting_catalogue_merge(inputs, tmp_path):
    import materials_aps_source_capsule as capsules
    verified,metadata,source,observation=candidate_data(inputs)
    verified,raw=complete_verified(verified,source["manifest_sha256"],tmp_path)
    source["staging_sha256"]=verified["staging_sha256"]
    observation["source_relation"]["staging_sha256"]=source["staging_sha256"]
    value=project((verified,metadata,source,observation));_,plan=assessment_for(value,inputs)
    capsule=build(verified,plan,raw)
    checked=capsules.validate(capsule,digest(capsule),plan,datetime.now(timezone.utc))
    assert len(checked["rows"])==1 and checked["rows"][0]["native"]["doi"]==source["doi"]
    assert plan["rows"]["works"][0]["canonical_arxiv_id"] is None


def test_candidate_worker_error_keeps_only_bounded_finite_reason_without_credentials():
    assert native_worker.held_result(ValueError("aps_catalogue_review_candidate_rows_or_matching_set_changed"))["reason"] == "aps_catalogue_review_candidate_rows_or_matching_set_changed"
    assert native_worker.held_result(ValueError("aps_catalogue_review_password=private"))["reason"] is None


@pytest.mark.parametrize("case", ["duplicate", "unsorted", "no_aps_anchor", "wrong_capture", "wrong_bag",
    "bad_row_pin", "negative_status", "unrelated", "doi_conflict", "existing_map", "existing_work",
    "existing_material", "metadata_provider_filled", "source_provider_filled", "expanded_count"])
def test_candidate_protocol_rejects_identity_conflicts_and_filled_provider_fields(inputs, case):
    data = candidate_data(inputs)
    _, metadata, source, observation = data
    extra = observation["papers"][1]
    if case == "duplicate": observation["papers"].append(deepcopy(extra))
    elif case == "unsorted": observation["papers"].reverse()
    elif case == "no_aps_anchor": observation["papers"] = [extra]
    elif case == "wrong_capture": observation["source_relation"]["original_capture_id"] = "1" * 64
    elif case == "wrong_bag": observation["source_relation"]["bag_sha256"] = "1" * 64
    elif case == "bad_row_pin": extra["row_sha256"] = "not-a-pin"
    elif case == "negative_status": extra["paper_status"] = "withdrawn"
    elif case == "unrelated": extra.update(id="arxiv:2601.99999", external_id="2601.99999")
    elif case == "doi_conflict": extra["doi"] = "10.1103/conflicting-doi"
    elif case == "existing_map": observation["paper_work_maps"] = [dict(paper_id=extra["id"])]
    elif case == "existing_work": observation["work_candidates"] = [dict(id=str(uuid4()))]
    elif case == "existing_material": observation["source_linked_material_candidates"] = [dict(material_id="existing")]
    elif case == "metadata_provider_filled":
        metadata["identifiers"]["arxiv"] = "arXiv:2601.99999"; source["metadata_data_sha256"] = digest(metadata)
    elif case == "source_provider_filled":
        source["provider_arxiv_literal"] = None
    elif case == "expanded_count":
        observation["papers"] += [dict(extra, id="arxiv:2601." + str(10000+i), external_id="2601." + str(10000+i), doi=source["doi"]) for i in range(10)]
        observation["papers"].sort(key=lambda p:p["id"])
    with pytest.raises(ValueError): project(data)


@pytest.mark.parametrize("case", ["top_context", "work_context", "map_to_arxiv", "graft_legacy", "assessment_context", "plan_context"])
def test_context_cannot_be_dropped_grafted_or_replaced_through_assessment_and_plan(inputs, case):
    value = project(candidate_data(inputs))
    assessed, plan = assessment_for(value, inputs)
    if case == "top_context": value["unmerged_candidate_context"]["unmerged_paper_candidates"] = []
    elif case == "work_context": del value["proposed_rows"]["works"][0]["identity_metadata"]["unmerged_candidate_context"]
    elif case == "map_to_arxiv": value["proposed_rows"]["paper_work_map"][0]["paper_id"] = "arxiv:2505.22274"
    elif case == "graft_legacy": value["schema"] = proposal.VERSION
    elif case == "assessment_context": assessed["unmerged_candidate_context"]["cross_source_merge_accepted"] = True
    else:
        plan["unmerged_candidate_context"]["unmerged_paper_candidates"] = []
        with pytest.raises(ValueError): review.plan_candidate_context(plan)
        return
    with pytest.raises((ValueError, KeyError)):
        review.registration_plan(value, assessed, digest(assessed))


async def seed_candidates(factory, inputs, tmp_path, *, declared=True):
    import sqlalchemy as sa
    from models.db import Base
    verified, legacy, _ = await seed_paper(factory, inputs)
    metadata = deepcopy(inputs[1]); source = deepcopy(legacy["source"])
    metadata["identifiers"]["doi"] = source["doi"]
    # The capability-owned module schema deliberately survives each case.
    # Give each synthetic paper its own capture and candidate, as production
    # captures require; keep immutable conflicts between real rows enforced.
    native = verified["rows"][0]["native"]
    native["capture_id"] = digest(["owned-candidate-capture", source["doi"]])
    native["bag_sha256"] = digest(["owned-candidate-bag", source["doi"]])
    source.update(original_capture_id=native["capture_id"], bag_sha256=native["bag_sha256"])
    arxiv = "2601." + str(next(_OWNED_ARXIV_IDS))
    if declared:
        metadata["identifiers"]["arxiv"] = "arXiv:" + arxiv
        source.update(arxiv_id=arxiv, provider_arxiv_literal="arXiv:" + arxiv, provider_revision=None)
    else:
        metadata["identifiers"].pop("arxiv", None)
        source.update(arxiv_id=None, provider_arxiv_literal=None, provider_revision=None)
    source["metadata_data_sha256"] = digest(metadata)
    verified, raw = complete_verified(verified, source["manifest_sha256"], tmp_path)
    source["staging_sha256"] = verified["staging_sha256"]
    async with factory() as db, db.begin():
        table = Base.metadata.tables["papers"]
        await db.execute(sa.insert(table).values(id="arxiv:"+arxiv, source="arxiv", id_scheme="arxiv",
            external_id=arxiv, doi=None if declared else source["doi"], title="Separate unmerged catalogue paper",
            authors=[], abstract="Synthetic owned candidate context", status="published"))
        papers = (await db.execute(sa.select(table).where(table.c.id.in_(["aps:"+source["doi"], "arxiv:"+arxiv])).order_by(table.c.id))).mappings().all()
        observed = [dict(id=x["id"], source=x["source"], id_scheme=x["id_scheme"], external_id=x["external_id"],
            doi=x["doi"], paper_status=x["status"], row_sha256=digest(dict(x))) for x in papers]
        target = await registration.target_identity(db)
    observation = dict(schema="aps-catalogue-readonly-observation/1", observed_at=datetime.now(timezone.utc).isoformat(),
        source_relation={k:source[k] for k in ("doi","arxiv_id","provider_arxiv_literal","provider_revision","metadata_sha256",
            "manifest_sha256","staging_sha256","original_capture_id","bag_sha256")}, fingerprint=target, papers=observed,
        paper_work_maps=[],work_candidates=[],source_linked_material_candidates=[],read_only_transaction_verified=True,
        database_writes=0,identity_or_material_assignments_applied=False)
    value=project((verified,metadata,source,observation)); _,plan=assessment_for(value,inputs)
    return verified, plan, raw


@pytest.mark.parametrize("declared", [True, False])
def test_owned_postgres_v2_pending_commit_replay_preserves_both_papers_and_unmerged_identity(isolated, inputs, tmp_path, declared):
    import sqlalchemy as sa
    from models.db import Base
    async def scenario(factory):
        verified,plan,raw=await seed_candidates(factory,inputs,tmp_path,declared=declared)
        backup=backup_database(isolated,tmp_path,plan["observed_target"])
        receipts=[]
        async with factory() as db,db.begin():
            await db.execute(sa.text("SET TRANSACTION READ ONLY"))
            result=await admin_worker.preflight(db,plan,digest(plan),plan["observed_target"])
            assert result["unmerged_paper_ids"]==[plan["unmerged_candidate_context"]["unmerged_paper_candidates"][0]["id"]]
        for _ in range(2):
            capsule=build(verified,plan,raw)
            async with factory() as db,db.begin():
                receipts.append(await intake.apply(db,plan,digest(plan),capsule,digest(capsule),plan["observed_target"],
                    dry_run=False,backup_root=tmp_path,backup=backup))
        assert receipts[0]["catalogue_inserted"]==5 and receipts[1]["catalogue_inserted"]==receipts[1]["native_inserted"]==receipts[1]["registry_inserted"]==0
        assert receipts[0]["readback"]==receipts[1]["readback"]
        assert len(receipts[0]["readback"]["papers"])==2
        async with factory() as db,db.begin():
            await db.execute(sa.text("SET TRANSACTION READ ONLY"))
            await review.verify_candidate_context(db,plan)
            actual=await intake.readback_rows(db,receipts[0]["readback"])
            assert digest(actual)==receipts[0]["readback_sha256"]
            maps=(await db.execute(sa.select(Base.metadata.tables["paper_work_map"]).where(
                Base.metadata.tables["paper_work_map"].c.paper_id == plan["existing_paper_anchor"]["id"]))).mappings().all()
            assert len(maps)==1 and maps[0]["paper_id"]==plan["existing_paper_anchor"]["id"]
        assert all(x["validity_status"]=="pending" for x in actual["material_claims"])
        assert actual["works"][0]["canonical_arxiv_id"] is None
    run_case(isolated,scenario)


@pytest.mark.parametrize("case", ["extra_row_changed", "new_matching_paper", "extra_work_map", "extra_local_hold"])
def test_owned_postgres_candidate_conflicts_and_negative_lifecycle_block_before_registration(isolated, inputs, tmp_path, monkeypatch, case):
    import sqlalchemy as sa
    from models.db import Base
    async def scenario(factory):
        _,plan,_=await seed_candidates(factory,inputs,tmp_path)
        extra=plan["unmerged_candidate_context"]["unmerged_paper_candidates"][0]["id"]
        if case=="extra_local_hold":
            import services.source_lifecycle as lifecycle
            from services.source_lifecycle_status import overlay_source_lifecycle
            original=lifecycle.resolve_paper_lifecycle
            async def held(db,ids):
                statuses=await original(db,ids);statuses[extra]=overlay_source_lifecycle("published","d"*64);return statuses
            monkeypatch.setattr(lifecycle,"resolve_paper_lifecycle",held)
        else:
            async with factory() as db,db.begin():
                if case=="extra_row_changed":
                    await db.execute(sa.update(Base.metadata.tables["papers"]).where(Base.metadata.tables["papers"].c.id==extra).values(title="Changed candidate"))
                elif case=="new_matching_paper":
                    await db.execute(sa.insert(Base.metadata.tables["papers"]).values(id="arxiv:2601.99999",source="arxiv",id_scheme="arxiv",external_id="2601.99999",doi=plan["source"]["doi"],title="New competing paper",authors=[],abstract="Synthetic",status="published"))
                else:
                    work=uuid4();await db.execute(sa.insert(Base.metadata.tables["works"]).values(id=work,canonical_title="Separately linked work",publication_status="active"))
                    await db.execute(sa.insert(Base.metadata.tables["paper_work_map"]).values(paper_id=extra,work_id=work,relation_type="published_version",match_method="exact_doi",review_status="accepted"))
        async with factory() as db,db.begin():
            await db.execute(sa.text("SET TRANSACTION READ ONLY"))
            with pytest.raises(ValueError,match="aps_catalogue_review_candidate_|aps_catalogue_review_additional_candidate_"):
                await admin_worker.preflight(db,plan,digest(plan),plan["observed_target"])
        async with factory() as db:
            assert (await db.execute(sa.select(sa.func.count()).select_from(Base.metadata.tables["materials"]).where(
                Base.metadata.tables["materials"].c.id.in_([m["id"] for m in plan["rows"]["materials"]])))).scalar_one()==0
    run_case(isolated,scenario)


def test_owned_worker_rechecks_extra_candidate_in_new_session_after_commit(isolated, inputs, tmp_path, monkeypatch):
    import sqlalchemy as sa
    from models.db import Base
    async def scenario(factory):
        async with factory() as db,db.begin():
            await db.execute(sa.text("CREATE TABLE IF NOT EXISTS alembic_version (version_num varchar(32) PRIMARY KEY)"))
            await db.execute(sa.text("INSERT INTO alembic_version VALUES ('0119_materials_figure_source') ON CONFLICT DO NOTHING"))
        verified,plan,raw=await seed_candidates(factory,inputs,tmp_path)
        backup=backup_database(isolated,tmp_path,plan["observed_target"])
        extra=plan["unmerged_candidate_context"]["unmerged_paper_candidates"][0]["id"]
        original=review.verify_candidate_context
        async def change_before_new_session_check(db,p,*,for_update=False):
            assert native_worker.COMMITTED is True
            async with factory() as changed,changed.begin():
                await changed.execute(sa.update(Base.metadata.tables["papers"]).where(Base.metadata.tables["papers"].c.id==extra).values(title="Changed after commit"))
            return await original(db,p,for_update=for_update)
        monkeypatch.setattr(review,"verify_candidate_context",change_before_new_session_check)
        capsule=build(verified,plan,raw)
        request=dict(mode="write-pending",catalogue_plan=plan,catalogue_plan_sha256=digest(plan),source_capsule=capsule,
            source_capsule_sha256=digest(capsule),target=plan["observed_target"],backup=backup)
        with pytest.raises(ValueError,match="candidate_rows_or_matching_set_changed") as error:
            await native_worker.execute(factory,request,backup_root=tmp_path)
        outcome=native_worker.held_result(error.value)
        assert native_worker.COMMITTED is True and outcome["acknowledged_commit"] is True
        assert outcome["database_outcome"]=="unknown_requires_readback" and outcome["automatic_retry_allowed"] is False
    run_case(isolated,scenario)
