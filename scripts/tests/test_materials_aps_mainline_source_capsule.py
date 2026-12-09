"""Synthetic transport contracts; these fixtures are never source authority."""

import base64
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import materials_aps_mainline_source_capsule as capsule  # noqa:E402
import materials_aps_source_sections as sections  # noqa:E402
from test_materials_aps_source_sections import evidence as evidence  # noqa:E402,F401

MANIFEST = base64.b64decode(
    (
        Path(__file__).with_name("fixtures")
        / "aps-mainline-fresh-source-code-manifest.b64"
    )
    .read_bytes()
    .strip(),
    validate=True,
)


def b64(value):
    return base64.b64encode(capsule.encoded(value)).decode()


@pytest.fixture
def bound(evidence):
    native, blocks, anchors = deepcopy(evidence)
    native.update(
        doi="10.1103/synthetic-private-source",
        review_row_id="d" * 64,
        capture_id="c" * 64,
        bag_sha256="b" * 64,
        member_path="synthetic/fulltext.xml",
        member_sha256="e" * 64,
    )
    stage = dict(
        schema="aps-private-canonical-staging/1",
        access="restricted",
        canonical_database_committed=False,
        published=False,
        rows=[native],
    )
    raw = capsule.encoded(stage)
    verified = dict(
        staging=stage,
        staging_sha256=capsule.digest(stage),
        staging_bytes_sha256=capsule.sha(raw),
        staging_path="synthetic-only",
        rows=[
            dict(
                native=native,
                original_member=dict(
                    path=native["member_path"], sha256=native["member_sha256"], bytes=17
                ),
                captured_at="2026-12-01T00:00:00Z",
            )
        ],
    )
    context = dict(
        schema="aps-mainline-fresh-source-context/1",
        doi=native["doi"],
        approved_source_capsule=False,
        published=False,
        source_completion_ref=dict(path="synthetic/complete.json", sha256="8" * 64),
        original_queue_end=700,
        primary_quantity_anchors_by_review_row={native["review_row_id"]: [anchors[0]]},
    )
    inventory = capsule.code_inventory(json.loads(MANIFEST))
    now = datetime.now(timezone.utc)
    proof = dict(
        schema="aps-mainline-fresh-source-verification/1",
        code_manifest_sha256=capsule.PROTOCOL,
        source_started_at=(now - timedelta(seconds=20)).isoformat(),
        source_completed_at=now.isoformat(),
        context_ref=dict(
            path="reports/mainline-fresh-source-contexts/"
            + capsule.digest(context)
            + ".json",
            sha256=capsule.digest(context),
        ),
        source_completion_ref=context["source_completion_ref"],
        fresh_source_verification=True,
        production_queue_and_ledger_unchanged=True,
        approved_mainline_source_capsule=False,
        scientific_acceptance=False,
        independent_expert_gold=False,
        full_paper_recall_measured=False,
        published=False,
        provider_calls=0,
        source_http_requests=0,
        database_writes=0,
        imported_source_files={
            name: inventory[name] for name in capsule.REQUIRED_IMPORTS
        },
        full_accounting_replay=dict(
            dispatch_authorized=False,
            production_queue_and_ledger_unchanged=True,
            current_ledger_sha256="9" * 64,
            full_native_history=dict(
                paid_history_dedup_complete=True,
                new_dispatch_permitted=False,
                ledger_sha256="9" * 64,
            ),
        ),
        verified_staging=verified,
        original_anchor_blocks={native["assertion_key"]: blocks},
        source_kinds={native["assertion_key"]: "prose"},
        source_kind_assessments={
            native["assertion_key"]: sections.assess(native, blocks, [anchors[0]])
        },
    )
    plan = dict(
        source=dict(
            doi=native["doi"],
            staging_sha256=capsule.digest(stage),
            original_capture_id=native["capture_id"],
            bag_sha256=native["bag_sha256"],
        ),
        source_sample_assignments=[
            dict(
                assertion_key=native["assertion_key"],
                graph_sha256=capsule.digest(native["graph"]),
            )
        ],
    )
    value = capsule.build(
        capsule.encoded(proof), capsule.encoded(context), MANIFEST, raw, plan
    )
    return value, plan, proof, context, now


