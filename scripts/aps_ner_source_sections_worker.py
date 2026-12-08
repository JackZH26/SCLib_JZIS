"""Supervised offline XML section assessment; no fresh-source or public authority."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path

from materials_aps_source_sections import assess, digest


def require(ok, reason):
    if not ok:
        raise ValueError("aps_source_sections_worker_" + reason)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    require(path.resolve(strict=True) == path and path.is_file(), "reference_alias")
    return json.loads(path.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--test-proof-sha", required=True)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    require(
        os.environ.get("SCLIB_APS_RESOURCE_ROOT") == str(root),
        "resource_supervisor_required",
    )
    with (root / "state/campaign/controller.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            fcntl.flock(lock, fcntl.LOCK_UN)
            raise ValueError(
                "aps_source_sections_worker_parent_controller_lock_required"
            )
    cap = Path(__file__).resolve().parents[1]
    require(cap.parent == root / "reports/source-sections-code", "code_root")
    require(sha(cap / "manifest.json") == cap.name, "manifest_changed")
    for name, expected in read(cap / "manifest.json")["files"].items():
        require(sha(cap / name) == expected, "code_changed")
    proof_path = root / "reports/aps-source-sections-tests-proof-20261208.json"
    require(sha(proof_path) == args.test_proof_sha, "test_proof_changed")
    proof = read(proof_path)
    require(
        proof["code_pin"] == cap.name
        and proof["tests_passed"] == 38
        and proof["resources"]["exit_code"] == 0
        and proof["resources"]["emergency_hold"] is None
        and proof["provider_calls"]
        == proof["source_http_requests"]
        == proof["database_writes"]
        == 0
        and proof["production_queue_and_ledger_unchanged"] is True,
        "tests_not_passed",
    )
    require(
        read(Path(proof["resources"]["output"] + ".resources.json"))
        == proof["resources"],
        "test_resources_changed",
    )
    source_report_path = (
        root
        / "reports/completed-source-private-staging/fd6eaaabbb421e7c92d96d793703fb2f3f1df256f343e18ae579f8ea0fc0ca09.json"
    )
    require(sha(source_report_path) == source_report_path.stem, "source_report_changed")
    report = read(source_report_path)
    require(
        report["sql_ready"] is False
        and report["published"] is False
        and report["doi"] == "10.1103/fbwl-c5x7",
        "source_scope_changed",
    )
    verification = report["source_verification"]
    stage_path = (
        root
        / "imports/canonical-staging/4ea2835e5bca05a48a44ef80d4b38aef9abed6fcde8136a78dac9277928bdfa1.json"
    )
    stage = read(stage_path)
    require(
        digest(stage) == stage_path.stem == verification["staging_sha256"]
        and sha(stage_path) == verification["staging_bytes_sha256"]
        and stage == verification["staging"]
        and stage["canonical_database_committed"] is False
        and stage["published"] is False,
        "staging_changed",
    )
    href = report["private_handoff_ref"]
    handoff_path = root / href["path"]
    require(
        sha(handoff_path) == href["sha256"] == stage["handoff_sha256"],
        "handoff_changed",
    )
    handoff = read(handoff_path)
    by_row = {row["row_id"]: row for row in handoff["rows"]}
    require(
        len(by_row) == len(handoff["rows"]) == len(stage["rows"]) == 2,
        "row_inventory_changed",
    )
    bundles, assessments = {}, []
    for native in stage["rows"]:
        reviewed = by_row[native["review_row_id"]]
        require(
            native["evidence"] == reviewed["evidence"]
            and native["candidate_sha256"] == reviewed["candidate_sha256"]
            and native["bundle_sha256"] == reviewed["bundle_sha256"]
            and native["member_sha256"] == reviewed["member_sha256"],
            "reviewed_source_changed",
        )
        path = root / reviewed["bundle_path"]
        bundle = read(path)
        require(
            digest(bundle) == native["bundle_sha256"]
            and bundle["version"] == "materials-source-bundle/1"
            and bundle["work_id"] == "aps:" + native["doi"],
            "bundle_changed",
        )
        bundles[str(path.relative_to(root))] = sha(path)
        assessments.append(
            assess(
                native,
                bundle["blocks"],
                ["430e198f331274240727b5a0d2466343ef7752539d15759c60420a6199bf6416"],
            )
        )
    value = dict(
        schema="aps-offline-xml-source-sections/1",
        code_pin=cap.name,
        source_report_ref=dict(
            path=str(source_report_path.relative_to(root)),
            sha256=sha(source_report_path),
        ),
        staging_sha256=stage_path.stem,
        source_bundles=bundles,
        assessments=assessments,
        source_kinds={
            item["assertion_key"]: item["declared_source_kind"] for item in assessments
        },
        all_supporting_section_types_retained=True,
        provider_calls=0,
        source_http_requests=0,
        database_writes=0,
        fresh_source_verification=False,
        approved_mainline_source_capsule=False,
        catalogue_binding_verified=False,
        scientific_acceptance=False,
        published=False,
    )
    from ingestion.materials_ner.aps_capacity import capacity_write

    path = root / "reports/source-section-assessments" / (digest(value) + ".json")
    raw = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    if path.exists():
        require(path.read_bytes() == raw, "immutable_assessment_changed")
    else:
        capacity_write(root, path, raw)
    print(
        json.dumps(
            dict(
                path=str(path.relative_to(root)),
                sha256=sha(path),
                rows=2,
                fresh_source_verification=False,
                scientific_acceptance=False,
                published=False,
            )
        )
    )


if __name__ == "__main__":
    main()
