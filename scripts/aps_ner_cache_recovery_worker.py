"""Resume a pinned VPS harvest's transfer; never collect from APS again."""

import argparse
import hashlib
import json
from pathlib import Path
import sys


def require(ok, reason):
    if not ok:
        raise ValueError("aps_cache_recovery_" + reason)


def recover(root, harvest_path, harvest_sha, start, end):
    from aps_ner_continuation import ledger, read, rows, pin
    from ingestion.materials_ner import aps_control as control, aps_local_cache as cache
    from ingestion.materials_ner.aps_transfer import pull_batch, SshArchive
    from ingestion.materials_ner.aps_capacity import capacity_write
    from aps_ner_pilot import READER, REMOTE
    import aps_ner_cache_eviction_guard as guard

    require(
        harvest_path.resolve(strict=True) == harvest_path
        and harvest_path.parent == root / "reports",
        "harvest_path",
    )
    require(
        hashlib.sha256(harvest_path.read_bytes()).hexdigest() == harvest_sha,
        "harvest_changed",
    )
    harvest = read(harvest_path)
    before = rows(root)
    require(
        len(before) == 28307
        and 500 <= start < end <= len(before)
        and end - start <= 20,
        "scope",
    )
    selected = before[start:end]
    require(
        harvest["offset"] == start
        and harvest["pilot_sha256"]
        == read(root / "control/campaign.json")["manifest_sha256"]
        and [d.casefold() for d in harvest["selected_dois"]]
        == [r["doi"].casefold() for r in selected]
        and all(r["state"] == "pending" for r in selected)
        and len(harvest["outcomes"]) == len(selected)
        and [x["doi"].casefold() for x in harvest["outcomes"]]
        == [r["doi"].casefold() for r in selected]
        and all(x["state"] == "captured" for x in harvest["outcomes"]),
        "frozen_complete_harvest_scope_changed",
    )
    control.check_scope(root, "transfer")
    require(cache.policy(root) is not None, "cache_policy_required")
    financial_before, _ = ledger(root)
    received = []
    with guard.installed(root) as skipped:
        for batch in harvest["batch_ids"]:
            from ingestion.materials_ner.aps_resources import before_dispatch

            before_dispatch()
            receipt = pull_batch(root, SshArchive(READER, REMOTE), batch)
            received.extend(receipt["entries"])
    require(
        [e["doi"].casefold() for e in received]
        == [r["doi"].casefold() for r in selected],
        "received_scope_changed",
    )
    # All retained objects and the complete batch receipt exist before queue
    # publication. No partial source batch is labelled captured.
    import sqlite3

    with sqlite3.connect(root / "state/campaign/queue.sqlite3") as db:
        db.execute("BEGIN IMMEDIATE")
        for batch in harvest["batch_ids"]:
            receipt = read(root / "receipts/transfers" / (batch + ".json"))
            for entry in receipt["entries"]:
                result = db.execute(
                    "UPDATE papers SET state='captured',batch_id=? WHERE lower(doi)=? AND state='pending'",
                    (batch, entry["doi"].casefold()),
                )
                require(result.rowcount == 1, "queue_member_changed")
    after = rows(root)
    received_by_doi = {e["doi"].casefold(): e for e in received}
    for old, new in zip(before, after, strict=True):
        if old["ordinal"] < start or old["ordinal"] >= end:
            require(old == new, "unselected_queue_changed")
        else:
            expected_batch = next(
                batch
                for batch in harvest["batch_ids"]
                if any(
                    e["doi"].casefold() == old["doi"].casefold()
                    for e in read(root / "receipts/transfers" / (batch + ".json"))[
                        "entries"
                    ]
                )
            )
            require(
                new == {**old, "state": "captured", "batch_id": expected_batch}
                and old["doi"].casefold() in received_by_doi,
                "captured_row_changed",
            )
    financial_after, _ = ledger(root)
    require(financial_before == financial_after, "financial_state_changed")
    _, present = cache.inventory(root)
    require(len(present) <= 200, "local_cache_limit")
    result = dict(
        schema=cache.VERSION,
        state="next_batch_prefetched",
        at=cache.now(),
        ordinal_from=start,
        requested=len(selected),
        received=len(received),
        dois=[e["doi"] for e in received],
        local_papers=len(present),
        phase_papers_unchanged=read(root / "control/campaign.json")["phase_papers"],
        harvest_ref=dict(path=str(harvest_path.relative_to(root)), sha256=harvest_sha),
        recovery_mode="retained_vps_transfer_only",
        source_http_requests=0,
        provider_calls=0,
        vps_originals_retained=True,
        eviction_candidates_retained=skipped,
        ledger_unchanged=True,
        original500_unchanged=pin(before[:500]) == pin(after[:500]),
        scientific_acceptance=False,
        published=False,
    )
    capacity_write(
        root,
        root
        / "reports"
        / ("cache-retained-transfer-recovery-" + pin(result) + ".json"),
        json.dumps(
            result, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode(),
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--harvest", type=Path, required=True)
    parser.add_argument("--harvest-sha", required=True)
    parser.add_argument("--start", type=int, required=True)
    parser.add_argument("--end", type=int, required=True)
    parser.add_argument("--test-proof-sha", required=True)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    cap = Path(__file__).resolve().parents[1]
    require(cap.parent == root / "reports/cache-eviction-guard-code", "code_root")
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
    proof_path = root / "reports/aps-cache-eviction-guard-tests-proof-20261208.json"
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
    print(
        json.dumps(recover(root, args.harvest, args.harvest_sha, args.start, args.end)),
        flush=True,
    )


if __name__ == "__main__":
    main()
