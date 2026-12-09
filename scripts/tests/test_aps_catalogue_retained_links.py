"""A retained catalogue pointer grants no cross-source identity or scientific authority."""
from copy import deepcopy
from pathlib import Path
import json
import sys
from uuid import uuid4
import pytest

SITE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SITE / p) for p in ("scripts", "api", "ingestion")]
import materials_aps_catalogue_proposal as proposal
import materials_aps_catalogue_review as review
import aps_ner_vps_admin_worker as admin_worker
import materials_aps_native_intake as intake
from services.source_registry import provenance_sha256 as digest
from test_materials_aps_catalogue_proposal import inputs as inputs, native as native
from test_aps_catalogue_unmerged_candidates import candidate_data, assessment_for, seed_candidates
from test_materials_aps_catalogue_registration import backup_database
from test_materials_aps_ner_canonical import isolated as isolated, run_case
from test_aps_native_intake import build

FALSE_FIELDS = (
    "credentials_exported", "cross_source_identity_accepted", "existing_links_modified",
    "identity_or_material_assignments_applied", "published", "scientific_acceptance",
    "source_kind_approval", "source_verification_refreshed", "target_designated_for_import",
    "related_target_rows_fetched",
)


def relation(data):
    observation = data[-1]
    papers = deepcopy(observation["papers"])
    anchor = "aps:" + data[2]["doi"]
    extra = next(p["id"] for p in papers if p["id"] != anchor)
    for p in papers:
        p["related_paper_id"] = extra if p["id"] == anchor else None
    value = dict(schema="aps-catalogue-related-readonly-observation/1",
        base_observation_sha256=digest(observation), database_writes=0,
        fingerprint=deepcopy(observation["fingerprint"]), observed_at=observation["observed_at"],
        paper_work_maps=[], papers=papers, probe_source_sha256="5"*64, provider_calls=0,
        read_only_transaction_verified=True, related_paper_ids_observed=True,
        source_linked_material_candidates=[], source_plan_sha256="6"*64,
        source_relation=deepcopy(observation["source_relation"]), work_candidates=[])
    value.update({k:False for k in FALSE_FIELDS})
    return value


def project(data, links):
    return proposal.project(*data, digest(data[-1]), retain_unmerged_candidates=True,
        related_observation=links, related_observation_sha256=digest(links))


def test_explicit_v3_retains_both_observations_and_only_the_aps_work_map(inputs):
    data=candidate_data(inputs,declared=False); links=relation(data); before=deepcopy((data,links))
    value=project(data,links); context=review.proposal_candidate_context(value)
    assert (data,links)==before
    assert value["schema"]==review.PROPOSAL_RELATED_VERSION
    assert context["full_observation"]==data[-1] and context["full_related_observation"]==links
    assert context["retained_paper_links"][0]["related_paper_id"]==links["papers"][1]["id"]
    assert context["unmerged_paper_candidates"]==[data[-1]["papers"][1]]
    assert context["cross_source_merge_accepted"] is context["existing_links_modified"] is False
    assert context["related_links_are_metadata_only"] is True
    work=value["proposed_rows"]["works"][0]
    assert work["canonical_arxiv_id"] is None and value["source"]["provider_arxiv_literal"] is None
    assert len(value["proposed_rows"]["paper_work_map"])==1
    assert value["proposed_rows"]["paper_work_map"][0]["paper_id"]==context["exact_aps_anchor"]["id"]
    old=proposal.project(*data,digest(data[-1]),retain_unmerged_candidates=True)
    assert old["schema"]==review.PROPOSAL_CANDIDATES_VERSION
    assert old["proposed_rows"]["works"][0]["id"]==work["id"]
    assert old["proposed_rows"]["materials"][0]["id"]==value["proposed_rows"]["materials"][0]["id"]
    assessed,plan=assessment_for(value,inputs)
    assert assessed["schema"]==review.ASSESSMENT_RELATED_VERSION
    assert plan["schema"]=="aps-catalogue-registration-plan/3"
    assert review.plan_candidate_context(plan)==context
    assert assessed["scientific_acceptance"] is assessed["public_release_authorized"] is False
    assert assessed["cross_source_work_merge_accepted"] is False
    assert all(x["physical_specimen_identity"]=="unresolved" for x in assessed["sample_assignments"])
    assert all(m["status"]=="pending_review" and m["records"]==[] for m in plan["rows"]["materials"])


