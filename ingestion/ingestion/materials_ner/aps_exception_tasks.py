"""Archive paper-local exceptions without granting acceptance or paid retries.

The caller holds the campaign controller lock and supplies a fresh, complete
ledger summary built from its read transaction. Classification is advisory:
normal source, resource and atomic budget admission still apply to the next
paper. This module never opens the campaign database or modifies source files.
"""

from collections.abc import Mapping
from hashlib import sha256
import fcntl
import json
import os
from pathlib import Path
import re
import tempfile


SCHEMA = "aps-exception-task/1"
LEDGER_SCHEMA = "aps-exception-ledger-summary/1"
LOCAL_REASONS = {
    "scientific_indeterminate": "parked_scientific_review",
    "source_recovery_required": "parked_source_review",
    "missing_coverage_review": "parked_coverage_review",
    "protected_source_no_retry": "blocked_no_automatic_retry",
    "candidate_validation_failed": "parked_source_review",
    "paper_scientific_output_hold": "parked_source_review",
    "source_batch_threshold_failed": "parked_batch_review",
    "supplement_access_denied": "blocked_external_access",
    "supplement_missing": "blocked_external_access",
    "retained_scientific_quarantine": "closed_retained_quarantine",
    "no_target_diagnostic": "closed_no_target_diagnostic",
    "source_review_pending": "parked_source_review",
}
SCOPES = {"candidate", "window", "paper", "batch", "auxiliary_source"}
HEX = re.compile(r"[0-9a-f]{64}\Z")
DOI = re.compile(r"10\.1103/[a-z0-9.()_;/:-]+\Z")


