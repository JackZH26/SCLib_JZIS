"""Keep journalled source dependencies out of eviction, without restoring them.

Native prepare/completed/apply retain their source, fee, VPS, protected-file
and deletion-journal checks. Only a candidate needing intentionally evicted
dependency bytes is retained while the planner considers the next candidate.
"""

from contextlib import contextmanager
import contextvars
import hashlib
import inspect
from pathlib import Path

PREPARE_SHA = "79214245b15773bca6d0ec76ab3392ded5e074cdf4fc1a9fa76407768844fe87"
OLD = "        chosen.append(completed(root, dict(row), entries))"
NEW = """        try:
            chosen.append(completed(root, dict(row), entries))
        except JournalledDependency as dependency:
            skipped.append(dependency.record)
""".rstrip()


class JournalledDependency(Exception):
    def __init__(self, record):
        super().__init__("journalled_evicted_dependency_kept_out_of_eviction")
        self.record = record


def require(ok, reason):
    if not ok:
        raise ValueError("aps_cache_eviction_guard_" + reason)


def transform(source):
    require(
        hashlib.sha256(source.encode()).hexdigest() == PREPARE_SHA,
        "native_prepare_changed",
    )
    require(source.count(OLD) == 1, "prepare_shape_changed")
    result = source.replace(OLD, NEW)
    compile(result, "<aps-guarded-native-cache-prepare>", "exec")
    return result


@contextmanager
def installed(root):
    """Process-local adapter; no recovery, parser changes or error fallback."""
    from ingestion.materials_ner import (
        aps_local_cache as cache,
        aps_transfer as transfer,
    )

    root = Path(root).resolve(strict=True)
    original_prepare, original_restore = cache.prepare, cache.restore_batch
    source = inspect.getsource(original_prepare)
    transformed = transform(source)
    current = contextvars.ContextVar("aps_eviction_candidate", default=None)
    skipped = []

    def completed(candidate_root, row, entries):
        require(
            Path(candidate_root).resolve(strict=True) == root, "candidate_root_changed"
        )
        token = current.set(
            dict(ordinal=row["ordinal"], doi=row["doi"], packet_path=row["packet_path"])
        )
        try:
            return cache.completed(candidate_root, row, entries)
        finally:
            current.reset(token)

    def restore(candidate_root, batch_id, manifest):
        selected = current.get()
        if selected is None:
            return original_restore(candidate_root, batch_id, manifest)
        require(
            Path(candidate_root).resolve(strict=True) == root, "recovery_root_changed"
        )
        original_manifest = transfer.read_local_manifest(root, batch_id)
        requested = manifest["entries"]
        require(
            requested and all(e in original_manifest["entries"] for e in requested),
            "dependency_manifest_changed",
        )
        missing, evidence = [], []
        for entry in requested:
            if cache.checked(root, entry["object_path"]).exists():
                continue
            valid = []
            for path in (root / cache.FOLDER / "deletions").glob(
                "*/" + entry["sha256"] + ".json"
            ):
                value = cache.read_object(path)
                paper = value["paper"]
                if (
                    all(
                        paper[k] == entry[k] for k in ("object_path", "sha256", "bytes")
                    )
                    and value.get("local_file_absent") is True
                    and value.get("vps_original_retained") is True
                ):
                    valid.append(path)
            require(
                bool(valid), "missing_dependency_has_no_authorized_deletion_journal"
            )
            missing.append(entry["doi"].casefold())
            evidence.extend(
                dict(path=str(p.relative_to(root)), sha256=cache.file_sha(p))
                for p in sorted(valid)
            )
        require(bool(missing), "unexpected_restore_without_missing_dependency")
        raise JournalledDependency(
            dict(
                schema="aps-eviction-candidate-dependency/1",
                selected_candidate=selected,
                dependency_batch_id=batch_id,
                intentionally_evicted_dois=missing,
                deletion_journal_refs=evidence,
                selected_local_copy_retained=True,
                selected_copy_still_counts_towards_limit=True,
                full_ner_replay_verified=False,
                deletion_eligible=False,
                source_recovery_attempted=False,
                provider_calls=0,
                scientific_acceptance=False,
                published=False,
            )
        )

    namespace = dict(original_prepare.__globals__)
    namespace.update(
        completed=completed, JournalledDependency=JournalledDependency, skipped=skipped
    )
    exec(compile(transformed, "<aps-guarded-native-cache-prepare>", "exec"), namespace)
    cache.prepare, cache.restore_batch = namespace["prepare"], restore
    try:
        yield skipped
    finally:
        cache.prepare, cache.restore_batch = original_prepare, original_restore
