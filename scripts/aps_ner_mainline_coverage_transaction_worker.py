"""Run only frozen and tested paper coverage code under the original guard."""

import argparse
import hashlib
import json
from pathlib import Path
import sys


def require(ok, reason):
    if not ok:
        raise ValueError("aps_coverage_transaction_worker_" + reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("prepare", "execute"))
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--preparation", type=Path, required=True)
    p.add_argument("--transport-proof-sha", required=True)
    p.add_argument("--transaction-proof-sha", required=True)
    args = p.parse_args()
    root = args.root.resolve(strict=True)
    cap = Path(__file__).resolve().parents[1]
    require(cap.parent == root / "reports/mainline-coverage-transactions", "code_root")
    raw = (cap / "manifest.json").read_bytes()
    require(sha(raw) == cap.name, "manifest_changed")
    code = json.loads(raw)
    for name, digest in code["files"].items():
        path = cap / name
        require(
            path.resolve(strict=True) == path and sha(path.read_bytes()) == digest,
            "code_changed",
        )
    for name, digest in code["prerequisite_proofs"].items():
        path = root / name
        require(
            path.resolve(strict=True) == path and sha(path.read_bytes()) == digest,
            "prerequisite_proof_changed",
        )
    # Preserve the already passed history checks. The only admission-source
    # edit normalizes its previously relative positive review path.
    old = (
        root
        / "reports/mainline-coverage-admission-code"
        / code["original_admission_code"]
    )
    old_raw = (old / "manifest.json").read_bytes()
    require(sha(old_raw) == old.name, "original_admission_manifest_changed")
    old_code = json.loads(old_raw)
    name = "scripts/aps_ner_mainline_coverage_admission.py"
    before = (old / name).read_bytes()
    require(sha(before) == old_code["files"][name], "original_admission_source_changed")
    needle = b'coverage.prepare(root, Path(prepared["review_ref"]["path"]))'
    replacement = b'coverage.prepare(root, root / Path(prepared["review_ref"]["path"]))'
    require(
        before.count(needle) == 1
        and before.replace(needle, replacement) == (cap / name).read_bytes(),
        "unverified_admission_changes",
    )
    for kind, expected_pin, expected_sha in (
        ("transport", code["transport_code"], args.transport_proof_sha),
        ("transaction", cap.name, args.transaction_proof_sha),
    ):
        proof_path = (
            root
            / "reports"
            / ("aps-mainline-coverage-" + kind + "-tests-proof-20261208.json")
        )
        require(
            proof_path.resolve(strict=True) == proof_path
            and sha(proof_path.read_bytes()) == expected_sha,
            "test_proof_changed",
        )
        proof = json.loads(proof_path.read_bytes())
        require(
            proof["code_pin"] == expected_pin
            and proof["resources"]["exit_code"] == 0
            and proof["resources"]["emergency_hold"] is None
            and proof["new_api_requests"] == 0
            and proof["production_queue_and_ledger_unchanged"] is True,
            "tests_not_passed",
        )
        resources_path = Path(proof["resources"]["output"] + ".resources.json")
        require(
            json.loads(resources_path.read_bytes()) == proof["resources"],
            "test_resource_proof_changed",
        )
    transport_cap = (
        root / "reports/mainline-coverage-transport-code" / code["transport_code"]
    )
    transport_manifest = (transport_cap / "manifest.json").read_bytes()
    require(sha(transport_manifest) == transport_cap.name, "transport_manifest_changed")
    for name, digest in json.loads(transport_manifest)["files"].items():
        require(
            code["files"][name] == digest
            and sha((transport_cap / name).read_bytes()) == digest,
            "transport_changed_since_tests",
        )
    sys.path.insert(
        0, str(root / "reports/continuation-code" / code["continuation_code"])
    )
    from aps_ner_continuation import bootstrap

    tasks = bootstrap(root)
    sys.path.insert(0, str(cap / "scripts"))
    import aps_ner_mainline_coverage_transaction as transaction

    transaction.assert_supervised(root)
    if args.mode == "prepare":
        admission = transaction.derive(root, args.preparation)
        result = transaction.retain(
            root,
            root
            / "reports/mainline-coverage-transaction-admissions"
            / (transaction.pin(admission) + ".json"),
            admission,
        )
    else:
        result = transaction.execute(root, args.preparation, tasks)
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
