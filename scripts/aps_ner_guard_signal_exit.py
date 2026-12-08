"""A bounded own-child exit check after Darwin denies a group signal."""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

BASE_SHA256 = "45822775c993bfbf567e480d0bb9bf8a36df022fac42f6fa85dbac3ebd1d1b0c"
OLD = b'''    except PermissionError:
        # Darwin can return EPERM for a process group whose last member just
        # exited. Reap only our Popen child; never suppress a live denial.
        if process.poll() is None:
            raise
'''
NEW = b'''    except PermissionError as denied:
        # A denial remains fatal while our own child is alive. A short bounded
        # wait also observes exits not yet visible to the first WNOHANG poll.
        if process.poll() is None:
            try:
                process.wait(timeout=0.25)
            except subprocess.TimeoutExpired:
                raise denied
'''


def transform(raw):
    if hashlib.sha256(raw).hexdigest() != BASE_SHA256 or raw.count(OLD) != 1:
        raise ValueError("aps_signal_exit_unrecognized_supervisor")
    result = raw.replace(OLD, NEW)
    compile(result, "aps_resources.py", "exec")
    return result


def load(root):
    import aps_ner_guard_cooldown
    from ingestion.materials_ner.aps_control import put_once
    from ingestion.materials_ner.contract import canonical, digest

    base, parent_manifest = aps_ner_guard_cooldown.load(root)
    fixed = transform(Path(base.__file__).read_bytes())
    manifest = dict(
        schema="aps-signal-exit-supervisor/1",
        parent_supervisor_sha256=BASE_SHA256,
        parent_manifest=parent_manifest,
        supervisor_sha256=hashlib.sha256(fixed).hexdigest(),
        own_child_exit_wait_seconds=0.25,
        live_signal_denial_fatal=True,
        resource_thresholds_unchanged=True,
    )
    folder = Path(root) / "reports/signal-exit-supervisors" / digest(manifest)
    path = folder / "aps_resources.py"
    if folder.exists():
        if folder.is_symlink() or any(p.is_symlink() for p in folder.iterdir()):
            raise ValueError("aps_signal_exit_capsule_symlink")
        if (folder / "manifest.json").read_bytes() != canonical(manifest).encode() or path.read_bytes() != fixed:
            raise ValueError("aps_signal_exit_capsule_changed")
    else:
        put_once(folder / "manifest.json", canonical(manifest).encode())
        put_once(path, fixed)
        path.chmod(0o444)
        (folder / "manifest.json").chmod(0o444)
        folder.chmod(0o555)
    spec = importlib.util.spec_from_file_location("ingestion.materials_ner._aps_signal_exit_supervisor", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, manifest
