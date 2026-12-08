"""Private transport envelope for the tested mainline Mac source replay.

The authenticated administrative caller supplies the independent capsule pin.
Hashes bind bytes and scope; they do not authenticate a caller. Public prepare
always runs the frozen source child. It never renews a saved proof's timestamp.
Catalogue acceptance, SQL, science and public admission remain separate.
"""

import base64
from copy import deepcopy
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import materials_aps_source_sections as sections

VERSION = "aps-private-mainline-source-capsule/1"
PROTOCOL = "f5c74aef74a5811f257fcdd06cefb74b13319044e560418d48baeb6e8224ee9c"
TEST_PROOF = "414dd4f10a6da61e5d2f1df00beee5ae0fc9b269eb29583d47728a6559005d21"
RECOVERY_PROTOCOL = "76604e8a6bae9754577edb0183ca600a736cf98e884c23f0fe7b84be1d7eaaa3"
RECOVERY_TEST_PROOF = "68ac3aaa857375f161b1df478d073864d5d9816700ed787edf8d4391deadde31"
RECOVERY_REF = dict(
    path="state/campaign/continuation-recoveries/2665b32e84fadcf1552d5710968136fd48b79459c615a47a8ff02f8eee6f84aa.json",
    sha256="2665b32e84fadcf1552d5710968136fd48b79459c615a47a8ff02f8eee6f84aa",
)
LIMIT = 32 * 1024**2
MAX_AGE_SECONDS = 900
REQUIRED_IMPORTS = {
    "worker/scripts/aps_ner_mainline_fresh_source.py",
    "worker/scripts/aps_ner_mainline_fresh_source_worker.py",
    "continuation/aps_ner_continuation.py",
    "continuation/aps_ner_continuation_dispatch.py",
    "continuation/aps_ner_coverage_dispatch.py",
    "coverage/scripts/aps_ner_mainline_review.py",
    "coverage/scripts/aps_ner_mainline_coverage_admission.py",
    "history/scripts/aps_ner_completed_source.py",
    "history/scripts/aps_ner_completed_source_worker.py",
    "history/scripts/aps_ner_mainline_audit.py",
    "history/scripts/aps_ner_mainline_audit_transaction.py",
    "history/scripts/aps_ner_verified_source_worker.py",
    "completion/scripts/aps_ner_completion_ref.py",
    "source_sections/scripts/materials_aps_source_sections.py",
    "native/ingestion/ingestion/materials_ner/aps_ner_budget.py",
    "native/ingestion/ingestion/materials_ner/aps_ner_source.py",
    "native/ingestion/ingestion/materials_ner/aps_ner_staging.py",
    "native/ingestion/ingestion/materials_ner/aps_review.py",
    "native/ingestion/ingestion/materials_ner/contract.py",
}


def protocol_spec(protocol):
    require(protocol in {PROTOCOL, RECOVERY_PROTOCOL}, "frozen_protocol_changed")
    recovery = protocol == RECOVERY_PROTOCOL
    return dict(
        test_proof=RECOVERY_TEST_PROOF if recovery else TEST_PROOF,
        required_imports=REQUIRED_IMPORTS
        | ({"history/scripts/aps_ner_continuation_recovery.py"} if recovery else set()),
        recovery_ref=deepcopy(RECOVERY_REF) if recovery else None,
    )


