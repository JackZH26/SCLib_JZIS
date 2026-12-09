"""Observe exact APS/provider-declared arXiv catalogue identities, read-only.

This proposes no formula equivalence, work merge, publication status, material
assignment or scientific approval. Database credentials stay in the API image.
"""

import argparse
import ast
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

SITE = Path(__file__).resolve().parents[1]
PROJECT = SITE.parent
ROOT = PROJECT / "runtime/materials-aps-ner-v1"
STAGING = "25bb8bec085bf74f3178e97012ce564252af09055f837c59f0f087713807e62f"


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def checked(path):
    if (
        path.resolve(strict=True) != path
        or not path.is_relative_to(ROOT)
        or path.stat().st_size > 32 * 1024**2
    ):
        raise ValueError("private_source_path_changed")
    return path.read_bytes()


def source_relation(staging_sha256=STAGING):
    if not isinstance(staging_sha256, str) or not re.fullmatch(
        r"[a-f0-9]{64}", staging_sha256
    ):
        raise ValueError("staging_pin_required")
    stage = json.loads(
        checked(ROOT / "imports/canonical-staging" / f"{staging_sha256}.json")
    )
    if (
        digest(stage) != staging_sha256
        or stage.get("schema") != "aps-private-canonical-staging/1"
        or stage.get("access") != "restricted"
        or stage.get("canonical_database_committed") is not False
        or stage.get("published") is not False
        or not 0 < len(stage["rows"]) <= 64
    ):
        raise ValueError("staging_changed")
    identities = {(r["doi"], r["capture_id"], r["bag_sha256"]) for r in stage["rows"]}
    if len(identities) != 1:
        raise ValueError("one_exact_aps_capture_required")
    doi, capture, bag = identities.pop()
    if not re.fullmatch(r"10\.1103/[^\s\\]+", doi) or doi != doi.lower():
        raise ValueError("aps_doi_required")
    manifest_bytes = checked(ROOT / "manifests" / f"{stage['batch_id']}.json")
    if hashlib.sha256(manifest_bytes).hexdigest() != stage["batch_id"]:
        raise ValueError("manifest_bytes_changed")
    manifest = json.loads(manifest_bytes)
    entries = [
        e
        for e in manifest["entries"]
        if (e["doi"], e["capture_id"], e["sha256"]) == (doi, capture, bag)
    ]
    if len(entries) != 1:
        raise ValueError("metadata_capture_identity_changed")
    entry = entries[0]
    raw = checked(ROOT / entry["metadata_path"])
    if hashlib.sha256(raw).hexdigest() != entry["metadata_sha256"]:
        raise ValueError("metadata_bytes_changed")
    data = json.loads(raw)["data"]
    ids = data["identifiers"]
    if ids["doi"].lower() != doi.lower():
        raise ValueError("metadata_doi_conflict")
    literal = ids.get("arxiv")
    match = None
    if literal is not None:
        if not isinstance(literal, str):
            raise ValueError("provider_arxiv_literal")
        match = re.fullmatch(
            r"(\d{4}\.\d{4,5}|[a-z.-]+/\d{7})(v[1-9]\d*)?",
            literal.removeprefix("arXiv:"),
        )
        if match is None:
            raise ValueError("provider_arxiv_literal")
    return dict(
        doi=doi.lower(),
        arxiv_id=match[1] if match else None,
        provider_arxiv_literal=literal,
        provider_revision=match[2] if match else None,
        metadata_sha256=entry["metadata_sha256"],
        manifest_sha256=stage["batch_id"],
        staging_sha256=staging_sha256,
        original_capture_id=capture,
        bag_sha256=bag,
        declaration_basis=(
            "explicit_aps_metadata_identifiers_arxiv"
            if match
            else "exact_aps_metadata_identifiers_doi"
        ),
        identity_accepted=False,
    )


def paper_identity_parameters(source):
    identifiers = ["aps:" + source["doi"]]
    if source["arxiv_id"] is not None:
        identifiers.append("arxiv:" + source["arxiv_id"])
    return dict(doi=source["doi"], ids=identifiers, arxiv=source["arxiv_id"])


def work_identity_predicate(sa, table, source, work_ids):
    # An absent arXiv identifier is not an IS NULL match against other works.
    terms = [
        table.c.id.in_(work_ids),
        sa.func.lower(table.c.canonical_doi) == source["doi"],
    ]
    if source["arxiv_id"] is not None:
        terms.append(table.c.canonical_arxiv_id == source["arxiv_id"])
    return sa.or_(*terms)


