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

The third extraction slice `[540,560)` completed at
`2026-12-08T01:46:15.599718Z`, bringing completed extraction to 560 papers.
It retained the original budget, controller lock, resource guard and paper
completion receipts. Normal papers continue independently of the archived
exception tasks. Extraction completion alone grants no scientific or public
admission.

`aps_ner_mainline_coverage.py` and its dedicated preparation worker now derive
coverage questions for each completed paper. The complete cohort manifest
retains every paper and extraction-exception reference. Questions retain every
original window, held fact, empty-result claim and split-part denominator.
Packing independently reconstructs all original source character ranges and
enforces the original coverage policy: at most 25,000 Unicode source
characters, eight cases, 60,000 UTF-8 request bytes including a 1,024-byte
margin, and 12,000 output tokens. An oversized complete candidate remains a
paper preparation hold; identity, source-integrity and unknown errors still
stop the operation.

For packets with no eligible candidates, a diagnostic view verifies the
original paid returns, source bundle, candidate compilations, capture member
and full window inventory. It preserves held records without promoting them.
Any eligible candidate requires the original source-review reader. Nineteen
diagnostic views (26 held rows) were checked field for field against their
previously prepared original source sheets. This is an equivalence check for
those dispositions, not a new source assessment or an A/B throughput result.

Twenty-one preparation checks passed. Real preparation for `[500,540)` then
retained all 40 papers and produced 95 diagnostic cases in 101 proposed
requests, without any preparation-held papers. Two new original source sheets
were prepared for `10.1103/dqyr-pbnr` (five eligible candidates) and
`10.1103/dtn4-zd6v` (eight). These are prepared questions and source sheets;
they contain no new model verdicts. Preparation made zero API requests, cost
zero, and left every queue and ledger field unchanged. Dispatch authorization,
paid-history deduplication, coverage completion, final scientific acceptance
and publication remain false.

Private evidence:

- Frozen four-file coverage preparation code:
  `reports/mainline-coverage-code/b78bb56125d42a1a5215066277501444b797e86d148ff72de475346ab0c60ee3`.
- Tests and resource proof: `aps-mainline-coverage-tests-20261208.log` and
  `aps-mainline-coverage-tests-proof-20261208.json`.
- Real preparation:
  `aps-mainline-coverage-cohort-preparation-11339715aa469758da9c243913398932433abe539f30cf46548d9b6cd506daf8.json`.
- Preparation resource proof:
  `aps-mainline-coverage-prepare-proof-20261208.json`: 561.002633 seconds,
  165.539195 CPU seconds, 0.29508 mean cores, 293,175,296 peak RSS bytes and
  382 seconds throttled, with no emergency hold. Waiting remains in elapsed
  time; these figures do not establish end-to-end throughput.

One existing guarded prefetch and one waiting coordinator are assigned to
`[560,580)`. They wait for the completed preparation proof, then use the
unchanged bounded continuation controller. Their intent and completion files
are authoritative; do not duplicate their prefetch or dispatch.

The next coverage component needs a separate one-shot transaction with strict
native `COVERAGE_ENUM/2` output parsing, complete historical-question deduplication,
atomic budget admission and independent post-dispatch fee replay. It must not
reuse an unchanged paid question under a new policy, packing or identifier.
Known-cost invalid scientific output can become a paper task; unknown costs
and provider/integrity holds retain the global stop. The two new positive
source sheets can use the existing generic source-audit transaction with fresh
admission, without repeating the completed four-candidate review.

The 200-paper source-cache bound does not bound derived evidence storage.
Future shared immutable ledger snapshots should preserve full prior-row
replay while avoiding repeated whole-ledger copies. Existing evidence and
frozen controller files must remain unchanged, and this storage improvement
must not block the current bounded mainline.

`aps_ner_mainline_coverage_admission.py` adds a separate read-only admission
preparation step. It identifies a diagnostic question by the original DOI,
extraction job, retained response and diagnostic meaning/raw fact. A new row
ID, policy label, packing, context-part number or rephrased empty-window claim
does not create another question. A prior paid part retains the whole
question's obligation for separate read-only resolution. Positive source
checks are distinguished from coverage questions. This is a conservative
original-question check, without a claim of general scientific equivalence.

