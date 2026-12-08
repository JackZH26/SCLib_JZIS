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

The first continuation slice completed all 20 papers at
`2026-12-08T00:29:59.859777Z`, raising extraction to 520. From its controller
intent at `00:16:22.089187Z`, it took 817.770590 seconds (88.0443 papers/hour
for extraction only) and added 33 settled requests, $0.045814775. No paper in
this slice was deferred. These measurements do not establish full-pipeline
throughput.

`scripts/aps_ner_mainline_review.py` now prepares an explicit one-paper review
view. Every view retains the complete original capture-batch inventory, all
20 paper states/completion references, and any separate exception references.
The selected DOI and packet are exact; the other papers are neither accepted
nor removed from the denominator. The process-local adapter runs the original
candidate/window/anchor reader unchanged and restores the original functions
on exit. An ordinary reader without this explicit scope cannot silently accept
the resulting scoped sheet. Production readers still require corresponding
explicit support and all existing admission gates.

Fifteen new synthetic checks passed, including complete batch partitioning,
rejection of foreign or missing members, exact selected packets, immutable
evidence, restoration after failure, and rejection of cross-paper rows. Real
preparation and independent source-sheet replay completed for all 20 new
papers. Four eligible candidates belong to one paper; the other papers retain
their held/no-target and coverage obligations. This preparation made no model
requests and did not change the queue or ledger.

The frozen adapter is
`reports/mainline-review-code/59c13a0e79b4894f8abdc0d6652326651ba7d49419f47b693e5b0bdc8e0d7bf9/aps_ner_mainline_review.py`.
The complete private preparation report is
`reports/aps-mainline-review-preparation-db86d2bac2c070449669bb25bc7ab3a838baed97bb850467ea5da414c2824d0f.json`.
Preparation used 287.552536 seconds at 0.59894 mean cores and 203,898,880 peak
RSS bytes, without an emergency hold. It grants no paid dispatch, scientific
acceptance, coverage completion, or publication.

Before paid mainline review, implement a one-shot audit transaction that can
retain a known-cost HTTP-200 scientific-output failure as a paper task. The
historical generic audit path classifies parser failures as `provider_failed`
and creates a global provider hold. Existing provider holds must remain
protected; do not clear them or use that old classification as a bypass.

The second extraction slice `[520,540)` completed at
`2026-12-08T01:11:01.384804Z`, raising extraction to 540. Its queued source-audit
transport checks then ran: 21 passed and three fixture setups failed because
their manufactured row/anchor IDs did not satisfy the existing 64-hex schema.
Only those fixture IDs were corrected; the three affected checks passed on
rerun. The transport code was unchanged. Seventeen additional checks verified
the new transaction's budget/freshness boundary, complete prior-ledger
preservation, new-connection cost replay and rejection of changed request,
account, HTTP, response, cost, old row, response reuse or queue bindings.
All native SQLite tests used disposable state and left production unchanged.

`aps_ner_mainline_audit.py` retains the original ROW4 request/job identities,
parser, pricing and atomic reservation. A strictly identified HTTP-200 return
with known usage that fails that parser becomes an `invalid_scientific_output`
settled receipt and a paper task. No invalid verdict is accepted. HTTP errors
still create provider holds, and unknown identity/usage retains an unknown
charge. Serial dispatch stops this paper before another chunk starts. Neither
historical provider holds nor parser rules are changed.

`aps_ner_mainline_audit_transaction.py` binds a fresh original-source replay,
every historical retained request, fixed imported baseline proofs, explicit
synthetic request omissions, account, budget, paper scope and one-shot intent.
Unchanged questions share the same transaction identity across timestamps.
Every old ledger field must survive, and only the expected new job prefix may
be added. Post-dispatch replay uses new ledger connections and retained native
request/context/HTTP/raw/receipt/cost bindings. The dedicated worker verifies
the frozen code and matching test evidence before preparing or executing.

The first live paper review completed for DOI `10.1103/dch7-3f7y`: one new
request cost $0.002624300, with all four candidates receiving `correct` in the
model-assisted source check. A private handoff was retained. This is no expert
Gold assessment, full-paper recall result, final scientific admission or
publication. The other papers retain their coverage/version/identity gates.
The transaction and posterior independent evaluation replay completed at
`2026-12-08T01:18:27.720932Z`; the full NER queue was unchanged. The next source
prefetch `[540,560)` and a waiting continuation coordinator were then started.

Private evidence:

- Frozen six-file transaction code:
  `reports/mainline-audit-transactions/99664722544b7f93793bbfbe29842cbadb93a9e892d7ae4504be5b1524ccbf7d`.
- Original failed fixture run, three targeted fixes and 17 new transaction
  checks: `aps-mainline-audit-tests-20261208.log`,
  `aps-mainline-audit-transport-fix-20261208.log`, and
  `aps-mainline-audit-transaction-tests-20261208.log`, with resource/proof files.
- Read-only preparation:
  `reports/mainline-audit-admissions/c6fbc1f54d27d0feac5fbfd562eb9ebf4da508bbfc6ca1d81d2b0ff4e9140ef2.json`.
  Its $0.015033250 worst bound was not a charge or future admission.
- Actual fresh execution admission SHA:
  `a14f2d505fec923f4d18655d6753898c0134e5aa1535e3b0b25d22ccd3985880`.
- Execution folder:
  `state/campaign/mainline-audits/0c5131b62d90f2886f398cff28aff93522cd0b42679f1b8e20ecde3132a4f53a`;
  `complete.json` SHA `c822b6720c212c15e142385d747dc4d1877ab9ddda66ef4025b8baba0883ca73`.
- Actual paid job:
  `94cb3157ad69ad910fa6b97855d444692d03aeb6cfe64bfbc13388c43fa4058f`.
- Execute resource receipt: 71.385390 seconds, 0.54803 mean cores,
  320,733,184 peak RSS bytes, no emergency hold. This is a component duration.

The earlier second-slice prefetch took 1,155.978416 seconds, including resource
waiting (680 seconds throttled). It completed with 200 local papers and no
emergency hold. Resource and waiting time remain part of full-pipeline
efficiency; they are not removed to claim the end-to-end target.