def _bytes(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def _require(condition, reason):
    if not condition:
        raise ValueError("aps_exception_" + reason)


def _integer(value):
    return type(value) is int and value >= 0


def _pin(value):
    return isinstance(value, str) and HEX.fullmatch(value) is not None


def _jobs(value):
    return (isinstance(value, list) and all(_pin(job) for job in value)
            and len(set(value)) == len(value))


def classify_failure(reason, ledger_summary, packet=None):
    """Fail closed; never infer a local failure from free-form exception text.

    ``relevant_job_states`` must cover precisely reason.paid_job_ids. The
    summary's full_scan_verified flag means the controller checked *all* ledger
    rows and persisted holds, not just the current paper. Known assessed costs
    do not make provider_hold safe. Even owned reservations must drain before
    this conservative isolation boundary is crossed.
    """
    code = reason.get("code") if isinstance(reason, Mapping) else None
    result = {
        "schema": "aps-exception-classification/1",
        "action": "stop_global",
        "reason_code": code if isinstance(code, str) else "unstructured_failure",
        "task_status": "blocked_global",
        "mainline_blocking": True,
        "automatic_retry": False,
        "automatic_paid_repeat": False,
        "publication_eligible": False,
        "scientific_acceptance": False,
        "next_dispatch_requires_fresh_admission": True,
    }
    if not isinstance(reason, Mapping) or not isinstance(ledger_summary, Mapping):
        return result
    if code not in LOCAL_REASONS or reason.get("scope") not in SCOPES:
        return result
    if any(reason.get(flag) is not True for flag in (
        "source_identity_verified", "source_integrity_verified", "global_control_verified"
    )):
        return result
    jobs = reason.get("paid_job_ids")
    if not _jobs(jobs):
        return result
    ledger = ledger_summary
    if (ledger.get("schema") != LEDGER_SCHEMA
            or ledger.get("full_scan_verified") is not True
            or not _pin(ledger.get("ledger_sha256"))
            or "campaign_hold" not in ledger or ledger["campaign_hold"] is not None
            or ledger.get("settled_costs_known") is not True
            or type(ledger.get("orphan_count")) is not int or ledger["orphan_count"] != 0):
        return result
    counts = ledger.get("state_counts")
    states = ledger.get("relevant_job_states")
    if (not isinstance(counts, Mapping) or not counts
            or any(not _integer(n) for n in counts.values())
            or any(state != "settled" and count != 0 for state, count in counts.items())
            or not isinstance(states, Mapping) or set(states) != set(jobs)
            or any(state != "settled" for state in states.values())
            or counts.get("settled", 0) < len(jobs)):
        return result
    if packet is not None:
        if not isinstance(packet, Mapping) or packet.get("state") not in {
            "held", "awaiting_source_review", "reused_awaiting_review"
        }:
            return result
        if packet.get("global_hold") not in (None, False):
            return result
        if packet.get("reason_code") not in (None, code):
            return result
    return {**result, "action": "defer_paper", "mainline_blocking": False,
            "task_status": LOCAL_REASONS[code], "ledger_sha256": ledger["ledger_sha256"]}


def task_identity(*, campaign_id, doi, ordinal, stage, reason, origin):
    """Use original lineage, not a changing current packet/row identifier.

    ``origin`` is a nonempty JSON mapping supplied by the versioned importer;
    examples are original job/window/result/source-result SHA or an original
    coverage case and source SHA. Reusing that identity with different evidence
    is a conflict, never an implicit permission to pay again.
    """
    _require(isinstance(campaign_id, str) and bool(campaign_id.strip()), "campaign")
    _require(isinstance(doi, str) and bool(DOI.fullmatch(doi)), "doi")
    _require(_integer(ordinal), "ordinal")
    _require(isinstance(stage, str) and bool(stage.strip()), "stage")
    _require(isinstance(reason, Mapping) and isinstance(reason.get("code"), str)
             and bool(reason["code"]) and reason.get("scope") in SCOPES, "reason")
    _require(isinstance(origin, Mapping) and bool(origin), "origin_required")
    identity = {"schema": "aps-exception-origin/1", "campaign_id": campaign_id,
                "doi": doi, "ordinal": ordinal, "stage": stage,
                "reason_code": reason["code"], "scope": reason["scope"],
                "origin": dict(origin)}
    return sha256(_bytes(identity)).hexdigest(), identity


def _root(root):
    root = Path(root).absolute()
    _require(root.resolve(strict=True) == root and root.is_dir(), "root_alias")
    return root


def _evidence(root, refs):
    _require(isinstance(refs, list) and bool(refs), "evidence_required")
    normalized = []
    seen = set()
    for ref in refs:
        _require(isinstance(ref, Mapping) and set(ref) == {"path", "sha256"}, "evidence_shape")
        name, pin = ref["path"], ref["sha256"]
        _require(isinstance(name, str) and name and _pin(pin), "evidence_pin")
        relative = Path(name)
        _require(not relative.is_absolute() and ".." not in relative.parts
                 and str(relative) == name, "evidence_path")
        path = root / relative
        _require(path.resolve(strict=True) == path and path.is_file(), "evidence_alias")
        _require(path not in seen, "duplicate_evidence")
        seen.add(path)
        checksum = sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                checksum.update(chunk)
        _require(checksum.hexdigest() == pin, "evidence_changed")
        normalized.append({"path": name, "sha256": pin})
    return sorted(normalized, key=lambda x: x["path"])


def _mkdir(path):
    if path.exists() or path.is_symlink():
        _require(path.resolve(strict=True) == path and path.is_dir(), "archive_alias")
    else:
        path.mkdir(mode=0o700)


def _sync(directory):
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _atomic_write(path, raw, *, immutable):
    fd, temporary = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
    temporary = Path(temporary)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        if immutable:
            try:
                os.link(temporary, path)
            except FileExistsError:
                _require(path.resolve(strict=True) == path and path.is_file(), "receipt_alias")
                _require(path.read_bytes() == raw, "immutable_conflict")
        else:
            os.replace(temporary, path)
        _sync(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


def archive_task(root, *, campaign_id, doi, ordinal, stage, reason,
                 evidence_refs, paid_job_ids, origin):
    """Persist a pinned, immutable receipt and recoverable independent index.

    Receipt creation precedes index replacement. A crash between the two is
    repaired by an identical retry, without duplicating the task. Conflicting
    data for an existing original identity is refused. No task grants retry,
    publication or a queue transition; the caller must separately classify it.
    """
    root = _root(root)
    _require(_jobs(paid_job_ids), "paid_jobs")
    task_id, identity = task_identity(campaign_id=campaign_id, doi=doi, ordinal=ordinal,
                                    stage=stage, reason=reason, origin=origin)
    if "paid_job_ids" in reason:
        _require(sorted(reason["paid_job_ids"]) == sorted(paid_job_ids), "paid_jobs_mismatch")
    refs = _evidence(root, evidence_refs)
    receipt = {"schema": SCHEMA, "task_id": task_id, "identity": identity,
               "reason": dict(reason), "evidence_refs": refs,
               "paid_job_ids": sorted(paid_job_ids),
               "status": LOCAL_REASONS.get(reason["code"], "blocked_global"),
               "retry_policy": {"automatic_retry": False, "automatic_paid_repeat": False,
                                "manual_review_required": True},
               "source_and_negative_evidence_retained": True,
               "source_review_complete": False, "scientific_acceptance": False,
               "coverage_obligations_retained": True, "publication_eligible": False,
               "published": False, "queue_or_ledger_modified": False}
    raw = _bytes(receipt)
    folder = root
    for component in ("state", "campaign", "exception-tasks"):
        folder /= component
        _mkdir(folder)
    lock_path = folder / ".lock"
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        index_path = folder / "index.json"
        if index_path.exists() or index_path.is_symlink():
            _require(index_path.resolve(strict=True) == index_path and index_path.is_file(), "index_alias")
            index = json.loads(index_path.read_bytes())
            _require(isinstance(index, dict) and index.get("schema") == "aps-exception-index/1"
                     and isinstance(index.get("tasks"), dict), "index_shape")
        else:
            index = {"schema": "aps-exception-index/1", "tasks": {}}
        # Existing index entries are immutable references, not trustable claims.
        for prior_id, prior in index["tasks"].items():
            _require(_pin(prior_id) and isinstance(prior, dict)
                     and set(prior) == {"receipt_sha256", "path"}
                     and prior["path"] == prior_id + ".json"
                     and _pin(prior["receipt_sha256"]), "index_entry")
            target = folder / prior["path"]
            _require(target.resolve(strict=True) == target and target.is_file()
                     and sha256(target.read_bytes()).hexdigest() == prior["receipt_sha256"], "index_receipt_changed")
        entry = {"receipt_sha256": sha256(raw).hexdigest(), "path": task_id + ".json"}
        _require(task_id not in index["tasks"] or index["tasks"][task_id] == entry, "immutable_conflict")
        _atomic_write(folder / entry["path"], raw, immutable=True)
        if task_id not in index["tasks"]:
            index["tasks"][task_id] = entry
            _atomic_write(index_path, _bytes(index), immutable=False)
        return {"task_id": task_id, "receipt_sha256": entry["receipt_sha256"],
                "receipt_path": str((folder / entry["path"]).relative_to(root)),
                "status": receipt["status"], "published": False}
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