BODY = r'''
async def run():
 async with get_session_factory()() as db,db.begin():
  await db.execute(sa.text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'))
  await db.execute(sa.text("SET LOCAL statement_timeout='20s'"))
  assert (await db.execute(sa.text('SHOW transaction_read_only'))).scalar_one()=='on'
  target=await target_identity(db)
  paper_ids=(await db.execute(sa.text("SELECT id FROM papers WHERE lower(doi)=:doi OR id=ANY(:ids) OR (source='arxiv' AND external_id=:arxiv) ORDER BY id LIMIT 11"),paper_identity_parameters(source))).scalars().all()
  assert len(paper_ids)<=10
  papers=[];maps=[];work_ids=set()
  for paper_id in paper_ids:
   t=Base.metadata.tables['papers'];row=dict((await db.execute(sa.select(t).where(t.c.id==paper_id))).mappings().one())
   papers.append(dict(id=paper_id,row_sha256=digest(row),source=row['source'],id_scheme=row['id_scheme'],external_id=row['external_id'],doi=row['doi'],paper_status=row['status']))
   t=Base.metadata.tables['paper_work_map'];rows=(await db.execute(sa.select(t).where(t.c.paper_id==paper_id))).mappings().all()
   for raw in rows:
    row=dict(raw);work_ids.add(row['work_id'])
    maps.append(dict(paper_id=paper_id,work_id=str(row['work_id']),row_sha256=digest(row),relation_type=row['relation_type'],review_status=row['review_status'],match_method=row['match_method']))
  t=Base.metadata.tables['works']
  rows=(await db.execute(sa.select(t).where(work_identity_predicate(sa,t,source,work_ids)).order_by(t.c.id).limit(21))).mappings().all()
  assert len(rows)<=20
  works=[dict(id=str(x['id']),row_sha256=digest(dict(x)),canonical_doi=x['canonical_doi'],canonical_arxiv_id=x['canonical_arxiv_id'],publication_status=x['publication_status']) for x in rows]
  linked=(await db.execute(sa.text("""SELECT c.id::text AS claim_id,c.paper_id,c.material_id,c.work_id::text,c.validity_status,c.source_kind,
      m.formula,rs.id::text AS sample_id,rs.sample_label,rs.composition_context
      FROM material_claims c JOIN materials m ON m.id=c.material_id
      JOIN research_events ev ON ev.id=c.event_id JOIN material_states s ON s.id=ev.state_id
      JOIN research_samples rs ON rs.id=s.sample_id
      WHERE c.paper_id=ANY(:ids) ORDER BY c.paper_id,c.id LIMIT 65"""),dict(ids=paper_ids))).mappings().all()
  assert len(linked)<=64
  material_candidates=[]
  for raw in linked:
   row=dict(raw);t=Base.metadata.tables['materials']
   material=dict((await db.execute(sa.select(t).where(t.c.id==row['material_id']))).mappings().one())
   context=row.pop('composition_context') or {}
   row['source_sample_context']={k:context[k] for k in ['target_kind','form_raw','substrate_raw'] if k in context}
   row['source_sample_context_sha256']=digest(context);row['material_row_sha256']=digest(material)
   material_candidates.append(row)
  print(json.dumps(dict(schema='aps-catalogue-readonly-observation/1',observed_at=datetime.now(timezone.utc).isoformat(),source_relation=source,
    fingerprint=target,papers=papers,paper_work_maps=maps,work_candidates=works,source_linked_material_candidates=material_candidates,
    read_only_transaction_verified=True,identity_or_material_assignments_applied=False,database_writes=0,credentials_exported=False,target_designated_for_import=False)))
try:asyncio.run(run())
except Exception as error:
 print(json.dumps(dict(state='catalogue_observation_held',error_type=type(error).__name__,database_writes=0,credentials_exported=False)))
 raise SystemExit(2)
'''


