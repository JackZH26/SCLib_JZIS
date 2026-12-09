"""Frozen, offline verification of a pending transition inspection capsule."""

import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import sqlite3
import sys


def require(ok, reason):
    if not ok:
        raise ValueError("aps_transition_source_worker_" + reason)


def protected(root):
    from ingestion.materials_ner.contract import digest

    result = {
        "files": {},
        "rows": {},
        "active": str(
            (root.parent / "materials-aps-ner-software/current").resolve(strict=True)
        ),
    }
    for name, table, order in (
        ("ner/campaign/budget.sqlite3", "attempts", "job_id"),
        ("state/campaign/queue.sqlite3", "papers", "ordinal"),
    ):
        with sqlite3.connect((root / name).as_uri() + "?mode=ro", uri=True) as db:
            db.row_factory = sqlite3.Row
            result["rows"][table] = digest(
                [dict(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY {order}")]
            )
            if table == "attempts":
                result["rows"]["campaign_hold"] = digest(
                    [dict(r) for r in db.execute("SELECT * FROM campaign_hold")]
                )
    for prefix in (
        "control",
        "state/campaign",
        "state/local-cache",
        "reviews",
        "imports",
    ):
        for path in sorted((root / prefix).rglob("*")):
            require(not path.is_symlink(), "protected_symlink")
            if (
                path.is_file()
                and path.suffix == ".json"
                and path.name != "resources.json"
            ):
                result["files"][str(path.relative_to(root))] = hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()
    return result


def rejected_pending(root, pin):
    from ingestion.materials_ner.aps_control import WorkflowHold
    import aps_ner_verified_source_worker as native

    expected = root / "imports/canonical-staging" / (pin + ".json")
    require(not expected.exists(), "pending_capsule_already_staged")
    try:
        native.verify_staging(root, pin)
    except FileNotFoundError as error:
        require(
            Path(error.filename) == expected and not expected.exists(),
            "unexpected_native_missing_path",
        )
        return dict(
            error_type=type(error).__name__,
            missing_staging=str(expected.relative_to(root)),
            actual_worker_sha256=hashlib.sha256(
                Path(native.__file__).read_bytes()
            ).hexdigest(),
        )
    except WorkflowHold as error:
        causes = []
        current = error
        while current is not None:
            causes.append(str(current))
            current = current.__cause__
        require(
            any("missing regular file: " + pin + ".json" == s for s in causes)
            and not expected.exists(),
            "unexpected_native_rejection",
        )
        return dict(
            error_type=type(error).__name__,
            causes=causes,
            missing_staging=str(expected.relative_to(root)),
            actual_worker_sha256=hashlib.sha256(
                Path(native.__file__).read_bytes()
            ).hexdigest(),
        )
    raise ValueError("aps_transition_source_worker_pending_capsule_accepted")


def run(root, mode, pin=None):
    from ingestion.materials_ner import aps_tc_transition_capsule as capsule
    from ingestion.materials_ner import aps_capacity
    from ingestion.materials_ner.contract import digest
    import aps_ner_cohort500 as cohort

    root = Path(root).resolve(strict=True)
    aps_capacity.MIN_FREE = max(aps_capacity.MIN_FREE, 100 * 1024**3)
    cohort.supervised(root)
    with (root / "state/campaign/controller.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            fcntl.flock(lock, fcntl.LOCK_UN)
            raise ValueError("aps_transition_source_worker_parent_lock_required")
    release = Path(capsule.__file__).resolve().parents[4]
    raw = (release / "manifest.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == release.name, "release_manifest_changed")
    manifest = json.loads(raw)
    for relative, expected in manifest["files"].items():
        path = release / "site" / relative
        require(
            path.resolve(strict=True) == path
            and path.is_relative_to(release / "site")
            and hashlib.sha256(path.read_bytes()).hexdigest() == expected,
            "frozen_source_changed",
        )
    before = protected(root)
    require(
        Path(before["active"]).name
        == "de97638916678753c49a307060d123014d51e14fb5b73357ad6171d415950f58",
        "active_changed",
    )
    if mode == "prepare":
        require(pin is None, "prepare_has_no_existing_pin")
        path, value = capsule.prepare(root)
    else:
        require(mode == "verify", "unsupported_mode")
        path, value = capsule.verify(root, pin)
    rejection = rejected_pending(root, digest(value))
    imported = {}
    for name, module in tuple(sys.modules.items()):
        if (name == "ingestion" or name.startswith("ingestion.")) and getattr(
            module, "__file__", None
        ):
            file = Path(module.__file__).resolve()
            require(file.is_relative_to(release / "site"), "unfrozen_import")
            relative = str(file.relative_to(release / "site"))
            sha = hashlib.sha256(file.read_bytes()).hexdigest()
            require(manifest["files"].get(relative) == sha, "imported_source_changed")
            imported[relative] = sha
    require(protected(root) == before, "production_changed")
    return dict(
        schema="aps-transition-source-verification/1",
        mode=mode,
        capsule_path=str(path),
        capsule_sha256=digest(value),
        frozen_release=release.name,
        imported_source_files=imported,
        protected_sha256=digest(before),
        denominator=11,
        pending_source_audit=7,
        retained_sample_holds=4,
        native_issue_counts={
            rid: len(v["issues"]) for rid, v in value["native_validation"].items()
        },
        native_graphs_valid=sum(
            v["valid"] for v in value["native_validation"].values()
        ),
        actual_native_pending_rejection=rejection,
        source_replay_verified=True,
        ordinary_packet=False,
        native_source_admission=False,
        active_release_changed=False,
        new_api_requests=0,
        scientific_acceptance=False,
        published=False,
    )


if __name__ == "__main__":

    def offline(event, args):
        if event in {"socket.connect", "socket.getaddrinfo", "subprocess.Popen"}:
            raise RuntimeError("aps_transition_source_worker_offline_only")

    sys.addaudithook(offline)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--mode", choices=("prepare", "verify"), required=True)
    parser.add_argument("--pin")
    args = parser.parse_args()
    print(json.dumps(run(args.root, args.mode, args.pin), sort_keys=True), flush=True)
