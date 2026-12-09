"""Verify APS staging with its frozen NER runtime, apart from the current API.

Only supervised private administrative callers may use this adapter. The child
shares the caller's process group so resource pauses cover source verification.
No API credentials, database URLs, model requests or SQL enter that child.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


LIMIT = 32 * 1024**2
WORKER = Path(__file__).with_name("aps_ner_verified_source_worker.py")


def require(ok, message):
    if not ok:
        raise ValueError("aps_canonical_source_" + message)


def digest(value):
    return hashlib.sha256(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    ).hexdigest()


def bounded_bytes(path):
    require(path.is_file() and path.stat().st_size <= LIMIT, "file_size")
    with path.open("rb") as stream:
        value = stream.read(LIMIT + 1)
    require(len(value) <= LIMIT, "file_size")
    return value


def frozen_runtime(root):
    release = (root.parent / "materials-aps-ner-software/current").resolve(strict=True)
    manifest_bytes = bounded_bytes(release / "manifest.json")
    require(
        hashlib.sha256(manifest_bytes).hexdigest() == release.name, "release_identity"
    )
    manifest = json.loads(manifest_bytes)
    files = manifest["files"]
    require(isinstance(files, dict) and 0 < len(files) <= 4096, "release_files")
    for name, pin in files.items():
        relative = Path(name)
        require(
            not relative.is_absolute() and ".." not in relative.parts, "release_path"
        )
        path = release / "site" / relative
        require(path.resolve(strict=True) == path, "release_symlink")
        require(
            hashlib.sha256(bounded_bytes(path)).hexdigest() == pin,
            "release_file_changed",
        )
    python = root.parent / "materials-ner-venv/bin/python"
    require(python.is_file(), "python_missing")
    return release, python


def verify_staging(root, pin):
    require(isinstance(pin, str) and re.fullmatch("[a-f0-9]{64}", pin), "staging_pin")
    root = Path(root).resolve(strict=True)
    stage_path = root / "imports/canonical-staging" / f"{pin}.json"
    require(stage_path.resolve(strict=True) == stage_path, "staging_symlink")
    stage_bytes = bounded_bytes(stage_path)
    require(digest(json.loads(stage_bytes)) == pin, "staging_changed")
    release, python = frozen_runtime(root)
    worker_sha = hashlib.sha256(bounded_bytes(WORKER)).hexdigest()
    # No inherited project/provider credentials or database connection strings.
    keep = {"PATH", "HOME", "LANG", "LC_ALL", "TZ", "TMPDIR", "SYSTEMROOT", "TERM"}
    env = {key: value for key, value in os.environ.items() if key in keep}
    env.update(
        PYTHONPATH=os.pathsep.join(
            [str(release / "site/ingestion"), str(release / "site/scripts")]
        ),
        SCLIB_APS_PROJECT_DIR=str(root.parent.parent),
        OMP_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1",
        NUMEXPR_NUM_THREADS="1",
    )
    # Spool instead of keeping unbounded subprocess output in parent memory.
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        try:
            result = subprocess.run(
                [str(python), "-B", str(WORKER), str(root), pin],
                cwd=root,
                env=env,
                stdout=output,
                stderr=errors,
                timeout=900,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            raise ValueError("aps_canonical_source_worker_failed") from None
        require(result.returncode == 0, "worker_failed")
        require(output.tell() <= LIMIT, "worker_output_size")
        output.seek(0)
        verified = json.loads(output.read(LIMIT + 1))
    require(
        verified["staging_sha256"] == pin
        and digest(verified["staging"]) == pin
        and verified["staging_path"] == str(stage_path)
        and verified["staging_bytes_sha256"] == hashlib.sha256(stage_bytes).hexdigest()
        and bounded_bytes(stage_path) == stage_bytes,
        "replay_changed",
    )
    require(frozen_runtime(root)[0] == release, "active_release_changed")
    manifest = json.loads(bounded_bytes(release / "manifest.json"))
    imported = verified["imported_source_files"]
    require(
        isinstance(imported, dict)
        and imported
        and all(manifest["files"].get(name) == sha for name, sha in imported.items()),
        "imported_source_changed",
    )
    require(
        hashlib.sha256(bounded_bytes(WORKER)).hexdigest() == worker_sha,
        "worker_changed",
    )
    verified["source_verifier"] = dict(
        frozen_release_sha256=release.name, worker_sha256=worker_sha
    )
    return verified
