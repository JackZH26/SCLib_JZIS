"""Synthetic cases for exact legacy/recovery protocol dispatch and provenance."""

import base64
from copy import deepcopy
from datetime import timedelta
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import materials_aps_mainline_source_capsule as source
import materials_aps_mainline_intake_bridge as bridge
import materials_aps_ner_projection as projection
from test_aps_mainline_intake_bridge import bound as bound  # noqa:F401
from test_materials_aps_ner_canonical import native as native  # noqa:F401

MANIFEST = base64.b64decode(
    (
        Path(__file__).with_name("fixtures")
        / "aps-recovery-fresh-source-code-manifest.b64"
    )
    .read_bytes()
    .strip(),
    validate=True,
)


def b64(value):
    return base64.b64encode(source.encoded(value)).decode()


@pytest.fixture
def recovered(bound):
    value, plan, proof, context, now, *rest = deepcopy(bound)
    context.update(
        source_protocol_sha256=source.RECOVERY_PROTOCOL,
        continuation_recovery_ref=deepcopy(source.RECOVERY_REF),
        original_queue_end=700,
    )
    proof.update(
        code_manifest_sha256=source.RECOVERY_PROTOCOL,
        native_completed_queue_recovery_ref=deepcopy(source.RECOVERY_REF),
    )
    proof["context_ref"] = dict(
        path="reports/mainline-fresh-source-contexts/"
        + source.digest(context)
        + ".json",
        sha256=source.digest(context),
    )
    inventory = source.code_inventory(json.loads(MANIFEST), source.RECOVERY_PROTOCOL)
    proof["imported_source_files"] = {
        n: inventory[n]
        for n in source.protocol_spec(source.RECOVERY_PROTOCOL)["required_imports"]
    }
    progress = []
    for ordinal in range(700, 800):
        item = dict(
            ordinal=ordinal,
            plan_sha256="1" * 64,
            status_sha256="2" * 64,
            completion_sha256="3" * 64,
            packet_sha256="4" * 64,
        )
        if 780 <= ordinal < 792:
            item.update(
                partial_prefix_recovery_ref=deepcopy(source.RECOVERY_REF),
                plan_sha256="f9b7c86ca5dd5e377ed95d51174f66a1d46a99c108ceefbdbea9fb9c3cae8087",
                status_sha256="56b1280c7392ede5ad8085289e4b1f1754286e90ade1230bec84bf73049b9160",
            )
        elif 792 <= ordinal < 800:
            item.update(
                plan_sha256="57f4effa90cb0cadfff2815c60ea8b744c09901521d60af9d6e9fa7676fb69bf",
                status_sha256="8a5d65d2bade94c99e5106e23c3673f77ebbe7b7fcbc37b12db4d413603dab8e",
            )
        progress.append(item)
    proof["native_completed_queue_progress"] = progress
    value.update(
        code_manifest_base64=base64.b64encode(MANIFEST).decode(),
        context_base64=b64(context),
        source_verification_base64=b64(proof),
    )
    return value, plan, proof, context, now, *rest


def test_recovered_protocol_reaches_pending_projection_with_primary_and_support_roles(
    recovered,
):
    value, plan, proof, _, now, bindings, kinds, primary, support = recovered
    verified = bridge.validate_for_intake(value, source.digest(value), plan, now)
    binding = verified["mainline_source_binding"]
    assert binding["protocol_code_manifest_sha256"] == source.RECOVERY_PROTOCOL
    assert binding["continuation_recovery_ref"] == source.RECOVERY_REF
    assert (
        verified["mainline_source_verification_receipt"][
            "protocol_code_manifest_sha256"
        ]
        == source.RECOVERY_PROTOCOL
    )
    result = projection.prepare_rows(verified, bindings, kinds)
    assert len(result["source_registry"]["claim_source_occurrences"]) == 1
    claim = result["rows"]["material_claims"][0]
    origin = claim["extraction_metadata"]["aps_native_origin"]
    assert (
        origin["mainline_source_binding"]["continuation_recovery_ref"]
        == source.RECOVERY_REF
    )
    assert origin["mainline_source_binding"]["quantity_source_assessment"][
        "primary_quantity_anchors"
    ] == [primary]
    assert any(
        e["locator"]["original_anchor_sha256"] == support
        and e["locator"]["quantity_evidence_role"] == "supporting"
        for e in result["rows"]["event_evidence"]
    )
    assert claim["validity_status"] == "pending" and result["published"] is False
    assert proof["scientific_acceptance"] is False


