"""Freeze a two-window criterion-context router alongside pressure qualifiers."""

import argparse
import json
from pathlib import Path
import shutil

from aps_ner_prepare_throughput_release import raw_json, pin, replace_once
from aps_ner_vp_repair_stage import require_guard

PARENT = "8de81769c37c3bbcd5a6cecd3753575757066dcc679ee75a6c719716622025ad"
ACTIVE = "387017535042ce7d49afbccdb1688350caabb90ae22cdb51e9e4e788049fc939"
PACKAGE = "ingestion/ingestion/materials_ner/"
MODULES = [PACKAGE + "aps_laniga_context_overlay.py"]
ROUTER = PACKAGE + "aps_candidate_repair.py"


def transform(content, modules):
    if set(modules) != set(MODULES) or set(modules).intersection(content):
        raise ValueError("aps_laniga_release_module_set_changed")
    changed = {**content, **modules}
    changed[ROUTER] = replace_once(
        content[ROUTER],
        b"    capsule = read_object(folder/'repair.json')\n",
        b"    capsule = read_object(folder/'repair.json')\n"
        b"    if capsule.get('schema') == 'aps-laniga-criterion-context-overlay-capsule/1':\n"
        b"        from .aps_laniga_context_overlay import verify_packet as verify_overlay\n"
        b"        return verify_overlay(root, workdir, path, packet)\n",
    )
    review = PACKAGE + "aps_review.py"
    changed[review] = replace_once(
        content[review],
        b"                if row.get('relative_pressure_review_overlay'):\n",
        b"                if row.get('laniga_criterion_context_overlay'):\n"
        b"                    from .aps_laniga_context_overlay import attach_row\n"
        b"                    attach_row(row, record, packet, context_version)\n"
        b"                if row.get('relative_pressure_review_overlay'):\n",
    )
    changed[review] = replace_once(
        changed[review],
        b"    figure_evidence=None\n",
        b"    for index, case in enumerate(cases):\n"
        b"        row = rows[case['row_id']]\n"
        b"        if row.get('laniga_criterion_context_overlay'):\n"
        b"            from .aps_laniga_context_overlay import attach_context\n"
        b"            cases[index] = attach_context(case, row, bundles[row['bundle_sha256']], sheet.get('review_context_policy'))\n"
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
    if (software / "current").resolve() != software / "releases" / ACTIVE:
        raise ValueError("aps_laniga_release_active_parent_changed")
    raw = (parent / "manifest.json").read_bytes()
    if pin(raw) != PARENT:
        raise ValueError("aps_laniga_release_parent_manifest_changed")
    manifest = json.loads(raw)
    content = {}
    for name, expected in manifest["files"].items():
        path = parent / "site" / name
        if (
            path.resolve() != path
            or not path.is_relative_to(parent / "site")
            or ".." in Path(name).parts
        ):
            raise ValueError("aps_laniga_release_parent_path")
        raw = path.read_bytes()
        if pin(raw) != expected:
            raise ValueError("aps_laniga_release_parent_file_changed")
        content[name] = raw
    site = Path(__file__).resolve().parents[1]
    changed = transform(content, {n: (site / n).read_bytes() for n in MODULES})
    if shutil.disk_usage(root).free < 100 * 1024**3 + 2 * sum(
        map(len, changed.values())
    ):
        raise ValueError("aps_laniga_release_disk_floor")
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
                raise ValueError("aps_laniga_release_frozen_file_changed")
        else:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with path.open("xb") as stream:
                path.chmod(0o600)
                stream.write(raw)
    report = dict(
        schema="aps-laniga-context-overlay-candidate/1",
        parent_release=PARENT,
        active_release=ACTIVE,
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
        / ("aps-laniga-context-overlay-candidate-" + pin(raw) + ".json")
    )
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("aps_laniga_release_report_changed")
    else:
        with path.open("xb") as stream:
            path.chmod(0o600)
            stream.write(raw)
    return dict(report_path=str(path), report_sha256=pin(raw), release=release.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    print(json.dumps(prepare(parser.parse_args().root)))
