# Materials and Timeline read latency, 2026-12-07

The user requested diagnosis and a tenfold improvement to the live Materials
and Timeline pages. This is a corrective performance/reliability release; the
target remains a measurement goal, not an asserted result.

## Evidence and cause

Three fresh Chromium contexts per route and viewport, against production before
changes, measured these medians for useful content:

| Route | Desktop 1440 px | Mobile 390 px |
| --- | ---: | ---: |
| Materials, 50 results and pagination | 3,882.5 ms | 3,674.2 ms |
| Timeline, complete drawn chart | 6,670.1 ms | 6,867.0 ms |

No production cache was purged. These are three-sample medians, not p95s or
controlled mobile-network emulation. The baseline used HTTP/1.1. Independent
read-only `EXPLAIN (ANALYZE, BUFFERS)` found two 1.46–1.51 s Materials scans of
13,270 admitted results, repeated on every request; shared-buffer reads were
already warm. Timeline repeated the full join, provenance checks and response
assembly, then transferred 748,433 compressed bytes only after client hydration.
Five globally preloaded font weights also competed with render-critical assets.

The replacement caches only validated public response bytes, checks committed
scientific/source epochs on every read, coalesces cold requests, refuses a build
whose sources change, and bypasses private/writing snapshots. Existing database
triggers cover all dependencies; there is no schema migration or admission-rule
change. Raw responses from the production read-only candidate have identical
SHA256 values to the original services (Materials `9402c026ef3125453109c0811cd0d4bbc5a2e28d3d32c78b743e89ead040d5e5`,
Timeline `ad181d187a42701eba579ca05c0bc9a08836c0261f2d1cd819ea7ed8cc1c5e1f`).
Subsequent candidate service reads took approximately 1–2 ms; these are not page
load times and exclude network transfer.

Timeline progressively renders the entire current point set as a compact PNG
overview rasterized from SVG before downloading interactive details. It does not reduce the point
budget, fabricate dates, or replace observations. First useful chart and fully
interactive times must be reported separately after release. Font preload
priority and HTTP/2 transport can be corrected without changing scientific data.

Evidence directory:
`/Users/jackzhou/Documents/YorkMsc/docs/reviews/SCLib_Materials_Timeline_Performance_20261207`.

## Release and rollback owner

**Execution and rollback owner: Codex in this active Materials/Timeline repair
task**, using the user's authorized production connection. Under
`docs/OBSERVABILITY_SLO.md`, the incident exception is limited to this corrective
reliability deployment if the current AI error budget still fails. It does not
reuse the PR #231 frontend-only exception or change any SLO threshold. Retain
the actual gate output; do not manufacture requests to improve availability.

Application activation requires exact-revision Test and Security workflows,
signed immutable API/frontend images, schema compatibility, backup/restore
evidence, a serialized release lock, and rehearsed rollback. Preserve the
current Search/Ask configuration, workload identities, dataset mounts, ingestion
pause and three-candidate Discovery release. HTTP/2 changes require a backed-up
host configuration, `nginx -t`, graceful reload, and live transport/health checks.

Rollback means restoring the recorded prior API/frontend containers and Nginx
configuration if health, authentication, data equality, Discovery, or functional
acceptance regresses. Do not downgrade the database: this change adds no schema.
Keep actual baseline container/image identities in a private release receipt.

## Acceptance

- Compare public API counts, point identities, quantities and provenance to the
  retained before-release responses, accounting explicitly for any real source
  changes; verify cold/MISS versus validated HIT behavior separately.
- Test filtering, pagination, family/year/range controls, overlapping-point
  selection, keyboard access, retry and mobile overflow.
- Repeat the same live browser measurement, retaining first useful content and
  full interactivity separately. Do not call the target achieved unless measured.
- Verify public health, runtime revision, preserved Discovery/CIF assets and
  retained rollback images; append observed outcomes to the delivery record.