@pytest.mark.parametrize(
    "change",
    [
        "context_missing",
        "context_foreign",
        "context_protocol",
        "proof_protocol",
        "proof_missing",
        "proof_foreign",
        "import_missing",
        "progress_missing",
        "progress_duplicate",
        "extra_partial",
        "partial_plan",
        "partial_status",
        "stale",
        "model_call",
        "progress_object",
        "huge_ordinal",
        "negative_start",
        "successor_plan",
        "successor_status",
    ],
)
def test_rehashing_cannot_hide_missing_recovery_or_expand_source_authority(
    recovered, change
):
    value, plan, proof, context, now, *_ = deepcopy(recovered)
    if change == "context_missing":
        del context["continuation_recovery_ref"]
    elif change == "context_foreign":
        context["continuation_recovery_ref"]["sha256"] = "f" * 64
    elif change == "context_protocol":
        context["source_protocol_sha256"] = source.PROTOCOL
    elif change == "proof_protocol":
        proof["code_manifest_sha256"] = source.PROTOCOL
    elif change == "proof_missing":
        del proof["native_completed_queue_recovery_ref"]
    elif change == "proof_foreign":
        proof["native_completed_queue_recovery_ref"]["sha256"] = "f" * 64
    elif change == "import_missing":
        del proof["imported_source_files"][
            "history/scripts/aps_ner_continuation_recovery.py"
        ]
    elif change == "progress_missing":
        proof["native_completed_queue_progress"].pop(80)
    elif change == "progress_duplicate":
        proof["native_completed_queue_progress"][81] = deepcopy(
            proof["native_completed_queue_progress"][80]
        )
    elif change == "extra_partial":
        proof["native_completed_queue_progress"][0]["partial_prefix_recovery_ref"] = (
            deepcopy(source.RECOVERY_REF)
        )
    elif change == "partial_plan":
        proof["native_completed_queue_progress"][80]["plan_sha256"] = "f" * 64
    elif change == "partial_status":
        proof["native_completed_queue_progress"][80]["status_sha256"] = "f" * 64
    elif change == "stale":
        now += timedelta(seconds=901)
    elif change == "progress_object":
        proof["native_completed_queue_progress"][0] = "untrusted"
    elif change == "huge_ordinal":
        proof["native_completed_queue_progress"][-1]["ordinal"] = 10**100
    elif change == "negative_start":
        context["original_queue_end"] = -(10**100)
    elif change == "successor_plan":
        proof["native_completed_queue_progress"][92]["plan_sha256"] = "f" * 64
    elif change == "successor_status":
        proof["native_completed_queue_progress"][92]["status_sha256"] = "f" * 64
    else:
        proof["provider_calls"] = 1
    proof["context_ref"] = dict(
        path="reports/mainline-fresh-source-contexts/"
        + source.digest(context)
        + ".json",
        sha256=source.digest(context),
    )
    value.update(context_base64=b64(context), source_verification_base64=b64(proof))
    with pytest.raises(ValueError):
        bridge.validate_for_intake(value, source.digest(value), plan, now)


def test_unknown_protocol_has_no_dispatch_or_legacy_fallback():
    with pytest.raises(ValueError, match="frozen_protocol_changed"):
        source.protocol_spec("f" * 64)


def test_protocol_spec_cannot_be_mutated_by_a_caller():
    spec = source.protocol_spec(source.RECOVERY_PROTOCOL)
    spec["required_imports"].clear()
    spec["recovery_ref"]["sha256"] = "changed"
    next_spec = source.protocol_spec(source.RECOVERY_PROTOCOL)
    assert next_spec["recovery_ref"] == source.RECOVERY_REF
    assert (
        "history/scripts/aps_ner_continuation_recovery.py"
        in next_spec["required_imports"]
    )