def test_real_code_manifest_and_complete_synthetic_scope_keep_caption_and_uncertainty(
    bound,
):
    value, plan, proof, _, now = bound
    before = deepcopy(bound)
    verified = capsule.validate(value, capsule.digest(value), plan, now)
    assert verified == proof["verified_staging"] and bound == before
    assert (
        proof["scientific_acceptance"]
        is proof["independent_expert_gold"]
        is proof["published"]
        is False
    )
    assert next(iter(proof["source_kinds"].values())) == "prose"
    assessment = next(iter(proof["source_kind_assessments"].values()))
    assert any(
        x["section"] == "figure_caption"
        for x in assessment["complete_anchor_sections"].values()
    )
    verified["rows"][0]["native"]["provider_revision"] = "invented"
    assert bound == before


@pytest.mark.parametrize(
    "change",
    [
        "protocol",
        "context",
        "source_ref",
        "import_missing",
        "import_changed",
        "import_unknown",
        "renewed_timestamp",
        "published",
        "gold",
        "recall",
        "model_call",
        "queue_changed",
        "paid_retry",
        "accounting_ledger",
        "assignment_missing",
        "assignment_duplicate",
        "source_doi",
        "source_capture",
        "graph",
        "native_version",
        "kind",
        "support_assessment",
        "block_quote",
        "member_hash",
        "member_size",
        "stage_bytes",
        "unexpected_field",
    ],
)
def test_rehashed_capsules_still_reject_altered_code_scope_anchors_and_authority(
    bound, change
):
    value, plan, proof, context, now = deepcopy(bound)
    key = next(iter(proof["source_kinds"]))
    if change == "protocol":
        value["code_manifest_base64"] = b64({"files": {}})
    elif change == "context":
        value["context_base64"] = b64(dict(context, doi="10.1103/other"))
    elif change == "source_ref":
        proof["source_completion_ref"]["sha256"] = "0" * 64
    elif change == "import_missing":
        del proof["imported_source_files"][next(iter(capsule.REQUIRED_IMPORTS))]
    elif change == "import_changed":
        proof["imported_source_files"][next(iter(capsule.REQUIRED_IMPORTS))] = "0" * 64
    elif change == "import_unknown":
        proof["imported_source_files"]["runtime/unreviewed.py"] = "0" * 64
    elif change == "renewed_timestamp":
        value["completed_at"] = (now + timedelta(seconds=1)).isoformat()
    elif change in {"published", "gold", "recall"}:
        proof[
            {
                "published": "published",
                "gold": "independent_expert_gold",
                "recall": "full_paper_recall_measured",
            }[change]
        ] = True
    elif change == "model_call":
        proof["provider_calls"] = 1
    elif change == "queue_changed":
        proof["production_queue_and_ledger_unchanged"] = False
    elif change == "paid_retry":
        proof["full_accounting_replay"]["full_native_history"][
            "new_dispatch_permitted"
        ] = True
    elif change == "accounting_ledger":
        proof["full_accounting_replay"]["current_ledger_sha256"] = "0" * 64
    elif change == "assignment_missing":
        plan["source_sample_assignments"] = []
    elif change == "assignment_duplicate":
        plan["source_sample_assignments"] *= 2
    elif change == "source_doi":
        plan["source"]["doi"] = "10.1103/other"
    elif change == "source_capture":
        plan["source"]["original_capture_id"] = "0" * 64
    elif change == "graph":
        plan["source_sample_assignments"][0]["graph_sha256"] = "0" * 64
    elif change == "native_version":
        proof["verified_staging"]["rows"][0]["native"]["provider_revision"] = "v1"
    elif change == "kind":
        value["source_kinds"][key] = "figure"
    elif change == "support_assessment":
        proof["source_kind_assessments"][key]["complete_anchor_sections"].popitem()
    elif change == "block_quote":
        proof["original_anchor_blocks"][key][0]["text"] = "invented"
    elif change == "member_hash":
        proof["verified_staging"]["rows"][0]["original_member"]["sha256"] = "0" * 64
    elif change == "member_size":
        proof["verified_staging"]["rows"][0]["original_member"]["bytes"] = True
    elif change == "stage_bytes":
        value["staging_bytes_base64"] = base64.b64encode(
            capsule.encoded(proof["verified_staging"]["staging"]) + b" "
        ).decode()
    else:
        value["unexpected_field"] = True
    value["source_verification_base64"] = b64(proof)
    value["catalogue_plan_sha256"] = capsule.digest(plan)
    with pytest.raises((ValueError, KeyError, TypeError)):
        capsule.validate(value, capsule.digest(value), plan, now)


