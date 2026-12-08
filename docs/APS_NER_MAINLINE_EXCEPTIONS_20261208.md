# APS mainline continuation and independent exception tasks

The original controller stopped extraction at 500 papers while the entire
cohort's source/scientific/coverage acceptance remained incomplete. On
2026-12-08 the user explicitly instructed that exceptional papers be archived
and handled as separate subtasks so they do not block the main flow.

`scripts/aps_ner_continuation.py` implements a separate bounded entry point. It
does not change the old `phase_papers=500` contract, frozen science code, prior
500 queue rows, or historical acceptance decisions. Its first scope is the
already captured papers at ordinals `[500,520)`. Each subsequent scope has its
own plan, ledger baseline, parent lock and immutable intent. A prior intent is
not permission to retry.

| Condition | Mainline behavior | Retained obligation |
| --- | --- | --- |
| Extraction with complete window receipts | Continue to next paper | Independent source/scientific/coverage/version acceptance |
| Known scientific-output failure with exact settled-cost replay | Archive and defer the paper; continue | Separate task, original responses and negative results |
| Precisely recognized text-format or oversized-table problem | Archive and defer without truncating or claiming completion | Source recovery task and original capture |
| Hash/DOI identity mismatch, unknown error, orphan, unknown cost, provider/campaign hold | Stop new dispatch | Reconcile the actual global condition |
| Source or scientific exception in an older batch | Keep its original disposition | Does not block independent later extraction |

`aps_exception_tasks.py` stores immutable task receipts and an atomic index.
Original lineage determines task identity; conflicting replacement content is
rejected. Evidence paths and bytes are verified. No task grants publication,
automatic paid repetition, or deletion. Mainline downstream tasks exclude
deferred papers from their normal paper list, retain them separately, and keep
the full batch denominator.

The initial import created 58 task receipts: 20 DOI parents, 34 case children,
and four batch obligations. Another 266 terminal diagnostics remain referenced
without creating automatic retry jobs. The original 500 rows and all 3,883
ledger entries were unchanged. This is an evidence-preserving task archive;
original paper files were neither moved nor deleted.

The continuation dispatcher retains three-request concurrency and stop/drain
behavior. It uses observed successful responses in the previous half hour for
rate increases, binds the ramp to the current account, and conservatively
resets unverified scheduling state without resetting money. The resource guard
continues to enforce the 0.6-core target and memory limits. Each source write
has a 100-GiB free-space floor. Local source cache remains at most 200 papers.
Key03, daily $40, phase $25 and lifetime $400 limits remain in force.

The controller authenticates its supervised worker through the parent PID,
held controller lock, exact resource root and frozen-code/plan identity. Each
paper's retained request, context, scope, provider return, HTTP receipt,
candidate bytes and recorded usage/cost are checked before its queue result
is finalized. The original paid parser, pricing and logical job identities are
unchanged. Normal extraction does not imply scientific acceptance or release.

Private runtime evidence under `runtime/materials-aps-ner-v1`:

- Exception import: `reports/exception-task-imports/c029e2b50da589410e6dd167aebc5dfaf8f231910f7127a6969e0cd13ec33073.json`.
- Task index: `state/campaign/exception-tasks/index.json`.
- Frozen six-file continuation capsule: `reports/continuation-code/fff82e8ff3ffd4e200df418d5f0913f3b4c78276655284f9f05e5aadd01d695d`.
- First plan: `control/continuations/fd05d88b2c5aebc419d5f182e6c175c0b02d5a537511a67609154106481d8219.json`.
- Actual controller launch: `reports/aps-mainline-continuation-launch-20261208.json`; live state: `state/campaign/continuation-current.json`.
- Preparation and three existing paid jobs' read-only replay: `reports/aps-mainline-continuation-prepare-v6-20261208.log`.
- Tests: `aps-mainline-continuation-tests-v2-20261208.log` (72 checks), `tests-v4` (10 new report-chain checks and one affected immutable-record check), `tests-v5` (four parent/guard checks). Ruff passed for the seven new Python files.
- All failed collection/import logs, earlier unused capsules and draft plan remain retained. The first import incorrectly expected a generic `complete` state; the corrected importer binds the actual `untouched_partition_completed` successor, preserves the 296/2/2 case split and does not claim full coverage.

The existing 15-minute automation was updated through the application tool and
read back with exact prompt and metadata verification. Its prior complete
instructions are retained in `reports/aps-heartbeat-before-exception-mainline-20261208T001006Z.toml`
(SHA `80cd1bf5f6d4be63b8be84a0317e5c540e4bbc707ae4c77ec963e3c4e499b8da`).
The user's latest scheduling instruction overrides that historical prompt's
prohibition on extraction beyond 500; financial, resource, scientific and
publication constraints remain.

After this first bounded slice, refill the next slice using the existing
VPS/cache mechanism and create a fresh plan. Advance normal downstream
acceptance separately. Do not use `prepare_review(packet_ids=...)` as a DOI
filter: it can include other members of the capture batch. A precise paper
scope is needed before applying that path to a mixed normal/deferred batch.
The 40–60 papers/hour objective remains an end-to-end objective; no extraction
or task-registration rate is reported as satisfying it.
