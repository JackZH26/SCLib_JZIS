"""Read-only replay of a completed source transaction after other work settled.

The live ledger is never filtered or patched. Full native history and every
later charge are verified before the original receipt parser sees an explicit
historical transaction view. This module has no dispatch or SQL entry point.
"""

from copy import deepcopy
import hashlib
import inspect
import json

SOURCE_REPLAY_SHA = "3806d93154a4b0e94575fff8c60572a87f86a6c42d0fdad35ae508872e32a527"
HISTORY_SHA = "13b38aed255215a70e2daefe784c799a7e3826c2a223a468958d150d72b7f095"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_completed_source_" + reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def transaction_view(admission, entries):
    """Retain every baseline field and expose later rows as an explicit suffix."""
    before = admission["ledger_before"]
    old = {r["job_id"]: r for r in before}
    current = {r["job_id"]: r for r in entries}
    jobs = [r["job_id"] for r in admission["requests"]]
    require(
        len(old) == len(before)
        and len(current) == len(entries)
        and len(jobs) == len(set(jobs)) > 0,
        "duplicate_identity",
    )
    require(all(current.get(k) == row for k, row in old.items()), "old_row_changed")
    require(not set(jobs) & set(old), "already_paid_at_admission")
    require(set(jobs) <= set(current), "completed_job_missing")
    require(
        all(
            r["state"] == "settled"
            and type(r["assessed"]) is int
            and r["assessed"] >= 0
            for r in entries
        ),
        "unsettled_or_unknown_charge",
    )
    original = set(old) | set(jobs)
    view = sorted([*before, *(current[j] for j in jobs)], key=lambda r: r["job_id"])
    later = [r for r in entries if r["job_id"] not in original]
    return deepcopy(view), deepcopy(later)


def source_replayer(transaction):
    """Clone the pinned read-only parser with an explicit historical-view input."""
    native = inspect.getsource(transaction.replay_new)
    require(sha(native.encode()) == SOURCE_REPLAY_SHA, "native_replay_changed")
    signature = "def replay_new(root, admission, *, allow_partial):"
    lookup = "    _, after = ledger(root)"
    queue_check = 'pin(rows(root)) == admission["queue_sha256"]'
    require(native.count(signature) == native.count(lookup) == 1, "native_shape")
    require(native.count(queue_check) == 1, "native_queue_shape")
    historical = (
        native.replace(
            signature,
            "def replay_at_snapshot(root, admission, *, allow_partial, completed_entries, completed_queue=None):",
        )
        .replace(lookup, "    after = completed_entries")
        .replace(
            queue_check,
            'pin(rows(root) if completed_queue is None else completed_queue) == admission["queue_sha256"]',
        )
    )
    namespace = dict(transaction.__dict__)
    exec(compile(historical, "<pinned-completed-source-replay>", "exec"), namespace)
    return namespace["replay_at_snapshot"]


def queue_view(admission, current, *, original_end, expected_progress, pin):
    """Reconstruct the exact original hash; allow only separately proven progress."""
    require(
        type(original_end) is int
        and 0 <= original_end <= len(current)
        and all(row["ordinal"] == n for n, row in enumerate(current)),
        "queue_inventory_changed",
    )
    original = deepcopy(current)
    for row in original[original_end:]:
        row.update(state="pending", batch_id=None, packet_path=None, details=None)
    require(pin(original) == admission["queue_sha256"], "historical_queue_hash_changed")
    require(
        set(expected_progress)
        == set(range(original_end, original_end + len(expected_progress)))
        and original_end + len(expected_progress) <= len(current),
        "queue_progress_not_contiguous",
    )
    for ordinal, row in enumerate(current):
        expected = expected_progress.get(ordinal, original[ordinal])
        require(row == expected, "unproven_queue_change")
    return original


