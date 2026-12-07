"""Canonical endpoint cache regressions, in the owned disposable database."""
import asyncio

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from models.materials_timeline import MaterialsTimeline
from services.materials_response_cache import MaterialsResponseCache
from models.db import get_engine
from tests.test_research_freeze import seed
from tests.test_materials_context import sample, composition, protocol


EMPTY = dict(points=[], total_results=0, total_materials=0, total_papers=0,
             plotted_results=0, omitted_without_date=0, omitted_invalid_quantity=0,
             sampled=False, families={}, date_min=None, date_max=None)


@pytest_asyncio.fixture(loop_scope='function')
async def db_session():
    engine = get_engine()
    try:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            yield db
    finally:
        await engine.dispose()


async def read(cache, db, build, variant=None):
    return await cache.response(db, variant=variant or {'max_points': 20000},
        model=MaterialsTimeline, build=build, cache_control='private, no-store')


@pytest.mark.asyncio
@pytest.mark.parametrize('table', ['materials', 'papers', 'works', 'material_claims',
    'research_events', 'material_states', 'research_samples', 'event_evidence',
    'claim_source_occurrences', 'source_revisions'])
async def test_every_mutable_dependency_invalidates_after_raw_sql(db_session, table):
    cache = MaterialsResponseCache()
    calls = []
    async def build():
        calls.append(True)
        return EMPTY
    await db_session.commit()
    first = await read(cache, db_session, build)
    second = await read(cache, db_session, build)
    assert first.body == second.body
    assert first.headers['x-materials-cache'] == 'MISS'
    assert second.headers['x-materials-cache'] == 'HIT'
    # Trigger coverage includes empty raw SQL statements; no scientific facts
    # need to be fabricated or mutated for the dependency invalidation test.
    await db_session.execute(text(f'UPDATE {table} SET id=id WHERE false'))
    await db_session.commit()
    changed = await read(cache, db_session, build)
    assert changed.headers['x-materials-cache'] == 'MISS'
    assert len(calls) == 2
    assert changed.headers['cache-control'] == 'private, no-store'


@pytest.mark.asyncio
@pytest.mark.parametrize('kind', ['composition', 'protocol'])
async def test_immutable_context_insert_invalidates(db_session, kind):
    f = await seed(db_session)
    s = await sample(db_session, f)
    await db_session.commit()
    cache = MaterialsResponseCache()
    async def build(): return EMPTY
    assert (await read(cache, db_session, build)).headers['x-materials-cache'] == 'MISS'
    assert (await read(cache, db_session, build)).headers['x-materials-cache'] == 'HIT'
    if kind == 'composition': await composition(db_session, f, s['id'])
    else: await protocol(db_session, f)
    await db_session.commit()
    assert (await read(cache, db_session, build)).headers['x-materials-cache'] == 'MISS'


@pytest.mark.asyncio
async def test_change_during_build_is_neither_served_nor_cached(db_session):
    await db_session.commit()
    cache = MaterialsResponseCache()
    async def build():
        await db_session.execute(text('UPDATE papers SET id=id WHERE false'))
        await db_session.commit()
        return EMPTY
    with pytest.raises(HTTPException) as error:
        await read(cache, db_session, build)
    assert error.value.status_code == 503
    assert not cache.pages.entries


@pytest.mark.asyncio
async def test_private_transaction_bypasses_shared_response(db_session):
    cache = MaterialsResponseCache()
    async def build(): return EMPTY
    await db_session.execute(text('UPDATE papers SET id=id WHERE false'))
    assert (await read(cache, db_session, build)).headers['x-materials-cache'] == 'BYPASS'
    assert not cache.pages.entries


@pytest.mark.asyncio
async def test_variant_and_concurrent_cold_reads(monkeypatch):
    from services import materials_response_cache as module
    async def revision(db): return ('same-committed-database', 1)
    monkeypatch.setattr(module, 'catalogue_revision', revision)
    cache = MaterialsResponseCache()
    calls = []
    async def build():
        calls.append(True)
        await asyncio.sleep(.02)
        return EMPTY
    responses = await asyncio.gather(*(read(cache, object(), build) for _ in range(3)))
    assert len(calls) == 1
    assert [r.headers['x-materials-cache'] for r in responses] == ['MISS', 'HIT', 'HIT']
    await read(cache, object(), build, {'max_points': 2000})
    assert len(calls) == 2