def recovery_scope(context, proof, protocol):
    expected = protocol_spec(protocol)["recovery_ref"]
    if expected is None:
        require(
            "continuation_recovery_ref" not in context
            and "native_completed_queue_recovery_ref" not in proof,
            "legacy_recovery_forbidden",
        )
        require(
            context.get("source_protocol_sha256", PROTOCOL) == PROTOCOL,
            "context_protocol_changed",
        )
        return
    require(
        context.get("source_protocol_sha256") == protocol
        and context.get("continuation_recovery_ref") == expected
        and proof.get("native_completed_queue_recovery_ref") == expected,
        "explicit_recovery_scope_required",
    )
    progress = proof.get("native_completed_queue_progress")
    require(
        isinstance(progress, list)
        and 0 < len(progress) <= 28307
        and all(isinstance(p, dict) for p in progress),
        "recovery_progress_required",
    )
    ordinals = [p.get("ordinal") for p in progress]
    require(
        all(type(n) is int and 500 <= n < 28307 for n in ordinals)
        and type(context.get("original_queue_end")) is int
        and 500 <= context["original_queue_end"] <= 780
        and max(ordinals) >= 799
        and ordinals == list(range(context["original_queue_end"], max(ordinals) + 1)),
        "recovery_progress_partition",
    )
    partial = [p for p in progress if "partial_prefix_recovery_ref" in p]
    require(
        [p["ordinal"] for p in partial] == list(range(780, 792))
        and all(
            p["partial_prefix_recovery_ref"] == expected
            and p["plan_sha256"]
            == "f9b7c86ca5dd5e377ed95d51174f66a1d46a99c108ceefbdbea9fb9c3cae8087"
            and p["status_sha256"]
            == "56b1280c7392ede5ad8085289e4b1f1754286e90ade1230bec84bf73049b9160"
            for p in partial
        ),
        "original_failed_prefix_required",
    )
    successor = [p for p in progress if 792 <= p["ordinal"] < 800]
    require(
        len(successor) == 8
        and all(
            p["plan_sha256"]
            == "57f4effa90cb0cadfff2815c60ea8b744c09901521d60af9d6e9fa7676fb69bf"
            and p["status_sha256"]
            == "8a5d65d2bade94c99e5106e23c3673f77ebbe7b7fcbc37b12db4d413603dab8e"
            for p in successor
        ),
        "actual_successor_required",
    )


def require(ok, reason):
    if not ok:
        raise ValueError("aps_mainline_capsule_" + reason)


