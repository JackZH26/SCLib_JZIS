"""Fixed SSH host entry point for a bounded private native intake job."""

import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys

ROOT = Path("/data/sclib/aps-ner-v1/administration")
LIMIT = 48 * 1024**2
STAGE = "request"


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError("aps_native_host_" + reason)


def directory(path):
    path.mkdir(mode=0o700, exist_ok=True)
    require(
        path.resolve(strict=True) == path
        and path.stat().st_uid == os.getuid()
        and path.stat().st_mode & 0o077 == 0,
        "private_directory_changed",
    )


def retain(path, raw, mode=0o600):
    if path.exists():
        require(
            path.resolve(strict=True) == path and path.read_bytes() == raw,
            "immutable_file_changed",
        )
    else:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())


def checked(value, expected_bundle, expected_capsule):
    require(
        set(value)
        == {
            "schema",
            "job_id",
            "bundle",
            "bundle_sha256",
            "request",
            "expected_api_container_id",
        },
        "envelope_shape",
    )
    require(
        value["schema"] == "aps-private-native-job/1"
        and re.fullmatch(r"[a-f0-9]{32}", value["job_id"]),
        "job_identity",
    )
    require(
        value["bundle_sha256"] == digest(value["bundle"]) == expected_bundle
        and value["request"]["source_capsule_sha256"]
        == digest(value["request"]["source_capsule"])
        == expected_capsule,
        "independent_transport_pins_required",
    )
    require(value["request"]["mode"] in {"verify", "dry-run", "write-pending"}, "mode")
    bundle = value["bundle"]
    require(
        set(bundle) == {"schema", "source_git_head", "files"}
        and bundle["schema"] == "aps-native-runtime-bundle/1"
        and re.fullmatch(r"[a-f0-9]{40}", bundle["source_git_head"]),
        "bundle_identity",
    )
    files = bundle["files"]
    require(
        all(
            isinstance(name, str) and isinstance(text, str)
            for name, text in files.items()
        ),
        "text_source_required",
    )
    require(
        0 < len(files) <= 512
        and sum(len(v.encode()) for v in files.values()) <= 8 * 1024**2,
        "bounded_code_release_required",
    )
    for name, text in files.items():
        path = Path(name)
        require(
            not path.is_absolute()
            and ".." not in path.parts
            and str(path) == name
            and name.endswith(".py")
            and path.parts[0] in {"api", "scripts", "ingestion"},
            "code_path_allowlist",
        )
    require(
        "scripts/aps_ner_native_worker.py" in files and "api/models/db.py" in files,
        "complete_private_worker_required",
    )
    return value


def api_identity(pin):
    item = json.loads(
        subprocess.check_output(["docker", "inspect", "sclib-api"], timeout=10)
    )[0]
    require(
        item["Id"] == pin and item["State"]["Running"] is True, "api_container_changed"
    )
    return item


BOOTSTRAP = "import runpy,sys;sys.path[:0]=['/opt/aps-native/scripts','/opt/aps-native/api','/opt/aps-native/ingestion'];runpy.run_path('/opt/aps-native/scripts/aps_ner_native_worker.py',run_name='__main__')"


def job_argv(name, folder, image):
    return [
        "docker",
        "run",
        "-i",
        "--rm",
        "--pull=never",
        "--name",
        name,
        "--user",
        "0:0",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--cpus=0.6",
        "--memory=512m",
        "--memory-swap=512m",
        "--pids-limit=64",
        "--network=container:sclib-api",
        "--tmpfs=/tmp:rw,noexec,nosuid,size=64m",
        "--mount",
        "type=bind,src=" + str(folder) + ",dst=/opt/aps-native,readonly",
        "--mount",
        "type=bind,src="
        + str(ROOT / "backups")
        + ",dst="
        + str(ROOT / "backups")
        + ",readonly",
        "--env",
        "SCLIB_APS_PRIVATE_DATABASE_URL",
        "--entrypoint",
        "python",
        image,
        "-B",
        "-c",
        BOOTSTRAP,
    ]


