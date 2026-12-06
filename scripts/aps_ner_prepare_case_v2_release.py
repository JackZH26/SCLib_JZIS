"""Freeze exact-case reuse v2 and strict review routes without activating them."""

from __future__ import annotations

import argparse
import fcntl
import json
from pathlib import Path
import shutil

from aps_ner_guard_cooldown import transform as fix_cooldown
from aps_ner_prepare_throughput_release import raw_json, pin, replace_once

PARENT = "7d6e1bcac6546d3266d459343f11d9f26befcec3b9ce9c0345d400c819ef0cef"
PACKAGE = "ingestion/ingestion/materials_ner/"
MODULE = PACKAGE + "aps_case_audit_v2.py"


def transform(content, module):
    changed = dict(content)
    if MODULE in content:
        raise ValueError("aps_case_v2_already_present")
    changed[MODULE] = module
    name = PACKAGE + "aps_ner_audit.py"
    changed[name] = replace_once(
        content[name],
        b"    if review.get('audit_request_policy') == CASE_REUSE_POLICY:\n",
        b"    if review.get('audit_request_policy') == 'responses_case_reuse_source_audit/2':\n"
        b"        from .aps_case_audit_v2 import run\n"
        b"        return run(root,review_path,profile_path=profile_path,budget_path=budget_path)\n"
        b"    if review.get('audit_request_policy') == CASE_REUSE_POLICY:\n",
    )
    name = PACKAGE + "aps_review.py"
    value = content[name]
    value = replace_once(
        value,
        b"    composite_policy = 'responses_case_reuse_source_audit/1'\n",
        b"    composite_policy = 'responses_case_reuse_source_audit/1'\n"
        b"    composite_v2 = 'responses_case_reuse_source_audit/2'\n"
        b"    composite_policies = {composite_policy, composite_v2}\n",
    )
    value = replace_once(
        value,
        b"provenance['method'] in {figure_policy,composite_policy}",
        b"provenance['method'] in {figure_policy,*composite_policies}",
    )
    value = replace_once(
        value,
        b"            any(k in response for k in ('reuse_plan', 'fresh_chunks', 'case_reuse'))):\n",
        b"            str(response.get('schema','')).startswith('responses_case_reuse_source_audit/') or\n"
        b"            any(k in response for k in ('reuse_plan', 'fresh_chunks', 'case_reuse'))):\n",
    )
    value = replace_once(
        value,
        b"_check(provenance['method'] == composite_policy and response.get('schema') == composite_policy,",
        b"_check(provenance['method'] in composite_policies and response.get('schema') == provenance['method'],",
    )
    value = replace_once(
        value,
        b"    elif provenance['method'] == composite_policy:\n",
        b"    elif provenance['method'] == composite_v2:\n"
        b"        from .aps_case_audit_v2 import verify_response\n"
        b"        output = verify_response(root, sheet, response)\n"
        b"    elif provenance['method'] == composite_policy:\n",
    )
    value = replace_once(
        value,
        b"    if provenance['method'] == composite_policy:\n",
        b"    if provenance['method'] in composite_policies:\n",
    )
    changed[name] = value
    name = PACKAGE + "aps_resources.py"
    changed[name] = fix_cooldown(content[name])
    for name, raw in changed.items():
        if name.endswith(".py"):
            compile(raw, name, "exec")
    return changed


def prepare(root):
    from aps_ner_cohort500 import supervised

    root = Path(root).resolve(strict=True)
    supervised(root)
    with (root / "state/campaign/controller.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            fcntl.flock(lock, fcntl.LOCK_UN)
            raise ValueError("aps_case_v2_parent_controller_lock_required")
    software = root.parent / "materials-aps-ner-software"
    parent = software / "releases" / PARENT
    raw = (parent / "manifest.json").read_bytes()
    if pin(raw) != PARENT:
        raise ValueError("aps_case_v2_parent_manifest_changed")
    manifest = json.loads(raw)
    content = {}
    for name, expected in manifest["files"].items():
        path = parent / "site" / name
        if (
            path.resolve() != path
            or not path.is_relative_to(parent / "site")
            or ".." in Path(name).parts
        ):
            raise ValueError("aps_case_v2_parent_path")
        raw = path.read_bytes()
        if pin(raw) != expected:
            raise ValueError("aps_case_v2_parent_file_changed")
        content[name] = raw
    changed = transform(
        content, (Path(__file__).resolve().parents[1] / MODULE).read_bytes()
    )
    if shutil.disk_usage(root).free < 100 * 1024**3 + 2 * sum(
        map(len, changed.values())
    ):
        raise ValueError("aps_case_v2_disk_floor")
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
                raise ValueError("aps_case_v2_frozen_file_changed")
        else:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with path.open("xb") as stream:
                path.chmod(0o600)
                stream.write(raw)
    report = dict(
        schema="aps-case-audit-v2-candidate/1",
        parent_release=PARENT,
        release=release.name,
        file_count=len(changed),
        added_files=[MODULE],
        changed_files=sorted(k for k in content if content[k] != changed[k]),
        installed=False,
        provider_calls=0,
        scientific_acceptance=False,
        published=False,
        generic_repair_apply_support=False,
        bounded_recovery_ready=False,
    )
    raw = raw_json(report)
    path = root / "reports" / ("aps-case-audit-v2-candidate-" + pin(raw) + ".json")
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("aps_case_v2_report_changed")
    else:
        with path.open("xb") as stream:
            path.chmod(0o600)
            stream.write(raw)
    return dict(report_path=str(path), report_sha256=pin(raw), release=release.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    print(json.dumps(prepare(parser.parse_args().root)))