def encoded(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def instant(value):
    require(isinstance(value, str), "timestamp_required")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(result.tzinfo is not None, "timezone_required")
    return result.astimezone(timezone.utc)


def unique_pairs(pairs):
    value = {}
    for key, item in pairs:
        require(key not in value, "duplicate_json_key")
        value[key] = item
    return value


def decoded(value):
    require(isinstance(value, str) and len(value) <= LIMIT, "encoded_size")
    raw = base64.b64decode(value, validate=True)
    require(len(raw) <= LIMIT // 2, "decoded_size")
    value = json.loads(raw, object_pairs_hook=unique_pairs)
    encoded(value)  # Reject non-finite JSON before using any supplied values.
    return value, raw


def code_inventory(manifest, protocol=PROTOCOL):
    require(
        manifest["schema"] == "aps-mainline-fresh-source-code/1"
        and manifest["approved_mainline_source_capsule"] is False
        and manifest["legacy_source_capsule_allowlist_modified"] is False,
        "protocol_identity_changed",
    )
    inventory = {"worker/" + name: pin for name, pin in manifest["files"].items()}
    for label, root in manifest["roots"].items():
        inventory.update(
            {label + "/" + name: pin for name, pin in root["files"].items()}
        )
    require(
        protocol_spec(protocol)["required_imports"] <= set(inventory),
        "required_code_inventory_missing",
    )
    require(
        sha(Path(sections.__file__).read_bytes())
        == inventory["source_sections/scripts/materials_aps_source_sections.py"],
        "api_section_implementation_changed",
    )
    return inventory


def validate(capsule, expected_sha256, catalogue_plan, now):
    """Read-only validation for trusted private transport, without Mac file access."""
    require(
        isinstance(capsule, dict)
        and set(capsule)
        == {
            "schema",
            "catalogue_plan_sha256",
            "completed_at",
            "code_manifest_base64",
            "context_base64",
            "source_verification_base64",
            "staging_bytes_base64",
            "source_kinds",
            "pending_source_transport_only",
        }
        and capsule["schema"] == VERSION
        and capsule["pending_source_transport_only"] is True
        and digest(capsule) == expected_sha256
        and capsule["catalogue_plan_sha256"] == digest(catalogue_plan),
        "authenticated_scope_pin_required",
    )
    require(len(encoded(capsule)) <= LIMIT, "capsule_size")
    manifest, manifest_raw = decoded(capsule["code_manifest_base64"])
    protocol = sha(manifest_raw)
    spec = protocol_spec(protocol)
    inventory = code_inventory(manifest, protocol)
    proof, proof_raw = decoded(capsule["source_verification_base64"])
    context, context_raw = decoded(capsule["context_base64"])
    require(
        proof["schema"] == "aps-mainline-fresh-source-verification/1"
        and proof["code_manifest_sha256"] == protocol
        and proof["context_ref"]["sha256"] == sha(context_raw)
        and Path(proof["context_ref"]["path"]).as_posix()
        == "reports/mainline-fresh-source-contexts/" + sha(context_raw) + ".json"
        and context["schema"] == "aps-mainline-fresh-source-context/1"
        and context["approved_source_capsule"] is False
        and context["published"] is False
        and proof["source_completion_ref"] == context["source_completion_ref"],
        "original_mainline_scope_changed",
    )
    recovery_scope(context, proof, protocol)
    require(sha(proof_raw) == digest(proof), "noncanonical_source_proof")
    require(
        proof["fresh_source_verification"] is True
        and proof["production_queue_and_ledger_unchanged"] is True
        and proof["approved_mainline_source_capsule"] is False
        and all(
            proof[key] is False
            for key in (
                "scientific_acceptance",
                "independent_expert_gold",
                "full_paper_recall_measured",
                "published",
            )
        )
        and all(
            type(proof[key]) is int and proof[key] == 0
            for key in (
                "provider_calls",
                "source_http_requests",
                "database_writes",
            )
        ),
        "source_authority_changed",
    )
    started, completed = (
        instant(proof["source_started_at"]),
        instant(proof["source_completed_at"]),
    )
    require(
        isinstance(now, datetime)
        and now.tzinfo is not None
        and capsule["completed_at"] == proof["source_completed_at"]
        and 0 <= (completed - started).total_seconds() <= MAX_AGE_SECONDS
        and 0 <= (now - completed).total_seconds() <= MAX_AGE_SECONDS,
        "fresh_actual_replay_required",
    )
    imported = proof["imported_source_files"]
    require(
        isinstance(imported, dict)
        and spec["required_imports"] <= set(imported)
        and all(inventory.get(name) == pin for name, pin in imported.items()),
        "loaded_source_closure_changed",
    )
    accounting = proof["full_accounting_replay"]
    history = accounting["full_native_history"]
    require(
        accounting["dispatch_authorized"] is False
        and accounting["production_queue_and_ledger_unchanged"] is True
        and history["paid_history_dedup_complete"] is True
        and history["new_dispatch_permitted"] is False
        and history["ledger_sha256"] == accounting["current_ledger_sha256"],
        "original_accounting_replay_changed",
    )
    stage, stage_raw = decoded(capsule["staging_bytes_base64"])
    verified = proof["verified_staging"]
    source = catalogue_plan["source"]
    require(
        stage == verified["staging"]
        and sha(stage_raw) == verified["staging_bytes_sha256"]
        and digest(stage) == verified["staging_sha256"] == source["staging_sha256"]
        and stage["schema"] == "aps-private-canonical-staging/1"
        and stage["access"] == "restricted"
        and stage["canonical_database_committed"] is False
        and stage["published"] is False
        and context["doi"] == source["doi"],
        "original_native_staging_changed",
    )
    assignments = catalogue_plan["source_sample_assignments"]
    by_key = {row["assertion_key"]: row for row in assignments}
    rows = {row["assertion_key"]: row for row in stage["rows"]}
    items = verified["rows"]
    require(
        0 < len(items) == len(rows) == len(by_key) == len(assignments) <= 64
        and len(stage["rows"]) == len(rows)
        and len({item["native"]["assertion_key"] for item in items}) == len(items)
        and len({item["native"]["review_row_id"] for item in items}) == len(items)
        and set(rows)
        == set(by_key)
        == set(capsule["source_kinds"])
        == set(proof["source_kinds"])
        == set(proof["source_kind_assessments"])
        == set(proof["original_anchor_blocks"])
        and {item["native"]["review_row_id"] for item in items}
        == set(context["primary_quantity_anchors_by_review_row"]),
        "complete_original_assertion_scope_required",
    )
    for item in items:
        native = item["native"]
        key = native["assertion_key"]
        require(
            native == rows[key]
            and native["source_class"] == "aps"
            and native["quality_status"] == "accepted"
            and native["doi"] == source["doi"]
            and native["capture_id"] == source["original_capture_id"]
            and native["bag_sha256"] == source["bag_sha256"]
            and native["provider_revision"] is None
            and native["version_status"] == "unresolved"
            and digest(native["graph"]) == by_key[key]["graph_sha256"],
            "native_capture_graph_or_version_changed",
        )
        assessed = sections.assess(
            native,
            proof["original_anchor_blocks"][key],
            context["primary_quantity_anchors_by_review_row"][native["review_row_id"]],
        )
        require(
            assessed == proof["source_kind_assessments"][key]
            and assessed["declared_source_kind"]
            == proof["source_kinds"][key]
            == capsule["source_kinds"][key],
            "original_quantity_and_supporting_anchors_changed",
        )
        member = item["original_member"]
        require(
            member["path"] == native["member_path"]
            and member["sha256"] == native["member_sha256"]
            and type(member["bytes"]) is int
            and member["bytes"] > 0,
            "original_member_changed",
        )
        instant(item["captured_at"])
    return deepcopy(verified)


def build(proof_raw, context_raw, manifest_raw, staging_raw, catalogue_plan):
    """Internal envelope of a real child result; hashes alone grant no authority."""
    proof = json.loads(proof_raw)
    value = dict(
        schema=VERSION,
        catalogue_plan_sha256=digest(catalogue_plan),
        completed_at=proof["source_completed_at"],
        pending_source_transport_only=True,
        code_manifest_base64=base64.b64encode(manifest_raw).decode(),
        context_base64=base64.b64encode(context_raw).decode(),
        source_verification_base64=base64.b64encode(proof_raw).decode(),
        staging_bytes_base64=base64.b64encode(staging_raw).decode(),
        source_kinds=deepcopy(proof["source_kinds"]),
    )
    validate(
        value, digest(value), catalogue_plan, instant(proof["source_completed_at"])
    )
    return value


def bounded(path):
    require(path.resolve(strict=True) == path and path.is_file(), "source_path_changed")
    require(path.stat().st_size <= LIMIT // 2, "source_size")
    with path.open("rb") as f:
        raw = f.read(LIMIT // 2 + 1)
    require(len(raw) <= LIMIT // 2, "source_size")
    return raw


def local_protocol(root, protocol=PROTOCOL):
    protocol_spec(protocol)
    cap = root / "reports/mainline-fresh-source-code" / protocol
    manifest_raw = bounded(cap / "manifest.json")
    require(sha(manifest_raw) == protocol, "frozen_protocol_changed")
    manifest = json.loads(manifest_raw)
    project = root.parent.parent
    inventories = [(cap, manifest["files"])]
    for declaration in manifest["roots"].values():
        directory = project / declaration["directory"]
        raw = bounded(project / declaration["manifest_path"])
        require(
            sha(raw) == declaration["manifest_sha256"]
            and json.loads(raw)["files"] == declaration["files"],
            "root_manifest_changed",
        )
        inventories.append((directory, declaration["files"]))
    for directory, files in inventories:
        for name, pin in files.items():
            require(sha(bounded(directory / name)) == pin, "source_code_changed")
    return cap, manifest_raw


def prepare(root, catalogue_plan, context_sha256):
    """Supervised Mac-only replay; never load an old proof as a fresh result."""
    root = Path(root).resolve(strict=True)
    require(
        os.environ.get("SCLIB_APS_RESOURCE_ROOT") == str(root),
        "resource_guard_required",
    )
    with (root / "state/campaign/controller.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            fcntl.flock(lock, fcntl.LOCK_UN)
            raise ValueError("aps_mainline_capsule_parent_lock_required")
    require(not (root / "control/STOP").exists(), "operator_stop")
    require(
        isinstance(context_sha256, str)
        and re.fullmatch("[a-f0-9]{64}", context_sha256),
        "context_pin",
    )
    staging_sha256 = catalogue_plan["source"]["staging_sha256"]
    require(
        isinstance(staging_sha256, str)
        and re.fullmatch("[a-f0-9]{64}", staging_sha256),
        "staging_pin",
    )
    context_path = (
        root / "reports/mainline-fresh-source-contexts" / (context_sha256 + ".json")
    )
    context_raw = bounded(context_path)
    require(sha(context_raw) == context_sha256, "context_changed")
    context = json.loads(context_raw)
    protocol = context.get("source_protocol_sha256", PROTOCOL)
    spec = protocol_spec(protocol)
    cap, manifest_raw = (
        local_protocol(root) if protocol == PROTOCOL else local_protocol(root, protocol)
    )
    manifest = json.loads(manifest_raw)
    test_path = root / "reports" / manifest["test_proof_basename"]
    require(
        sha(bounded(test_path)) == spec["test_proof"],
        "original_protocol_test_proof_changed",
    )
    keep = {"PATH", "HOME", "LANG", "LC_ALL", "TZ", "TMPDIR", "SYSTEMROOT", "TERM"}
    env = {key: value for key, value in os.environ.items() if key in keep}
    env.update(
        SCLIB_APS_PROJECT_DIR=str(root.parent.parent),
        SCLIB_APS_RESOURCE_ROOT=str(root),
        PYTHONDONTWRITEBYTECODE="1",
        OMP_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        VECLIB_MAXIMUM_THREADS="1",
        NUMEXPR_NUM_THREADS="1",
    )
    argv = [
        str(root.parent / "materials-ner-venv/bin/python"),
        "-B",
        str(cap / "scripts/aps_ner_mainline_fresh_source_worker.py"),
        "--root",
        str(root),
        "--context-sha",
        context_sha256,
        "--test-proof-sha",
        spec["test_proof"],
    ]
    invoked_at = datetime.now(timezone.utc)
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        try:
            result = subprocess.run(
                argv,
                cwd=root,
                env=env,
                stdout=output,
                stderr=errors,
                timeout=900,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            raise ValueError("aps_mainline_capsule_source_worker_failed") from None
        require(
            result.returncode == 0 and output.tell() <= LIMIT, "source_worker_failed"
        )
        output.seek(0)
        ref = json.loads(output.read(LIMIT + 1))
    require(
        ref["path"]
        == "reports/mainline-fresh-source-verifications/" + ref["sha256"] + ".json"
        and re.fullmatch("[a-f0-9]{64}", ref["sha256"]),
        "source_result_ref_changed",
    )
    proof_raw = bounded(root / ref["path"])
    require(sha(proof_raw) == ref["sha256"], "source_result_changed")
    proof = json.loads(proof_raw)
    require(proof["context_ref"]["sha256"] == context_sha256, "worker_context_changed")
    received_at = datetime.now(timezone.utc)
    require(
        invoked_at
        <= instant(proof["source_started_at"])
        <= instant(proof["source_completed_at"])
        <= received_at,
        "saved_proof_cannot_replace_actual_invocation",
    )
    stage_path = root / "imports/canonical-staging" / (staging_sha256 + ".json")
    staging_raw = bounded(stage_path)
    require(
        (
            local_protocol(root)
            if protocol == PROTOCOL
            else local_protocol(root, protocol)
        )
        == (cap, manifest_raw)
        and bounded(context_path) == context_raw
        and not (root / "control/STOP").exists(),
        "replay_inputs_changed",
    )
    capsule = build(proof_raw, context_raw, manifest_raw, staging_raw, catalogue_plan)
    validate(capsule, digest(capsule), catalogue_plan, received_at)
    return capsule
