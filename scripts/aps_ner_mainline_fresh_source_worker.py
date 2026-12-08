"""Fresh native source replay with explicit mainline scope and code closure.

No paid retry, source download, SQL or legacy source-capsule approval occurs.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import sysconfig

from aps_ner_mainline_fresh_source import (
    VERSION,
    bind_source_result,
    checked_path,
    classify_source,
    digest,
    encoded,
    imported_files,
    read_bytes,
    read_ref,
    recovery_reference,
    require,
    verify_roots,
)


def sha(path):
    return hashlib.sha256(read_bytes(path)).hexdigest()


def read(path):
    return json.loads(read_bytes(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--context-sha", required=True)
    parser.add_argument("--test-proof-sha", required=True)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    project = root.parent.parent
    cap = Path(__file__).resolve().parents[1]
    require(cap.parent == root / "reports/mainline-fresh-source-code", "code_root")
    require(sha(cap / "manifest.json") == cap.name, "protocol_manifest_changed")
    manifest = read(cap / "manifest.json")
    require(manifest["schema"] == "aps-mainline-fresh-source-code/1", "protocol_schema")
    for name, expected in manifest["files"].items():
        require(sha(checked_path(cap, name)) == expected, "worker_code_changed")
    roots = verify_roots(project, manifest["roots"])
    runtime = manifest["python_runtime"]
    executable = Path(sys.executable).resolve(strict=True)
    require(
        executable == checked_path(project, runtime["executable_path"])
        and sha(executable) == runtime["executable_sha256"]
        and sys.version == runtime["version"]
        and sys.implementation.cache_tag == runtime["cache_tag"]
        and roots["stdlib"]["directory"]
        == Path(sysconfig.get_path("stdlib")).resolve(strict=True),
        "python_runtime_changed",
    )
    require(
        roots["native"]["directory"].parent.name
        == "de97638916678753c49a307060d123014d51e14fb5b73357ad6171d415950f58"
        and (project / "runtime/materials-aps-ner-software/current").resolve(
            strict=True
        )
        == roots["native"]["directory"].parent,
        "active_native_release_changed",
    )
    roots["worker"] = dict(directory=cap, files=manifest["files"])
    sys.path.insert(0, str(roots["continuation"]["directory"]))
    from aps_ner_continuation import bootstrap, ledger, pin, rows

    bootstrap(root)
    for label in ("audit", "coverage", "completion", "history", "source_sections"):
        sys.path.insert(0, str(roots[label]["directory"] / "scripts"))
    import aps_ner_continuation as continuation
    import aps_ner_mainline_audit_transaction as transaction
    import aps_ner_mainline_coverage_admission as coverage_logic
    import aps_ner_mainline_review as scopes
    from aps_ner_completed_source import replay_completed
    from aps_ner_completed_source_worker import queue_progress
    from aps_ner_completion_ref import read_completion
    from aps_ner_verified_source_worker import verify_staging
    from materials_aps_source_sections import assess
    from ingestion.materials_ner import aps_ner_staging as staging
    from ingestion.materials_ner.aps_capacity import capacity_write

    transaction.assert_supervised(root)
    proof_name = manifest["test_proof_basename"]
    require(
        isinstance(proof_name, str)
        and Path(proof_name).name == proof_name
        and proof_name.startswith("aps-mainline-fresh-source-tests-proof-")
        and proof_name.endswith(".json"),
        "test_proof_path",
    )
    proof_path = root / "reports" / proof_name
    require(sha(proof_path) == args.test_proof_sha, "test_proof_changed")
    proof = read(proof_path)
    require(
        proof["code_pin"] == cap.name
        and proof["tests_passed"] == manifest["test_count"]
        and proof["resources"]["exit_code"] == 0
        and proof["resources"]["emergency_hold"] is None
        and proof["provider_calls"]
        == proof["source_http_requests"]
        == proof["database_writes"]
        == 0
        and proof["production_queue_and_ledger_unchanged"] is True,
        "tests_not_passed",
    )
    require(
        read(Path(proof["resources"]["output"] + ".resources.json"))
        == proof["resources"],
        "test_resource_proof_changed",
    )
    sections_proof = read(
        root / "reports/aps-source-sections-tests-proof-20261208.json"
    )
    require(
        sections_proof["code_pin"] == roots["source_sections"]["directory"].name
        and sections_proof["tests_passed"] == 38
        and sections_proof["resources"]["exit_code"] == 0
        and sections_proof["resources"]["emergency_hold"] is None
        and sections_proof["production_queue_and_ledger_unchanged"] is True,
        "quantity_section_tests_not_passed",
    )
    require(
        read(Path(sections_proof["resources"]["output"] + ".resources.json"))
        == sections_proof["resources"]
        and sections_proof["provider_calls"]
        == sections_proof["source_http_requests"]
        == sections_proof["database_writes"]
        == 0,
        "quantity_section_resources_changed",
    )
    require(re.fullmatch("[a-f0-9]{64}", args.context_sha) is not None, "context_pin")
    context_path = (
        root / "reports/mainline-fresh-source-contexts" / (args.context_sha + ".json")
    )
    require(sha(context_path) == args.context_sha, "context_changed")
    context = read(context_path)
    require(
        context["schema"] == "aps-mainline-fresh-source-context/1"
        and context["approved_source_capsule"] is False
        and context["published"] is False,
        "context_scope",
    )
    recovery_ref = recovery_reference(context)
    require(
        recovery_ref is not None and context.get("source_protocol_sha256") == cap.name,
        "explicit_recovery_protocol_scope",
    )
    started = datetime.now(timezone.utc).isoformat()
    before, _ = ledger(root)
    queue_sha = pin(rows(root))
    completed, complete_path = read_ref(root, context["source_completion_ref"])
    done, checked_complete = read_completion(
        root,
        dict(
            path=str(complete_path), sha256=context["source_completion_ref"]["sha256"]
        ),
        doi=context["doi"],
        stage="source",
    )
    require(
        done == completed and checked_complete == complete_path,
        "source_completion_changed",
    )
    require(
        done["state"] == "model_source_review_complete"
        and done["exception_task"] is None,
        "source_not_normal",
    )
    admission = read(complete_path.parent / "admission.json")
    require(
        digest(admission) == done["admission_sha256"]
        and transaction.transaction_key(admission) == complete_path.parent.name,
        "original_admission_changed",
    )
    evaluation_path = complete_path.parent / "evaluation.json"
    require(
        Path(done["evaluation"]["path"]) == evaluation_path
        and sha(evaluation_path) == done["evaluation"]["sha256"],
        "source_evaluation_changed",
    )
    evaluation = read(evaluation_path)
    index = read(root / "state/campaign/exception-tasks/index.json")
    for task_id, item in index["tasks"].items():
        path = checked_path(root / "state/campaign/exception-tasks", item["path"])
        require(
            path.stem == task_id and sha(path) == item["receipt_sha256"],
            "exception_index_changed",
        )
        task = read(path)
        require(task["task_id"] == task_id, "exception_identity_changed")
        require(
            task["identity"]["doi"].casefold() != context["doi"].casefold(),
            "paper_has_parked_exception",
        )
    query, query_path = read_ref(root, context["query_ref"])
    require(
        query_path.name == "preparation.json"
        and query_path.parent.name == context["query_ref"]["sha256"]
        and query["doi"] == context["doi"],
        "coverage_query_changed",
    )
    if context["coverage_completion_ref"] is None:
        require(
            not query["requests"] and not query["source"]["cases"],
            "unreviewed_diagnostics",
        )
    else:
        coverage_done, coverage_path = read_completion(
            root,
            context["coverage_completion_ref"],
            doi=context["doi"],
            stage="coverage",
        )
        require(
            coverage_done["state"] == "model_coverage_diagnostic_complete"
            and coverage_done["exception_task"] is None,
            "coverage_not_normal",
        )
        coverage_admission_record = read(coverage_path.parent / "admission.json")
        require(
            digest(coverage_admission_record) == coverage_done["admission_sha256"]
            and coverage_admission_record["preparation_sha256"]
            == context["query_ref"]["sha256"],
            "coverage_scope_changed",
        )
    expected_progress, progress_proofs = queue_progress(
        root,
        rows(root),
        context["original_queue_end"],
        continuation,
        recovery_ref=recovery_ref,
    )
    accounting = replay_completed(
        root,
        admission,
        transaction=transaction,
        coverage_admission=coverage_logic,
        query=query,
        original_end=context["original_queue_end"],
        expected_progress=expected_progress,
    )
    require(
        accounting["outcomes"] == evaluation["paid_outcomes"]
        and sum(row["assessed_nanodollars"] for row in accounting["outcomes"])
        == done["assessed_nanodollars"],
        "original_paid_outcomes_changed",
    )
    native = evaluation["native_evaluation"]
    handoff_path = Path(native["private_handoff"])
    require(sha(handoff_path) == handoff_path.stem, "handoff_changed")
    with scopes.installed(root, admission["scope"]) as reader:
        review = scopes.read_file(root, admission["review_ref"])
        directory = Path(review["sheet_path"]).parent
        final = read(directory / "final-decision.json")
        decision = read(directory / ("decision-" + final["decision_sha256"] + ".json"))
        require(
            reader.evaluate_review(root, admission["scope"]["batch_id"], decision)
            == native,
            "native_review_changed",
        )
        staged = staging.stage_handoff(root, handoff_path.stem)
        if context["expected_staging_sha256"] is not None:
            require(
                staged["staging_sha256"] == context["expected_staging_sha256"],
                "expected_staging_changed",
            )
        verified = verify_staging(root, staged["staging_sha256"])
    bind_source_result(done, admission, evaluation, verified["staging"], verified)
    handoff = read(handoff_path)
    bundles = {}
    for row in handoff["rows"]:
        bundle_path = checked_path(root, row["bundle_path"])
        bundle = read(bundle_path)
        require(digest(bundle) == row["bundle_sha256"], "source_bundle_changed")
        bundles[row["bundle_sha256"]] = bundle
    assessments, blocks = classify_source(
        verified,
        handoff,
        bundles,
        context["primary_quantity_anchors_by_review_row"],
        assess,
    )
    after, _ = ledger(root)
    require(before == after and queue_sha == pin(rows(root)), "production_changed")
    verify_roots(project, manifest["roots"])
    imported = imported_files(
        project,
        roots,
        sys.modules,
        dependency_roots=(project / "runtime/materials-ner-venv",),
    )
    completed_at = datetime.now(timezone.utc).isoformat()
    value = dict(
        schema=VERSION,
        code_manifest_sha256=cap.name,
        source_started_at=started,
        source_completed_at=completed_at,
        context_ref=dict(
            path=str(context_path.relative_to(root)), sha256=args.context_sha
        ),
        source_completion_ref=context["source_completion_ref"],
        scope_sha256=digest(admission["scope"]),
        verified_staging=verified,
        source_kind_assessments=assessments,
        original_anchor_blocks=blocks,
        source_kinds={
            key: item["declared_source_kind"] for key, item in assessments.items()
        },
        imported_source_files=imported,
        full_accounting_replay=accounting,
        native_completed_queue_progress=progress_proofs,
        native_completed_queue_recovery_ref=recovery_ref,
        production_queue_and_ledger_unchanged=True,
        provider_calls=0,
        source_http_requests=0,
        database_writes=0,
        fresh_source_verification=True,
        approved_mainline_source_capsule=False,
        scientific_acceptance=False,
        independent_expert_gold=False,
        full_paper_recall_measured=False,
        published=False,
    )
    path = (
        root / "reports/mainline-fresh-source-verifications" / (digest(value) + ".json")
    )
    capacity_write(root, path, encoded(value))
    require(
        before == ledger(root)[0] and queue_sha == pin(rows(root)),
        "production_changed_during_store",
    )
    require(
        imported_files(
            project,
            roots,
            sys.modules,
            dependency_roots=(project / "runtime/materials-ner-venv",),
        )
        == imported,
        "imports_changed_during_store",
    )
    print(
        json.dumps(
            dict(
                path=str(path.relative_to(root)),
                sha256=sha(path),
                doi=context["doi"],
                rows=len(verified["rows"]),
                fresh_source_verification=True,
                approved_mainline_source_capsule=False,
                scientific_acceptance=False,
                published=False,
            )
        )
    )


if __name__ == "__main__":
    main()