The history scan binds every retained request and paid HTTP/raw response,
preserves the original three imported baseline rows and two explicit
synthetic request omissions, and retains request-only directories. It returns
collision evidence without changing any attempt. Fresh paper preparation,
key-03/account binding, original budget limits and queue/ledger hashes are
checked again. Its worker always reports `dispatch_authorized=false` and
contains no paid entry point. Strict paid coverage transport and posterior
scientific/fee replay are still required before coverage requests can run.

The first draft code capsule is
`reports/mainline-coverage-admission-code/881d16042f6a76e17dd922e7b96a49b8fbad9016644b67022b25a737e2d90a95`.
Compilation and Ruff passed. Its new synthetic history checks and one real
read-only admission preparation were initially queued under the resource guard
after `[560,580)`. Their subsequent results are recorded below.
An earlier code-only capsule `19324576f46ba56c29cb0ab3d5b38d03efa3a9abb3e5a0f5a95c6cac1c8757c8`
was retained before the worker was added and has never dispatched anything.

The same finite follow-up first processes the two new positive source sheets
through the already tested, frozen generic source-audit transaction, with
fresh admission for each paper. Paper-local scientific failures become tasks;
unknown charges, provider/integrity holds and resource emergencies stop the
operation. It never repeats the completed four-candidate source check. The
waiting helper is
`aps-mainline-normal-followup-after-560-580-20261208-v2.py`. Its predecessor
was superseded while still waiting, before dispatch: the review DOI belongs
to its pinned scope rather than a top-level review field. The predecessor's
intent, original bytes and zero-dispatch resolution remain retained.

The single next `[580,600)` prefetch and continuation are also queued. They
wait for this finite follow-up and preserve every existing budget, source,
resource and capacity gate. The follow-up accepts paper task outcomes as
completed scheduling work; it does not wait for those exceptions to pass
science acceptance before continuing the mainline.

An independent coverage transport library is now prepared in
`aps_ner_mainline_coverage_transport.py`. It constructs only native
`COVERAGE_ENUM/2` requests and uses the original strict parser, job identity,
pricing and atomic reservation/settlement. The ROW4 transport is unchanged.
Every request requires the original guarded parent lock, exact input/job
allowlist, fresh source check, current key-03/account/budget configuration,
25,000-character and full UTF-8 bounds. Existing attempt directories are
refused before writing any byte. Known-cost invalid output retains its raw
return and becomes a paper scientific hold; provider errors and unknown
charges remain global holds. A source check expiring after reservation leaves
an unresolved reservation and grants no automatic retry or fabricated return.

The frozen library and new synthetic checks are in
`reports/mainline-coverage-transport-code/87363bf26af5daee4d45c3e47d014c0099cd5d11c3210f38b6c5a793d4cc028e`.
Compilation and Ruff passed. Sixteen native disposable-ledger/FakeProvider
checks subsequently passed after `[580,600)` completed, under the original
guard and parent lock. They used zero real API calls and left production
unchanged. The library has no standalone CLI; the separate guarded
transaction below supplies the live entry point. Successful transport tests
alone do not authorize a live coverage request.
The preceding `53c9620465c3f093226efd29d4e9ef7fecaf291bf1bc69780103b0b8b23e95ec`
capsule remains retained. Only the disposable test clock changed: it now
assesses synthetic requests inside the frozen verified period without
extending production's authorization deadline. No transport check has run yet.

The `[560,580)` extraction slice completed at
`2026-12-08T02:29:13.184357Z`, raising extraction to 580. The first queued
positive source transaction also completed: DOI `10.1103/dqyr-pbnr` had five
model-assisted `correct` verdicts, with its two previously held rows remaining
quarantined. The single request cost $0.003078925. Its immutable completion is
`state/campaign/mainline-audits/b161e2e635784e2b019cefa3aa39604a165271f8143eca5e76d47c48d2f0df7b/complete.json`,
SHA `78f2faa9a3af4b14bb943d40386d48e688013522237c3acb069cb369956f0fe0`.
This is a source assessment, without final scientific or public admission.

