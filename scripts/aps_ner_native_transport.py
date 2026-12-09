"""Fresh Mac source to a bounded private VPS pending-intake job, default verify."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

from aps_ner_vps_admin import API as SERVICE_CONTAINER, ROOT, PROJECT, SITE, load_plan

SCRIPTS = (
    "aps_ner_native_worker.py",
    "aps_ner_vps_admin_worker.py",
    "materials_aps_source_capsule.py",
    "materials_aps_mainline_source_capsule.py",
    "materials_aps_mainline_intake_bridge.py",
    "materials_aps_source_sections.py",
    "materials_aps_native_intake.py",
    "materials_aps_catalogue_review.py",
    "materials_aps_catalogue_registration.py",
    "materials_aps_ner_target.py",
    "materials_aps_ner_canonical.py",
    "materials_aps_ner_projection.py",
    "aps_ner_verified_source.py",
    "aps_ner_verified_source_worker.py",
)
INGESTION = (
    "ingestion/ingestion/__init__.py",
    "ingestion/ingestion/materials_ner/__init__.py",
    "ingestion/ingestion/materials_ner/contract.py",
    "ingestion/ingestion/materials_ner/quantities.py",
    "ingestion/ingestion/extract/__init__.py",
    "ingestion/ingestion/extract/scientific_values.py",
)
LIMIT = 48 * 1024**2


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


def bundle(site):
    if subprocess.check_output(
        ["git", "status", "--porcelain"], cwd=site, text=True
    ).strip():
        raise ValueError("Commit the concrete native transport sources before VPS use")
    head = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=site, text=True
    ).strip()
    tracked = (
        subprocess.check_output(["git", "ls-files", "-z", "--", "api"], cwd=site)
        .decode()
        .split("\0")
    )
    paths = [
        name
        for name in tracked
        if name.endswith(".py") and not name.startswith(("api/tests/", "api/alembic/"))
    ]
    paths += ["scripts/" + name for name in SCRIPTS] + list(INGESTION)
    files = {}
    for name in paths:
        path = site / name
        if path.resolve(strict=True) != path:
            raise ValueError("Native software source path changed")
        files[name] = path.read_text()
    if (
        len(files) > 512
        or sum(len(text.encode()) for text in files.values()) > 8 * 1024**2
    ):
        raise ValueError("Native software bundle exceeds fixed bounds")
    return dict(schema="aps-native-runtime-bundle/1", source_git_head=head, files=files)


def retain(root, prefix, value):
    pin = digest(value)
    path = root / "reports" / (prefix + pin + ".json")
    raw = (
        json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2) + "\n"
    ).encode()
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("Immutable native artifact changed")
    else:
        with path.open("xb") as stream:
            os.chmod(path, 0o600)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    return dict(report_path=str(path), report_sha256=pin)


def publish_reference(root, reference):
    """Local metadata only; no import from the separate frozen NER package."""
    path = Path(reference["report_path"])
    if (
        set(reference) != {"report_path", "report_sha256"}
        or not path.is_relative_to(root / "reports")
        or path.resolve(strict=True) != path
        or digest(json.loads(path.read_bytes())) != reference["report_sha256"]
    ):
        raise ValueError("Retained native observation reference changed")
    pointer = root / "state/campaign/private-native-transport-current.json"
    if pointer.parent.resolve(strict=True) != pointer.parent:
        raise ValueError("Native metadata directory changed")
    fd, temporary = tempfile.mkstemp(prefix=".native-current-", dir=pointer.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(json.dumps(reference, indent=2).encode())
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, pointer)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def transmit(value, host):
    data = canonical(value)
    if len(data) > LIMIT:
        raise ValueError("Private source transport exceeds fixed bounds")
    argv = [
        "ssh",
        "-4",
        "-T",
        "-oBatchMode=yes",
        "-oStrictHostKeyChecking=yes",
        "-oConnectTimeout=10",
        "jzis-vps2",
        shlex.join(
            [
                "python3",
                "-B",
                "-c",
                host,
                value["bundle_sha256"],
                value["request"]["source_capsule_sha256"],
            ]
        ),
    ]
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(
            argv, stdin=subprocess.PIPE, stdout=output, stderr=errors
        )
        started = time.monotonic()
        try:
            for offset in range(0, len(data), 65536):
                process.stdin.write(data[offset : offset + 65536])
                process.stdin.flush()
                due = started + min(len(data), offset + 65536) / (1024**2)
                if due > time.monotonic():
                    time.sleep(due - time.monotonic())
            process.stdin.close()
            code = process.wait(timeout=750)
        except BaseException:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
            raise
        output.seek(0)
        raw = output.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("Private native response exceeds fixed bounds")
    answer = json.loads(raw)
    return code, answer


def selected_plan(root, plan_sha256=None):
    if plan_sha256 is None:
        return load_plan(root)
    if (
        not isinstance(plan_sha256, str)
        or re.fullmatch("[a-f0-9]{64}", plan_sha256) is None
    ):
        raise ValueError("aps_native_transport_explicit_plan_pin_required")
    path = (
        root / "reports" / ("aps-catalogue-registration-plan-" + plan_sha256 + ".json")
    )
    if path.resolve(strict=True) != path or path.stat().st_size > 4 * 1024**2:
        raise ValueError("aps_native_transport_explicit_plan_path_changed")
    value = json.loads(path.read_bytes())
    if (
        digest(value) != plan_sha256
        or value["schema"] not in {"aps-catalogue-registration-plan/1", "aps-catalogue-registration-plan/2", "aps-catalogue-registration-plan/3"}
        or value["scientific_acceptance"] is not False
        or value["published"] is not False
    ):
        raise ValueError("aps_native_transport_explicit_plan_changed")
    return dict(report_path=str(path), report_sha256=plan_sha256), value


def source_capsule_for_plan(root, plan, mainline_context_sha256=None):
    if mainline_context_sha256 is not None:
        if (
            not isinstance(mainline_context_sha256, str)
            or re.fullmatch("[a-f0-9]{64}", mainline_context_sha256) is None
        ):
            raise ValueError("aps_native_transport_mainline_context_pin_required")
        from materials_aps_mainline_source_capsule import prepare

        # Kinds come from the fresh native replay and per-anchor assessment.
        # No caller-supplied prose flag can replace that child.
        return prepare(root, plan, mainline_context_sha256)
    from materials_aps_source_capsule import prepare

    stage_path = (
        root
        / "imports/canonical-staging"
        / (plan["source"]["staging_sha256"] + ".json")
    )
    stage = json.loads(stage_path.read_bytes())
    if not stage["rows"] or not all(
        row.get("figure_scope_qualification") for row in stage["rows"]
    ):
        raise ValueError(
            "Native pilot requires explicitly reviewed figure source kinds"
        )
    return prepare(
        root, plan, {row["assertion_key"]: "figure" for row in stage["rows"]}
    )


def worker(mode, *, mainline_context_sha256=None, catalogue_plan_sha256=None):
    if (mainline_context_sha256 is None) != (catalogue_plan_sha256 is None):
        raise ValueError(
            "aps_native_transport_mainline_context_and_explicit_plan_required"
        )
    if mainline_context_sha256 is not None and not all(
        isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value)
        for value in (mainline_context_sha256, catalogue_plan_sha256)
    ):
        raise ValueError(
            "aps_native_transport_mainline_context_and_explicit_plan_required"
        )
    software = bundle(SITE)
    plan_ref, plan = selected_plan(ROOT, catalogue_plan_sha256)
    budget = ROOT / "ner/campaign/budget.sqlite3"
    budget_before = hashlib.sha256(budget.read_bytes()).hexdigest()
    host = SITE / "scripts/aps_ner_native_host.py"
    host_sha = hashlib.sha256(host.read_bytes()).hexdigest()
    capsule = source_capsule_for_plan(ROOT, plan, mainline_context_sha256)
    capsule_ref = retain(ROOT, "aps-fresh-source-capsule-", capsule)
    backup_ref = json.loads(
        (ROOT / "state/campaign/vps-administration-current.json").read_bytes()
    )
    backup_receipt = json.loads(Path(backup_ref["report_path"]).read_bytes())
    if digest(backup_receipt) != backup_ref["report_sha256"]:
        raise ValueError("Retained backup reference changed")
    request = dict(
        mode=mode,
        catalogue_plan=plan,
        catalogue_plan_sha256=plan_ref["report_sha256"],
        source_capsule=capsule,
        source_capsule_sha256=capsule_ref["report_sha256"],
        target=plan["observed_target"],
        backup=backup_receipt["backup"]["descriptor"],
    )
    value = dict(
        schema="aps-private-native-job/1",
        job_id=uuid4().hex,
        bundle=software,
        bundle_sha256=digest(software),
        request=request,
        expected_api_container_id=SERVICE_CONTAINER,
    )
    request_ref = retain(ROOT, "aps-private-native-request-", value)
    code, answer = transmit(value, host.read_text())
    if (
        hashlib.sha256(host.read_bytes()).hexdigest() != host_sha
        or bundle(SITE) != software
    ):
        raise ValueError(
            "Native software changed during dispatch; inspect retained request and job"
        )
    if hashlib.sha256(budget.read_bytes()).hexdigest() != budget_before:
        raise ValueError("NER budget ledger changed during native dispatch")
    result = dict(
        schema="aps-private-native-transport-observation/1",
        source_git_head=software["source_git_head"],
        request=request_ref,
        capsule=capsule_ref,
        result=answer,
        exit_code=code,
        host_source_sha256=host_sha,
        budget_file_unchanged=True,
        provider_calls=0,
        paper_downloads=0,
        paper_deletions=0,
        published=False,
    )
    reference = retain(ROOT, "aps-private-native-transport-", result)
    publish_reference(ROOT, reference)
    print(json.dumps(reference))
    if code:
        raise SystemExit(code)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode",
        choices=("verify", "dry-run", "write-pending"),
        default="verify",
        nargs="?",
    )
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--mainline-context-sha256")
    parser.add_argument("--catalogue-plan-sha256")
    args = parser.parse_args()
    sys.path[:0] = [
        str(PROJECT / "runtime/materials-aps-ner-software/current/site/ingestion")
    ]
    if args.worker:
        # Current API projection/SQL code remains separate from the frozen
        # source child. Put current API/contract paths first in this parent.
        sys.path[:0] = [str(SITE / x) for x in ("scripts", "api", "ingestion")]
        worker(
            args.mode,
            mainline_context_sha256=args.mainline_context_sha256,
            catalogue_plan_sha256=args.catalogue_plan_sha256,
        )
    else:
        from ingestion.materials_ner.aps_resources import guarded_process

        with (ROOT / "state/campaign/controller.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            log = (
                ROOT
                / "reports"
                / ("aps-private-native-" + args.mode + "-" + uuid4().hex + ".log")
            )
            child = [
                str(PROJECT / "runtime/api-venv/bin/python"),
                "-B",
                str(Path(__file__).resolve()),
                args.mode,
                "--worker",
            ]
            if args.mainline_context_sha256 is not None:
                child += ["--mainline-context-sha256", args.mainline_context_sha256]
            if args.catalogue_plan_sha256 is not None:
                child += ["--catalogue-plan-sha256", args.catalogue_plan_sha256]
            result = guarded_process(
                ROOT,
                child,
                output=log,
            )
            print(json.dumps(result))
            raise SystemExit(result["exit_code"])
