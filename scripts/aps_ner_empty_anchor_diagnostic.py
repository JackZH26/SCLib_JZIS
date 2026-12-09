"""Retain an explicit indeterminate answer with no evidence as a diagnostic hold.

No anchor, scientific verdict or source check is inferred. Only a known HTTP
200 charge can be reconciled, through the original budget settlement function.
This does not alter the frozen parser or admit any scientific result.
"""
from contextlib import closing
import hashlib
import json
from pathlib import Path

from ingestion.materials_ner import aps_ner_audit as audit
from ingestion.materials_ner import aps_coverage_calibration as coverage
from ingestion.materials_ner.aps_capacity import capacity_write
from ingestion.materials_ner.contract import canonical, digest

POLICY = "aps-empty-anchor-indeterminate/1"


def require(value, reason):
    if not value:
        raise ValueError("aps_empty_anchor_" + reason)


def diagnostic_rows(raw, piece):
    """Only an already-indeterminate empty-anchor row gets a local disposition."""
    try:
        audit.parsed_output(raw, piece, policy=audit.COVERAGE_ENUM_POLICY)
    except ValueError as error:
        require(str(error) == "aps_audit_verdict_not_source_bound", "different_parser_failure")
    else:
        raise ValueError("aps_empty_anchor_no_failure")
    rows = coverage.provider_output(raw)["records"]
    expected = {c["row_id"]:c for c in piece["cases"]}
    fields = set(audit.output_schema()["properties"]["records"]["items"]["properties"])
    require(len(rows) == len(expected) and {v.get("row_id") for v in rows} == set(expected), "row_identity")
    result, failures = {}, []
    for row in rows:
        case = expected[row["row_id"]]
        require(case["context_ids"] and all(i in piece["contexts"] for i in case["context_ids"]), "source_context_missing")
        blocks = [piece["contexts"][i] for i in case["context_ids"]]
        require(all(isinstance(b.get("text"), str) and b["text"] for b in blocks), "source_text_missing")
        if row.get("checked_evidence_ids") == []:
            require(set(row) == fields and row["verdict"] == "indeterminate"
                    and row["disposition"] == "quarantined" and type(row["source_checked"]) is bool
                    and isinstance(row["checked_evidence_ids"], list)
                    and isinstance(row["rationale"], str) and row["rationale"].strip(), "not_explicit_indeterminate")
            # Preserve the actual verdict and rationale. An unsubstantiated
            # source_checked=true is explicitly not carried into local records.
            result[row["row_id"]] = dict(row, source_checked=False)
            failures.append(dict(row_id=row["row_id"], reason="explicit_indeterminate_without_checked_evidence",
                original_record_sha256=digest(row), original_verdict=row["verdict"],
                original_source_checked=row["source_checked"], source_response_verdict_accepted=False,
                evidence_ids_added=[], model_context_absence_claim_verified=False,
                supplied_context_count=len(blocks), supplied_context_chars=sum(len(b["text"]) for b in blocks),
                supplied_contexts_sha256=digest(blocks)))
        else:
            # No valid-looking peer is accepted merely by removing the bad row:
            # apply the complete original schema/source check to that exact peer.
            peer_raw = dict(raw, output=[dict(type="message", content=[dict(type="output_text",
                             text=canonical(dict(records=[row])))])])
            checked = audit.parsed_output(peer_raw, dict(cases=[case], contexts=piece["contexts"]),
                                           policy=audit.COVERAGE_ENUM_POLICY)
            result[row["row_id"]] = checked[0]
    require(failures, "no_empty_anchor_row")
    return [result[c["row_id"]] for c in piece["cases"]], failures


def read(root, path):
    path = root / path
    require(path.resolve(strict=True) == path and path.is_relative_to(root) and path.is_file(), "artifact_path")
    return audit.read_object(path)


