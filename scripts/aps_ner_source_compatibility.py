"""Replay retained APS native sources across two pinned runtimes, offline.

This is a compatibility check, never a substitute for the public capsule
prepare() or an authenticated native write. It does not activate either runtime,
call a model, connect to SQL, or persist a transferable source capsule.
"""

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

import materials_aps_source_capsule as capsule
from aps_ner_verified_source import bounded_bytes, digest, require, WORKER, LIMIT
from aps_ner_vps_admin import load_plan

PARENT = capsule.RELEASE
CANDIDATE = "1ac1793e99d982cc6948689fcbd9607d880a59afcf243880217a6a0e873e51d9"
STAGE = "25bb8bec085bf74f3178e97012ce564252af09055f837c59f0f087713807e62f"


def environment(root, release):
    keep = {"PATH", "HOME", "LANG", "LC_ALL", "TZ", "TMPDIR", "SYSTEMROOT", "TERM"}
    env = {key: value for key, value in os.environ.items() if key in keep}
    env.update(
        PYTHONPATH=os.pathsep.join(
            [str(release / "site/ingestion"), str(release / "site/scripts")]
        ),
        SCLIB_APS_PROJECT_DIR=str(root.parent.parent),
        PYTHONDONTWRITEBYTECODE="1",
        OMP_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1",
        NUMEXPR_NUM_THREADS="1",
    )
    # Only the resource supervisor capability is retained for authorized cache
    # restoration; provider credentials and database settings are never copied.
    require(
        os.environ.get("SCLIB_APS_RESOURCE_ROOT") == str(root), "supervisor_required"
    )
    env["SCLIB_APS_RESOURCE_ROOT"] = str(root)
    return env


def manifest(release):
    raw = bounded_bytes(release / "manifest.json")
    require(hashlib.sha256(raw).hexdigest() == release.name, "release_identity")
    for name, expected in json.loads(raw)["files"].items():
        relative = Path(name)
        require(
            not relative.is_absolute() and ".." not in relative.parts, "release_path"
        )
        path = release / "site" / relative
        require(path.resolve(strict=True) == path, "release_symlink")
        require(
            hashlib.sha256(bounded_bytes(path)).hexdigest() == expected,
            "release_changed",
        )
    return raw


def child(root, release, argv):
    python = root.parent / "materials-ner-venv/bin/python"
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        result = subprocess.run(
            [str(python), "-B", *argv],
            cwd=root,
            env=environment(root, release),
            stdout=output,
            stderr=errors,
            timeout=900,
            check=False,
        )
        if result.returncode:
            # The child environment contains neither provider nor SQL secrets.
            # Retain bounded private diagnostics instead of losing its cause.
            errors.seek(0)
            with tempfile.NamedTemporaryFile(
                prefix="aps-source-compatibility-error-",
                suffix=".stderr",
                dir=root / "reports",
                delete=False,
            ) as diagnostic:
                diagnostic.write(errors.read(256 * 1024))
            raise ValueError("compatibility_worker_failed:" + diagnostic.name)
        require(result.returncode == 0, "compatibility_worker_failed")
        require(output.tell() <= LIMIT, "worker_output_size")
        output.seek(0)
        return json.loads(output.read(LIMIT + 1))


