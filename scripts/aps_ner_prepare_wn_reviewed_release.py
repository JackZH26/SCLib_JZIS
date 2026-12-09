"""Freeze the new WN context and explicit review route without activation."""

import json
from pathlib import Path
import shutil

from aps_ner_prepare_throughput_release import raw_json, pin, replace_once
from aps_ner_vp_repair_stage import require_guard

PARENT = "f8479821c5d2a6d02bed10ee6b28c2a538e6b05a12faf2896f348a3fa9274b23"
ACTIVE = "e59b2c7cb86fcdbc4f7242ea1e89ff5e82e8522010172e6d5bf2e8df5982f2b9"
PACKAGE = "ingestion/ingestion/materials_ner/"
MODULES = [
    PACKAGE + n + ".py"
    for n in (
        "aps_wn_reviewed_overlay",
        "aps_wn_scoped_review_reuse",
        "aps_wn_scoped_case_audit",
    )
]
MODULES += ["scripts/aps_ner_wn_review_scope.py"]


def transform(content, modules):
    if set(modules) != set(MODULES) or set(modules).intersection(content):
        raise ValueError("aps_wn_reviewed_module_set_changed")
    changed = {**content, **modules}
    router, review = PACKAGE + "aps_candidate_repair.py", PACKAGE + "aps_review.py"
    changed[router] = replace_once(
        content[router],
        b"    capsule = read_object(folder/'repair.json')\n",
        b"    capsule = read_object(folder/'repair.json')\n"
        b"    if capsule.get('schema') == 'aps-wn-reviewed-context-overlay-capsule/1':\n"
        b"        from .aps_wn_reviewed_overlay import verify_packet as verify_wn_reviewed\n"
        b"        return verify_wn_reviewed(root, workdir, path, packet)\n",
    )
    changed[review] = replace_once(
        content[review],
        b"                if row.get('wn_cross_window_source_overlay'):\n",
        b"                if row.get('wn_reviewed_context_overlay'):\n"
        b"                    from .aps_wn_reviewed_overlay import attach_row\n"
        b"                    attach_row(row, record, packet, context_version)\n"
        b"                if row.get('wn_cross_window_source_overlay'):\n",
    )
    changed[review] = replace_once(
        changed[review],
        b"    figure_evidence=None\n",
        b"    for case in cases:\n"
        b"        row = rows[case['row_id']]\n"
        b"        if row.get('wn_reviewed_context_overlay'):\n"
        b"            from .aps_wn_reviewed_overlay import attach_case\n"
        b"            attach_case(case, row)\n"
        b"    figure_evidence=None\n",
    )
    changed[review] = replace_once(
        changed[review],
        b"    partial_policy='responses_partial_case_source_audit/1'\n",
        b"    wn_scoped_policy='responses_wn_scoped_claim_reuse/1'\n"
        b"    if (provenance['method'].startswith('responses_wn_scoped_claim_reuse/') or\n"
        b"            str(response.get('schema','')).startswith('responses_wn_scoped_claim_reuse/') or\n"
        b"            'scoped_claim_reuse' in response):\n"
        b"        _check(provenance['method']==wn_scoped_policy and response.get('schema')==wn_scoped_policy\n"
        b"               and provenance['model']=='gpt-6-luna', 'WN scoped review policy mismatch')\n"
        b"    partial_policy='responses_partial_case_source_audit/1'\n",
    )
    changed[review] = replace_once(
        changed[review],
        b'    elif "audit" in response:\n',
        b"    elif provenance['method']==wn_scoped_policy:\n"
        b"        from .aps_wn_scoped_case_audit import verify_response\n"
        b"        output=verify_response(root,sheet,response)\n"
        b'    elif "audit" in response:\n',
    )
    changed[review] = replace_once(
        changed[review],
        b"    return kind, checked\n",
        b"    if provenance['method']==wn_scoped_policy:\n"
        b"        checked['scoped_claim_reuse']=response['scoped_claim_reuse']\n"
        b"    return kind, checked\n",
    )
    for name in [*MODULES, router, review]:
        compile(changed[name], name, "exec")
    return changed


def prepare(root):
    root = Path(root).resolve(strict=True)
    require_guard(root)
    software = root.parent / "materials-aps-ner-software"
    parent = software / "releases" / PARENT
    if (software / "current").resolve() != software / "releases" / ACTIVE:
        raise ValueError("aps_wn_reviewed_active_parent_changed")
    raw = (parent / "manifest.json").read_bytes()
    if pin(raw) != PARENT:
        raise ValueError("aps_wn_reviewed_parent_manifest_changed")
    manifest = json.loads(raw)
    content = {}
    for name, expected in manifest["files"].items():
        path = parent / "site" / name
        if (
            path.resolve(strict=True) != path
            or not path.is_relative_to(parent / "site")
            or ".." in Path(name).parts
        ):
            raise ValueError("aps_wn_reviewed_parent_path")
        raw = path.read_bytes()
        if pin(raw) != expected:
            raise ValueError("aps_wn_reviewed_parent_file_changed")
        content[name] = raw
    site = Path(__file__).resolve().parents[1]
    changed = transform(content, {n: (site / n).read_bytes() for n in MODULES})
    if shutil.disk_usage(root).free < 100 * 1024**3 + 2 * sum(
        map(len, changed.values())
    ):
        raise ValueError("aps_wn_reviewed_disk_floor")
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
                raise ValueError("aps_wn_reviewed_frozen_file_changed")
        else:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with path.open("xb") as stream:
                path.chmod(0o600)
                stream.write(raw)
    report = dict(
        schema="aps-wn-reviewed-context-candidate/1",
        parent_release=PARENT,
        release=release.name,
        file_count=len(changed),
        added_files=MODULES,
        changed_files=sorted(k for k in content if content[k] != changed[k]),
        installed=False,
        provider_calls=0,
        scientific_acceptance=False,
        published=False,
        native_compatibility_verified=False,
        explicit_scoped_review_route=True,
    )
    raw = raw_json(report)
    path = (
        root / "reports" / ("aps-wn-reviewed-context-candidate-" + pin(raw) + ".json")
    )
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("aps_wn_reviewed_report_changed")
    else:
        with path.open("xb") as stream:
            path.chmod(0o600)
            stream.write(raw)
    return dict(report_path=str(path), report_sha256=pin(raw), release=release.name)
