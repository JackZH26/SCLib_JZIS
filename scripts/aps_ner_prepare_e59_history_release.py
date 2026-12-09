"""Freeze a finite historical-capsule route without activating the runtime."""

import json
from pathlib import Path
import shutil

from aps_ner_prepare_throughput_release import raw_json, pin, replace_once
from aps_ner_vp_repair_stage import require_guard

PARENT = "e59b2c7cb86fcdbc4f7242ea1e89ff5e82e8522010172e6d5bf2e8df5982f2b9"
PACKAGE = "ingestion/ingestion/materials_ner/"
MODULE = PACKAGE + "aps_e59_history_route.py"
ROUTER = PACKAGE + "aps_candidate_repair.py"


def transform(content, modules):
    if set(modules) != {MODULE} or MODULE in content:
        raise ValueError("aps_e59_candidate_module_set_changed")
    changed = {**content, **modules}
    changed[ROUTER] = replace_once(
        content[ROUTER],
        b"    capsule = read_object(folder/'repair.json')\n",
        b"    from .aps_e59_history_route import KNOWN, verify_packet as verify_history\n"
        b"    if pin in KNOWN:\n"
        b"        return verify_history(root, workdir, path, packet)\n"
        b"    capsule = read_object(folder/'repair.json')\n",
    )
    for name in (MODULE, ROUTER):
        compile(changed[name], name, "exec")
    return changed


def prepare(root):
    root = Path(root).resolve(strict=True)
    require_guard(root)
    software = root.parent / "materials-aps-ner-software"
    parent = software / "releases" / PARENT
    if (software / "current").resolve() != parent:
        raise ValueError("aps_e59_candidate_active_parent_changed")
    raw = (parent / "manifest.json").read_bytes()
    if pin(raw) != PARENT:
        raise ValueError("aps_e59_candidate_manifest_changed")
    manifest = json.loads(raw)
    content = {}
    for name, expected in manifest["files"].items():
        path = parent / "site" / name
        if path.resolve(strict=True) != path or not path.is_relative_to(parent / "site") or ".." in Path(name).parts:
            raise ValueError("aps_e59_candidate_parent_path")
        raw = path.read_bytes()
        if pin(raw) != expected:
            raise ValueError("aps_e59_candidate_parent_file_changed")
        content[name] = raw
    site = Path(__file__).resolve().parents[1]
    changed = transform(content, {MODULE: (site / MODULE).read_bytes()})
    if shutil.disk_usage(root).free < 100 * 1024**3 + 2 * sum(map(len, changed.values())):
        raise ValueError("aps_e59_candidate_disk_floor")
    encoded = raw_json({**manifest, "files": {k: pin(v) for k, v in sorted(changed.items())}})
    release = software / "releases" / pin(encoded)
    for name, raw in [*[("site/" + k, v) for k, v in changed.items()], ("manifest.json", encoded)]:
        path = release / name
        if path.exists():
            if path.is_symlink() or path.read_bytes() != raw:
                raise ValueError("aps_e59_candidate_frozen_file_changed")
        else:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with path.open("xb") as stream:
                path.chmod(0o600)
                stream.write(raw)
    report = dict(
        schema="aps-e59-history-router-candidate/1",
        parent_release=PARENT,
        release=release.name,
        file_count=len(changed),
        added_files=[MODULE],
        changed_files=sorted(k for k in content if content[k] != changed[k]),
        installed=False,
        provider_calls=0,
        scientific_acceptance=False,
        published=False,
        history_compatibility_verified=False,
        wn_overlay_integrated=False,
        native_compatibility_verified=False,
    )
    raw = raw_json(report)
    path = root / "reports" / ("aps-e59-history-router-candidate-" + pin(raw) + ".json")
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("aps_e59_candidate_report_changed")
    else:
        with path.open("xb") as stream:
            path.chmod(0o600)
            stream.write(raw)
    return dict(report_path=str(path), report_sha256=pin(raw), release=release.name)