def check(root):
    import fcntl

    root = Path(root).resolve(strict=True)
    # The caller holds the controller lock throughout tests, restore and replay.
    with (root / "state/campaign/controller.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            fcntl.flock(lock, fcntl.LOCK_UN)
            raise ValueError("aps_source_compatibility_parent_lock_required")
    software = root.parent / "materials-aps-ner-software"
    require((software / "current").resolve().name == PARENT, "active_release_changed")
    worker_pin = hashlib.sha256(bounded_bytes(WORKER)).hexdigest()
    require(worker_pin == capsule.WORKER, "source_worker_changed")
    releases = [software / "releases" / pin for pin in (PARENT, CANDIDATE)]
    manifests = {r.name: manifest(r) for r in releases}
    reference, plan = load_plan(root)
    require(plan["source"]["staging_sha256"] == STAGE, "pilot_scope_changed")
    path = root / "imports/canonical-staging" / (STAGE + ".json")
    raw_stage = bounded_bytes(path)
    stage = json.loads(raw_stage)
    require(digest(stage) == STAGE, "staging_changed")
    batch = stage["batch_id"]
    # Reuse the authorized eviction journal and the retained VPS archive only.
    # verify_local_batch owns SHA/size checking, room-making and restore records.
    restore_code = (
        "import json;from pathlib import Path;"
        "from ingestion.materials_ner.aps_transfer import verify_local_batch;"
        "from ingestion.materials_ner.aps_local_cache import inventory;"
        f"r=Path({str(root)!r});before=len(inventory(r)[1]);"
        f"m=verify_local_batch(r,{batch!r});"
        "print(json.dumps(dict(local_papers_before=before,"
        "local_papers_after=len(inventory(r)[1]),verified_entries=len(m['entries']))))"
    )
    cache = child(root, releases[-1], ["-c", restore_code])
    outputs = []
    for release in releases:
        verified = child(root, release, [str(WORKER), str(root), STAGE])
        require(verified["staging"] == stage, "staging_replay_changed")
        require(
            verified["staging_bytes_sha256"] == hashlib.sha256(raw_stage).hexdigest(),
            "stage_bytes_changed",
        )
        imported = verified["imported_source_files"]
        files = json.loads(manifests[release.name])["files"]
        require(
            bool(imported) and all(files.get(k) == v for k, v in imported.items()),
            "source_imports_changed",
        )
        verified["source_verifier"] = dict(
            frozen_release_sha256=release.name, worker_sha256=worker_pin
        )
        kinds = {row["native"]["assertion_key"]: "figure" for row in verified["rows"]}
        require(
            all(
                row["native"].get("figure_scope_qualification")
                for row in verified["rows"]
            ),
            "figure_qualification_missing",
        )
        value = capsule.build(
            verified,
            plan,
            kinds,
            manifests[release.name],
            raw_stage,
            datetime.now(timezone.utc).isoformat(),
        )
        require(
            capsule.validate(value, digest(value), plan, datetime.now(timezone.utc))
            == verified,
            "capsule_replay_changed",
        )
        semantic = {
            key: val
            for key, val in verified.items()
            if key not in {"imported_source_files", "source_verifier"}
        }
        outputs.append(
            dict(
                release=release.name,
                imported_files=len(imported),
                source_sha256=digest(semantic),
                rows=len(verified["rows"]),
            )
        )
        require(
            manifest(release) == manifests[release.name],
            "release_changed_during_replay",
        )
    require(
        outputs[0]["source_sha256"] == outputs[1]["source_sha256"],
        "cross_runtime_source_changed",
    )
    require(
        (software / "current").resolve().name == PARENT
        and bounded_bytes(path) == raw_stage,
        "active_or_staging_changed",
    )
    require(
        hashlib.sha256(bounded_bytes(WORKER)).hexdigest() == worker_pin,
        "worker_changed_during_replay",
    )
    report = dict(
        schema="aps-native-source-runtime-compatibility/1",
        at=datetime.now(timezone.utc).isoformat(),
        catalogue_plan_sha256=reference["report_sha256"],
        staging_sha256=STAGE,
        runtime_replays=outputs,
        cache=cache,
        provider_calls=0,
        aps_http_requests=0,
        runtime_activated=False,
        new_scientific_acceptance=False,
        sql_connections=0,
        published=False,
        retained_source_restoration_may_have_occurred=True,
        transferable_capsule_saved=False,
    )
    raw = json.dumps(report, sort_keys=True, separators=(",", ":")).encode()
    result = (
        root
        / "reports"
        / (
            "aps-native-source-runtime-compatibility-"
            + hashlib.sha256(raw).hexdigest()
            + ".json"
        )
    )
    with result.open("xb") as stream:
        result.chmod(0o600)
        stream.write(raw)
    return dict(report_path=str(result), report_sha256=hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    print(json.dumps(check(parser.parse_args().root)))
