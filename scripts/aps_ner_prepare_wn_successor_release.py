"""Freeze the exact complete-review control route without changing science inputs."""

import json
from pathlib import Path
import shutil

from aps_ner_prepare_throughput_release import raw_json, pin, replace_once
from aps_ner_vp_repair_stage import require_guard

PARENT = "7298719f14335e95a8061a91547486f4280fed39f7b6e867b116599b5b019519"
ACTIVE = "e59b2c7cb86fcdbc4f7242ea1e89ff5e82e8522010172e6d5bf2e8df5982f2b9"
MODULE = "ingestion/ingestion/materials_ner/aps_wn_review_successor.py"
CAMPAIGN = "scripts/aps_ner_campaign.py"


def transform(content, module):
    if MODULE in content or content[CAMPAIGN].count(b"incomplete.replay_if_present(") != 2:
        raise ValueError("aps_wn_successor_parent_control_changed")
    changed = {**content, MODULE: module}
    changed[CAMPAIGN] = replace_once(
        content[CAMPAIGN], b"def completed_audit(root, batch, packets, *, required_context_version=None):\n",
        b"def pending_source_audit(root, batch, packets):\n"
        b"    from ingestion.materials_ner.aps_wn_review_successor import replay_if_present\n"
        b"    return replay_if_present(root, batch, packets)\n\n\n"
        b"def completed_audit(root, batch, packets, *, required_context_version=None):\n",
    ).replace(b"incomplete.replay_if_present(", b"pending_source_audit(")
    for name in (MODULE, CAMPAIGN):
        compile(changed[name], name, "exec")
    return changed


def prepare(root):
    from ingestion.materials_ner.aps_wn_reviewed_overlay import compiler_identity
    from ingestion.materials_ner.aps_control import put_once

    root = Path(root).resolve(strict=True)
    require_guard(root)
    software = root.parent / "materials-aps-ner-software"
    if (software / "current").resolve().name != ACTIVE:
        raise ValueError("aps_wn_successor_active_changed")
    parent = software / "releases" / PARENT
    raw = (parent / "manifest.json").read_bytes()
    if pin(raw) != PARENT:
        raise ValueError("aps_wn_successor_parent_manifest")
    manifest = json.loads(raw)
    content = {}
    for name, expected in manifest["files"].items():
        path = parent / "site" / name
        if path.resolve(strict=True) != path or not path.is_relative_to(parent / "site"):
            raise ValueError("aps_wn_successor_parent_path")
        content[name] = path.read_bytes()
        if pin(content[name]) != expected:
            raise ValueError("aps_wn_successor_parent_bytes")
    source = Path(__file__).resolve().parents[1] / MODULE
    changed = transform(content, source.read_bytes())
    identity = compiler_identity()
    for name, expected in identity.items():
        relative = name if name.startswith("scripts/") else "ingestion/ingestion/materials_ner/" + name
        if pin(content[relative]) != expected or changed[relative] != content[relative]:
            raise ValueError("aps_wn_successor_science_compiler_changed")
    if shutil.disk_usage(root).free < 100 * 1024**3 + 2 * sum(map(len, changed.values())):
        raise ValueError("aps_wn_successor_disk_floor")
    encoded = raw_json({**manifest, "files": {k: pin(v) for k, v in sorted(changed.items())}})
    release = software / "releases" / pin(encoded)
    for name, data in [*[("site/" + k, v) for k, v in changed.items()], ("manifest.json", encoded)]:
        put_once(release / name, data)
    report = dict(
        schema="aps-wn-successor-candidate/1", parent_release=PARENT, release=release.name,
        file_count=len(changed), added_files=[MODULE], changed_files=[CAMPAIGN],
        science_compiler_identity=identity, science_compiler_bytes_unchanged=True,
        provider_calls=0, installed=False, scientific_acceptance=False, published=False,
        native_compatibility_verified=False,
    )
    raw = raw_json(report)
    path = root / "reports" / ("aps-wn-successor-candidate-" + pin(raw) + ".json")
    put_once(path, raw)
    return dict(report_path=str(path), report_sha256=pin(raw), release=release.name)
