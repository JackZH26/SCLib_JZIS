"""Bounded Mac entry point for private VPS preflight and retained SQL backup."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time
from uuid import uuid4

SITE = Path(__file__).resolve().parents[1]
PROJECT = SITE.parent
ROOT = PROJECT / "runtime/materials-aps-ner-v1"
FILES = (
    "aps_ner_vps_admin_worker.py",
    "materials_aps_catalogue_review.py",
    "materials_aps_ner_target.py",
)
API = "7cfc775341c4be32c0b5bad0d054e598b2d679c8130a9470e5b5ae4665c01491"
DATABASE = "96be4451b665bc9248c70ba12a6f0fec6760433756956432662b2c2b9e516ecc"


def canonical(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def load_plan(root):
    reference = json.loads(
        (root / "state/campaign/catalogue-registration-plan-current.json").read_bytes()
    )
    path = Path(reference["report_path"])
    if (
        not path.is_relative_to(root / "reports")
        or path.resolve(strict=True) != path
        or path.stat().st_size > 4 * 1024**2
    ):
        raise ValueError("Private pinned plan path changed")
    value = json.loads(path.read_bytes())
    if digest(value) != reference["report_sha256"]:
        raise ValueError("Private plan bytes changed")
    return reference, value


def request(root, site, mode):
    reference, plan = load_plan(root)
    head = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=site, text=True
    ).strip()
    bundle = dict(
        schema="aps-vps-admin-bundle/1",
        source_git_head=head,
        files={name: (site / "scripts" / name).read_text() for name in FILES},
    )
    if subprocess.check_output(
        ["git", "status", "--porcelain"], cwd=site, text=True
    ).strip():
        raise ValueError("Commit the reviewed administration sources before VPS use")
    return dict(
        schema="aps-vps-admin-request/1",
        job_id=uuid4().hex,
        mode=mode,
        bundle=bundle,
        bundle_sha256=digest(bundle),
        plan=plan,
        plan_sha256=reference["report_sha256"],
        expected_api_container_id=API,
        expected_database_container_id=DATABASE,
    )


def transport(value, host_source):
    raw = canonical(value)
    if len(raw) > 8 * 1024**2:
        raise ValueError("Administration request size exceeded")
    command = [
        "ssh",
        "-4",
        "-T",
        "-oBatchMode=yes",
        "-oStrictHostKeyChecking=yes",
        "-oConnectTimeout=10",
        "jzis-vps2",
        shlex.join(["python3", "-B", "-c", host_source]),
    ]
    # Pace private metadata/code transfer as well as paper transfers. Spool
    # only bounded, noncredential output; SSH never receives DB credentials.
    import tempfile

    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as error:
        process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=output, stderr=error
        )
        started = time.monotonic()
        try:
            for offset in range(0, len(raw), 65536):
                process.stdin.write(raw[offset : offset + 65536])
                process.stdin.flush()
                due = started + min(len(raw), offset + 65536) / (1024**2)
                if due > time.monotonic():
                    time.sleep(due - time.monotonic())
            process.stdin.close()
            code = process.wait(timeout=1500)
        except BaseException:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
            raise
        output.seek(0)
        answer = output.read(8 * 1024**2 + 1)
    if len(answer) > 8 * 1024**2:
        raise ValueError("Bounded administration response exceeded")
    value = json.loads(answer)
    if code:
        raise ValueError(
            "VPS administration held: "
            + str(value.get("stage"))
            + ":"
            + str(value.get("error_type"))
            + ":"
            + str(value.get("reason"))
        )
    return value


def worker(mode):
    before = hashlib.sha256(
        (ROOT / "ner/campaign/budget.sqlite3").read_bytes()
    ).hexdigest()
    value = request(ROOT, SITE, mode)
    host = SITE / "scripts/aps_ner_vps_admin_host.py"
    sources = {
        str(SITE / "scripts" / name): hashlib.sha256(
            (SITE / "scripts" / name).read_bytes()
        ).hexdigest()
        for name in (*FILES, host.name)
    }
    observed = transport(value, host.read_text())
    if any(
        hashlib.sha256(Path(path).read_bytes()).hexdigest() != pin
        for path, pin in sources.items()
    ):
        raise ValueError("Administration sources changed during work")
    after = hashlib.sha256(
        (ROOT / "ner/campaign/budget.sqlite3").read_bytes()
    ).hexdigest()
    if before != after or observed["preflight"]["plan_sha256"] != value["plan_sha256"]:
        raise ValueError("Ledger or pinned preflight result changed")
    observed.update(
        source_files_sha256=sources,
        host_transport_sha256=sources[str(host)],
        budget_file_unchanged=True,
        provider_calls=0,
        paper_downloads=0,
        paper_deletions=0,
    )
    path = ROOT / "reports" / ("vps-administration-" + digest(observed) + ".json")
    with path.open("xb") as stream:
        os.chmod(path, 0o600)
        stream.write(json.dumps(observed, ensure_ascii=False, indent=2).encode())
        stream.flush()
        os.fsync(stream.fileno())
    reference = dict(report_path=str(path), report_sha256=digest(observed))
    from ingestion.materials_ner.aps_resources import write_state

    write_state(ROOT / "state/campaign/vps-administration-current.json", reference)
    print(json.dumps(reference))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode", choices=("preflight", "backup"), default="preflight", nargs="?"
    )
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    sys.path.insert(
        0, str(PROJECT / "runtime/materials-aps-ner-software/current/site/ingestion")
    )
    if args.worker:
        worker(args.mode)
    else:
        from ingestion.materials_ner.aps_resources import guarded_process

        with (ROOT / "state/campaign/controller.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            log = (
                ROOT
                / "reports"
                / ("aps-vps-administration-" + args.mode + "-" + uuid4().hex + ".log")
            )
            receipt = guarded_process(
                ROOT,
                [
                    sys.executable,
                    "-B",
                    str(Path(__file__).resolve()),
                    args.mode,
                    "--worker",
                ],
                output=log,
            )
            print(json.dumps(receipt))
            raise SystemExit(receipt["exit_code"])