The waiting coordinator then encountered a status-keyword collision while
recording that already completed transaction. The scientific worker had
exited successfully and settled its fee; its paid request was not repeated.
A read-only successor independently replayed the original ledger delta,
HTTP/raw/request/cost bindings and native source evaluation. The first replay
stopped on a reference-path convention mismatch; the corrected replay passed
with zero API calls and unchanged production queue/ledger. Absolute native
evaluation references and relative scoped-review references remain explicitly
distinguished. Failed helpers, intents and original logs remain retained.

The current normal successor is
`aps-mainline-normal-followup-after-560-580-20261208-v4.py`. It adopts that
original completed result and dispatches only the still-unstarted second
source review, followed by the pending read-only admission checks. The
single prefetch successor `aps-mainline-prefetch-580-600-guard-20261208-v3.py`
reuses the existing waiting `[580,600)` coordinator; the previous prefetch
helpers had stopped before any download. Coverage transport tests have their
own zero-API successor after `[580,600)`. Every old hold and failed helper
remains preserved; no settled question is repaid to repair scheduler state.

The second source review completed for DOI `10.1103/dtn4-zd6v`: seven correct
and one incorrect candidate out of eight, 87.5%, below the required threshold.
All twelve sheet rows remain quarantined. Its two paid requests settled at
$0.006739600, and the whole paper was parked as independent exception task
`5ad303385a35aef1dd92a4e2a7161f9bde2d5cc02257eed7dc0e2ae2265e8253`.
The original negative results and complete paid returns remain retained. This
failure is not averaged with another paper to claim a passing result.
Its completed transaction is
`state/campaign/mainline-audits/c41cbe71a981789cec5169cddcd307d0ce36a5503b1e685c4547a5436cce29cb/complete.json`,
SHA `1d063c282bb184eb4d8e49f040e0026aa21e4821c0e71460bde0910254200089`.

The nineteen new coverage-admission checks then passed. Real read-only
admission preparation for one diagnostic-only paper replayed 4,027 retained
requests, including 2,628 coverage requests, with zero original-question
collisions. The original three baselines, two synthetic request omissions and
two request-only directories were preserved. Its two proposed requests have
a $0.028945250 worst bound; preparation cost zero and grants no paid dispatch.
The production queue and every ledger field were unchanged. The report is
`reports/mainline-coverage-admissions/bf1ab2a1ccee7508fa0b29a017e8582cfca0c0e188254a7b6bbecf3e8f101e4b.json`.
Preparation took 30.350730 seconds, 0.58992 mean cores and 289,882,112 peak
RSS bytes, without an emergency hold. This proves that paper's read-only
admission, not all 95 questions or a completed coverage workflow. Before
using the positive-source preparation path, explicitly resolve its relative
review reference against the runtime root and test that path.

The normal follow-up completed after parking the failed paper. The single
`[580,600)` prefetch consequently started; its original waiting continuation
coordinator remains in use. The exception does not block the mainline.

`[580,600)` completed at `2026-12-08T03:00:57.728297Z`, raising extraction
to 600. The associated prefetch had delivered all 20 papers with 200 local
papers: 426.577639 seconds, 0.38759 mean cores, 299,220,992 peak RSS bytes,
18 seconds throttled and no emergency hold. These are separate component
measurements, without an end-to-end throughput claim.

The separate `aps_ner_mainline_coverage_transaction.py` and worker now provide
a one-shot paper transaction. Its frozen ten-file capsule is
`reports/mainline-coverage-transactions/c4d74db9c58ef85d7b21f838a85f47676436292f9ba1ee3905a692b395c573fa`.
Eighteen new checks passed, including native disposable SQLite/FakeProvider
execution, native fee and raw-return replay, prior-row and queue preservation,
response reuse rejection, incomplete-part retention, independent paper tasks,
reentry refusal and positive review-path resolution. Only that path-resolution
line changed in the previously tested admission component. The worker verifies
the exact original history proof, transport proof, new transaction proof and
all frozen files before live execution. No old passed suite was rerun.

