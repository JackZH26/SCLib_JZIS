"""Supervised private staging from a historically replayed completed source audit.

No model, source download, SQL, source-capsule approval or publication occurs.
"""

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys


def require(ok, reason):
    if not ok:
        raise ValueError("aps_completed_source_worker_" + reason)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    require(path.resolve(strict=True) == path, "reference_alias")
    return json.loads(path.read_bytes())


def queue_progress(root, current, original_end, continuation, *, recovery_ref=None):
    """Bind later queue rows to complete, unchanged native controller receipts."""
    end = next((r["ordinal"] for r in current if r["state"] == "pending"), len(current))
    require(len(current) == 28307 and original_end <= end, "queue_boundary")
    plans = {}
    recovered = None
    if recovery_ref is not None:
        from aps_ner_continuation_recovery import validate

        recovered = validate(root, recovery_ref, continuation, current=current)
    for path in (root / "control/continuations").glob("*.json"):
        plan = read(path)
        if not original_end <= plan["start"] < plan["end"] <= end:
            continue
        require(
            sha(path) == path.stem == continuation.pin(plan), "progress_plan_changed"
        )
        require(
            plan["schema"] == continuation.SCHEMA
            and plan["parent_release"] == continuation.PARENT
            and plan["capsule_sha256"]
            == sha(Path(continuation.__file__).parent / "capsule.json"),
            "progress_native_code_changed",
        )
        folder = root / "state/campaign/continuations" / path.stem
        status_path = folder / "status.json"
        if not status_path.exists():
            continue
        status = read(status_path)
        effective_end = plan["end"]
        if status["state"] != "completed_extraction_slice":
            if recovered is None or path.stem != recovered["original_plan_sha256"]:
                continue
            effective_end = recovered["prefix_end"]
        else:
            require(
                status["plan_sha256"] == path.stem
                and status["papers"] == plan["end"] - plan["start"],
                "progress_status_changed",
            )
        require(plan["start"] not in plans, "ambiguous_completed_progress")
        continuation.verify_scope(plan, current)
        plans[plan["start"]] = (path, plan, folder, status_path, effective_end)
    expected, proofs, cursor, used_plans = {}, [], original_end, set()
    while cursor < end:
        require(cursor in plans, "completed_progress_gap")
        used_plans.add(cursor)
        path, plan, folder, status_path, effective_end = plans[cursor]
        for ordinal, doi, batch in plan["selected"]:
            if ordinal >= effective_end:
                break
            complete_path = folder / "papers" / f"{ordinal}-complete.json"
            done = read(complete_path)
            packet_path = Path(done["packet"]["path"])
            require(
                packet_path == folder / "papers" / f"{ordinal}-result.json"
                and sha(packet_path) == done["packet"]["sha256"],
                "progress_packet_changed",
            )
            packet = read(packet_path)
            require(
                done["ordinal"] == ordinal
                and done["doi"] == doi
                and done["scientific_acceptance"] is False
                and done["published"] is False
                and packet["doi"] == doi
                and packet["batch_id"] == batch
                and (
                    (
                        done["state"] == packet["state"] == "awaiting_source_review"
                        and done["exception_task"] is None
                    )
                    or (
                        done["state"] == "deferred_exception"
                        and done["exception_task"] is not None
                    )
                ),
                "progress_completion_identity",
            )
            expected[ordinal] = dict(
                ordinal=ordinal,
                doi=doi,
                state=done["state"],
                batch_id=batch,
                packet_path=packet.get("receipt_path"),
                details=continuation.encoded(
                    dict(
                        windows=packet.get("total_windows"),
                        candidates=sum(
                            r.get("eligible_rows", 0)
                            for r in packet.get("attempts", [])
                        ),
                        continuation_sha256=path.stem,
                        exception_task=done["exception_task"],
                    )
                ).decode(),
            )
            proofs.append(
                dict(
                    ordinal=ordinal,
                    plan_sha256=path.stem,
                    completion_sha256=sha(complete_path),
                    packet_sha256=sha(packet_path),
                    status_sha256=sha(status_path),
                )
            )
            if recovered is not None and path.stem == recovered["original_plan_sha256"]:
                proofs[-1]["partial_prefix_recovery_ref"] = recovered["record_ref"]
        cursor = effective_end
    require(set(plans) == used_plans, "overlapping_progress_plans")
    require(set(expected) == set(range(original_end, end)), "incomplete_progress")
    return expected, proofs


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--test-proof-sha", required=True)
    args = p.parse_args()
    root = args.root.resolve(strict=True)
    cap = Path(__file__).resolve().parents[1]
    require(cap.parent == root / "reports/completed-source-code", "code_root")
    require(sha(cap / "manifest.json") == cap.name, "manifest_changed")
    code = read(cap / "manifest.json")
    for name, digest in code["files"].items():
        path = cap / name
        require(
            path.resolve(strict=True) == path and sha(path) == digest, "code_changed"
        )
    for kind, parent in (
        ("source_code", "mainline-audit-transactions"),
        ("coverage_code", "mainline-coverage-transactions"),
        ("completion_code", "completion-ref-code"),
    ):
        path = root / "reports" / parent / code[kind]
        require(sha(path / "manifest.json") == path.name, "original_manifest_changed")
        for name, digest in read(path / "manifest.json")["files"].items():
            require(sha(path / name) == digest, "original_code_changed")
    proof_path = root / "reports/aps-completed-source-tests-proof-20261208-v3.json"
    require(sha(proof_path) == args.test_proof_sha, "test_proof_changed")
    proof = read(proof_path)
    require(
        proof["code_pin"] == cap.name
        and proof["tests_passed"] == 47
        and proof["resources"]["exit_code"] == 0
        and proof["resources"]["emergency_hold"] is None
        and proof["provider_calls"] == proof["source_http_requests"] == 0
        and proof["production_queue_and_ledger_unchanged"] is True,
        "tests_not_passed",
    )
    require(
        read(Path(proof["resources"]["output"] + ".resources.json"))
        == proof["resources"],
        "test_resources_changed",
    )
    sys.path.insert(
        0, str(root / "reports/continuation-code" / code["continuation_code"])
    )
    from aps_ner_continuation import bootstrap, ledger, pin, rows

    bootstrap(root)
    sys.path.insert(
        0,
        str(
            root
            / "reports/mainline-audit-transactions"
            / code["source_code"]
            / "scripts"
        ),
    )
    sys.path.insert(
        0,
        str(
            root
            / "reports/mainline-coverage-transactions"
            / code["coverage_code"]
            / "scripts"
        ),
    )
    sys.path.insert(
        0,
        str(root / "reports/completion-ref-code" / code["completion_code"] / "scripts"),
    )
    sys.path.insert(0, str(cap / "scripts"))
    import aps_ner_mainline_audit_transaction as transaction
    import aps_ner_mainline_coverage_admission as coverage
    import aps_ner_mainline_review as scopes
    from aps_ner_completion_ref import read_completion
    from aps_ner_completed_source import replay_completed
    from ingestion.materials_ner import aps_ner_staging as staging
    from ingestion.materials_ner.aps_capacity import capacity_write

    transaction.assert_supervised(root)
    before, _ = ledger(root)
    queue_sha = pin(rows(root))
    reference = read(root / "reports/aps-normal-flow660-source-fbwl-c5x7-20261208.log")
    require(
        reference["sha256"]
        == "7f36ab4afeb0312c6f0501e0a28482d7e47b2baeb4a5edc88f4e88d071921298",
        "original_completion_changed",
    )
    done, complete = read_completion(
        root, reference, doi="10.1103/fbwl-c5x7", stage="source"
    )
    require(
        done["state"] == "model_source_review_complete"
        and done["exception_task"] is None,
        "source_not_accepted",
    )
    admission = read(complete.parent / "admission.json")
    require(
        pin(admission) == done["admission_sha256"]
        and transaction.transaction_key(admission) == complete.parent.name,
        "admission_changed",
    )
    evaluation_path = Path(done["evaluation"]["path"])
    require(
        evaluation_path == complete.parent / "evaluation.json"
        and sha(evaluation_path) == done["evaluation"]["sha256"],
        "evaluation_changed",
    )
    evaluation = read(evaluation_path)
    query_path = (
        root
        / "reports/mainline-coverage-preparations/63569c634c012e1727c8348269b30299e8665edc94362f1cbaf0b5be7516ca55/preparation.json"
    )
    require(sha(query_path) == query_path.parent.name, "historical_query_changed")
    import aps_ner_continuation as continuation

    expected_progress, progress_proofs = queue_progress(
        root, rows(root), 660, continuation
    )
    accounting = replay_completed(
        root,
        admission,
        transaction=transaction,
        coverage_admission=coverage,
        query=read(query_path),
        original_end=660,
        expected_progress=expected_progress,
    )
    accounting["native_completed_queue_progress"] = progress_proofs
    require(
        accounting["outcomes"] == evaluation["paid_outcomes"]
        and evaluation["failure"] is None,
        "original_outcome_changed",
    )
    require(
        sum(x["assessed_nanodollars"] for x in accounting["outcomes"])
        == done["assessed_nanodollars"]
        == 1096050,
        "original_cost_changed",
    )
    native = evaluation["native_evaluation"]
    require(
        native["batch_disposition"] == "accepted"
        and native["database_committed"] is False
        and native["published"] is False,
        "private_source_state_changed",
    )
    handoff = Path(native["private_handoff"])
    require(sha(handoff) == handoff.stem, "handoff_changed")
    verifier = cap / "scripts/aps_ner_verified_source_worker.py"
    spec = importlib.util.spec_from_file_location(
        "completed_source_private_verifier", verifier
    )
    source_worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(source_worker)
    with scopes.installed(root, admission["scope"]) as reader:
        report = scopes.read_file(root, admission["review_ref"])
        directory = Path(report["sheet_path"]).parent
        final = read(directory / "final-decision.json")
        decision = read(directory / ("decision-" + final["decision_sha256"] + ".json"))
        require(
            reader.evaluate_review(root, admission["scope"]["batch_id"], decision)
            == native,
            "source_decision_changed",
        )
        staged = staging.stage_handoff(root, handoff.stem)
        verified = source_worker.verify_staging(root, staged["staging_sha256"])
    require(len(verified["rows"]) == staged["rows"] == 2, "staging_row_scope_changed")
    locators = []
    for row in read(handoff)["rows"]:
        bundle = read(root / row["bundle_path"])
        bundle = bundle.get("bundle", bundle)
        blocks = {b["id"]: b for b in bundle["blocks"]}
        for anchor, value in row["evidence"].items():
            block = blocks[value["block_id"]]
            locator = block["locator"]
            candidate_kind = (
                "table"
                if "/table" in locator
                else "abstract"
                if "/abstract[" in locator
                else "prose"
                if "/body[" in locator
                else "unclassified"
            )
            locators.append(
                dict(
                    review_row_id=row["row_id"],
                    anchor_id=anchor,
                    block_id=block["id"],
                    block_sha256=block["sha256"],
                    original_xml_locator=locator,
                    candidate_section_kind=candidate_kind,
                    source_kind_approval=False,
                )
            )
    after, _ = ledger(root)
    require(before == after and queue_sha == pin(rows(root)), "production_changed")
    value = dict(
        schema="aps-completed-source-private-staging/1",
        code_pin=cap.name,
        doi=done["doi"],
        source_completion_ref=reference,
        accounting_replay=accounting,
        private_handoff_ref=dict(
            path=str(handoff.relative_to(root)), sha256=sha(handoff)
        ),
        staging=staged,
        source_verification=verified,
        source_locator_candidates=locators,
        approved_mainline_source_capsule=False,
        source_kinds_declared=False,
        catalogue_binding_verified=False,
        production90_selection_constructed=False,
        sql_ready=False,
        provider_calls=0,
        source_http_requests=0,
        production_queue_and_ledger_unchanged=True,
        full_paper_recall_measured=False,
        independent_expert_gold=False,
        scientific_acceptance=False,
        published=False,
    )
    path = root / "reports/completed-source-private-staging" / (pin(value) + ".json")
    capacity_write(
        root,
        path,
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode(),
    )
    print(
        json.dumps(
            dict(
                path=str(path.relative_to(root)),
                sha256=sha(path),
                staging_sha256=staged["staging_sha256"],
                rows=2,
                sql_ready=False,
                provider_calls=0,
                scientific_acceptance=False,
                published=False,
            )
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
