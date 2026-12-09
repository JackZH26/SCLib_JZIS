"""Freeze explicit partial-history verification; no provider entry or activation."""

import json
from pathlib import Path
import shutil

from aps_ner_prepare_throughput_release import raw_json, pin, replace_once
from aps_ner_vp_repair_stage import require_guard

PARENT = "ef0cd5376173c3d9dac4c4df091822f20cb5c92bd61d4b07695497b6123f512c"
ACTIVE = "387017535042ce7d49afbccdb1688350caabb90ae22cdb51e9e4e788049fc939"
PACKAGE = "ingestion/ingestion/materials_ner/"
MODULES = [
    PACKAGE + "aps_partial_case_audit.py",
    "scripts/aps_ner_partial_case_partition.py",
]


def transform(content, modules):
    if set(modules) != set(MODULES) or set(modules).intersection(content):
        raise ValueError("aps_partial_release_module_set_changed")
    changed = {**content, **modules}
    name = PACKAGE + "aps_review.py"
    changed[name] = replace_once(
        content[name],
        b"    figure_policy='responses_original_figure_semantic_bridge/1'\n",
        b"    partial_policy='responses_partial_case_source_audit/1'\n"
        b"    if (provenance['method'].startswith('responses_partial_case_source_audit/') or\n"
        b"            str(response.get('schema','')).startswith('responses_partial_case_source_audit/') or\n"
        b"            any(k in response for k in ('partial_reuse_plan','partial_fresh_chunks','partial_case_reuse','retained_partial_inventory'))):\n"
        b"        _check(provenance['method']==partial_policy and response.get('schema')==partial_policy\n"
        b"               and provenance['model']=='gpt-6-luna', 'partial source audit policy mismatch')\n"
        b"    figure_policy='responses_original_figure_semantic_bridge/1'\n",
    )
    changed[name] = replace_once(
        changed[name],
        b"    elif provenance['method'] == composite_v2:\n",
        b"    elif provenance['method'] == partial_policy:\n"
        b"        from .aps_partial_case_audit import verify_response\n"
        b"        output = verify_response(root, sheet, response)\n"
        b"    elif provenance['method'] == composite_v2:\n",
    )
    changed[name] = replace_once(
        changed[name],
        b"    if provenance['method']==figure_policy:\n        checked['original_figure_source']=response['figure_bridge']\n",
        b"    if provenance['method']==partial_policy:\n"
        b"        checked['partial_case_reuse']=response['partial_case_reuse']\n"
        b"    if provenance['method']==figure_policy:\n        checked['original_figure_source']=response['figure_bridge']\n",
    )
    name = PACKAGE + "aps_incomplete_quarantine.py"
    start, end = (
        content[name].index(b"def require_complete("),
        content[name].index(b"\ndef build("),
    )
    original = content[name][start:end]
    changed[name] = replace_once(
        content[name],
        original,
        b"def require_complete(root, batch=None):\n"
        b"    from .aps_partial_case_audit import require_complete as verified_complete\n"
        b"    return verified_complete(root, batch)\n\n",
    )
    changed[name] = replace_once(
        changed[name],
        b'    _check(not pointer.is_symlink(), "pointer_symlink")\n',
        b'    _check(not pointer.is_symlink(), "pointer_symlink")\n'
        b"    from .aps_partial_case_audit import resolved\n"
        b"    if resolved(root, batch, packets):\n"
        b"        return None\n",
    )
    name = PACKAGE + "aps_case_audit_v2.py"
    changed[name] = replace_once(
        content[name],
        b'            "responses_original_figure_semantic_bridge/1",\n',
        b'            "responses_original_figure_semantic_bridge/1",\n'
        b'            "responses_partial_case_source_audit/1",\n',
    )
    changed[name] = replace_once(
        changed[name],
        b'    if provenance["method"] in {OLD_POLICY, POLICY}:\n',
        b'    if provenance["method"] == "responses_partial_case_source_audit/1":\n'
        b'        return set(response["partial_case_reuse"]["model_versions"]), set(response["provider_response_ids"])\n'
        b'    if provenance["method"] in {OLD_POLICY, POLICY}:\n',
    )
    name = PACKAGE + "aps_ner_audit.py"
    changed[name] = replace_once(
        content[name],
        b"    if review.get('audit_request_policy')=='responses_original_figure_semantic_bridge/1':\n",
        b"    if str(review.get('audit_request_policy','')).startswith('responses_partial_case_source_audit/'):\n"
        b"        raise ValueError('aps_partial_case_audit_requires_one_shot_transaction')\n"
        b"    if review.get('audit_request_policy')=='responses_original_figure_semantic_bridge/1':\n",
    )
    for path, raw in changed.items():
        if path.endswith(".py"):
            compile(raw, path, "exec")
    return changed


def prepare(root):
    root = Path(root).resolve(strict=True)
    require_guard(root)
    software = root.parent / "materials-aps-ner-software"
    parent = software / "releases" / PARENT
    if (software / "current").resolve() != software / "releases" / ACTIVE:
        raise ValueError("aps_partial_release_active_changed")
    raw = (parent / "manifest.json").read_bytes()
    if pin(raw) != PARENT:
        raise ValueError("aps_partial_release_manifest_changed")
    manifest = json.loads(raw)
    content = {}
    for name, expected in manifest["files"].items():
        path = parent / "site" / name
        if (
            path.resolve() != path
            or not path.is_relative_to(parent / "site")
            or ".." in Path(name).parts
        ):
            raise ValueError("aps_partial_release_parent_path")
        raw = path.read_bytes()
        if pin(raw) != expected:
            raise ValueError("aps_partial_release_parent_file_changed")
        content[name] = raw
    site = Path(__file__).resolve().parents[1]
    changed = transform(content, {n: (site / n).read_bytes() for n in MODULES})
    if shutil.disk_usage(root).free < 100 * 1024**3 + 2 * sum(
        map(len, changed.values())
    ):
        raise ValueError("aps_partial_release_disk_floor")
    encoded = raw_json(
        {**manifest, "files": {k: pin(v) for k, v in sorted(changed.items())}}
    )
    release = software / "releases" / pin(encoded)
    for name, raw in [
        *(("site/" + k, v) for k, v in changed.items()),
        ("manifest.json", encoded),
    ]:
        path = release / name
        if path.exists():
            if path.is_symlink() or path.read_bytes() != raw:
                raise ValueError("aps_partial_release_frozen_file_changed")
        else:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with path.open("xb") as stream:
                path.chmod(0o600)
                stream.write(raw)
    report = dict(
        schema="aps-partial-source-verifier-candidate/1",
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
        provider_dispatch_entry=False,
        native_compatibility_verified=False,
        new_overlay_capsules_required=True,
        old_incomplete_pointer_retained=True,
    )
    raw = raw_json(report)
    path = (
        root
        / "reports"
        / ("aps-partial-source-verifier-candidate-" + pin(raw) + ".json")
    )
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("aps_partial_release_report_changed")
    else:
        with path.open("xb") as stream:
            path.chmod(0o600)
            stream.write(raw)
    return dict(report_path=str(path), report_sha256=pin(raw), release=release.name)
