"""Freeze WN source and dispatch routes without activating the runtime."""

import json
from pathlib import Path
import shutil

from aps_ner_prepare_throughput_release import raw_json, pin, replace_once
from aps_ner_vp_repair_stage import require_guard

PARENT = "263011f4600cfc4f23e61086039952a526b1006508ba04fb961c987f1e1dcceb"
ACTIVE = "e59b2c7cb86fcdbc4f7242ea1e89ff5e82e8522010172e6d5bf2e8df5982f2b9"
PACKAGE = "ingestion/ingestion/materials_ner/"
MODULES = [
    PACKAGE + n + ".py"
    for n in (
        "aps_wn_cross_window_ownership",
        "aps_wn_cross_window_graph",
        "aps_wn_field_evidence",
        "aps_wn_paid_peer_guard",
        "aps_wn_packet_history_route",
        "aps_wn_unresolved_sample",
        "aps_wn_source_overlay",
    )
]
ROUTER = PACKAGE + "aps_candidate_repair.py"


def transform(content, modules):
    if set(modules) != set(MODULES) or set(modules).intersection(content):
        raise ValueError("aps_wn_candidate_module_set_changed")
    changed = {**content, **modules}
    changed[ROUTER] = replace_once(
        content[ROUTER],
        b"    capsule = read_object(folder/'repair.json')\n",
        b"    capsule = read_object(folder/'repair.json')\n"
        b"    if capsule.get('schema') == 'aps-wn-cross-window-source-overlay-capsule/1':\n"
        b"        from .aps_wn_source_overlay import verify_packet as verify_wn\n"
        b"        return verify_wn(root, workdir, path, packet)\n",
    )
    review = PACKAGE + "aps_review.py"
    changed[review] = replace_once(
        content[review],
        b"                if row.get('laniga_criterion_context_overlay'):\n",
        b"                if row.get('wn_cross_window_source_overlay'):\n"
        b"                    from .aps_wn_source_overlay import attach_row\n"
        b"                    attach_row(row, record, packet, context_version)\n"
        b"                if row.get('laniga_criterion_context_overlay'):\n",
    )
    changed[review] = replace_once(
        changed[review],
        b"    figure_evidence=None\n",
        b"    for case in cases:\n"
        b"        row = rows[case['row_id']]\n"
        b"        if row.get('wn_cross_window_source_overlay'):\n"
        b"            from .aps_wn_source_overlay import attach_case\n"
        b"            attach_case(case, row)\n"
        b"    figure_evidence=None\n",
    )
    audit = PACKAGE + "aps_ner_audit.py"
    changed[audit] = replace_once(
        content[audit],
        b"def _paid_chunk_from_source_pin(root, audit_input, chunk, runtime, funds, source_pin, *, policy=POLICY):\n",
        b"def _paid_chunk_from_source_pin(root, audit_input, chunk, runtime, funds, source_pin, *, policy=POLICY):\n"
        b"    from .aps_wn_source_overlay import deny_protected_dispatch\n"
        b"    deny_protected_dispatch(audit_input, chunk)\n",
    )
    for name in [*MODULES, ROUTER, review, audit]:
        compile(changed[name], name, "exec")
    return changed


def prepare(root):
    root = Path(root).resolve(strict=True)
    require_guard(root)
    software = root.parent / "materials-aps-ner-software"
    parent = software / "releases" / PARENT
    if (software / "current").resolve() != software / "releases" / ACTIVE:
        raise ValueError("aps_wn_candidate_active_parent_changed")
    raw = (parent / "manifest.json").read_bytes()
    if pin(raw) != PARENT:
        raise ValueError("aps_wn_candidate_manifest_changed")
    manifest = json.loads(raw)
    content = {}
    for name, expected in manifest["files"].items():
        path = parent / "site" / name
        if (
            path.resolve(strict=True) != path
            or not path.is_relative_to(parent / "site")
            or ".." in Path(name).parts
        ):
            raise ValueError("aps_wn_candidate_parent_path")
        raw = path.read_bytes()
        if pin(raw) != expected:
            raise ValueError("aps_wn_candidate_parent_file_changed")
        content[name] = raw
    site = Path(__file__).resolve().parents[1]
    changed = transform(content, {n: (site / n).read_bytes() for n in MODULES})
    if shutil.disk_usage(root).free < 100 * 1024**3 + 2 * sum(
        map(len, changed.values())
    ):
        raise ValueError("aps_wn_candidate_disk_floor")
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
                raise ValueError("aps_wn_candidate_frozen_file_changed")
        else:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with path.open("xb") as stream:
                path.chmod(0o600)
                stream.write(raw)
    report = dict(
        schema="aps-wn-source-overlay-candidate/1",
        parent_release=PARENT,
        release=release.name,
        file_count=len(changed),
        added_files=MODULES,
        changed_files=sorted(k for k in content if content[k] != changed[k]),
        installed=False,
        provider_calls=0,
        scientific_acceptance=False,
        published=False,
        history_compatibility_verified=False,
        wn_overlay_integrated=True,
        dispatch_source_denial_integrated=True,
        native_compatibility_verified=False,
    )
    raw = raw_json(report)
    path = root / "reports" / ("aps-wn-source-overlay-candidate-" + pin(raw) + ".json")
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("aps_wn_candidate_report_changed")
    else:
        with path.open("xb") as stream:
            path.chmod(0o600)
            stream.write(raw)
    return dict(report_path=str(path), report_sha256=pin(raw), release=release.name)
