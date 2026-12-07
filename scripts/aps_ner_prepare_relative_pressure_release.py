"""Freeze a relative-pressure review router; never activate a candidate."""

import argparse
import json
from pathlib import Path
import shutil

from aps_ner_prepare_throughput_release import raw_json, pin, replace_once
from aps_ner_vp_repair_stage import require_guard

PARENT = "387017535042ce7d49afbccdb1688350caabb90ae22cdb51e9e4e788049fc939"
PACKAGE = "ingestion/ingestion/materials_ner/"
MODULES = [
    PACKAGE + n
    for n in ("aps_relative_pressure_review.py", "aps_relative_pressure_overlay.py")
]
ROUTER = PACKAGE + "aps_candidate_repair.py"


def transform(content, modules):
    if set(modules) != set(MODULES) or set(modules).intersection(content):
        raise ValueError("aps_relative_overlay_module_set_changed")
    changed = {**content, **modules}
    changed[ROUTER] = replace_once(
        content[ROUTER],
        b"    capsule = read_object(folder/'repair.json')\n",
        b"    capsule = read_object(folder/'repair.json')\n"
        b"    if capsule.get('schema') == 'aps-relative-pressure-review-overlay-capsule/1':\n"
        b"        from .aps_relative_pressure_overlay import verify_packet as verify_overlay\n"
        b"        return verify_overlay(root, workdir, path, packet)\n",
    )
    review = PACKAGE + "aps_review.py"
    changed[review] = replace_once(
        content[review],
        b"                if row.get('field_scope_qualification'):\n",
        b"                if row.get('relative_pressure_review_overlay'):\n"
        b"                    from .aps_relative_pressure_overlay import attach_core\n"
        b"                    attach_core(row, record, packet, context_version)\n"
        b"                if row.get('field_scope_qualification'):\n",
    )
    changed[review] = replace_once(
        changed[review],
        b"    figure_evidence=None\n",
        b"    for case in cases:\n"
        b"        if case['core_to_verify'].get('reported_pressure_uncertainty'):\n"
        b"            _check(sheet.get('review_context_policy') == 'aps-source-review-context/4', 'relative pressure context changed')\n"
        b"            from .aps_relative_pressure_overlay import attach_contract\n"
        b"            attach_contract(case)\n"
        b"    figure_evidence=None\n",
    )
    for name, raw in changed.items():
        if name.endswith(".py"):
            compile(raw, name, "exec")
    return changed


def prepare(root):
    root = Path(root).resolve(strict=True)
    require_guard(root)
    software = root.parent / "materials-aps-ner-software"
    parent = software / "releases" / PARENT
    if (software / "current").resolve() != parent:
        raise ValueError("aps_relative_overlay_active_parent_changed")
    raw = (parent / "manifest.json").read_bytes()
    if pin(raw) != PARENT:
        raise ValueError("aps_relative_overlay_parent_manifest_changed")
    manifest = json.loads(raw)
    content = {}
    for name, expected in manifest["files"].items():
        path = parent / "site" / name
        if (
            path.resolve() != path
            or not path.is_relative_to(parent / "site")
            or ".." in Path(name).parts
        ):
            raise ValueError("aps_relative_overlay_parent_path")
        raw = path.read_bytes()
        if pin(raw) != expected:
            raise ValueError("aps_relative_overlay_parent_file_changed")
        content[name] = raw
    site = Path(__file__).resolve().parents[1]
    changed = transform(content, {n: (site / n).read_bytes() for n in MODULES})
    if shutil.disk_usage(root).free < 100 * 1024**3 + 2 * sum(
        map(len, changed.values())
    ):
        raise ValueError("aps_relative_overlay_disk_floor")
    encoded = raw_json(
        {**manifest, "files": {k: pin(v) for k, v in sorted(changed.items())}}
    )
    release = software / "releases" / pin(encoded)
    for name, raw in [
        *[("site/" + k, v) for k, v in changed.items()],
        ("manifest.json", encoded),
    ]:
        path = release / name
        if path.exists():
            if path.is_symlink() or path.read_bytes() != raw:
                raise ValueError("aps_relative_overlay_frozen_file_changed")
        else:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with path.open("xb") as stream:
                path.chmod(0o600)
                stream.write(raw)
    report = dict(
        schema="aps-relative-pressure-overlay-candidate/1",
        parent_release=PARENT,
        release=release.name,
        file_count=len(changed),
        added_files=MODULES,
        changed_files=sorted(k for k in content if content[k] != changed[k]),
        installed=False,
        provider_calls=0,
        scientific_acceptance=False,
        published=False,
        generic_repair_apply_support=False,
        native_compatibility_verified=False,
    )
    raw = raw_json(report)
    path = (
        root
        / "reports"
        / ("aps-relative-pressure-overlay-candidate-" + pin(raw) + ".json")
    )
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("aps_relative_overlay_report_changed")
    else:
        with path.open("xb") as stream:
            path.chmod(0o600)
            stream.write(raw)
    return dict(report_path=str(path), report_sha256=pin(raw), release=release.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    print(json.dumps(prepare(parser.parse_args().root)))
