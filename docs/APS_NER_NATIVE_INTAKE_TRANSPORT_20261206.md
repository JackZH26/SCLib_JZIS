# Private APS source and pending SQL transport

This component joins fresh Mac source verification to the reviewed catalogue and native pending writer.
It has no public registration route, no model call and no scientific, ML or publication admission.
The source proposal, previous negative reviews, unknown provider version and original capture time remain intact.

```mermaid
flowchart LR
  A[Fresh frozen Mac source child] --> B[Hash pinned source capsule]
  B --> C[Authenticated private SSH]
  C --> D[Confined one-job VPS API runtime]
  D --> E[Reviewed catalogue rows]
  E --> F[Actual row hashes and sample bindings]
  F --> G[Native pending rows and source registry]
  G --> H[Caller commit and new-session readback]
```

`materials_aps_source_capsule.prepare()` always runs the separate frozen source worker.
It cannot load or renew a previous capsule. The envelope binds the exact staging bytes, complete assertion slice,
catalogue plan, original capture/member, graph hashes, source kinds, imported software identities and completion time.
The receiver requires the 7d1caa66 frozen manifest, fb24b592 verifier worker and a maximum age of 900 seconds.
The committed base64 fixture contains only the existing software manifest; it contains no APS article or credential.

A hash is an integrity pin, not authentication. Only the trusted administrative Mac caller may send the capsule through
the existing authenticated SSH connection. The expected code-bundle and capsule pins are passed separately from stdin.
Neither model JSON nor a public request can supply a stored `verified=true` shortcut.

`materials_aps_native_intake.apply()` registers the reviewed catalogue, obtains complete real row hashes and then
computes native rows from those bindings inside one SERIALIZABLE outer transaction. It retains the existing integrity,
publication, lifecycle and APS lock order, target fingerprint, local negative holds, insert-or-verify and conflict gates.
A composite savepoint rolls back catalogue, evidence, native rows and source registry together. Both temporary dry-run
inserts and pending writes require the genuine target-bound retained PostgreSQL backup. The helper never commits the caller.
The original public canonical `apply()` still freshly verifies source before entering the private SQL half.

Full readback covers every target row, including the source registry and original paper anchor.
The worker commits only in `write-pending`, then opens a new read-only session and compares the full stored rows.
Distinct fresh capsule timestamps do not change canonical identities: identical source/catalogue content must replay with zero inserts.
An attempted commit or failed post-commit readback is reported as requiring reconciliation, never as a rollback or an automatic retry.

`aps_ner_native_transport.py` defaults to `verify`. This is strictly read-only and explicitly leaves new catalogue bindings
and canonical rows incomplete. `dry-run` and `write-pending` require the reviewed final 0119 schema before inserting anything.
The current 0118 candidate is therefore eligible only for read-only source/target verification.

The VPS uses an existing API image in a single temporary container. Its pinned code release and backup directory are read-only mounts;
the deployed API files stay intact. The job has no published port, all capabilities dropped, 0.6 CPU and 512 MiB limits,
and only the existing database URL supplied in VPS process memory/environment. No database URL enters argv or returns to the Mac.
Code files, manifests, source capsules and results stay private and content addressed. The Mac parent and frozen child share
the existing CPU/RSS guard; software/source transfer is paced at 1 MiB/s.
Local observation pointers use an atomic metadata writer in the API parent, without importing helpers from the separate frozen NER namespace.

The initial CLI is limited to the explicitly reviewed figure slice. Other source-kind mappings require separate reviewed inputs;
it does not silently classify tables or abstracts as prose. No original paper is downloaded or deleted by this transport.
No live native write, production migration, phase expansion or release is implied by these engineering checks.
