"""Read-only composition of partial source audits; never a scientific acceptance.

Reconstruct the original scope and replay every paid return. Missing or malformed
parts remain missing. An optimistic accuracy bound can justify a conservative
batch quarantine, but cannot replace a complete source review or clear a hold.
"""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sqlite3

POLICY = "aps-partial-source-audit-inventory/1"


def _check(value, reason):
    if not value:
        raise ValueError("aps_partial_audit_" + reason)


def _summary(source, pieces, observations):
    """Summarize already replayed parts without counting them as whole rows."""
    ids = [c["row_id"] for c in source["cases"]]
    _check(ids and len(ids) == len(set(ids)), "duplicate_or_empty_source")
    _check(len(pieces) == len(observations), "incomplete_piece_inventory")
    grouped = {row_id: [] for row_id in ids}
    for piece, observation in zip(pieces, observations):
        expected = [c["row_id"] for c in piece["cases"]]
        _check(len(expected) == len(set(expected)), "duplicate_piece_row")
        state = observation["state"]
        _check(state in {"verified", "malformed_held", "retired", "unattempted"}, "state")
        records = observation.get("verified_records", [])
        _check(
            (len(records) == len(expected) and {r["row_id"] for r in records} == set(expected))
            if state == "verified"
            else not records,
            "invalid_verified_scope",
        )
        mapped = {r["row_id"]: r for r in records}
        for row_id in expected:
            _check(row_id in grouped, "unexpected_row")
            record = mapped.get(row_id)
            if record:
                _check(
                    record["source_checked"] is True
                    and record["verdict"] in {"correct", "incorrect", "indeterminate"}
                    and record["disposition"] in {"accepted", "quarantined"}
                    and (record["verdict"] == "correct" or record["disposition"] == "quarantined"),
                    "invalid_verified_record",
                )
            grouped[row_id].append((state, record))
    rows, counts, excluded = [], Counter(), 0
    for row_id, parts in grouped.items():
        _check(parts, "missing_row")
        reviewed = [r for state, r in parts if state == "verified"]
        complete = len(reviewed) == len(parts)
        # A negative valid part precludes a correct aggregate, even if another
        # part has not returned. Malformed returns do not enter this bound.
        negatives = [r for r in reviewed if r["verdict"] != "correct"]
        excluded += bool(negatives)
        verdict = None
        if complete:
            verdict = next(
                v
                for v in ("incorrect", "indeterminate", "correct")
                if any(r["verdict"] == v for r in reviewed)
            )
            counts[verdict] += 1
        rows.append(
            dict(
                row_id=row_id,
                expected_parts=len(parts),
                verified_parts=len(reviewed),
                source_review_complete=complete,
                verified_aggregate_verdict=verdict,
                unresolved_part_states=[s for s, _ in parts if s != "verified"],
                retained_verified_negative_records=deepcopy(negatives),
            )
        )
    n = len(ids)
    maximum = n - excluded
    return dict(
        rows=rows,
        selected_rows=n,
        fully_reviewed_rows=sum(counts.values()),
        fully_reviewed_counts={v: counts[v] for v in ("correct", "incorrect", "indeterminate")},
        maximum_possible_correct=maximum,
        optimistic_accuracy_upper_bound=maximum / n,
        required_accuracy=dict(numerator=9, denominator=10),
        threshold_unreachable=10 * maximum < 9 * n,
        all_selected_sources_checked=all(r["source_review_complete"] for r in rows),
    )


