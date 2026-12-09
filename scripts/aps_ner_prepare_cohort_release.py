"""Freeze a bounded 400-to-500 controller without activating it or calling AI."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil

from aps_ner_prepare_throughput_release import raw_json, replace_once

PARENT = "dffeaec598ce380f0847e521a2dc2f085c56cdab4e97841ba41fff88f81c42ed"
PACKAGE = "ingestion/ingestion/materials_ner/"


def pin(raw):
    return hashlib.sha256(raw).hexdigest()


def transform(content, additions):
    changed = dict(content)
    name = "scripts/aps_ner_campaign.py"
    value = content[name]
    substitutions = [
        (b"import time\n", b"import time\nimport aps_ner_cohort500 as cohort\n"),
        (b"{20, 100, 200, 400, 28307}", b"{20, 100, 200, 400, 500, 28307}"),
        (
            b"    return value\n\n\ndef seed_costs",
            b"    if value['phase_papers'] == 500:\n        cohort.validate_active_config(root, value)\n    return value\n\n\ndef seed_costs",
        ),
        (
            b"    resources.before_dispatch()\n    if action == 'repair':",
            b"    resources.before_dispatch()\n    cohort.worker_scope(root, cfg, action, ordinal)\n    if action == 'repair':",
        ),
        (
            b"                     phase400=cfg['phase_papers'] == 400)",
            b"                     phase400=cfg['phase_papers'] == 400, phase500=cfg['phase_papers'] == 500,\n                     packing_policy=cfg.get('coverage_packing_policy') if cfg['phase_papers'] == 500 else None)",
        ),
        (
            b"        initialize(root)\n        try:",
            b"        initialize(root)\n        cohort.milestone(root, 'started')\n        try:",
        ),
        (
            b"            reviews = []\n",
            b"            cohort.milestone(root, 'extraction_completed')\n            reviews = []\n",
        ),
        (
            b"            for batch in sorted({r['batch_id'] for r in selected}):",
            b"            selected = [r for r in selected if r['ordinal'] >= cohort.review_floor(cfg)]\n            for batch in sorted({r['batch_id'] for r in selected}):",
        ),
        (
            b"            value = dict(state='awaiting_source_review', at=stamp(), phase_papers=cfg['phase_papers'],",
            b"            cohort.milestone(root, 'review_preparation_completed')\n            value = dict(state='awaiting_source_review', at=stamp(), phase_papers=cfg['phase_papers'],",
        ),
        (
            b"            reports = []\n",
            b"            rows = [r for r in rows if r['ordinal'] >= cohort.review_floor(cfg)]\n            reports = []\n",
        ),
        (
            b"            value = dict(state='awaiting_phase_calibration', at=stamp(), phase_papers=cfg['phase_papers'],",
            b"            cohort.milestone(root, 'source_audit_completed')\n            value = dict(state='awaiting_phase_calibration', at=stamp(), phase_papers=cfg['phase_papers'],",
        ),
        (
            b"            value = {**previous, 'at':stamp(), 'coverage_calibration':pointer}",
            b"            cohort.milestone(root, 'coverage_diagnostic_completed')\n            value = {**previous, 'at':stamp(), 'coverage_calibration':pointer}",
        ),
        (
            b"'advance','advance200','advance400','worker'",
            b"'advance','advance200','advance400','advance500','worker'",
        ),
        (
            b"    elif args.action in {'advance', 'advance200', 'advance400'}:",
            b"    elif args.action == 'advance500':\n        cohort.advance(ROOT)\n        run(ROOT)\n    elif args.action in {'advance', 'advance200', 'advance400'}:",
        ),
    ]
    for before, after in substitutions:
        value = replace_once(value, before, after)
    if value.count(b"{20, 100, 200, 400}") != 2:
        raise ValueError("aps_cohort_parent_phase_gates_changed")
    value = value.replace(b"{20, 100, 200, 400}", b"{20, 100, 200, 400, 500}")
    changed[name] = value
    name = PACKAGE + "aps_coverage_calibration.py"
    value = content[name]
    substitutions = [
        (
            b"def run(root, *, profile_path, budget_path, phase100=False, phase200=False, phase400=False, packing_policy=None):",
            b"def run(root, *, profile_path, budget_path, phase100=False, phase200=False, phase400=False, phase500=False, packing_policy=None):",
        ),
        (
            b"(phase100, phase200, phase400))",
            b"(phase100, phase200, phase400, phase500))",
        ),
        (
            b"    phase = 400 if phase400 else 200 if phase200 else 100 if phase100 else 20",
            b"    if phase500:\n        from aps_ner_cohort500 import coverage_scope, PACKING\n        if packing_policy != PACKING:\n            raise ValueError('coverage_phase500_packing_required')\n    phase = 500 if phase500 else 400 if phase400 else 200 if phase200 else 100 if phase100 else 20",
        ),
        (
            b"    scope = phase400_scope(root) if phase400 else",
            b"    scope = coverage_scope(root) if phase500 else phase400_scope(root) if phase400 else",
        ),
    ]
    for before, after in substitutions:
        value = replace_once(value, before, after)
    changed[name] = value
    if set(additions) != {
        "scripts/aps_ner_cohort_checkpoint.py",
        "scripts/aps_ner_cohort500.py",
    }:
        raise ValueError("aps_cohort_addition_scope")
    changed.update(additions)
    for name, raw in changed.items():
        if name.endswith(".py"):
            compile(raw, name, "exec")
    return changed


def prepare(root):
    software = root.parent / "materials-aps-ner-software"
    parent = software / "releases" / PARENT
    manifest_raw = (parent / "manifest.json").read_bytes()
    if pin(manifest_raw) != PARENT:
        raise ValueError("aps_cohort_parent_manifest_changed")
    manifest = json.loads(manifest_raw)
    content = {}
    for name, expected in manifest["files"].items():
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("aps_cohort_manifest_path")
        path = parent / "site" / relative
        if path.resolve() != path:
            raise ValueError("aps_cohort_source_symlink")
        raw = path.read_bytes()
        if pin(raw) != expected:
            raise ValueError("aps_cohort_parent_file_changed")
        content[name] = raw
    base = Path(__file__).resolve().parent
    additions = {
        "scripts/" + name: (base / name).read_bytes()
        for name in ("aps_ner_cohort_checkpoint.py", "aps_ner_cohort500.py")
    }
    candidate = transform(content, additions)
    if shutil.disk_usage(root).free < 100 * 1024**3 + 2 * sum(
        map(len, candidate.values())
    ):
        raise ValueError("aps_cohort_disk_floor")
    next_manifest = {
        **manifest,
        "files": {name: pin(raw) for name, raw in sorted(candidate.items())},
    }
    encoded = raw_json(next_manifest)
    release = software / "releases" / pin(encoded)
    for name, raw in [
        *[("site/" + k, v) for k, v in candidate.items()],
        ("manifest.json", encoded),
    ]:
        path = release / name
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if path.exists():
            if path.read_bytes() != raw:
                raise ValueError("aps_cohort_candidate_changed")
        else:
            with path.open("xb") as stream:
                path.chmod(0o600)
                stream.write(raw)
    value = dict(
        schema="aps-cohort500-candidate/1",
        parent_release=PARENT,
        release=release.name,
        changed_files=sorted(k for k in content if content[k] != candidate[k]),
        added_files=sorted(candidate.keys() - content.keys()),
        file_count=len(candidate),
        installed=False,
        controls_unchanged=True,
        provider_calls=0,
        phase_expansion=False,
        scientific_acceptance=False,
        published=False,
    )
    report = root / "reports" / f"aps-cohort500-candidate-{pin(raw_json(value))}.json"
    if report.exists():
        if report.read_bytes() != raw_json(value):
            raise ValueError("aps_cohort_candidate_report_changed")
    else:
        with report.open("xb") as stream:
            report.chmod(0o600)
            stream.write(raw_json(value))
    print(
        json.dumps(
            dict(
                report_path=str(report),
                report_sha256=pin(raw_json(value)),
                release=release.name,
            )
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    prepare(parser.parse_args().root)
