"""Prepare a bounded source-review stage without dispatch or production changes."""

import argparse
import fcntl
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

RELEASE = "92ac6f5388783f6b2fddeb8a850084f96811c465a4adfbefec62a2b5ad92aa50"
MODULE = "aps_tc_transition_review_stage.py"
WORKER = "aps_ner_transition_review_stage_worker.py"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_transition_review_stage_worker_" + reason)


def source_release(root):
    release = root.parent / "materials-aps-ner-software/releases" / RELEASE
    raw = (release / "manifest.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == RELEASE, "manifest_changed")
    manifest = json.loads(raw)
    for rel, pin in manifest["files"].items():
        file = release / "site" / rel
        require(
            file.resolve(strict=True) == file
            and hashlib.sha256(file.read_bytes()).hexdigest() == pin,
            "frozen_file_changed",
        )
    return release, manifest


def freeze(root):
    from ingestion.materials_ner.aps_capacity import capacity_write
    from ingestion.materials_ner.contract import canonical, digest

    source_release(root)
    site = Path(__file__).resolve().parents[1]
    raw = {
        MODULE: (site / "ingestion/ingestion/materials_ner" / MODULE).read_bytes(),
        WORKER: Path(__file__).read_bytes(),
    }
    for name, content in raw.items():
        compile(content, name, "exec")
    manifest = dict(
        schema="aps-transition-review-stage-code/1",
        source_release=RELEASE,
        files={k: hashlib.sha256(v).hexdigest() for k, v in raw.items()},
    )
    folder = root / "reports/transition-review-stage-code" / digest(manifest)
    for name, content in raw.items():
        capacity_write(root, folder / name, content)
    capacity_write(root, folder / "manifest.json", canonical(manifest).encode())
    return dict(
        code_pin=digest(manifest),
        source_release=RELEASE,
        new_api_requests=0,
        installed=False,
    )


def run(root, mode, code_pin=None, report_pin=None):
    from ingestion.materials_ner import aps_capacity
    from ingestion.materials_ner.contract import canonical, digest
    import aps_ner_cohort500 as cohort
    from aps_ner_transition_source_worker import protected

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
            raise ValueError("aps_transition_review_stage_worker_parent_lock_required")
    before = protected(root)
    require(
        Path(before["active"]).name
        == "de97638916678753c49a307060d123014d51e14fb5b73357ad6171d415950f58",
        "active_changed",
    )
    if mode == "freeze":
        result = freeze(root)
    else:
        require(
            isinstance(code_pin, str)
            and len(code_pin) == 64
            and all(c in "0123456789abcdef" for c in code_pin),
            "code_pin",
        )
        folder = root / "reports/transition-review-stage-code" / code_pin
        require(folder.resolve(strict=True) == folder, "code_path")
        raw = (folder / "manifest.json").read_bytes()
        require(hashlib.sha256(raw).hexdigest() == code_pin, "code_manifest_changed")
        code = json.loads(raw)
        require(
            code["source_release"] == RELEASE
            and set(code["files"]) == {MODULE, WORKER},
            "code_identity",
        )
        for name, pin in code["files"].items():
            path = folder / name
            require(
                path.resolve(strict=True) == path
                and hashlib.sha256(path.read_bytes()).hexdigest() == pin,
                "code_changed",
            )
        require(Path(__file__).resolve() == folder / WORKER, "unfrozen_worker")
        release, manifest = source_release(root)
        name = "ingestion.materials_ner.aps_tc_transition_review_stage"
        spec = importlib.util.spec_from_file_location(name, folder / MODULE)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        value = module.derive(root)
        pin = digest(value)
        path = root / "reports/transition-review-stage-projections" / (pin + ".json")
        if mode == "prepare":
            require(report_pin is None, "prepare_existing_pin")
            aps_capacity.capacity_write(root, path, canonical(value).encode())
        else:
            require(
                mode == "verify" and report_pin == pin, "independent_replay_changed"
            )
            require(
                path.resolve(strict=True) == path
                and path.read_bytes() == canonical(value).encode(),
                "saved_projection_changed",
            )
        imports = {}
        for name, imported in tuple(sys.modules.items()):
            if (name == "ingestion" or name.startswith("ingestion.")) and getattr(
                imported, "__file__", None
            ):
                file = Path(imported.__file__).resolve()
                if file == folder / MODULE:
                    continue
                require(file.is_relative_to(release / "site"), "unfrozen_import")
                rel = str(file.relative_to(release / "site"))
                sha = hashlib.sha256(file.read_bytes()).hexdigest()
                require(manifest["files"].get(rel) == sha, "imported_source_changed")
                imports[rel] = sha
        result = dict(
            schema="aps-transition-review-stage-source-replay/1",
            mode=mode,
            report_path=str(path),
            report_sha256=pin,
            code_pin=code_pin,
            frozen_source_release=RELEASE,
            imported_source_files=imports,
            denominator=11,
            pending_source_rows=7,
            retained_sample_holds=4,
            request_count=len(value["requests"]),
            request_bytes=sum(r["request_bytes"] for r in value["requests"]),
            history_request_files=value["history"]["retained_request_files_checked"],
            history_synthetic_missing_requests=2,
            related_coverage_diagnostic_parts=len(
                value["history"]["related_coverage_diagnostic_parts"]
            ),
            related_positive_source_audit_cases=len(
                value["history"]["related_positive_source_audit_cases"]
            ),
            same_scientific_core_matches=len(
                value["history"]["same_scientific_core_matches"]
            ),
            independent_source_replay_verified=True,
            original_native_issues_retained=14,
            residual_coverage_obligations=7,
            new_api_requests=0,
            execution_ready=False,
            native_intake_authorized=False,
            scientific_acceptance=False,
            published=False,
        )

    require(protected(root) == before, "production_changed")
    return dict(result, protected_sha256=digest(before), active_release_changed=False)


if __name__ == "__main__":

    def offline(event, args):
        if event in {"socket.connect", "socket.getaddrinfo", "subprocess.Popen"}:
            raise RuntimeError("aps_transition_review_stage_worker_offline_only")

    sys.addaudithook(offline)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument(
        "--mode", choices=("freeze", "prepare", "verify"), required=True
    )
    parser.add_argument("--code-pin")
    parser.add_argument("--report-pin")
    args = parser.parse_args()
    print(
        json.dumps(
            run(args.root, args.mode, args.code_pin, args.report_pin), sort_keys=True
        ),
        flush=True,
    )