def inspect_partial(root, review_path):
    """Rebind a frozen review and read retained responses and the ledger only.

    This returns an inventory, not aps-source-review/2 or a reviewed handoff.
    A later controller integration must explicitly handle incomplete quarantine.
    """
    from . import aps_audit_recovery as recovery, aps_ner_audit as audit
    from . import aps_ner_budget as budget, aps_review as review
    from .aps_control import read_object
    from .contract import canonical, digest

    root, review_path = Path(root), Path(review_path)
    ref = read_object(review_path)
    policy = ref.get("audit_request_policy")
    _check(policy in {audit.LEGACY_POLICY, audit.POLICY, audit.ENUM_POLICY}, "policy")
    sheet = read_object(Path(ref["sheet_path"]))
    pin = digest(sheet)
    folder = root / "reviews" / sheet["batch_id"] / pin
    _check(Path(ref["sheet_path"]) == folder / "sheet.json", "sheet_path")
    _check(Path(ref["audit_input_path"]) == folder / "source-audit-input.json", "source_path")
    source = read_object(folder / "source-audit-input.json")
    _check(
        pin == ref["sheet_sha256"] and digest(source) == ref["audit_input_sha256"],
        "source_identity",
    )
    _check(source == review._audit_input(root, sheet, pin), "source_reconstruction")
    _check([c["row_id"] for c in source["cases"]] == sheet["sample_row_ids"], "sample_scope")
    extraction_ids = {
        a.get("response_id")
        for row in sheet["rows"]
        for a in read_object(root / row["packet_path"])["attempts"]
    }
    pieces = audit.chunks(source, policy)
    observations, seen = [], set()
    database = root / "ner/campaign/budget.sqlite3"
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        inventory = {
            r["job_id"]: dict(r) for r in db.execute("SELECT * FROM attempts ORDER BY job_id")
        }
        ledger_pin = digest(list(inventory.values()))
        for piece in pieces:
            job_id = audit.job_id(source, piece, policy=policy)
            directory = root / "ner/campaign/attempts" / job_id
            row = inventory.get(job_id)
            item = dict(
                job_id=job_id,
                chunk_sha256=digest(piece),
                row_ids=[c["row_id"] for c in piece["cases"]],
            )
            if row is None:
                _check(not directory.exists(), "orphan_attempt_directory")
                observations.append({**item, "state": "unattempted"})
                continue
            _check(
                row["state"] in {"settled", "provider_hold"} and row["assessed"] is not None,
                "unresolved_charge",
            )
            body = audit.request_body(piece, policy=policy)
            _check(
                (directory / "request.json").read_bytes() == canonical(body).encode(),
                "request_bytes",
            )
            raw, http = audit.retained_return(directory, body)
            job = read_object(directory / "job.json")
            intent = read_object(directory / "dispatch-intent.json")
            _check(
                job["job_id"] == job_id
                and job["kind"] == policy
                and job["input_sha256"] == digest(source)
                and job["chunk_sha256"] == digest(piece),
                "job_identity",
            )
            _check(
                intent == dict(job_id=job_id, request_body_sha256=digest(body)), "dispatch_identity"
            )
            receipt = json.loads(row["receipt_json"])
            _check(
                http["http_status"] == 200
                and receipt["response_sha256"] == http["response_sha256"]
                and receipt["response_id"] == raw["id"]
                and receipt["job_id"] == job_id
                and receipt["http"] == http,
                "receipt_identity",
            )
            _check(raw["id"] not in seen and raw["id"] not in extraction_ids, "response_reused")
            seen.add(raw["id"])
            _check(
                row["assessed"]
                == budget.usage_cost(json.loads(row["config_json"]), raw.get("usage") or {}),
                "charge_changed",
            )
            item.update(
                response_sha256=http["response_sha256"],
                response_id=raw["id"],
                assessed_nanodollars=row["assessed"],
                ledger_row_sha256=digest(row),
            )
            if row["state"] == "settled" and receipt.get("state") == "audit_completed":
                item.update(
                    state="verified",
                    verified_records=audit.parsed_output(raw, piece, policy=policy),
                )
            else:
                failures, quarantines = recovery.rejected_anchor_rows(raw, piece, policy)
                # Keep all malformed judgments verbatim as untrusted evidence,
                # including the negative rationale; never count them as reviewed.
                output = json.loads(
                    "".join(
                        c["text"]
                        for m in raw["output"]
                        if m.get("type") == "message"
                        for c in m.get("content", [])
                        if c.get("type") == "output_text"
                    )
                )
                item.update(
                    binding_failures=failures,
                    quarantined_rows=quarantines,
                    unaccepted_original_records=output["records"],
                )
                if row["state"] == "provider_hold":
                    _check(receipt.get("state") == "provider_failed", "unexpected_hold")
                    item["state"] = "malformed_held"
                else:
                    _check(
                        receipt.get("state") == "audit_return_quarantined"
                        and receipt.get("scientific_verdict_accepted") is False,
                        "unexpected_settlement",
                    )
                    proof_ref = receipt["local_reconciliation"]
                    proof = read_object(Path(proof_ref["path"]))
                    expected = dict(
                        schema="aps-invalid-source-audit-retirement/1",
                        job_id=job_id,
                        policy=policy,
                        input_sha256=digest(source),
                        chunk_sha256=digest(piece),
                        response_sha256=http["response_sha256"],
                        original_receipt=receipt["prior_validation_receipt"],
                        binding_failures=failures,
                        quarantined_rows=quarantines,
                        new_provider_requests=0,
                        scientific_verdict_accepted=False,
                        published=False,
                        state="retired_incomplete_audit_scope_requires_new_evidence_review",
                    )
                    _check(
                        proof == expected and digest(proof) == proof_ref["sha256"],
                        "retirement_proof",
                    )
                    item.update(state="retired", retirement_sha256=digest(proof))
            observations.append(item)
    summary = _summary(source, pieces, observations)
    return dict(
        schema=POLICY,
        batch_id=sheet["batch_id"],
        sheet_sha256=pin,
        review_reference_sha256=hashlib.sha256(review_path.read_bytes()).hexdigest(),
        source_input_sha256=digest(source),
        original_policy=policy,
        ledger_snapshot_sha256=ledger_pin,
        chunks=observations,
        summary=summary,
        conservative_quarantine_candidate=summary["threshold_unreachable"],
        review_evaluation_written=False,
        live_retirement_performed=False,
        dispatch_authorized=False,
        new_provider_requests=0,
        scientific_acceptance=False,
        full_paper_recall_measured=False,
        published=False,
    )
