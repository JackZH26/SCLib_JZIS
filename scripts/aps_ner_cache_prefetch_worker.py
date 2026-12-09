"""Use the frozen native prefetch with the tested eviction dependency guard."""

import argparse
import hashlib
import json
from pathlib import Path
import sys


def require(ok, reason):
    if not ok:
        raise ValueError("aps_cache_prefetch_" + reason)


def prefetch(root, start, end):
    from aps_ner_continuation import ledger, pin, rows, read
    from aps_ner_local_cache import prefetch as native_prefetch
    import aps_ner_cache_eviction_guard as guard

    before = rows(root)
    require(
        len(before) == 28307 and 500 <= start < end <= 28307 and end - start <= 20,
        "scope",
    )
    pending = next((r["ordinal"] for r in before if r["state"] == "pending"), None)
    selected = before[start:end]
    require(
        pending == start
        and all(r["state"] == "pending" for r in selected)
        and not any(r["state"] in ("captured", "processing") for r in before),
        "pending_scope_changed",
    )
    # A previous capture must be resumed from its retained VPS archive, never
    # recollected under another prefetch invocation.
    wanted = {r["doi"].casefold() for r in selected}
    for path in (root / "reports").glob("cache-prefetch-harvest-*.json"):
        harvest = read(path)
        require(
            not wanted.intersection(d.casefold() for d in harvest["selected_dois"]),
            "retained_harvest_requires_transfer_recovery",
        )
    financial_before, _ = ledger(root)
    with guard.installed(root) as skipped:
        result = native_prefetch(root)
    after = rows(root)
    financial_after, _ = ledger(root)
    require(financial_before == financial_after, "financial_state_changed")
    require(
        all(
            old == new
            for old, new in zip(before, after, strict=True)
            if not start <= old["ordinal"] < end
        ),
        "unselected_queue_changed",
    )
    require(
        result["state"] == "next_batch_prefetched"
        and result["ordinal_from"] == start
        and result["requested"] == end - start
        and result["local_papers"] <= 200,
        "native_prefetch_scope_changed",
    )
    return dict(
        result,
        eviction_candidates_retained=skipped,
        original500_unchanged=pin(before[:500]) == pin(after[:500]),
        ledger_unchanged=True,
        capture_mode="native_first_capture_on_whitelisted_vps",
        automatic_reentry=False,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True, type=Path)
    p.add_argument("--start", required=True, type=int)
    p.add_argument("--end", required=True, type=int)
    p.add_argument("--test-proof-sha", required=True)
    args = p.parse_args()
    root = args.root.resolve(strict=True)
    cap = Path(__file__).resolve().parents[1]
    require(cap.parent == root / "reports/cache-prefetch-code", "code_root")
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
    # The dependency handling itself is byte-identical to the separately
    # tested and successfully used retained-transfer recovery capsule.
    old = root / "reports/cache-eviction-guard-code" / code["eviction_guard_code"]
    old_raw = (old / "manifest.json").read_bytes()
    require(
        hashlib.sha256(old_raw).hexdigest() == old.name,
        "original_guard_manifest_changed",
    )
    name = "scripts/aps_ner_cache_eviction_guard.py"
    require(
        (old / name).read_bytes() == (cap / name).read_bytes(),
        "guard_changed_since_regression_checks",
    )
    for name, digest in code["prerequisite_proofs"].items():
        path = root / name
        require(
            hashlib.sha256(path.read_bytes()).hexdigest() == digest,
            "prerequisite_proof_changed",
        )
    proof_path = root / "reports/aps-cache-prefetch-tests-proof-20261208.json"
    require(
        hashlib.sha256(proof_path.read_bytes()).hexdigest() == args.test_proof_sha,
        "test_proof_changed",
    )
    proof = json.loads(proof_path.read_bytes())
    require(
        proof["code_pin"] == cap.name
        and proof["resources"]["exit_code"] == 0
        and proof["resources"]["emergency_hold"] is None
        and proof["provider_calls"] == 0
        and proof["production_queue_and_ledger_unchanged"] is True,
        "tests_not_passed",
    )
    sys.path.insert(
        0, str(root / "reports/continuation-code" / code["continuation_code"])
    )
    from aps_ner_continuation import bootstrap

    bootstrap(root)
    sys.path.insert(0, str(cap / "scripts"))
    from aps_ner_mainline_audit_transaction import assert_supervised

    assert_supervised(root)
    print(json.dumps(prefetch(root, args.start, args.end)), flush=True)


if __name__ == "__main__":
    main()