def main(raw, expected_bundle, expected_capsule):
    global STAGE
    require(
        os.getuid() == 0 and socket.gethostname().split(".")[0] == "srv1554116",
        "wrong_vps",
    )
    os.nice(19)
    require(len(raw) <= LIMIT, "request_size")
    value = checked(json.loads(raw), expected_bundle, expected_capsule)
    for path in (ROOT, ROOT / "jobs", ROOT / "native-releases"):
        directory(path)
    lock = (ROOT / "controller.lock").open("a")
    os.chmod(ROOT / "controller.lock", 0o600)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    job = ROOT / "jobs" / value["job_id"]
    directory(job)
    retain(job / "native-request.json", canonical(value))
    folder = ROOT / "native-releases" / expected_bundle
    directory(folder)
    for name, text in value["bundle"]["files"].items():
        path = folder / name
        for parent in reversed(path.relative_to(folder).parents):
            if str(parent) != ".":
                directory(folder / parent)
        retain(path, text.encode(), mode=0o400)
    STAGE = "database_context"
    api = api_identity(value["expected_api_container_id"])
    code = "import json;from config import get_settings;print(json.dumps({'database_url':get_settings().database_url}))"
    private = subprocess.run(
        ["docker", "exec", "sclib-api", "python", "-B", "-c", code],
        capture_output=True,
        timeout=20,
    )
    require(
        private.returncode == 0 and len(private.stdout) <= 32768,
        "database_context_failed_private_output_withheld",
    )
    context = json.loads(private.stdout)
    environment = {k: v for k, v in os.environ.items() if k in {"PATH", "LANG", "HOME"}}
    environment["SCLIB_APS_PRIVATE_DATABASE_URL"] = context["database_url"]
    name = "sclib-aps-native-" + value["job_id"]
    command = job_argv(name, folder, api["Image"])
    STAGE = "private_native_job"
    try:
        result = subprocess.run(
            command,
            input=canonical(value["request"]),
            env=environment,
            capture_output=True,
            timeout=600,
        )
    except BaseException:
        subprocess.run(
            ["docker", "rm", "--force", name], capture_output=True, timeout=20
        )
        raise
    require(len(result.stdout) <= LIMIT, "bounded_result_required")
    answer = json.loads(result.stdout)
    # Retain a finite post-commit/unknown state even when the worker failed.
    receipt = dict(
        schema="aps-private-native-job-receipt/1",
        job_id=value["job_id"],
        bundle_sha256=expected_bundle,
        source_git_head=value["bundle"]["source_git_head"],
        source_capsule_sha256=expected_capsule,
        worker_exit_code=result.returncode,
        result=answer,
        credentials_exported=False,
        published=False,
    )
    retain(job / "native-receipt.json", canonical(receipt))
    api_identity(value["expected_api_container_id"])
    for file, text in value["bundle"]["files"].items():
        require(
            (folder / file).read_bytes() == text.encode(), "code_changed_during_job"
        )
    return receipt


if __name__ == "__main__":
    try:
        receipt = main(sys.stdin.buffer.read(LIMIT + 1), *sys.argv[1:])
        print(json.dumps(receipt, ensure_ascii=False))
        raise SystemExit(0 if receipt["worker_exit_code"] == 0 else 2)
    except Exception as error:
        reason = str(error)
        safe = (
            reason
            if re.fullmatch(r"aps_native_host_[a-z0-9_:]{1,160}", reason)
            else None
        )
        print(
            json.dumps(
                dict(
                    state="private_native_job_held",
                    stage=STAGE,
                    error_type=type(error).__name__,
                    reason=safe,
                    database_outcome="inspect_retained_job_and_readback"
                    if STAGE == "private_native_job"
                    else "no_native_write_started",
                    automatic_retry_allowed=False,
                    credentials_exported=False,
                )
            )
        )
        raise SystemExit(2)