Every dispatch performs an actual fresh replay of the same original prepared
source and records its timestamp, input hash and job binding. Original
admission timestamps remain retained. Post-dispatch replay uses new ledger
connections, reconstructs every native request/context/intent/HTTP/raw/usage
and classification binding, checks source freshness at reservation, protects
all prior ledger fields, and refuses reused response IDs or a changed model.
All split parts remain in the original denominator. Parser-invalid known-cost
returns become paper tasks; provider, unknown-charge and integrity failures
stop the operation. Existing paper tasks stay outside normal paid work.
Equal ledger states share an immutable complete baseline snapshot. These
snapshots still need the planned storage improvement before unrestricted
corpus growth; existing full provenance is retained.

The corrected positive-source path also completed a real read-only replay for
`10.1103/dqyr-pbnr`, without model calls or ledger/queue changes. Its report is
`reports/mainline-coverage-transaction-admissions/70bdd39a2b0caf07a96965c84b2e097506bde2ec9743b6a348a72e7be25c829f.json`.
It used 35.267896 seconds, 0.59148 mean cores and 290,734,080 peak RSS bytes,
without an emergency hold.

The first live coverage transaction then completed for `10.1103/d3rk-kh1k`:
one original empty-window diagnostic, two contiguous source parts, both
`correct`, no missing parts and no follow-up task. Its two new requests cost
$0.003571850. This supports the original no-target disposition for the supplied
parsed text; it does not measure full-paper recall or grant scientific/public
admission. The original rationale, all anchors, source checks and paid returns
remain retained. Production queue fields and every pre-existing ledger field
were unchanged.

Private evidence:

- Completion:
  `state/campaign/mainline-coverage/849878e664eecd351626d725e596b27b126d21c5f333c2ae07576880d527d1dc/complete.json`,
  SHA `e1f2b0efd1ac3554a245711132c7253b7f9bec2f13e05c8be6b2424ae0cd883b`.
- Evaluation SHA:
  `de1a08e2d69c70bd83aedc52d84fb27a5b812f3dc7019b04c8b177f57de6a7c1`.
- Native paid jobs:
  `a8272e8d86c2ff501749c357424dcaadca32b3f5a4c441fe08c3f803c84b18c9`
  and `a2ca5874ffe269720e20ff87cf22d42e7f6fcb5966bcf88d035b625a4714bd03`.
- Execute resource receipt:
  `aps-mainline-coverage-first-execute-20261208.log.resources.json`,
  73.485839 seconds, 0.56506 mean cores, 303,874,048 peak RSS bytes,
  16 seconds throttled and no emergency hold.

The subsequent `[600,620)` transfer exposed a cache-planning deadlock. A
completed old paper's replay needed an intentionally evicted dependency;
the transfer held `transfer.lock` and recursively tried to acquire it during
dependency restoration. The resource guard was healthy. Stack and open-file
evidence distinguish this from DFT resource waiting.

`aps_ner_cache_eviction_guard.py` keeps that candidate's local original and
considers the next eviction candidate. It recognizes only missing dependencies
with matching object/SHA/size and an authorized deletion journal proving local
absence and VPS retention. It neither restores those dependencies during
eviction planning nor grants deletion credit for the retained candidate.
Missing unexplained files, source mismatches and unknown errors still stop.
All other candidates undergo the unchanged complete NER replay, VPS object
verification, protected-file and deletion-journal checks. The adapter restores
the native functions on exit and leaves the frozen science release unchanged.

Twelve checks passed, including a real flock reproduction, conservative
candidate selection, unexplained-loss rejection and retained-only transfer
recovery with a complete synthetic 28,307-row queue. The stalled transfer was
stopped before Mac receipt publication. All 20 sources had already been
archived on the VPS, so `aps_ner_cache_recovery_worker.py` resumed only their
transfer. It made no APS collection or model request and preserved the entire
ledger and original 500 rows. Recovery completed in 282.098503 seconds at
0.59892 mean cores, with 335,118,336 peak RSS bytes and no emergency hold.
One dependent candidate remained local and counted toward the 200-paper cap.

