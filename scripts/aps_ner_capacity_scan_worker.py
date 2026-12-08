"""One guarded, read-only native-versus-DirEntry capacity measurement."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
import time


def require(ok, reason):
    if not ok:
        raise ValueError("aps_capacity_scan_worker_" + reason)


def verify(root, cap, proof_sha):
    require(cap.parent == root / "reports/capacity-scan-code", "code_root")
    raw = (cap / "manifest.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == cap.name, "manifest_changed")
    code = json.loads(raw)
    for name, digest in code["files"].items():
        path = cap / name
        require(
            path.resolve(strict=True) == path
            and hashlib.sha256(path.read_bytes()).hexdigest() == digest,
            "code_changed",
        )
    proof_path = root / "reports/aps-capacity-scan-tests-proof-20261208.json"
    require(
        hashlib.sha256(proof_path.read_bytes()).hexdigest() == proof_sha,
        "test_proof_changed",
    )
    proof = json.loads(proof_path.read_bytes())
    require(
        proof["code_pin"] == cap.name
        and proof["resources"]["exit_code"] == 0
        and proof["resources"]["emergency_hold"] is None
        and proof["provider_calls"] == 0
        and proof["source_http_requests"] == 0
        and proof["production_queue_and_ledger_unchanged"] is True,
        "tests_not_passed",
    )
    resources = Path(proof["resources"]["output"] + ".resources.json")
    require(
        json.loads(resources.read_bytes()) == proof["resources"],
        "test_resource_proof_changed",
    )
    return code


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True, type=Path)
    p.add_argument("--test-proof-sha", required=True)
    args = p.parse_args()
    root = args.root.resolve(strict=True)
    cap = Path(__file__).resolve().parents[1]
    code = verify(root, cap, args.test_proof_sha)
    sys.path.insert(
        0, str(root / "reports/continuation-code" / code["continuation_code"])
    )
    from aps_ner_continuation import bootstrap, ledger, rows, pin

    bootstrap(root)
    sys.path.insert(0, str(cap / "scripts"))
    from aps_ner_mainline_audit_transaction import assert_supervised
    from ingestion.materials_ner import aps_capacity as capacity
    import aps_ner_capacity_scan as adapter

    assert_supervised(root)
    before, _ = ledger(root)
    queue_sha = pin(rows(root))

    def measure(scan):
        wall, cpu = time.perf_counter(), time.process_time()
        size = scan(root)
        return dict(
            bytes=size,
            elapsed_seconds=time.perf_counter() - wall,
            cpu_seconds=time.process_time() - cpu,
        )

    native = measure(capacity.project_bytes)
    original = capacity.project_bytes
    with adapter.installed(root):
        candidate = measure(capacity.project_bytes)
    require(capacity.project_bytes is original, "native_scanner_not_restored")
    require(native["bytes"] == candidate["bytes"], "actual_retained_bytes_differ")
    after, _ = ledger(root)
    require(before == after and queue_sha == pin(rows(root)), "production_changed")
    print(
        json.dumps(
            dict(
                schema="aps-capacity-scan-measurement/1",
                code_pin=cap.name,
                native=native,
                candidate=candidate,
                exact_retained_bytes_equal=True,
                cpu_ratio=native["cpu_seconds"] / candidate["cpu_seconds"],
                elapsed_ratio=native["elapsed_seconds"] / candidate["elapsed_seconds"],
                native_limits_and_reservations_unchanged=True,
                production_queue_and_ledger_unchanged=True,
                ledger_sha256=before["ledger_sha256"],
                provider_calls=0,
                source_http_requests=0,
                full_pipeline_throughput_established=False,
                scientific_acceptance=False,
                published=False,
            )
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
