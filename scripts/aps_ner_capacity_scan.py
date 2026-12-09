"""Enumerate the same retained bytes using DirEntry metadata, without caching."""

from contextlib import contextmanager
import hashlib
import inspect
import os
from pathlib import Path

NATIVE_SHA = "112bf69cffabf4ea94a861b3d2220f0d3a94109cf650bc3e9fb76097a46037f4"


def project_bytes(root):
    """Match native inode deduplication, allocation and no-follow traversal.

    The top directory itself is not charged by the native scan. Every child
    inode, including directories and symlinks, is charged exactly once. The
    directory queue deliberately survives a disappearing directory entry so
    a failed descent remains an error, as in native os.walk(onerror=raise).
    """
    stack = [os.fspath(root)]
    seen = set()
    total = 0
    while stack:
        base = stack.pop()
        directories = []
        with os.scandir(base) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    directories.append(entry.path)
                try:
                    info = entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    # Native lstat also tolerates concurrent atomic publication
                    # and reservation release; other scan errors propagate.
                    continue
                key = (info.st_dev, info.st_ino)
                if key not in seen:
                    seen.add(key)
                    total += max(info.st_size, info.st_blocks * 512)
        # Recheck symlinks at descent, matching os.walk(followlinks=False).
        stack.extend(p for p in reversed(directories) if not os.path.islink(p))
    return total


@contextmanager
def installed(root):
    """Replace only the pinned scanner; reservations and limits stay native."""
    from ingestion.materials_ner import aps_capacity as capacity

    root = Path(root).resolve(strict=True)
    original = capacity.project_bytes
    if hashlib.sha256(inspect.getsource(original).encode()).hexdigest() != NATIVE_SHA:
        raise ValueError("aps_capacity_native_scanner_changed")

    def checked(candidate):
        if Path(candidate).resolve(strict=True) != root:
            raise ValueError("aps_capacity_scan_root_changed")
        return project_bytes(candidate)

    capacity.project_bytes = checked
    try:
        yield
    finally:
        capacity.project_bytes = original
