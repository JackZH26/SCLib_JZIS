"""Freeze a tested throughput candidate; never activate it or issue API requests.

The parent runtime remains immutable. Existing calibration inputs retain the
historical request boundaries and receipts. Source packing is an explicit option
for a new admitted cohort, and cannot re-bill a completed calibration phase.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil

PARENT = "7d1caa6610ccd0b396633c588d87ce508f4e6099136b4956c54baef1fd9fb531"
PACKAGE = "ingestion/ingestion/materials_ner/"


def raw_json(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def pin(raw):
    return hashlib.sha256(raw).hexdigest()


def replace_once(raw, before, after):
    if raw.count(before) != 1:
        raise ValueError("aps_throughput_parent_source_changed")
    return raw.replace(before, after, 1)


def transform(content, packing_source):
    changed = dict(content)
    key = PACKAGE + "aps_ner_audit.py"
    value = replace_once(
        content[key],
        b"def chunks(audit_input, policy=POLICY):\n",
        b"""def iter_chunks(audit_input, policy=POLICY):
    if 'packing_policy' in audit_input:
        from .aps_audit_packing import POLICY as PACKING, iter_pack
        if audit_input['packing_policy'] != PACKING or policy != COVERAGE_ENUM_POLICY:
            raise ValueError('aps_audit_packing_policy_unknown')
        yield from iter_pack(audit_input['cases'], payload,
                             lambda piece: request_body(piece, policy=policy))
        return
""",
    )
    start, end = value.index(b"def iter_chunks("), value.index(b"def request_body(")
    region = value[start:end]
    region = replace_once(region, b"    result, pending = [], []", b"    pending = []")
    region = region.replace(
        b"result.append(payload(pending))", b"yield payload(pending)"
    )
    region = replace_once(
        region,
        b"result.extend(payload([part]) for part in splitter(case))",
        b"yield from (payload([part]) for part in splitter(case))",
    )
    region = replace_once(region, b"    return result", b"")
    region += b"""def chunks(audit_input, policy=POLICY):
    return list(iter_chunks(audit_input, policy))


"""
    changed[key] = value[:start] + region + value[end:]
    changed[key] = replace_once(
        changed[key],
        b"""def job_id(audit_input, chunk, *, policy=POLICY):
    return digest({'kind': policy, 'audit_input_sha256': digest(audit_input),
                   'request': request_body(chunk, policy=policy)})
""",
        b"""def _job_id_from_source_pin(source_pin, chunk, *, policy=POLICY):
    return digest({'kind': policy, 'audit_input_sha256': source_pin,
                   'request': request_body(chunk, policy=policy)})


def job_id(audit_input, chunk, *, policy=POLICY):
    return _job_id_from_source_pin(digest(audit_input), chunk, policy=policy)
""",
    )
    value = replace_once(
        changed[key],
        b"def paid_chunk(root, audit_input, chunk, runtime, funds, *, policy=POLICY):\n",
        b"""def paid_chunk(root, audit_input, chunk, runtime, funds, *, policy=POLICY):
    return _paid_chunk_from_source_pin(root, audit_input, chunk, runtime, funds,
                                       digest(audit_input), policy=policy)


def _paid_chunk_from_source_pin(root, audit_input, chunk, runtime, funds, source_pin, *, policy=POLICY):
""",
    )
    start, end = (
        value.index(b"def _paid_chunk_from_source_pin("),
        value.index(b"def verify_chunks("),
    )
    region = value[start:end]
    region = replace_once(
        region,
        b"job = job_id(audit_input, chunk, policy=policy)",
        b"job = _job_id_from_source_pin(source_pin, chunk, policy=policy)",
    )
    region = replace_once(
        region,
        b"input_sha256=digest(audit_input), chunk_sha256=digest(chunk)",
        b"input_sha256=source_pin, chunk_sha256=digest(chunk)",
    )
    changed[key] = value[:start] + region + value[end:]
    key = PACKAGE + "aps_coverage_calibration.py"
    value = replace_once(
        content[key],
        b"def run(root, *, profile_path, budget_path, phase100=False, phase200=False, phase400=False):",
        b"def run(root, *, profile_path, budget_path, phase100=False, phase200=False, phase400=False, packing_policy=None):",
    )
    value = replace_once(
        value,
        b"    for doi in {c['doi'] for c in source['cases']}:\n",
        b"""    if packing_policy is not None:
        from .aps_audit_packing import POLICY as PACKING
        if packing_policy != PACKING or policy != audit.COVERAGE_ENUM_POLICY:
            raise ValueError('coverage_packing_policy_unknown')
        prior = root/'state/campaign'/f'coverage-phase{phase}-current.json'
        if prior.exists():
            raise ValueError('coverage_completed_phase_must_replay_original_requests')
        source['packing_policy'] = PACKING
    for doi in {c['doi'] for c in source['cases']}:
""",
    )
    value = replace_once(
        value,
        b"""    pieces = audit.chunks(source, policy)
    if len(parts) != len(pieces):
        raise ValueError('coverage_incomplete_parts')
""",
        b"""    from itertools import zip_longest
    pieces = audit.iter_chunks(source, policy)
    source_pin = digest(source)