def worker(staging_sha256=STAGING):
    if os.environ.get("SCLIB_APS_RESOURCE_ROOT") != str(ROOT):
        raise ValueError("catalogue_resource_supervisor_required")
    with (ROOT / "state/campaign/controller.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            fcntl.flock(lock, fcntl.LOCK_UN)
            raise ValueError("catalogue_parent_controller_lock_required")
    source = source_relation(staging_sha256)
    target_source = (SITE / "scripts/materials_aps_ner_target.py").read_text()
    module = ast.parse(target_source)
    function = next(
        x
        for x in module.body
        if isinstance(x, ast.AsyncFunctionDef) and x.name == "target_identity"
    )
    tables = next(
        x.value
        for x in module.body
        if isinstance(x, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "TARGET_TABLES" for t in x.targets)
    )
    # Explicit constant names, not arbitrary AST evaluation or writer imports.
    names = (
        "papers",
        "works",
        "paper_work_map",
        "source_snapshots",
        "materials",
        "evidence_artifacts",
        "research_samples",
        "sample_compositions",
        "material_states",
        "research_protocols",
        "research_events",
        "material_claims",
        "event_evidence",
        "source_revisions",
        "source_captures",
        "claim_source_occurrences",
    )
    assert isinstance(tables, ast.Tuple)
    assert ast.literal_eval(tables) == names
    helper_source = Path(__file__).read_text()
    helper_tree = ast.parse(helper_source)
    helpers = "\n".join(
        ast.get_source_segment(helper_source, node)
        for node in helper_tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name in {"paper_identity_parameters", "work_identity_predicate"}
    )
    code = (
        """import asyncio,json,os
from datetime import datetime,timezone
import sqlalchemy as sa
from models.db import Base,get_session_factory
from services.source_registry import provenance_sha256 as digest
os.nice(19)
def require(ok,message):
 if not ok:raise ValueError(message)
"""
        + "TARGET_TABLES="
        + repr(names)
        + "\nsource="
        + repr(source)
        + "\n"
        + ast.get_source_segment(target_source, function)
        + "\n"
        + helpers
        + "\n"
        + BODY
    )
    outer = """import json,os,socket,subprocess,sys
assert os.getuid()==0 and socket.gethostname().split('.')[0]=='srv1554116'
os.nice(19)
code=json.load(sys.stdin)['code']
p=subprocess.run(['docker','exec','-i','sclib-api','python','-B','-'],input=code,capture_output=True,text=True,timeout=60)
try:value=json.loads(p.stdout)
except Exception:value={'state':'catalogue_observation_held','error_type':'NonJsonResult','database_writes':0,'credentials_exported':False}
print(json.dumps(value));raise SystemExit(p.returncode)
"""
    result = subprocess.run(
        [
            "ssh",
            "-4",
            "-T",
            "-oBatchMode=yes",
            "-oStrictHostKeyChecking=yes",
            "-oConnectTimeout=10",
            "jzis-vps2",
            shlex.join(["python3", "-B", "-c", outer]),
        ],
        input=canonical({"code": code}),
        capture_output=True,
        timeout=80,
    )
    value = json.loads(result.stdout)
    value.update(
        probe_source_sha256=hashlib.sha256(code.encode()).hexdigest(),
        provider_calls=0,
        source_verification_refreshed=False,
        source_kind_approval=False,
        published=False,
    )
    if result.returncode:
        raise ValueError(
            "catalogue_observation_held:" + value.get("error_type", "unknown")
        )
    path = (
        ROOT / "reports" / ("catalogue-readonly-observation-" + digest(value) + ".json")
    )
    with path.open("xb") as stream:
        os.chmod(path, 0o600)
        stream.write(json.dumps(value, ensure_ascii=False, indent=2).encode())
    ref = dict(report_path=str(path), report_sha256=digest(value))
    from ingestion.materials_ner.aps_resources import write_state

    write_state(
        ROOT
        / "state/campaign"
        / (
            "catalogue-readonly-observation-current.json"
            if staging_sha256 == STAGING
            else f"catalogue-readonly-observation-{staging_sha256}-current.json"
        ),
        ref,
    )
    print(
        json.dumps(
            {
                **ref,
                "papers": len(value["papers"]),
                "work_candidates": len(value["work_candidates"]),
                "source_linked_material_candidates": len(
                    value["source_linked_material_candidates"]
                ),
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--staging-sha256", default=STAGING)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    sys.path.insert(
        0, str(PROJECT / "runtime/materials-aps-ner-software/current/site/ingestion")
    )
    if args.worker:
        worker(args.staging_sha256)
    else:
        from ingestion.materials_ner.aps_resources import guarded_process

        with (ROOT / "state/campaign/controller.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            log = (
                args.output
                or ROOT / "reports/aps-catalogue-readonly-observe-20261206.log"
            )
            if (
                log.parent.resolve(strict=True) != ROOT / "reports"
                or log.exists()
                or log.is_symlink()
            ):
                raise ValueError("new_private_observation_output_required")
            receipt = guarded_process(
                ROOT,
                [
                    sys.executable,
                    "-B",
                    str(Path(__file__).resolve()),
                    "--worker",
                    "--staging-sha256",
                    args.staging_sha256,
                ],
                output=log,
            )
            path = log.with_suffix(".log.resources.json")
            path.write_text(json.dumps(receipt, indent=2))
            os.chmod(path, 0o600)
            print(json.dumps(receipt))
            raise SystemExit(receipt["exit_code"])