def verify_later_charges(root, later, original, audit, budget, pin):
    """Read and bind all appended jobs, HTTP returns, native costs and reserves."""
    seen = {json.loads(r["receipt_json"]).get("response_id") for r in original}
    proofs = []
    for row in later:
        folder = root / "ner/campaign/attempts" / row["job_id"]
        files = {}
        for name in (
            "request.json",
            "job.json",
            "dispatch-intent.json",
            "http-receipt.json",
            "provider-response.json",
        ):
            path = folder / name
            require(path.resolve(strict=True) == path, "later_file_alias")
            files[name] = path.read_bytes()
        body, context, intent = (
            json.loads(files[n])
            for n in ("request.json", "job.json", "dispatch-intent.json")
        )
        raw, http = audit.retained_return(folder, body)
        receipt, funds = json.loads(row["receipt_json"]), json.loads(row["config_json"])
        require(
            raw == json.loads(files["provider-response.json"])
            and http == json.loads(files["http-receipt.json"])
            and http["http_status"] == 200
            and raw.get("status") == "completed"
            and raw.get("model") == body["model"] == funds["model"]
            and raw.get("service_tier") == body.get("service_tier") == "default"
            and isinstance(raw.get("id"), str)
            and raw["id"] not in seen,
            "later_provider_identity",
        )
        require(
            intent == dict(job_id=row["job_id"], request_body_sha256=pin(body))
            and context["account_ref"] == funds["account_ref"]
            and context["key_slot"] == "key-03"
            and (
                context.get("job_id") == row["job_id"]
                or (
                    isinstance(context.get("logical_job_id"), str)
                    and context.get("request_body_sha256") == pin(body)
                )
            )
            and receipt["job_id"] == row["job_id"]
            and receipt["http"] == http
            and receipt["response_sha256"] == sha(files["provider-response.json"])
            and receipt["response_id"] == raw["id"],
            "later_request_or_receipt_binding",
        )
        assessed = budget.usage_cost(funds, raw["usage"])
        require(
            type(row["reserved"]) is int
            and 0 <= assessed == row["assessed"] <= row["reserved"]
            and receipt["budget"]
            == dict(
                currency="USD",
                unit="nanodollar",
                reserved=row["reserved"],
                estimated_upper_cost=assessed,
                price_version=funds["price_version"],
                budget_configuration_sha256=pin(funds),
                actual_invoice_reconciled=False,
            ),
            "later_charge_changed",
        )
        seen.add(raw["id"])
        proofs.append(
            dict(
                job_id=row["job_id"],
                row_sha256=pin(row),
                files={name: sha(raw_bytes) for name, raw_bytes in files.items()},
                assessed_nanodollars=assessed,
            )
        )
    return proofs


def replay_completed(
    root,
    admission,
    *,
    transaction,
    coverage_admission,
    query,
    original_end,
    expected_progress,
):
    """Verify live state without changing its rows or the original paid parser."""
    from aps_ner_continuation import ledger, pin, rows
    from ingestion.materials_ner import aps_ner_audit as audit, aps_ner_budget as budget

    transaction.assert_supervised(root)
    require(
        sha(inspect.getsource(coverage_admission.history).encode()) == HISTORY_SHA,
        "native_history_changed",
    )
    replay = source_replayer(transaction)
    before, entries = ledger(root)
    current_queue = rows(root)
    queue_sha = pin(current_queue)
    original_queue = queue_view(
        admission,
        current_queue,
        original_end=original_end,
        expected_progress=expected_progress,
        pin=pin,
    )
    history = coverage_admission.history(
        root, entries, query["source"], query["requests"]
    )
    require(history["ledger_sha256"] == pin(entries), "history_ledger_changed")
    view, later = transaction_view(admission, entries)
    appended = verify_later_charges(root, later, view, audit, budget, pin)
    outcome = replay(
        root,
        admission,
        allow_partial=False,
        completed_entries=view,
        completed_queue=original_queue,
    )
    after, final = ledger(root)
    require(
        before == after and entries == final and pin(rows(root)) == queue_sha,
        "production_changed_during_replay",
    )
    return dict(
        outcomes=outcome,
        original_transaction_view_sha256=pin(view),
        current_ledger_sha256=pin(entries),
        original_queue_sha256=pin(original_queue),
        current_queue_sha256=queue_sha,
        proven_progress_papers=len(expected_progress),
        later_charges=appended,
        full_native_history=history,
        production_queue_and_ledger_unchanged=True,
        provider_calls=0,
        source_http_requests=0,
        dispatch_authorized=False,
        scientific_acceptance=False,
        published=False,
    )
