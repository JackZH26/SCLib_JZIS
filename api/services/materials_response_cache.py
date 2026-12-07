"""Public canonical responses, fenced by committed scientific/source revisions.

0054 covers claims, events, states, samples, evidence and source occurrences;
0067 covers materials/papers/works. 0096 takes the same integrity lock on
composition/protocol inserts and forbids their updates, deletes and truncation.
No TTL can keep an obsolete admission alive: every read checks the live fence.
Private dataset downloads and legacy projection tables are outside this cache.
"""
import asyncio
import json
from time import perf_counter

from fastapi import HTTPException, Response

from services.catalogue_cache import BoundedResponseCache, catalogue_revision


class MaterialsResponseCache:
    def __init__(self):
        self.pages = BoundedResponseCache(max_bytes=64 * 1024 * 1024, max_entries=128)
        self.lock = asyncio.Lock()

    async def response(self, db, *, variant, model, build, cache_control):
        start = perf_counter()
        variant = json.dumps(variant, sort_keys=True, separators=(',', ':')).encode()

        def response(payload, status):
            return Response(payload, media_type='application/json', headers={
                'Cache-Control': cache_control,
                'X-Materials-Cache': status,
                'Server-Timing': f'materials;dur={(perf_counter()-start)*1000:.2f}',
            })

        async def serialize():
            # Preserve response-model validation before storing public bytes.
            return model.model_validate(await build()).model_dump_json().encode()

        before = await catalogue_revision(db)
        if before is None:
            # A writing/repeatable-read caller must not share its private view.
            return response(await serialize(), 'BYPASS')
        key = (*before, variant)
        cached = self.pages.get(key)
        if cached is not None:
            return response(cached, 'HIT')
        async with self.lock:
            # Recheck after waiting; concurrent cold reads share one build.
            before = await catalogue_revision(db)
            if before is None:
                return response(await serialize(), 'BYPASS')
            key = (*before, variant)
            cached = self.pages.get(key)
            if cached is not None:
                return response(cached, 'HIT')
            payload = await serialize()
            if await catalogue_revision(db) != before:
                raise HTTPException(503, 'Materials sources changed during read; retry',
                                    headers={'Retry-After': '1', 'Cache-Control': 'no-store'})
            self.pages.put(key, payload)
            return response(payload, 'MISS')
