"""Freeze an opt-in row-bound source-audit candidate; never activate or dispatch."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil

from aps_ner_prepare_throughput_release import raw_json, replace_once

PARENT = "ce799db48b3c3964458bb3bbd60ca1f04d469d953b6cd4b1b2711ab664ec0545"
PACKAGE = "ingestion/ingestion/materials_ner/"
MODULE = PACKAGE + "aps_row_audit_schema.py"
PARTIAL_MODULE = PACKAGE + "aps_partial_audit.py"
QUARANTINE_MODULE = PACKAGE + "aps_incomplete_quarantine.py"


def transform_incomplete(content, module):
    """Separate incomplete quarantine from scientific and throughput endpoints."""
    changed = dict(content)
    if QUARANTINE_MODULE in changed:
        raise ValueError("aps_incomplete_quarantine_module_already_exists")
    changed[QUARANTINE_MODULE] = module
    name = "scripts/aps_ner_campaign.py"
    value = changed[name]
    value = replace_once(
        value,
        b"from ingestion.materials_ner import aps_resources as resources  # noqa: E402\n",
        b"from ingestion.materials_ner import aps_resources as resources  # noqa: E402\n"
        b"from ingestion.materials_ner import aps_incomplete_quarantine as incomplete  # noqa: E402\n",
    )
    value = replace_once(
        value,
        b'    """Replay a finalized complete audit for unchanged papers, without new requests."""\n',
        b'    """Replay a finalized complete audit for unchanged papers, without new requests."""\n'
        b"    incomplete.require_complete(root, batch)\n",
    )
    value = replace_once(
        value,
        b"        required = required_context(root, row['batch_id'])\n",
        b"        if incomplete.replay_if_present(root, row['batch_id'], packets) is not None:\n"
        b"            return\n"
        b"        required = required_context(root, row['batch_id'])\n",
    )
    value = replace_once(
        value,
        b"            reports = []\n            for batch in sorted({r['batch_id'] for r in rows}):\n",
        b"            reports, incomplete_reports = [], []\n"
        b"            for batch in sorted({r['batch_id'] for r in rows}):\n"
        b"                partial = incomplete.replay_if_present(\n"
        b"                    root, batch, batch_packets(root, batch, cfg['phase_papers']))\n"
        b"                if partial is not None:\n"
        b"                    incomplete_reports.append(partial)\n"
        b"                    continue\n",
    )
    value = replace_once(
        value,
        b"            cohort.milestone(root, 'source_audit_completed')\n",
        b"            if incomplete_reports:\n"
        b"                value = dict(incomplete.controller_result(root, reports, incomplete_reports),\n"
        b"                             at=stamp(), phase_papers=cfg['phase_papers'])\n"
        b"                resources.write_state(folder/'status.json', value)\n"
        b"                resources.write_state(folder/'notification-pending.json', {**value, 'budget':status(root)['budget']})\n"
        b"                return\n"
        b"            cohort.milestone(root, 'source_audit_completed')\n",
    )
    value = replace_once(
        value,
        b"def calibrate(root):\n",
        b"def calibrate(root):\n    incomplete.require_complete(root)\n",
    )
    changed[name] = value
    name = PACKAGE + "aps_review.py"
    changed[name] = replace_once(
        changed[name],
        b"def evaluate_review(root: Path, batch_id: str, decisions):\n",
        b"def evaluate_review(root: Path, batch_id: str, decisions):\n"
        b"    from .aps_incomplete_quarantine import require_complete\n"
        b"    require_complete(root, batch_id)\n",
    )
    name = PACKAGE + "aps_coverage_calibration.py"
    old = b"def run(root, *, profile_path, budget_path, phase100=False, phase200=False, phase400=False, phase500=False, packing_policy=None):\n"
    changed[name] = replace_once(
        changed[name],
        old,
        old + b"    from .aps_incomplete_quarantine import require_complete\n"
        b"    require_complete(root)\n",
    )
    name = "scripts/aps_ner_cohort500.py"
    value = changed[name]
    for function in ("prepare", "apply"):
        old = f"def {function}(root):\n".encode()
        value = replace_once(
            value,
            old,
            old
            + b"    from ingestion.materials_ner.aps_incomplete_quarantine import require_complete\n"
            b"    require_complete(root)\n",
        )
    value = replace_once(
        value,
        b"def milestone(root, name):\n",
        b"def milestone(root, name):\n"
        b"    if name in {'source_audit_completed', 'coverage_diagnostic_completed'}:\n"
        b"        from ingestion.materials_ner.aps_incomplete_quarantine import require_complete\n"
        b"        require_complete(root)\n",
    )
    changed[name] = value
    for name, raw in changed.items():
        if name.endswith(".py"):
            compile(raw, name, "exec")
    return changed


def pin(raw):
    return hashlib.sha256(raw).hexdigest()


def transform(content, module, partial_module):
    changed = dict(content)
    value = content[PACKAGE + "aps_ner_audit.py"]
    replacements = [
        (
            b"from .providers import ProviderFailure\n",
            b"from .providers import ProviderFailure\nfrom . import aps_row_audit_schema as row_schema\n",
        ),
        (
            b"ENUM_POLICY = 'responses_chunked_source_audit/3'\n",
            b"ENUM_POLICY = 'responses_chunked_source_audit/3'\nROW_POLICY = 'responses_chunked_source_audit/4'\n",
        ),
        (
            b"def iter_chunks(audit_input, policy=POLICY):\n",
            b"def iter_chunks(audit_input, policy=POLICY):\n"
            b"    if policy == ROW_POLICY:\n"
            b"        if 'packing_policy' in audit_input:\n"
            b"            raise ValueError('aps_row_audit_coverage_packing_not_supported')\n"
            b"        yield from row_schema.iter_chunks(audit_input['cases'], payload,\n"
            b"            lambda piece: request_body(piece, policy=policy))\n"
            b"        return\n",
        ),
        (
            b"def request_body(chunk, model='gpt-6-luna', *, policy=POLICY):\n",
            b"def request_body(chunk, model='gpt-6-luna', *, policy=POLICY):\n"
            b"    if policy == ROW_POLICY:\n"
            b"        instructions = INSTRUCTIONS + SEGMENT_INSTRUCTIONS + (\n"
            b"            'Return records as an object keyed by the exact requested row IDs. '\n"
            b"            'Each row may cite only its own supplied evidence anchor IDs.\\n')\n"
            b"        return dict(model=model, input=instructions+canonical(chunk), store=False,\n"
            b"            service_tier='default', reasoning={'effort':'high'}, max_output_tokens=12000,\n"
            b"            text={'format':{'type':'json_schema','name':'materials_ner','strict':True,\n"
            b"                'schema':row_schema.output_schema(chunk)}})\n",
        ),
        (
            b"    output = json.loads(''.join(c['text'] for c in parts if c.get('type') == 'output_text'))\n",
            b"    output = json.loads(''.join(c['text'] for c in parts if c.get('type') == 'output_text'))\n"
            b"    if policy == ROW_POLICY:\n"
            b"        return row_schema.parse_records(output, chunk)\n",
        ),
        (
            b"    if policy not in {LEGACY_POLICY, POLICY, ENUM_POLICY}:\n",
            b"    if policy not in {LEGACY_POLICY, POLICY, ENUM_POLICY, ROW_POLICY}:\n",
        ),
        (
            b"        records.extend(parsed_output(raw, chunk))\n",
            b"        records.extend(parsed_output(raw, chunk, policy=policy))\n",
        ),
        (
            b"        if review['audit_request_policy'] != ENUM_POLICY:\n",
            b"        if review['audit_request_policy'] not in {ENUM_POLICY, ROW_POLICY}:\n",
        ),
        (
            b"        policy = ENUM_POLICY\n",
            b"        policy = review['audit_request_policy']\n",
        ),
    ]
    for old, new in replacements:
        value = replace_once(value, old, new)
    old = b"    if policy in {POLICY, ENUM_POLICY}:\n"
    if value.count(old) != 2:
        raise ValueError("aps_row_audit_parent_aggregate_changed")
    value = value.replace(old, b"    if policy in {POLICY, ENUM_POLICY, ROW_POLICY}:\n")
    changed[PACKAGE + "aps_ner_audit.py"] = value
    value = content[PACKAGE + "aps_review.py"]
    old = (
        b"    if provenance['method'] in {'responses_chunked_source_audit/1', 'responses_chunked_source_audit/2',\n"
        b"                                'responses_chunked_source_audit/3'}:\n"
    )
    new = (
        b"    chunk_policies = {'responses_chunked_source_audit/1', 'responses_chunked_source_audit/2',\n"
        b"                      'responses_chunked_source_audit/3', 'responses_chunked_source_audit/4'}\n"
        b"    if (provenance['method'].startswith('responses_chunked_source_audit/') or\n"
        b"            str(response.get('schema', '')).startswith('responses_chunked_source_audit/')):\n"
        b"        _check(provenance['method'] in chunk_policies and\n"
        b"               response.get('schema') == provenance['method'], 'chunk audit policy mismatch')\n"
        b"    if provenance['method'] in chunk_policies:\n"
    )
    changed[PACKAGE + "aps_review.py"] = replace_once(value, old, new)
    if MODULE in changed:
        raise ValueError("aps_row_audit_module_already_exists")
    changed[MODULE] = module
    if PARTIAL_MODULE in changed:
        raise ValueError("aps_partial_audit_module_already_exists")
    changed[PARTIAL_MODULE] = partial_module
    for name, raw in changed.items():
        if name.endswith(".py"):
            compile(raw, name, "exec")
    return changed


def prepare(root):
    software = root.parent / "materials-aps-ner-software"
    parent = software / "releases" / PARENT
    manifest_bytes = (parent / "manifest.json").read_bytes()
    if pin(manifest_bytes) != PARENT:
        raise ValueError("aps_row_audit_parent_manifest_changed")
    manifest = json.loads(manifest_bytes)
    content = {}
    for name, expected in manifest["files"].items():
        path = parent / "site" / name
        if (
            path.resolve() != path
            or not path.is_relative_to(parent / "site")
            or ".." in Path(name).parts
        ):
            raise ValueError("aps_row_audit_parent_path")
        raw = path.read_bytes()
        if pin(raw) != expected:
            raise ValueError("aps_row_audit_parent_file_changed")
        content[name] = raw
    module = Path(__file__).resolve().parents[1] / MODULE
    partial_module = Path(__file__).resolve().parents[1] / PARTIAL_MODULE
    candidate = transform(content, module.read_bytes(), partial_module.read_bytes())
    candidate = transform_incomplete(
        candidate,
        (Path(__file__).resolve().parents[1] / QUARANTINE_MODULE).read_bytes(),
    )
    if shutil.disk_usage(root).free < 100 * 1024**3 + 2 * sum(
        map(len, candidate.values())
    ):
        raise ValueError("aps_row_audit_disk_floor")
    encoded = raw_json(
        {**manifest, "files": {k: pin(v) for k, v in sorted(candidate.items())}}
    )
    release = software / "releases" / pin(encoded)
    for name, raw in [
        *[("site/" + k, v) for k, v in candidate.items()],
        ("manifest.json", encoded),
    ]:
        path = release / name
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if path.exists():
            if path.read_bytes() != raw:
                raise ValueError("aps_row_audit_candidate_changed")
        else:
            with path.open("xb") as stream:
                path.chmod(0o600)
                stream.write(raw)
    report = dict(
        schema="aps-row-audit-candidate/1",
        parent_release=PARENT,
        release=release.name,
        changed_files=sorted(k for k in content if content[k] != candidate[k]),
        added_files=[MODULE, PARTIAL_MODULE, QUARANTINE_MODULE],
        file_count=len(candidate),
        installed=False,
        controls_unchanged=True,
        ledger_unchanged=True,
        provider_calls=0,
        phase_expansion=False,
        scientific_acceptance=False,
        published=False,
    )
    raw = raw_json(report)
    path = root / "reports" / ("aps-row-audit-candidate-" + pin(raw) + ".json")
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("aps_row_audit_candidate_report_changed")
    else:
        with path.open("xb") as stream:
            path.chmod(0o600)
            stream.write(raw)
    print(
        json.dumps(
            dict(report_path=str(path), report_sha256=pin(raw), release=release.name)
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    prepare(parser.parse_args().root)