The unchanged continuation controller then completed all 20 papers at
`2026-12-08T03:53:30.967099Z`, bringing extracted papers to 620. The cache guard
is frozen in `reports/cache-eviction-guard-code/165413ba106f9dbc34ec46292d9bef9427f8ac8c7c33cc029feb711c659a781f`.
The diagnosis, original stalled logs, sample, recovery logs and old waiting
coordinator's failure are retained; none were overwritten.

`aps_ner_cache_prefetch_worker.py` applies the same tested guard around future
native prefetches. It checks the exact next pending DOI scope and refuses APS
recollection if a retained harvest already includes any selected DOI. Five
additional native-prefetch/SQLite checks passed without real network or model
calls. The frozen wrapper is
`reports/cache-prefetch-code/e6b1c614915ab1ea3ca6e3b29bdd03a9924875364883395ddc9fdfe8629568e0`.
It preserves native capture, transfer, source exceptions, cache limits and
budget behavior; it does not turn source download outcomes into NER results.

Current-head CI also exposed two offline contract failures. A rejection-only
coverage path imported optional native aggregation before checking incomplete
parts, and the workflow contract assertion omitted the newly explicit
PYTHONPATH. Aggregation now loads only for a complete valid diagnostic; both
affected checks passed, including forced absence of the optional module.
The previously frozen live coverage worker remains unchanged. Full CI on the
new commit must be assessed independently.

Normal paper work retains independent exception references and the complete
original cohort/case/request denominator. Completed paid diagnostics are
excluded from new work, parked papers retain their unreviewed obligations,
and zero-diagnostic windows do not become full-paper recall claims. A bounded
normal diagnostic follow-up and measured read-only preparation are scheduled
after the 620-paper slice, before one `[620,640)` prefetch.

The normal queue preserves all 40 papers, 95 diagnostic cases and 101 proposed
requests: 37 normal papers have 89 cases/94 requests; the completed first
paper retains its one case/two paid requests; the parked paper retains five
unreviewed cases/requests; and one paper has no diagnostic cases. Queue
registration makes no model call or scientific decision. Its immutable record
is `state/campaign/normal-coverage-queues/9d5765d3aa1a4d873d41902363229c8d0f867d0423375c7ede245654ce37db13.json`.

One read-only coverage preparation was profiled under the same guard. It used
52.656840 elapsed seconds, 31.288152 CPU seconds, 0.59419 mean cores and
317,636,608 peak RSS bytes. Retained-history replay accounted for 27.070459
cumulative profiled seconds; two whole-project capacity scans accounted for
16.503287. These are overlapping elapsed-timer measurements, not independent
CPU totals or a throughput comparison. The original profile's
`total_cpu_seconds` field was mislabeled; its explicit correction and actual
resource receipt are retained in
`reports/aps-normal-coverage-profile-interpretation-20261208.json`.
Equivalent faster capacity enumeration and shared immutable history are
subsequent optimization candidates; neither is claimed implemented here.

They accept completed paper-task outcomes without waiting for exception
repair. New-component unit-test failures with proven zero live calls and
unchanged production state hold that component; the unchanged extraction
controller can continue. A live accounting, source-integrity, provider or
resource emergency still blocks continuation.

The seventh extraction slice `[620,640)` completed at
`2026-12-08T04:21:05.025945Z`, bringing extraction to 640 papers. Its guarded
prefetch completed all 20 papers with 200 local originals, using 494.147934
elapsed seconds and 172.307094 CPU seconds, without an emergency hold.

`aps_ner_capacity_scan.py` now supplies an optional process-local capacity
enumerator using `os.scandir` and `DirEntry.stat`. Every invocation still scans
the current tree. It preserves native device/inode deduplication, the larger
of logical size and allocated blocks, directory and symlink accounting,
no-follow traversal and error propagation. A disappearing directory still
fails descent; the native allowance for a disappearing file remains. The
native reservation lock, active leases, write charging, 128-GiB project cap
and 100-GiB free-space floor remain unchanged. The adapter verifies the exact
native function and restores it on exit.

