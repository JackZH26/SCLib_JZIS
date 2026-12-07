"""Offline partial-history partition: a retired case is not an unattempted case."""

from copy import deepcopy


def require(ok, reason):
    if not ok:
        raise ValueError("aps_partial_partition_" + reason)


def partition(old_source, new_source, inventory, changed_rows):
    from ingestion.materials_ner.contract import digest

    old = {c["row_id"]: c for c in old_source["cases"]}
    new = {c["row_id"]: c for c in new_source["cases"]}
    require(
        len(old) == len(old_source["cases"]) == len(new) == len(new_source["cases"]),
        "case_denominator_changed",
    )
    require(
        digest(old_source) == inventory["source_input_sha256"]
        and old_source["batch_id"] == new_source["batch_id"] == inventory["batch_id"],
        "historical_source_changed",
    )
    require(
        set(changed_rows) <= set(old)
        and len(set(changed_rows.values())) == len(changed_rows)
        and not (set(changed_rows.values()) & set(old))
        and (set(old) - set(changed_rows)) | set(changed_rows.values()) == set(new),
        "changed_row_mapping",
    )
    observations = {rid: [] for rid in old}
    for part in inventory["chunks"]:
        require(
            len(part["row_ids"]) == len(set(part["row_ids"]))
            and set(part["row_ids"]) <= set(old),
            "historical_part_scope",
        )
        for rid in part["row_ids"]:
            observations[rid].append(deepcopy(part))
    reused, changed, unattempted, blocked = [], [], [], []
    for rid, old_case in old.items():
        parts = observations[rid]
        require(parts, "missing_historical_part")
        states = [p["state"] for p in parts]
        require(
            set(states) <= {"verified", "retired", "unattempted"},
            "unresolved_provider_hold",
        )
        if rid in changed_rows:
            target = changed_rows[rid]
            require(
                digest(old_case) != digest({**new[target], "row_id": rid}),
                "identity_only_change_cannot_rebill",
            )
            changed.append(
                dict(
                    old_row_id=rid,
                    row_id=target,
                    old_case_sha256=digest(old_case),
                    case_sha256=digest(new[target]),
                    original_parts=parts,
                    source_review_complete=False,
                    dispatch_authorized=False,
                )
            )
            continue
        require(old_case == new[rid], "unselected_case_changed")
        base = dict(row_id=rid, case_sha256=digest(old_case), original_parts=parts)
        if all(s == "verified" for s in states):
            records = []
            for part in parts:
                matches = [r for r in part["verified_records"] if r["row_id"] == rid]
                require(len(matches) == 1, "verified_record_missing")
                record = matches[0]
                require(
                    record["source_checked"] is True
                    and record["verdict"] in {"correct", "incorrect", "indeterminate"}
                    and record["disposition"]
                    == (
                        "accepted" if record["verdict"] == "correct" else "quarantined"
                    ),
                    "verified_record_changed",
                )
                records.append(record)
            verdict = next(
                v
                for v in ("incorrect", "indeterminate", "correct")
                if any(r["verdict"] == v for r in records)
            )
            reused.append(
                {**base, "verified_parts": records, "aggregate_verdict": verdict}
            )
        elif all(s == "unattempted" for s in states):
            require(
                all(not p.get("verified_records") for p in parts),
                "unattempted_verdict_injected",
            )
            unattempted.append({**base, "dispatch_authorized": False})
        else:
            blocked.append(
                {
                    **base,
                    "reason": "unchanged_retired_or_incomplete_paid_case",
                    "dispatch_authorized": False,
                    "prior_verdict_accepted": False,
                }
            )
    require(
        len(reused) + len(changed) + len(unattempted) + len(blocked) == len(new),
        "incomplete_partition",
    )
    return dict(
        schema="aps-partial-case-partition/1",
        batch_id=new_source["batch_id"],
        original_input_sha256=digest(old_source),
        target_input_sha256=digest(new_source),
        source_inventory_sha256=digest(inventory),
        denominator=len(new),
        reused_verified_cases=reused,
        changed_cases=changed,
        never_attempted_cases=unattempted,
        blocked_paid_cases=blocked,
        provider_calls=0,
        dispatch_authorized=False,
        source_review_complete=False,
        scientific_acceptance=False,
        published=False,
    )
