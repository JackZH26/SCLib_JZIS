"""Verified mainline source bindings for native pending projection.

Stable original source/code/anchor bindings enter canonical provenance. Fresh
timestamps, current accounting and actual-import witnesses stay in the private
admission receipt, so re-verification cannot change a scientific row's identity.
No source, catalogue, SQL or publication authority is created here.
"""

from copy import deepcopy
import re

import materials_aps_mainline_source_capsule as source
import materials_aps_source_sections as sections

BINDING_VERSION = "aps-mainline-native-source-binding/1"
RECEIPT_VERSION = "aps-mainline-native-source-verification/1"
SHA = re.compile(r"[a-f0-9]{64}")


def require(ok, reason):
    if not ok:
        raise ValueError("aps_mainline_intake_" + reason)


def validate_for_intake(capsule, expected_sha256, catalogue_plan, now):
    verified = source.validate(capsule, expected_sha256, catalogue_plan, now)
    proof, proof_raw = source.decoded(capsule["source_verification_base64"])
    context, _ = source.decoded(capsule["context_base64"])
    _, manifest_raw = source.decoded(capsule["code_manifest_base64"])
    protocol = source.sha(manifest_raw)
    require(SHA.fullmatch(proof["scope_sha256"]), "original_scope_pin_required")
    binding = dict(
        schema=BINDING_VERSION,
        protocol_code_manifest_sha256=protocol,
        context_ref=deepcopy(proof["context_ref"]),
        original_scope_sha256=proof["scope_sha256"],
        original_source_completion_ref=deepcopy(proof["source_completion_ref"]),
        original_coverage_completion_ref=deepcopy(context["coverage_completion_ref"]),
        original_coverage_preparation_ref=deepcopy(context["query_ref"]),
        source={
            k: catalogue_plan["source"][k]
            for k in (
                "doi",
                "staging_sha256",
                "original_capture_id",
                "bag_sha256",
            )
        },
        source_kind_assessments=deepcopy(proof["source_kind_assessments"]),
    )
    if protocol == source.RECOVERY_PROTOCOL:
        binding["continuation_recovery_ref"] = deepcopy(
            context["continuation_recovery_ref"]
        )
    verified["mainline_source_binding"] = binding
    verified["mainline_source_verification_receipt"] = dict(
        schema=RECEIPT_VERSION,
        stable_source_binding_sha256=source.digest(binding),
        protocol_code_manifest_sha256=protocol,
        source_verification_sha256=source.sha(proof_raw),
        source_started_at=proof["source_started_at"],
        source_completed_at=proof["source_completed_at"],
        actual_imported_source_files_sha256=source.digest(
            proof["imported_source_files"]
        ),
        current_ledger_sha256=proof["full_accounting_replay"]["current_ledger_sha256"],
        current_queue_sha256=proof["full_accounting_replay"]["current_queue_sha256"],
        source_capsule_sha256=expected_sha256,
        scientific_acceptance=False,
        public_release_authorized=False,
    )
    return verified


def assertion_binding(verified, native, declared_kind):
    """Check a stable, already authenticated binding before pure projection."""
    if "mainline_source_binding" not in verified:
        return None
    value = verified["mainline_source_binding"]
    require(
        isinstance(value, dict)
        and value["schema"] == BINDING_VERSION
        and value["protocol_code_manifest_sha256"]
        in {source.PROTOCOL, source.RECOVERY_PROTOCOL}
        and SHA.fullmatch(value["original_scope_sha256"])
        and set(value["source_kind_assessments"])
        == {item["native"]["assertion_key"] for item in verified["rows"]},
        "complete_source_binding_required",
    )
    if value["protocol_code_manifest_sha256"] == source.RECOVERY_PROTOCOL:
        require(
            value.get("continuation_recovery_ref") == source.RECOVERY_REF,
            "recovery_binding_changed",
        )
    else:
        require(
            "continuation_recovery_ref" not in value,
            "legacy_recovery_binding_forbidden",
        )
    identity = value["source"]
    require(
        identity["doi"] == native["doi"]
        and identity["staging_sha256"] == verified["staging_sha256"]
        and identity["original_capture_id"] == native["capture_id"]
        and identity["bag_sha256"] == native["bag_sha256"],
        "source_capture_binding_changed",
    )
    assessed = value["source_kind_assessments"][native["assertion_key"]]
    require(
        assessed["schema"] == sections.VERSION
        and assessed["native_row_sha256"] == source.digest(native)
        and assessed["assertion_key"] == native["assertion_key"]
        and assessed["declared_source_kind"] == declared_kind
        and assessed["declared_kind_scope"] == "explicit_primary_quantity_anchors"
        and assessed["quantity_sha256"]
        == source.digest(native["graph"]["results"][0]["quantity"])
        and set(assessed["complete_anchor_sections"]) == set(native["evidence"]),
        "original_quantity_assessment_changed",
    )
    for key, item in assessed["complete_anchor_sections"].items():
        require(
            item["original_anchor"] == native["evidence"][key]
            and source.digest(item["original_anchor"]) == key
            and item["section"] == sections.section(item["original_anchor"]["locator"]),
            "original_supporting_anchor_changed",
        )
    primary = assessed["primary_quantity_anchors"]
    require(
        isinstance(primary, list)
        and 0 < len(primary) == len(set(primary))
        and set(primary) <= set(native["evidence"])
        and {assessed["complete_anchor_sections"][key]["section"] for key in primary}
        == {declared_kind}
        and declared_kind in {"prose", "abstract", "table"},
        "explicit_primary_quantity_binding_required",
    )
    # The full original block/quote and quantity-field tests already ran in the
    # authenticated source validator. Keep its complete assessment, not a boolean.
    return deepcopy(
        {k: v for k, v in value.items() if k != "source_kind_assessments"}
    ) | {
        "quantity_source_assessment": deepcopy(assessed),
    }
