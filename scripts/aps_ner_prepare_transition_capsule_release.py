"""Freeze an inspection-only verifier, preserving every active source file."""

import json
from pathlib import Path
import shutil

from aps_ner_prepare_throughput_release import raw_json, pin
from aps_ner_vp_repair_stage import require_guard

PARENT = "de97638916678753c49a307060d123014d51e14fb5b73357ad6171d415950f58"
MODULES = [
    "ingestion/ingestion/materials_ner/" + n + ".py"
    for n in (
        "aps_tc_transition_label",
        "aps_tc_transition_context",
        "aps_tc_transition_capsule",
    )
] + [
    "scripts/aps_ner_transition_source_worker.py",
    "scripts/aps_ner_verified_source_worker.py",
]


def prepare(root):
    root = Path(root).resolve(strict=True)
    require_guard(root)
    software = root.parent / "materials-aps-ner-software"
    parent = software / "releases" / PARENT
    if (software / "current").resolve(strict=True) != parent:
        raise ValueError("aps_transition_candidate_active_changed")
    manifest_raw = (parent / "manifest.json").read_bytes()
    if pin(manifest_raw) != PARENT:
        raise ValueError("aps_transition_candidate_parent_manifest_changed")
    manifest = json.loads(manifest_raw)
    content = {}
    for name, expected in manifest["files"].items():
        path = parent / "site" / name
        if (
            path.resolve(strict=True) != path
            or not path.is_relative_to(parent / "site")
            or pin(path.read_bytes()) != expected
        ):
            raise ValueError("aps_transition_candidate_parent_file_changed")
        content[name] = path.read_bytes()
    site = Path(__file__).resolve().parents[1]
    if set(MODULES).intersection(content):
        raise ValueError("aps_transition_candidate_must_only_add")
    added = {name: (site / name).read_bytes() for name in MODULES}
    for name, raw in added.items():
        compile(raw, name, "exec")
    combined = {**content, **added}
    if shutil.disk_usage(root).free < 100 * 1024**3 + 2 * sum(
        map(len, combined.values())
    ):
        raise ValueError("aps_transition_candidate_disk_floor")
    raw_manifest = raw_json(
        {
            **manifest,
            "files": {name: pin(raw) for name, raw in sorted(combined.items())},
        }
    )
    release = software / "releases" / pin(raw_manifest)
    for name, raw in [
        *[("site/" + name, raw) for name, raw in combined.items()],
        ("manifest.json", raw_manifest),
    ]:
        path = release / name
        if path.exists():
            if path.is_symlink() or path.read_bytes() != raw:
                raise ValueError("aps_transition_candidate_immutable_file_changed")
        else:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with path.open("xb") as stream:
                path.chmod(0o600)
                stream.write(raw)
    report = dict(
        schema="aps-transition-inspection-candidate/1",
        parent_release=PARENT,
        release=release.name,
        original_files_unchanged=len(content),
        added_files=MODULES,
        changed_files=[],
        installed=False,
        ordinary_repair_router_changed=False,
        public_source_capsule_allowlist_changed=False,
        provider_calls=0,
        native_source_admission=False,
        scientific_acceptance=False,
        published=False,
    )
    raw = raw_json(report)
    path = (
        root / "reports" / ("aps-transition-inspection-candidate-" + pin(raw) + ".json")
    )
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("aps_transition_candidate_report_changed")
    else:
        with path.open("xb") as stream:
            path.chmod(0o600)
            stream.write(raw)
    return dict(report_path=str(path), report_sha256=pin(raw), release=release.name)