@pytest.mark.parametrize("case", [
    "schema","base_pin","target","provider_filled","paper_removed","row_pin","related_missing",
    "outside_target","self_link","extra_outgoing","all_none","extra_map","work","material",
    "science","published","source_approved","writes","bool_writes","provider_call","target_fetched",
    "papers_reversed","source_plan_pin","predates_base","private_extra_field","nonexact_digest",
])
def test_retained_pointer_context_rejects_changed_scope_authority_and_graphs(inputs,case):
    data=candidate_data(inputs,declared=False); links=relation(data)
    if case=="schema":links["schema"]="aps-catalogue-readonly-observation/1"
    elif case=="base_pin":links["base_observation_sha256"]="0"*64
    elif case=="target":links["fingerprint"]["identity_sha256"]="0"*64
    elif case=="provider_filled":links["source_relation"]["arxiv_id"]="2601.04712"
    elif case=="paper_removed":links["papers"].pop()
    elif case=="row_pin":links["papers"][0]["row_sha256"]="0"*64
    elif case=="related_missing":del links["papers"][0]["related_paper_id"]
    elif case=="outside_target":links["papers"][0]["related_paper_id"]="arxiv:2000.99999"
    elif case=="self_link":links["papers"][0]["related_paper_id"]=links["papers"][0]["id"]
    elif case=="extra_outgoing":links["papers"][1]["related_paper_id"]=links["papers"][0]["id"]
    elif case=="all_none":links["papers"][0]["related_paper_id"]=None
    elif case=="extra_map":links["paper_work_maps"]=[dict(paper_id=links["papers"][1]["id"])]
    elif case=="work":links["work_candidates"]=[dict(id="existing")]
    elif case=="material":links["source_linked_material_candidates"]=[dict(id="existing")]
    elif case=="science":links["scientific_acceptance"]=True
    elif case=="published":links["published"]=True
    elif case=="source_approved":links["source_kind_approval"]=True
    elif case=="writes":links["database_writes"]=1
    elif case=="bool_writes":links["database_writes"]=False
    elif case=="provider_call":links["provider_calls"]=1
    elif case=="target_fetched":links["related_target_rows_fetched"]=True
    elif case=="papers_reversed":links["papers"].reverse()
    elif case=="source_plan_pin":links["source_plan_sha256"]="bad"
    elif case=="predates_base":links["observed_at"]="2020-01-01T00:00:00+00:00"
    elif case=="private_extra_field":links["private_dsn"]="synthetic-no-real-credential"
    elif case=="nonexact_digest":
        with pytest.raises(ValueError,match="related_observation_changed"):
            review.related_candidate_context(data[2],data[-1],digest(data[-1]),links,"0"*64)
        return
    with pytest.raises((ValueError,KeyError,TypeError)):
        project(data,links)


@pytest.mark.parametrize("case", ["no_opt_in","missing_pin","pin_without_report"])
def test_related_observation_requires_both_explicit_inputs_and_unmerged_opt_in(inputs,case):
    data=candidate_data(inputs,declared=False);links=relation(data)
    kwargs=dict(retain_unmerged_candidates=True,related_observation=links,related_observation_sha256=digest(links))
    if case=="no_opt_in":kwargs["retain_unmerged_candidates"]=False
    elif case=="missing_pin":kwargs["related_observation_sha256"]=None
    else:kwargs["related_observation"]=None
    with pytest.raises(ValueError,match="explicit_related_observation_policy_required"):
        proposal.project(*data,digest(data[-1]),**kwargs)


@pytest.mark.parametrize("case", ["v2_graft","drop_link","map_to_arxiv","work_arxiv","assessment_graft","plan_graft"])
def test_link_context_cannot_be_dropped_or_promoted_through_plan(inputs,case):
    data=candidate_data(inputs,declared=False);value=project(data,relation(data));assessed,plan=assessment_for(value,inputs)
    if case=="v2_graft":value["schema"]=review.PROPOSAL_CANDIDATES_VERSION
    elif case=="drop_link":value["unmerged_candidate_context"]["retained_paper_links"]=[]
    elif case=="map_to_arxiv":value["proposed_rows"]["paper_work_map"][0]["paper_id"]=value["unmerged_candidate_context"]["unmerged_paper_candidates"][0]["id"]
    elif case=="work_arxiv":value["proposed_rows"]["works"][0]["canonical_arxiv_id"]="2601.04712"
    elif case=="assessment_graft":assessed["unmerged_candidate_context"]["existing_links_modified"]=True
    else:
        plan["schema"]="aps-catalogue-registration-plan/2"
        with pytest.raises(ValueError):review.plan_candidate_context(plan)
        return
    with pytest.raises((ValueError,KeyError)):review.registration_plan(value,assessed,digest(assessed))