def inspect(root, source, piece, account, row):
    """Bind the known charge to the exact unchanged request and original return."""
    root = Path(root).resolve(strict=True)
    source_pin = digest(source)
    job = audit._job_id_from_source_pin(source_pin, piece, policy=audit.COVERAGE_ENUM_POLICY)
    folder = root / "ner/campaign/attempts" / job
    require(folder.resolve(strict=True) == folder, "attempt_path")
    body = audit.request_body(piece, policy=audit.COVERAGE_ENUM_POLICY)
    require(read(root, folder/"request.json") == body, "request_changed")
    require(read(root, folder/"dispatch-intent.json") == dict(job_id=job, request_body_sha256=digest(body)), "intent_changed")
    require(read(root, folder/"job.json") == dict(kind=audit.COVERAGE_ENUM_POLICY, job_id=job,
            key_slot="key-03", account_ref=account, input_sha256=source_pin, chunk_sha256=digest(piece)), "job_changed")
    for name in ("provider-response.json", "http-receipt.json"):
        require((folder/name).resolve(strict=True) == folder/name, "return_path")
    raw, http = audit.retained_return(folder, body)
    require(http["http_status"] == 200, "not_completed_http")
    records, failures = diagnostic_rows(raw, piece)
    funds = json.loads(row["config_json"])
    original = json.loads(row["receipt_json"])
    charge = audit.budget.usage_cost(funds, raw["usage"])
    require(row["reserved"] == audit.budget.maximum_cost(funds, len(canonical(body).encode())+1024, 12000),
            "reservation_changed")
    require(row["job_id"] == job and row["doi"] == "source-audit:"+source["batch_id"]
            and row["state"] == "provider_hold" and type(row["assessed"]) is int
            and row["assessed"] == charge and 0 <= charge <= row["reserved"], "charge_unknown_or_changed")
    require(original["state"] == "provider_failed" and original["job_id"] == job
            and original["response_id"] == raw["id"] and original["http"] == http
            and original["response_sha256"] == http["response_sha256"], "original_receipt_changed")
    require(original["budget"] == dict(currency="USD", unit="nanodollar", reserved=row["reserved"],
            estimated_upper_cost=charge, price_version=funds["price_version"],
            budget_configuration_sha256=digest(funds), actual_invoice_reconciled=False), "budget_receipt_changed")
    proof = dict(schema=POLICY, job_id=job, source_sha256=source_pin, chunk_sha256=digest(piece),
                 request_sha256=digest(body), response_sha256=http["response_sha256"],
                 original_ledger_row=row, original_receipt=original, records=records, binding_failures=failures,
                 compiler_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                 new_provider_requests=0, scientific_verdict_accepted=False, independent_expert_gold=False,
                 entire_source_coverage_complete=False, published=False)
    part = dict(job_id=job, response_sha256=http["response_sha256"], response_id=raw["id"],
                model=raw["model"], chunk_sha256=digest(piece))
    return proof, raw, part


def reconcile(root, source, piece, account, expected_row, *, expected_ledger):
    """Caller owns its guard/journal; existing settled rows cannot re-enter here."""
    root = Path(root).resolve(strict=True)
    ledger_path = root / "ner/campaign/budget.sqlite3"
    require(ledger_path.resolve(strict=True) == ledger_path, "ledger_path")
    with closing(audit.budget.open_ledger(root/"ner/campaign")) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            require([dict(v) for v in db.execute("SELECT * FROM attempts ORDER BY job_id")] == expected_ledger,
                    "full_ledger_compare_and_set")
            actual = db.execute("SELECT * FROM attempts WHERE job_id=?", (expected_row["job_id"],)).fetchone()
            require(actual is not None and dict(actual) == expected_row, "ledger_compare_and_set")
            proof, raw, part = inspect(root, source, piece, account, dict(actual))
            before = audit.budget.totals(db)
            path = root / "reports" / ("coverage-empty-anchor-reconciliation-"+digest(proof)+".json")
            capacity_write(root, path, canonical(proof).encode())
            original = proof["original_receipt"]
            receipt = audit.budget.settle(db, expected_row["job_id"], raw["usage"], dict(original,
                state="audit_diagnostic_quarantined", prior_validation_receipt=original,
                scientific_verdict_accepted=False, response_validation_policy=POLICY,
                local_reconciliation=dict(path=str(path), sha256=digest(proof))))
            after = dict(db.execute("SELECT * FROM attempts WHERE job_id=?", (expected_row["job_id"],)).fetchone())
            require(after == dict(expected_row, state="settled", receipt_json=canonical(receipt))
                    and audit.budget.totals(db) == before, "cost_or_other_fields_changed")
            db.commit()
        except BaseException:
            if db.in_transaction:
                db.rollback()
            raise
    return dict(proof_path=str(path), proof_sha256=digest(proof), part=part, records=proof["records"])


def replay(root, source, piece, account, settled_row):
    """Independently reconstruct the new provenance; do not borrow the old parser."""
    root = Path(root).resolve(strict=True)
    receipt = json.loads(settled_row["receipt_json"])
    require(settled_row["state"] == "settled" and receipt["state"] == "audit_diagnostic_quarantined"
            and receipt["response_validation_policy"] == POLICY
            and receipt["scientific_verdict_accepted"] is False, "settled_provenance")
    ref = receipt["local_reconciliation"]
    proof = read(root, ref["path"])
    require(digest(proof) == ref["sha256"], "proof_changed")
    expected, raw, part = inspect(root, source, piece, account, proof["original_ledger_row"])
    require(proof == expected and receipt["prior_validation_receipt"] == proof["original_receipt"], "proof_replay")
    expected_receipt = dict(proof["original_receipt"], state="audit_diagnostic_quarantined",
        prior_validation_receipt=proof["original_receipt"], scientific_verdict_accepted=False,
        response_validation_policy=POLICY, local_reconciliation=ref)
    require(settled_row == dict(proof["original_ledger_row"], state="settled", receipt_json=canonical(expected_receipt)),
            "settled_row_changed")
    require(settled_row["assessed"] == audit.budget.usage_cost(json.loads(settled_row["config_json"]), raw["usage"]),
            "replay_charge")
    return dict(part=part, records=proof["records"], binding_failures=proof["binding_failures"],
                assessed_nanodollars=settled_row["assessed"], ledger_row_sha256=digest(settled_row),
                response_validation_policy=POLICY, local_reconciliation=ref)