@pytest.mark.parametrize("seconds", [-1, 901])
def test_future_or_stale_actual_replay_is_not_current_admission(bound, seconds):
    value, plan, _, _, now = bound
    with pytest.raises(ValueError, match="fresh_actual_replay_required"):
        capsule.validate(
            value, capsule.digest(value), plan, now + timedelta(seconds=seconds)
        )


def test_outer_authenticated_pin_is_independent_of_caller_rehashing(bound):
    value, plan, _, _, now = bound
    with pytest.raises(ValueError, match="authenticated_scope_pin_required"):
        capsule.validate(value, "0" * 64, plan, now)


@pytest.mark.parametrize("raw", [b'{"a":1,"a":2}', b'{"a":NaN}'])
def test_ambiguous_or_nonfinite_json_is_rejected_before_scope_use(raw):
    with pytest.raises(ValueError):
        capsule.decoded(base64.b64encode(raw).decode())


@pytest.mark.parametrize("result_kind", ["failed_child", "saved_proof"])
def test_prepare_dispatches_real_frozen_child_before_accepting_any_saved_result(
    bound, tmp_path, monkeypatch, result_kind
):
    value, plan, proof, context, _ = bound
    root = tmp_path / "runtime/materials-aps-ner-v1"
    (root / "state/campaign").mkdir(parents=True)
    (root / "reports/mainline-fresh-source-contexts").mkdir(parents=True)
    cap = root / "reports/mainline-fresh-source-code" / capsule.PROTOCOL
    (cap / "scripts").mkdir(parents=True)
    ctx = capsule.digest(context)
    (root / "reports/mainline-fresh-source-contexts" / (ctx + ".json")).write_bytes(
        capsule.encoded(context)
    )
    manifest = json.loads(MANIFEST)
    test_path = root / "reports" / manifest["test_proof_basename"]
    test_path.write_bytes(b"synthetic-test-proof")
    monkeypatch.setattr(capsule, "TEST_PROOF", capsule.sha(test_path.read_bytes()))
    monkeypatch.setattr(capsule, "local_protocol", lambda r: (cap, MANIFEST))
    monkeypatch.setenv("SCLIB_APS_RESOURCE_ROOT", str(root))

    # These OS locks are held by the real bounded production parent. This unit
    # isolates child/receipt routing; the private real replay is verified separately.
    def locked(*args):
        raise BlockingIOError()

    monkeypatch.setattr(capsule.fcntl, "flock", locked)
    calls = []
    folder = root / "reports/mainline-fresh-source-verifications"
    folder.mkdir()
    proof_pin = capsule.digest(proof)
    (folder / (proof_pin + ".json")).write_bytes(capsule.encoded(proof))

    def dispatched(argv, **kwargs):
        calls.append((argv, kwargs["env"]))
        if result_kind == "saved_proof":
            kwargs["stdout"].write(
                capsule.encoded(
                    dict(
                        path="reports/mainline-fresh-source-verifications/"
                        + proof_pin
                        + ".json",
                        sha256=proof_pin,
                    )
                )
            )
        return SimpleNamespace(returncode=1 if result_kind == "failed_child" else 0)

    monkeypatch.setattr(capsule.subprocess, "run", dispatched)
    error = (
        "source_worker_failed"
        if result_kind == "failed_child"
        else "saved_proof_cannot_replace_actual_invocation"
    )
    with pytest.raises(ValueError, match=error):
        capsule.prepare(root, plan, ctx)
    assert len(calls) == 1 and calls[0][0][2] == str(
        cap / "scripts/aps_ner_mainline_fresh_source_worker.py"
    )
    assert calls[0][1]["SCLIB_APS_RESOURCE_ROOT"] == str(root)
    assert not any(
        "KEY" in name or "TOKEN" in name or "DATABASE" in name for name in calls[0][1]
    )


@pytest.mark.parametrize("guarded", [False, True])
def test_prepare_requires_both_real_supervision_and_a_locked_parent(
    tmp_path, monkeypatch, guarded
):
    root = tmp_path / "runtime/materials-aps-ner-v1"
    (root / "state/campaign").mkdir(parents=True)
    monkeypatch.delenv("SCLIB_APS_RESOURCE_ROOT", raising=False)
    if guarded:
        monkeypatch.setenv("SCLIB_APS_RESOURCE_ROOT", str(root))

    def forbidden(*args, **kwargs):
        pytest.fail("No source child may run without both supervision gates")

    monkeypatch.setattr(capsule.subprocess, "run", forbidden)
    error = "parent_lock_required" if guarded else "resource_guard_required"
    with pytest.raises(ValueError, match=error):
        capsule.prepare(root, {}, "0" * 64)
