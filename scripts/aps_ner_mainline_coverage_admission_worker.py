"""Prepare coverage admission from frozen, tested code; never dispatch."""

import argparse
import hashlib
import json
from pathlib import Path
import sys


def require(ok, reason):
    if not ok:
        raise ValueError("aps_coverage_admission_worker_" + reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--preparation", type=Path, required=True)
    p.add_argument("--test-proof", type=Path, required=True)
    args = p.parse_args()
    root = args.root.resolve(strict=True)
    folder = Path(__file__).resolve().parents[1]
    require(
        folder.parent == root / "reports/mainline-coverage-admission-code", "code_root"
    )
    raw = (folder / "manifest.json").read_bytes()
    require(sha(raw) == folder.name, "manifest_changed")
    code = json.loads(raw)
    for name, digest in code["files"].items():
        path = folder / name
        require(
            path.resolve(strict=True) == path and sha(path.read_bytes()) == digest,
            "code_changed",
        )
    proof = json.loads(args.test_proof.read_bytes())
    require(
        proof["code_pin"] == folder.name
        and proof["resources"]["exit_code"] == 0
        and proof["resources"]["emergency_hold"] is None
        and proof["new_api_requests"] == 0
        and proof["production_queue_and_ledger_unchanged"] is True,
        "tests_not_passed",
    )
    sys.path.insert(
        0, str(root / "reports/continuation-code" / code["continuation_code"])
    )
    from aps_ner_continuation import bootstrap

    bootstrap(root)
    sys.path.insert(0, str(folder / "scripts"))
    import aps_ner_mainline_coverage_admission as admission
    from aps_ner_mainline_audit_transaction import retain

    result = admission.derive(root, args.preparation)
    ref = retain(
        root,
        root
        / "reports/mainline-coverage-admissions"
        / (admission.pin(result) + ".json"),
        result,
    )
    print(
        json.dumps(
            dict(
                **ref,
                requests=len(result["requests"]),
                worst_nanodollars=result["budget"]["worst_nanodollars"],
                collision_count=len(result["history"]["collisions"]),
                new_api_requests=0,
                dispatch_authorized=False,
            )
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