def test_actual_retained_fbwl_pointer_is_metadata_without_inferred_provider_or_merge():
    f=Path(__file__).parent/"fixtures/aps_related_links"
    source=json.loads((f/"source.json").read_text());base=json.loads((f/"base.json").read_text());links=json.loads((f/"related.json").read_text())
    context=review.related_candidate_context(source,base,digest(base),links,digest(links))
    assert context["retained_paper_links"]==[
        dict(paper_id="aps:10.1103/fbwl-c5x7",related_paper_id="arxiv:2601.04712",
             row_sha256="7ee7fc0da55795790c3c146eeca9c1bcc26d85e6cc1f819927b0cb7f310970d4"),
        dict(paper_id="arxiv:2601.04712",related_paper_id=None,
             row_sha256="eaf4c00a9bc5be0ef47327dcf9a965d2666aac78f7007c4b9b14636a03cffe41")]
    assert source["arxiv_id"] is source["provider_arxiv_literal"] is None
    assert context["cross_source_merge_accepted"] is context["scientific_acceptance"] is False


def test_explicit_v3_transport_still_requires_paired_source_context(inputs,tmp_path):
    import aps_ner_native_transport as transport
    data=candidate_data(inputs,declared=False);value=project(data,relation(data));_,plan=assessment_for(value,inputs)
    (tmp_path/"reports").mkdir();p=tmp_path/"reports"/("aps-catalogue-registration-plan-"+digest(plan)+".json")
    p.write_text(json.dumps(plan))
    assert transport.selected_plan(tmp_path,digest(plan))[1]==plan
    with pytest.raises(ValueError,match="mainline_context_and_explicit_plan_required"):
        transport.worker("verify",catalogue_plan_sha256=digest(plan))


async def seed_linked(factory,inputs,tmp_path):
    import sqlalchemy as sa
    from models.db import Base
    verified,oldplan,raw=await seed_candidates(factory,inputs,tmp_path,declared=False)
    source=deepcopy(oldplan["source"]);metadata=deepcopy(inputs[1]);metadata["identifiers"]["doi"]=source["doi"];metadata["identifiers"].pop("arxiv",None)
    assert digest(metadata)==source["metadata_data_sha256"]
    base=deepcopy(oldplan["unmerged_candidate_context"]["full_observation"])
    anchor=oldplan["existing_paper_anchor"]["id"];extra=base["papers"][1]["id"]
    table=Base.metadata.tables["papers"]
    async with factory() as db,db.begin():
        await db.execute(sa.update(table).where(table.c.id==anchor).values(related_paper_id=extra))
        rows=(await db.execute(sa.select(table).where(table.c.id.in_([anchor,extra])).order_by(table.c.id))).mappings().all()
        hashes={r["id"]:digest(dict(r)) for r in rows}
    for p in base["papers"]:p["row_sha256"]=hashes[p["id"]]
    data=(verified,metadata,source,base);value=project(data,relation(data));_,plan=assessment_for(value,inputs)
    return verified,plan,raw,data


def test_owned_pending_intake_replay_preserves_exact_existing_pointer_and_unmerged_extra(isolated,inputs,tmp_path):
    import sqlalchemy as sa
    from models.db import Base
    async def scenario(factory):
        verified,plan,raw,_=await seed_linked(factory,inputs,tmp_path);backup=backup_database(isolated,tmp_path,plan["observed_target"])
        async with factory() as db,db.begin():
            await db.execute(sa.text("SET TRANSACTION READ ONLY"))
            await admin_worker.preflight(db,plan,digest(plan),plan["observed_target"])
        receipts=[]
        for _ in range(2):
            capsule=build(verified,plan,raw)
            async with factory() as db,db.begin():
                receipts.append(await intake.apply(db,plan,digest(plan),capsule,digest(capsule),plan["observed_target"],
                    dry_run=False,backup_root=tmp_path,backup=backup))
        assert receipts[0]["catalogue_inserted"]==5
        assert receipts[1]["catalogue_inserted"]==receipts[1]["native_inserted"]==receipts[1]["registry_inserted"]==0
        async with factory() as db,db.begin():
            await db.execute(sa.text("SET TRANSACTION READ ONLY"))
            actual=await intake.readback_rows(db,receipts[0]["readback"])
            assert digest(actual)==receipts[0]["readback_sha256"]
            await review.verify_candidate_context(db,plan)
            papers={p["id"]:p for p in actual["papers"]};anchor=plan["existing_paper_anchor"]["id"];extra=plan["unmerged_candidate_context"]["unmerged_paper_candidates"][0]["id"]
            assert papers[anchor]["related_paper_id"]==extra and papers[extra]["related_paper_id"] is None
            table=Base.metadata.tables["paper_work_map"]
            assert (await db.execute(sa.select(table.c.paper_id).where(table.c.paper_id==extra))).first() is None
            assert actual["works"][0]["canonical_arxiv_id"] is None
            assert all(c["validity_status"]=="pending" for c in actual["material_claims"])
    run_case(isolated,scenario)