""",
    )
    value = replace_once(
        value,
        b"    for part, piece in zip(parts, pieces):\n",
        b"""    for part, piece in zip_longest(parts, pieces):
        if part is None or piece is None:
            raise ValueError('coverage_incomplete_parts')
""",
    )
    value = replace_once(
        value,
        b"        job = audit.job_id(source, piece, policy=policy)\n",
        b"        job = audit._job_id_from_source_pin(source_pin, piece, policy=policy)\n",
    )
    value = replace_once(
        value,
        b"    folder = root/'reviews/coverage-calibration'/digest(source)\n",
        b"    source_pin = digest(source)\n    folder = root/'reviews/coverage-calibration'/source_pin\n",
    )
    value = replace_once(
        value,
        b"            part, _ = audit.paid_chunk(root, source, piece, runtime, funds, policy=policy)\n",
        b"""            part, _ = audit._paid_chunk_from_source_pin(root, source, piece, runtime, funds,
                                                        source_pin, policy=policy)
""",
    )
    changed[key] = value
    key = PACKAGE + "aps_transfer.py"
    value = replace_once(
        content[key],
        b"def verify_local_batch(root: Path, batch_id: str) -> dict:",
        b"def verify_local_batch(root: Path, batch_id: str, doi: str | None = None) -> dict:",
    )
    value = replace_once(
        value,
        b"""    if any(not _destination(root, e['object_path']).exists() for e in manifest['entries']):
        from .aps_local_cache import restore_batch
        restore_batch(root, batch_id, manifest)
    for entry in manifest['entries']:
""",
        b"""    selected = manifest['entries'] if doi is None else [
        e for e in manifest['entries'] if e['doi'].lower() == doi.lower()]
    if doi is not None and len(selected) != 1:
        raise TransferError('local batch has ambiguous or missing DOI')
    if any(not _destination(root, e['object_path']).exists() for e in selected):
        from .aps_local_cache import restore_batch
        restore_batch(root, batch_id, {**manifest, 'entries': selected})
    for entry in selected:
""",
    )
    changed[key] = value
    key = PACKAGE + "aps_ner.py"
    changed[key] = replace_once(
        content[key],
        b"    manifest = verify_local_batch(root, batch_id)\n",
        b"    manifest = verify_local_batch(root, batch_id, doi)\n",
    )
    changed[PACKAGE + "aps_audit_packing.py"] = packing_source
    for name, raw in changed.items():
        if name.endswith(".py"):
            compile(raw, name, "exec")
    return changed


def prepare(root):
    software = root.parent / "materials-aps-ner-software"
    parent = software / "releases" / PARENT
    manifest_raw = (parent / "manifest.json").read_bytes()
    if pin(manifest_raw) != PARENT:
        raise ValueError("aps_throughput_parent_manifest_changed")
    manifest = json.loads(manifest_raw)
    content = {}
    for name, expected in manifest["files"].items():
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("aps_throughput_manifest_path")
        path = parent / "site" / relative
        if path.resolve() != path:
            raise ValueError("aps_throughput_source_symlink")
        raw = path.read_bytes()
        if pin(raw) != expected:
            raise ValueError("aps_throughput_parent_file_changed")
        content[name] = raw
    packing = Path(__file__).resolve().parents[1] / PACKAGE / "aps_audit_packing.py"
    candidate = transform(content, packing.read_bytes())
    size = sum(map(len, candidate.values()))
    if shutil.disk_usage(root).free < 100 * 1024**3 + size * 2:
        raise ValueError("aps_throughput_disk_floor")
    next_manifest = {
        **manifest,
        "files": {name: pin(raw) for name, raw in sorted(candidate.items())},
    }
    encoded = raw_json(next_manifest)
    release = software / "releases" / pin(encoded)
    for name, raw in [
        *[(f"site/{k}", v) for k, v in candidate.items()],
        ("manifest.json", encoded),
    ]:
        path = release / name
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if path.exists():
            if path.read_bytes() != raw:
                raise ValueError("aps_throughput_candidate_changed")
        else:
            with path.open("xb") as stream:
                path.chmod(0o600)
                stream.write(raw)
    value = dict(
        schema="aps-throughput-candidate/1",
        parent_release=PARENT,
        release=release.name,
        changed_files=sorted(k for k in content if content[k] != candidate[k]),
        added_files=sorted(candidate.keys() - content.keys()),
        file_count=len(candidate),
        installed=False,
        provider_calls=0,
        source_downloads=0,
        source_deletions=0,
        controls_unchanged=True,
        scientific_acceptance=False,
        published=False,
    )
    path = root / "reports" / f"aps-throughput-candidate-{pin(raw_json(value))}.json"
    if path.exists():
        if path.read_bytes() != raw_json(value):
            raise ValueError("aps_throughput_candidate_report_changed")
    else:
        with path.open("xb") as stream:
            path.chmod(0o600)
            stream.write(raw_json(value))
    print(
        json.dumps(
            dict(
                report_path=str(path),
                report_sha256=pin(raw_json(value)),
                release=release.name,
            )
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    prepare(parser.parse_args().root)
