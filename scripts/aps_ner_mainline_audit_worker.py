"""Execute only frozen, tested mainline paper-audit code under a parent guard."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

BASE = "021bcc175a3b15e855505190955375da1772e20fb4c2facfe37564c05cb3f321"
CONTINUATION = "fff82e8ff3ffd4e200df418d5f0913f3b4c78276655284f9f05e5aadd01d695d"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_mainline_audit_worker_" + reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def check_tests(root, code):
    base = root / "reports/mainline-audit-code" / BASE
    manifest_raw = (base / "manifest.json").read_bytes()
    require(sha(manifest_raw) == BASE, "base_manifest_changed")
    manifest = json.loads(manifest_raw)
    for rel, pin in manifest["files"].items():
        require(sha((base / rel).read_bytes()) == pin, "base_bytes_changed")
    require(
        code["files"]["scripts/aps_ner_mainline_audit.py"]
        == manifest["files"]["scripts/aps_ner_mainline_audit.py"],
        "transport_changed_after_base_tests",
    )
    old = (base / "scripts/tests/test_aps_ner_mainline_audit.py").read_bytes()
    before = b'cases=[dict(row_id="synthetic-row", anchors={"synthetic-anchor": {}})],'
    after = b'cases=[dict(row_id="a" * 64, anchors={"b" * 64: {}})],'
    require(
        old.count(before) == 1
        and sha(old.replace(before, after))
        == code["files"]["scripts/tests/test_aps_ner_mainline_audit.py"],
        "unverified_base_test_changes",
    )
    base_result = json.loads(
        (
            root / "state/campaign/mainline-audit-test-followup/test-result.json"
        ).read_bytes()
    )
    require(
        base_result["code_pin"] == BASE
        and base_result["production_queue_and_ledger_unchanged"] is True
        and base_result["provider_calls"] == 0,
        "base_test_scope",
    )
    base_log = (root / "reports/aps-mainline-audit-tests-20261208.log").read_text()
    require("21 passed, 3 errors" in base_log, "base_test_evidence_changed")
    for mode, module, test in (
        (
            "transport-fix",
            "scripts/aps_ner_mainline_audit.py",
            "scripts/tests/test_aps_ner_mainline_audit.py",
        ),
        (
            "transaction-tests",
            "scripts/aps_ner_mainline_audit_transaction.py",
            "scripts/tests/test_aps_ner_mainline_audit_transaction.py",
        ),
    ):
        proof = json.loads(
            (
                root
                / "reports"
                / ("aps-mainline-audit-" + mode + "-proof-20261208.json")
            ).read_bytes()
        )
        require(
            proof["module_file_sha256"] == code["files"][module]
            and proof["test_file_sha256"] == code["files"][test]
            and proof["resources"]["exit_code"] == 0
            and proof["resources"]["emergency_hold"] is None
            and proof["provider_calls"] == 0
            and proof["production_queue_and_ledger_unchanged"] is True,
            "matching_native_tests_not_passed",
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("prepare", "execute"))
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--review", type=Path, required=True)
    args = p.parse_args()
    root = args.root.resolve(strict=True)
    folder = Path(__file__).resolve().parents[1]
    require(folder.parent == root / "reports/mainline-audit-transactions", "code_root")
    raw = (folder / "manifest.json").read_bytes()
    require(sha(raw) == folder.name, "code_manifest_changed")
    code = json.loads(raw)
    require(code["continuation_code"] == CONTINUATION, "runtime_changed")
    for rel, pin in code["files"].items():
        target = folder / rel
        require(
            target.resolve(strict=True) == target and sha(target.read_bytes()) == pin,
            "code_bytes_changed",
        )
    for rel, pin in code["proofs"].items():
        target = root / rel
        require(
            target.resolve(strict=True) == target and sha(target.read_bytes()) == pin,
            "test_proof_changed",
        )
    sys.path.insert(0, str(root / "reports/continuation-code" / CONTINUATION))
    from aps_ner_continuation import bootstrap

    tasks = bootstrap(root)
    sys.path.insert(0, str(folder / "scripts"))
    check_tests(root, code)
    import aps_ner_mainline_audit_transaction as transaction

    transaction.assert_supervised(root)
    require(
        args.review.resolve(strict=True) == args.review
        and args.review.parent == root / "state/campaign/mainline-reviews",
        "review_path",
    )
    if args.mode == "prepare":
        admission, _ = transaction.derive(root, args.review)
        result = transaction.retain(
            root,
            root
            / "reports/mainline-audit-admissions"
            / (transaction.pin(admission) + ".json"),
            admission,
        )
        result.update(
            requests=len(admission["requests"]),
            worst_nanodollars=admission["budget"]["worst_nanodollars"],
            dispatch_authorized=False,
            new_api_requests=0,
        )
    else:
        result = transaction.execute(root, args.review, tasks)
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