@pytest.mark.parametrize("case",["legacy_v2","link_removed","link_redirected","extra_work_map","negative_lifecycle","competing_work"])
def test_owned_existing_link_protocol_preserves_all_conflict_and_negative_guards(isolated,inputs,tmp_path,monkeypatch,case):
    import sqlalchemy as sa
    from models.db import Base
    async def scenario(factory):
        _,plan,_,data=await seed_linked(factory,inputs,tmp_path);anchor=plan["existing_paper_anchor"]["id"];extra=plan["unmerged_candidate_context"]["unmerged_paper_candidates"][0]["id"]
        if case=="legacy_v2":
            old=proposal.project(*data,digest(data[-1]),retain_unmerged_candidates=True);_,plan=assessment_for(old,inputs)
        elif case=="negative_lifecycle":
            import services.source_lifecycle as lifecycle
            original=lifecycle.resolve_paper_lifecycle
            async def held(db,ids):
                values=await original(db,ids);values[extra]="withdrawn";return values
            monkeypatch.setattr(lifecycle,"resolve_paper_lifecycle",held)
        else:
            async with factory() as db,db.begin():
                papers=Base.metadata.tables["papers"]
                if case in {"link_removed","link_redirected"}:
                    await db.execute(sa.update(papers).where(papers.c.id==anchor).values(related_paper_id=None if case=="link_removed" else anchor))
                else:
                    work=uuid4();table=Base.metadata.tables["works"]
                    await db.execute(sa.insert(table).values(id=work,canonical_title="Synthetic conflicting identity",publication_status="active",canonical_doi=plan["source"]["doi"] if case=="competing_work" else None))
                    if case=="extra_work_map":
                        await db.execute(sa.insert(Base.metadata.tables["paper_work_map"]).values(paper_id=extra,work_id=work,relation_type="published_version",match_method="exact_doi",review_status="accepted"))
        async with factory() as db,db.begin():
            await db.execute(sa.text("SET TRANSACTION READ ONLY"))
            with pytest.raises(ValueError,match="aps_catalogue_review_"):
                await admin_worker.preflight(db,plan,digest(plan),plan["observed_target"])
            table=Base.metadata.tables["materials"]
            assert (await db.execute(sa.select(table.c.id).where(table.c.id.in_([m["id"] for m in plan["rows"]["materials"]])))).first() is None
    run_case(isolated,scenario)

@pytest.mark.parametrize("case", [
    "exact", "removed", "redirected", "row_changed", "extra",
    "legacy_none", "legacy_linked", "legacy_graft",
])
def test_anchor_link_predicate_requires_pinned_v3_and_preserves_legacy_allnone(inputs,case):
    data=list(candidate_data(inputs,declared=False))
    anchor="aps:"+data[2]["doi"];extra=data[-1]["papers"][1]["id"]
    row=dict(id=anchor,related_paper_id=extra,title="Synthetic unchanged full row")
    for paper in data[-1]["papers"]:
        if paper["id"]==anchor:paper["row_sha256"]=digest(row)
    value=project(data,relation(data));_,plan=assessment_for(value,inputs)
    if case.startswith("legacy_"):
        legacy_row=dict(row,related_paper_id=None)
        for paper in data[-1]["papers"]:
            if paper["id"]==anchor:paper["row_sha256"]=digest(legacy_row)
        value=proposal.project(*data,digest(data[-1]),retain_unmerged_candidates=True)
        _,legacy_plan=assessment_for(value,inputs)
        if case=="legacy_graft":
            plan["schema"]=legacy_plan["schema"]
            with pytest.raises(ValueError):
                review.paper_anchor_link_matches(plan,row)
            return
        if case=="legacy_none":row=legacy_row
        assert review.paper_anchor_link_matches(legacy_plan,row) is (case=="legacy_none")
        return
    if case=="removed":row["related_paper_id"]=None
    elif case=="redirected":row["related_paper_id"]=anchor
    elif case=="row_changed":row["title"]="Changed since full-row observation"
    elif case=="extra":row["id"]=extra
    assert review.paper_anchor_link_matches(plan,row) is (case=="exact")