def test_native_projection_rejects_a_lost_recovery_binding(recovered):
    value, plan, _, _, now, bindings, kinds, *_ = recovered
    verified = bridge.validate_for_intake(value, source.digest(value), plan, now)
    del verified["mainline_source_binding"]["continuation_recovery_ref"]
    with pytest.raises(ValueError, match="recovery_binding_changed"):
        projection.prepare_rows(verified, bindings, kinds)


def test_later_completed_progress_and_fresh_accounting_do_not_change_pending_rows(
    recovered,
):
    value, plan, proof, context, now, bindings, kinds, *_ = deepcopy(recovered)
    first = bridge.validate_for_intake(value, source.digest(value), plan, now)
    later = now + timedelta(seconds=30)
    proof["source_started_at"] = (later - timedelta(seconds=10)).isoformat()
    proof["source_completed_at"] = later.isoformat()
    proof["full_accounting_replay"]["current_queue_sha256"] = "a" * 64
    proof["native_completed_queue_progress"].extend(
        dict(
            ordinal=i,
            plan_sha256="5" * 64,
            status_sha256="6" * 64,
            completion_sha256="7" * 64,
            packet_sha256="8" * 64,
        )
        for i in range(800, 820)
    )
    value.update(
        completed_at=proof["source_completed_at"], source_verification_base64=b64(proof)
    )
    second = bridge.validate_for_intake(value, source.digest(value), plan, later)
    assert first["mainline_source_binding"] == second["mainline_source_binding"]
    assert (
        first["mainline_source_verification_receipt"]
        != second["mainline_source_verification_receipt"]
    )
    assert projection.prepare_rows(first, bindings, kinds) == projection.prepare_rows(
        second, bindings, kinds
    )


@pytest.mark.parametrize("failure", ["saved_proof", "failed_child"])
def test_new_protocol_prepare_invokes_the_exact_child_and_rejects_saved_results(
    recovered, tmp_path, monkeypatch, failure
):
    value, plan, proof, context, _, *_ = recovered
    root = tmp_path / "runtime/materials-aps-ner-v1"
    (root / "state/campaign").mkdir(parents=True)
    folder = root / "reports/mainline-fresh-source-contexts"
    folder.mkdir(parents=True)
    context_sha = source.digest(context)
    (folder / (context_sha + ".json")).write_bytes(source.encoded(context))
    cap = root / "reports/mainline-fresh-source-code" / source.RECOVERY_PROTOCOL
    cap.mkdir(parents=True)
    manifest = json.loads(MANIFEST)
    test_path = root / "reports" / manifest["test_proof_basename"]
    test_path.write_bytes(b"synthetic-test-proof")
    monkeypatch.setattr(
        source, "RECOVERY_TEST_PROOF", source.sha(test_path.read_bytes())
    )
    calls = []

    def local(r, protocol):
        assert r == root and protocol == source.RECOVERY_PROTOCOL
        return cap, MANIFEST

    monkeypatch.setattr(source, "local_protocol", local)
    monkeypatch.setenv("SCLIB_APS_RESOURCE_ROOT", str(root))

    def locked(*a):
        raise BlockingIOError()

    monkeypatch.setattr(source.fcntl, "flock", locked)
    results = root / "reports/mainline-fresh-source-verifications"
    results.mkdir()
    proof_sha = source.digest(proof)
    (results / (proof_sha + ".json")).write_bytes(source.encoded(proof))

    def invoke(argv, **kw):
        calls.append(argv)
        assert argv[-1] == source.sha(test_path.read_bytes())
        if failure == "saved_proof":
            kw["stdout"].write(
                source.encoded(
                    dict(
                        path="reports/mainline-fresh-source-verifications/"
                        + proof_sha
                        + ".json",
                        sha256=proof_sha,
                    )
                )
            )
        return SimpleNamespace(returncode=1 if failure == "failed_child" else 0)

    monkeypatch.setattr(source.subprocess, "run", invoke)
    with pytest.raises(
        ValueError,
        match="source_worker_failed"
        if failure == "failed_child"
        else "saved_proof_cannot_replace_actual_invocation",
    ):
        source.prepare(root, plan, context_sha)
    assert len(calls) == 1 and calls[0][2] == str(
        cap / "scripts/aps_ner_mainline_fresh_source_worker.py"
    )