Ten new checks passed, including actual filesystem parity for nested paths,
hardlinks, symlinks/loops and sparse files, scan/stat failures, and native
temporary-file reservation/write limits. Production queue and ledger fields
were unchanged, with no source or model request. The frozen four-file capsule
is `reports/capacity-scan-code/605a0225cbe4622039ab887f6edb5d56eefaa98638d4aa1c9e60b449b179c615`.

A subsequent read-only measurement counted exactly 1,340,578,272 bytes with
both implementations. In this single native-then-candidate observation,
elapsed time was 5.100431 versus 2.048554 seconds and CPU time was 2.784124
versus 1.793272 seconds. Cache order and guard throttling limit the elapsed
comparison; these are component measurements, without a full-pipeline speed
claim. The complete guarded measurement used 12.248247 elapsed seconds,
6.083366 CPU seconds and 255,606,784 peak RSS bytes, without an emergency hold.
Queue and ledger fields remained unchanged. Test and measurement evidence is
retained in `aps-capacity-scan-tests-proof-20261208.json` and
`aps-capacity-scan-benchmark-20261208.log[.resources.json]`.

Only after both checks succeeded did the finite normal-paper follow-up enable
this enumerator around the unchanged frozen coverage and next-prefetch
workers. Their original source, budget, strict parser, fee replay and cache
eviction checks remain. An optional enumeration-test failure with verified
unchanged production state keeps the previous native enumerator; live
scientific integrity, accounting and resource failures still stop dispatch.
The next bounded source scope is `[640,660)`. Retained-history replay and
normal downstream acceptance remain separate work; extraction growth alone
does not establish the 40–60 fully processed papers/hour objective.

The eighth extraction slice `[640,660)` completed at
`2026-12-08T04:45:44.155839Z`, raising extraction to 660. The next normal
preparation completed for `[540,560)`: all 20 papers, 42 diagnostic cases and
65 proposed requests, without preparation holds or model calls. Three source
views have two, two and four eligible candidates. Preparation preserves their
remaining source, coverage, scientific and version obligations.

One source review, `10.1103/fbwl-c5x7`, then completed its single request for
$0.001096050. The orchestration layer incorrectly read the worker's output
reference as a completion object and stopped before further normal dispatch.
The original successful result and paid return remained intact. This was a
reference-reading error, with no unknown fee or provider hold.

`aps_ner_completion_ref.py` now resolves both absolute source references and
relative coverage references before examining the result. It verifies the
expected directory/stage, exact SHA, transaction/DOI identity, private model
state and accounting shape. Fourteen new checks passed, including both path
formats, changed identity/bytes, aliases/traversal, preserved parked results
and refusal to promote scientific/public status. The frozen two-file reader
is `reports/completion-ref-code/06dbeb4ecc3bdeb7560097490eeeeec87092e289d58110d4772f46cfb0a1d47d`.

The completed source transaction was independently replayed with the original
frozen accounting and source reader. Its original decision/evaluation, complete
usage/cost bindings, prior ledger and NER queue matched. Adoption made zero
API calls and did not pay the source question again. A separate successor
adopted the already completed preparation and source review, then resumed
the previously undispatched normal papers. The original failed operator,
waiting coordinator and logs remain retained; the successor does not clear
or reinterpret any financial hold.

Private evidence includes
`state/campaign/mainline-audits/710660dc1216e6a394a641a5df9b21f761d0cd3f5fd520d8f936d5e213c64066/complete.json`
(SHA `7f36ab4afeb0312c6f0501e0a28482d7e47b2baeb4a5edc88f4e88d071921298`),
`aps-completion-ref-tests-proof-20261208.json`,
`aps-normal-flow660-adopt-source-fbwl-c5x7-20261208.log` and the successor's
events under `state/campaign/normal-flow-followups/after-660-20261208-recovery-v2`.
This remains model-assisted private source review, without final scientific
acceptance, full-paper recall or publication.
