"""Freeze a one-line cooldown race fix without changing active NER software."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

PARENT = "ce799db48b3c3964458bb3bbd60ca1f04d469d953b6cd4b1b2711ab664ec0545"
FILE = "ingestion/ingestion/materials_ner/aps_resources.py"
OLD = b"time.sleep(min(2, cooldown_until - time.monotonic()))"
NEW = b"time.sleep(max(0.0, min(2, cooldown_until - time.monotonic())))"


def transform(raw):
    if raw.count(OLD) != 1 or NEW in raw:
        raise ValueError("aps_guard_unrecognized_cooldown_source")
    result = raw.replace(OLD, NEW)
    compile(result, FILE, "exec")
    return result


def load(root):
    """Load a hash-addressed supervisor; all thresholds and signals stay intact."""
    from ingestion.materials_ner.aps_control import put_once
    from ingestion.materials_ner.contract import canonical, digest

    root = Path(root)
    release = root.parent / "materials-aps-ner-software/releases" / PARENT
    manifest_bytes = (release / "manifest.json").read_bytes()
    assert hashlib.sha256(manifest_bytes).hexdigest() == PARENT
    raw = (release / "site" / FILE).read_bytes()
    parent_pin = hashlib.sha256(raw).hexdigest()
    assert parent_pin == json.loads(manifest_bytes)["files"][FILE]
    fixed = transform(raw)
    pin = hashlib.sha256(fixed).hexdigest()
    manifest = dict(
        schema="aps-cooldown-supervisor/1",
        parent_release=PARENT,
        parent_file_sha256=parent_pin,
        supervisor_sha256=pin,
        thresholds_unchanged=True,
    )
    folder = root / "reports/cooldown-supervisors" / digest(manifest)
    path = folder / "aps_resources.py"
    if folder.exists():
        if folder.is_symlink() or any(p.is_symlink() for p in folder.iterdir()):
            raise ValueError("aps_guard_capsule_symlink")
        if (folder / "manifest.json").read_bytes() != canonical(
            manifest
        ).encode() or path.read_bytes() != fixed:
            raise ValueError("aps_guard_capsule_changed")
    else:
        put_once(folder / "manifest.json", canonical(manifest).encode())
        put_once(path, fixed)
        path.chmod(0o444)
        (folder / "manifest.json").chmod(0o444)
        folder.chmod(0o555)
    spec = importlib.util.spec_from_file_location(
        "ingestion.materials_ner._aps_cooldown_supervisor", path
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, manifest
