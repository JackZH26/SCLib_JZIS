"""Supervised zero-provider validation of history and full native batch views."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys


def bounded_reference(root, ref):
    """Normalize a native once() reference without widening relative readers."""
    root = Path(root)
    path = Path(ref["path"])
    path = path if path.is_absolute() else root / path
    if (
        not path.is_relative_to(root)
        or path.resolve(strict=True) != path
        or not path.is_file()
    ):
        raise ValueError("aps_recovery_rehearsal_reference_path")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != ref["sha256"]:
        raise ValueError("aps_recovery_rehearsal_reference_changed")
    return dict(path=str(path.relative_to(root)), sha256=digest)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--proof-sha", required=True)
    p.add_argument("--reference-proof-sha", required=True)
    args = p.parse_args()
    root = args.root.resolve(strict=True)
    caller = Path(__file__).resolve().parents[1]
    declaration = json.loads((caller / "manifest.json").read_bytes())
    assert (
        hashlib.sha256((caller / "manifest.json").read_bytes()).hexdigest()
        == caller.name
    )
    assert (
        declaration["core_code"]
        == "62aa5841d3744e7915bc886cafebb1c8026215ecb5434ec07ecddcc8a3d541ad"
    )
    for name, digest in declaration["files"].items():
        path = caller / name
        assert (
            path.resolve(strict=True) == path
            and hashlib.sha256(path.read_bytes()).hexdigest() == digest
        )
    cap = root / "reports/continuation-recovery-code" / declaration["core_code"]
    manifest = json.loads((cap / "manifest.json").read_bytes())
    assert hashlib.sha256((cap / "manifest.json").read_bytes()).hexdigest() == cap.name
    for name, digest in manifest["files"].items():
        path = cap / name
        assert (
            path.resolve(strict=True) == path
            and hashlib.sha256(path.read_bytes()).hexdigest() == digest
        )
    croot = root / "reports/continuation-code" / manifest["continuation_code"]
    sys.path.insert(0, str(croot))
    import aps_ner_continuation as native

    native.bootstrap(root)
    sys.path.insert(0, str(cap / "scripts"))
    import aps_ner_continuation_recovery as recovery
    import aps_ner_completed_source_worker as history
    import aps_ner_mainline_review as review
    import aps_ner_mainline_coverage as coverage
    from ingestion.materials_ner.aps_capacity import capacity_write

    assert os.environ.get("SCLIB_APS_RESOURCE_ROOT") == str(root)
    with (root / "state/campaign/controller.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            fcntl.flock(lock, fcntl.LOCK_UN)
            raise ValueError("aps_recovery_rehearsal_parent_lock_required")
    proof_path = root / "reports/aps-continuation-recovery-tests-proof-20261208.json"
    assert hashlib.sha256(proof_path.read_bytes()).hexdigest() == args.proof_sha
    proof = native.read(proof_path)
    assert (
        proof["code_pin"] == cap.name
        and proof["new_tests_passed"] == 42
        and proof["legacy_review_tests_passed"] == 15
    )
    reference_proof_path = (
        root / "reports/aps-recovery-reference-tests-proof-20261208.json"
    )
    assert (
        hashlib.sha256(reference_proof_path.read_bytes()).hexdigest()
        == args.reference_proof_sha
    )
    reference_proof = native.read(reference_proof_path)
    assert (
        reference_proof["code_pin"] == caller.name
        and reference_proof["tests_passed"] == 6
    )
    assert (
        reference_proof["resources"]["exit_code"] == 0
        and reference_proof["resources"]["emergency_hold"] is None
    )
    assert (
        reference_proof["provider_calls"]
        == reference_proof["source_http_requests"]
        == 0
    )
    assert reference_proof["production_queue_and_ledger_unchanged"] is True
    before, _ = native.ledger(root)
    current = native.rows(root)
    failed_status = root / f"state/campaign/continuations/{recovery.FAILED}/status.json"
    failed_bytes = failed_status.read_bytes()
    record = recovery.build(root)
    path = (
        root
        / "state/campaign/continuation-recoveries"
        / (recovery.pin(record) + ".json")
    )
    capacity_write(root, path, recovery.encoded(record))
    ref = recovery.reference(root, path)
    projected = recovery.validate(root, ref, native)
    try:
        history.queue_progress(root, current, 700, native)
    except ValueError as error:
        assert str(error) == "aps_completed_source_worker_completed_progress_gap"
    else:
        raise AssertionError("legacy reader unexpectedly accepted the failed prefix")
    expected, progress = history.queue_progress(
        root, current, 700, native, recovery_ref=ref
    )
    assert (
        len(expected) == len(progress) == 100
        and [expected[i] for i in range(700, 800)] == current[700:800]
    )
    plan_path = root / record["original_plan_ref"]["path"]
    scopes = [
        bounded_reference(root, x)
        for x in review.build(root, plan_path, recovery_ref=ref)
    ]
    assert len(scopes) == 20
    for scope_ref in scopes:
        scope = review.read_file(root, scope_ref)
        assert (
            scope["continuation_recovery_ref"] == ref
            and scope["batch_denominator"] == len(scope["members"]) == 20
        )
        assert [m["complete_ref"] for m in scope["members"]] == [
            projected["member_origins"][m["ordinal"]]["complete_ref"]
            for m in scope["members"]
        ]
    cohort_ref = coverage.prepare_cohort(root, plan_path, recovery_ref=ref)
    cohort = review.read_file(root, cohort_ref)
    assert (
        cohort["paper_denominator"] == len(cohort["members"]) == 20
        and cohort["continuation_recovery_ref"] == ref
    )
    assert [m["complete_ref"] for m in cohort["members"]] == [
        projected["member_origins"][m["ordinal"]]["complete_ref"]
        for m in cohort["members"]
    ]
    assert (
        native.ledger(root)[0] == before
        and native.rows(root) == current
        and failed_status.read_bytes() == failed_bytes
    )
    report = dict(
        schema="aps-continuation-recovery-rehearsal/1",
        code_pin=cap.name,
        orchestrator_code_pin=caller.name,
        recovery_ref=ref,
        native_paid_recovery_proofs=projected["paid_proofs"],
        history_original_end=700,
        history_current_end=800,
        expected_progress_papers=100,
        native_history_progress_proofs=progress,
        full_batch_papers=20,
        source_scope_refs=scopes,
        coverage_cohort_ref=cohort_ref,
        original_failed_status_preserved=True,
        missing791_supervisor_resource_not_created=True,
        production_queue_and_ledger_unchanged=True,
        ledger_observation=before,
        test_proof_ref=recovery.reference(root, proof_path),
        reference_test_proof_ref=recovery.reference(root, reference_proof_path),
        provider_calls=0,
        source_http_requests=0,
        production_database_writes=0,
        new_paid_questions_prepared=False,
        fresh_scientific_source_replay_completed=False,
        native_source_transport_integrated=False,
        scientific_acceptance=False,
        published=False,
    )
    out = (
        root
        / "reports/continuation-recovery-rehearsals"
        / (recovery.pin(report) + ".json")
    )
    capacity_write(root, out, recovery.encoded(report))
    print(json.dumps(recovery.reference(root, out)), flush=True)


if __name__ == "__main__":
    main()
