"""Replay retained pressure qualifiers without changing any provider Fact or graph.

The history is an incomplete audit inventory, never a fabricated final decision.
Retired returns remain unaccepted, including other cases in the same response.
"""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from . import aps_relative_pressure_review as proposal
from .aps_capacity import capacity_write
from .aps_control import read_object
from .aps_pressure_suffix_overlay import checked
from .contract import canonical, digest

SCHEMA = "aps-relative-pressure-review-overlay-capsule/1"
PROOF = "aps-relative-pressure-review-overlay-source/1"
FIELD = "relative_pressure_review_overlay"
RESULTS = {"r1": "correct", "r2": "incorrect", "r3": "incorrect", "r4": None}


def require(ok, reason):
    if not ok:
        raise ValueError("aps_relative_overlay_" + reason)


def compiler_identity():
    folder = Path(__file__).parent
    return {
        n: sha256((folder / n).read_bytes()).hexdigest()
        for n in (
            "aps_relative_pressure_overlay.py",
            "aps_relative_pressure_review.py",
            "aps_candidate_repair.py",
            "aps_partial_audit.py",
            "aps_review.py",
            "aps_ner.py",
            "aps_ner_source.py",
            "core_tc.py",
            "contract.py",
            "quantities.py",
        )
    }


def validate_history(parent, original, sheet, source, inventory):
    require(
        sheet["batch_id"] == source["batch_id"] == inventory["batch_id"] == parent["batch_id"]
        and digest(sheet) == source["sheet_sha256"] == inventory["sheet_sha256"]
        and digest(source) == inventory["source_input_sha256"],
        "historical_identity",
    )
    require(
        sheet.get("review_context_policy") == "aps-source-review-context/4", "context4_required"
    )
    history = {}
    for rid, expected in RESULTS.items():
        rows = [r for r in sheet["rows"] if r["doi"] == parent["doi"] and r["result_id"] == rid]
        candidates = [c for c in original["records"] if c["result_id"] == rid]
        require(len(rows) == len(candidates) == 1, "original_row_required")
        row, candidate = rows[0], candidates[0]
        require(
            row["window"] == 0
            and row["packet_sha256"] == digest(parent)
            and row["candidate_sha256"] == digest(candidate)
            and row["capture_id"] == parent["capture_id"]
            and row["bundle_sha256"] == parent["bundle_sha256"]
            and row["member_sha256"] == parent["member"]["sha256"]
            and row["source_result_sha256"] == candidate["source_result_sha256"],
            "candidate_history_changed",
        )
        cases = [c for c in source["cases"] if c["row_id"] == row["row_id"]]
        parts = [p for p in inventory["chunks"] if row["row_id"] in p["row_ids"]]
        require(len(cases) == len(parts) == 1, "single_historical_case_required")
        part = parts[0]
        if expected is None:
            require(
                part["state"] == "retired"
                and not part.get("verified_records")
                and part.get("retirement_sha256")
                and part.get("binding_failures")
                and part.get("unaccepted_original_records"),
                "retired_return_must_remain_unaccepted",
            )
            verdict = None
        else:
            records = [v for v in part.get("verified_records", []) if v["row_id"] == row["row_id"]]
            require(part["state"] == "verified" and len(records) == 1, "verified_part_required")
            verdict = records[0]
            require(
                verdict["verdict"] == expected
                and verdict["source_checked"] is True
                and verdict["disposition"]
                == ("accepted" if expected == "correct" else "quarantined"),
                "historical_verdict_changed",
            )
        history[rid] = dict(
            row=deepcopy(row),
            case=deepcopy(cases[0]),
            original_part=deepcopy(part),
            prior_verified_verdict=deepcopy(verdict),
            prior_verdict_reusable=False,
        )
    require(len({h["row"]["row_id"] for h in history.values()}) == 4, "duplicate_history")
    return history


def historical_source(root, basis):
    from . import aps_partial_audit as partial

    require(set(basis) == {"report_path", "report_sha256"}, "partial_reference_shape")
    report = read_object(checked(root, basis["report_path"]))
    require(
        digest(report) == basis["report_sha256"]
        and report["source_review_complete"] is False
        and report["scientific_acceptance"] is False
        and report["published"] is False,
        "incomplete_report_changed",
    )
    inventory = partial.inspect_partial(root, checked(root, report["review_reference"]))
    inventory.pop("ledger_snapshot_sha256")
    require(
        inventory == report["source_inventory"]
        and digest(inventory) == report["source_inventory_sha256"],
        "retained_paid_history_changed",
    )
    folder = checked(root, "reviews/" + report["batch_id"] + "/" + report["sheet_sha256"])
    return (
        report,
        read_object(folder / "sheet.json"),
        read_object(folder / "source-audit-input.json"),
        inventory,
    )


def derive(root, workdir, parent_path, basis):
    from . import aps_candidate_repair as repair, aps_ner
    from .aps_ner_source import build_bundle
    from .aps_transfer import read_local_manifest

    root, workdir, parent_path = Path(root).resolve(strict=True), Path(workdir), Path(parent_path)
    require(
        workdir == root / "ner/campaign"
        and parent_path.resolve(strict=True) == parent_path
        and parent_path.is_relative_to(workdir / "papers"),
        "campaign_path",
    )
    parent = read_object(parent_path)
    require(
        parent_path.name == "packet-" + digest(parent) + ".json"
        and parent["total_windows"] == len(parent["attempts"]) == 1
        and not parent.get("offline_repair")
        and not parent.get("offline_addition")
        and parent["synthetic_only"] is False
        and parent["state"] == "awaiting_source_review",
        "plain_single_window_parent_required",
    )
    manifest = read_local_manifest(root, parent["batch_id"])
    entries = [
        e
        for e in manifest["entries"]
        if e["doi"] == parent["doi"] and e["capture_id"] == parent["capture_id"]
    ]
    require(
        len(entries) == 1
        and entries[0]["sha256"] == parent["bag_sha256"]
        and parent["member"] in entries[0]["members"],
        "original_capture_changed",
    )
    bundle = build_bundle(root, entries[0], parent["member"])
    require(
        digest(bundle.model_dump()) == parent["bundle_sha256"]
        and read_object(workdir / "bundles" / (parent["bundle_sha256"] + ".json"))
        == bundle.model_dump(),
        "original_bundle_changed",
    )
    original, output, scope = repair._sources(
        workdir, parent["attempts"][0], parent["bundle_sha256"]
    )
    require(
        aps_ner.compile_candidates(canonical(output), bundle, scope) == original,
        "original_compilation_changed",
    )
    report, sheet, source, inventory = historical_source(root, basis)
    history = validate_history(parent, original, sheet, source, inventory)
    compilation, changes = deepcopy(original), {}
    for index, candidate in enumerate(original["records"]):
        rid = candidate["result_id"]
        if rid not in RESULTS:
            continue
        require(
            FIELD not in candidate
            and not candidate.get("offline_repair")
            and not candidate.get("source_semantic_overlay"),
            "plain_candidate_required",
        )
        fact, prior = output["results"][index], history[rid]
        projected, view_proof = proposal.propose(
            fact, candidate, prior["row"], prior["case"], bundle.model_dump(), scope
        )
        proof = dict(
            schema=PROOF,
            policy=proposal.POLICY,
            parent_packet_sha256=digest(parent),
            parent_candidate_sha256=digest(candidate),
            original_fact_sha256=digest(fact),
            source_inventory_sha256=report["source_inventory_sha256"],
            qualification=deepcopy(projected["core_to_verify"][proposal.FIELD]),
            measurement_contract=deepcopy(
                projected["extraction_field_contract"]["measurement_conditions"]
            ),
            view_proof=view_proof,
            historical_basis=deepcopy(basis),
            history=prior,
            new_source_review_required=True,
            historical_verdict_reused_as_new=False,
            scientific_acceptance=False,
        )
        compilation["records"][index][FIELD] = proof
        changes[rid] = proof
    require(set(changes) == set(RESULTS), "four_qualifications_required")
    stripped = deepcopy(compilation)
    for candidate in stripped["records"]:
        candidate.pop(FIELD, None)
    require(stripped == original, "provider_graph_changed")
    return parent, compilation, changes


def attach_core(candidate, record, packet, context_version):
    proof = candidate[FIELD]
    original = {k: v for k, v in candidate.items() if k != FIELD}
    require(
        packet.get("offline_repair")
        and context_version == 4
        and proof["schema"] == PROOF
        and proof["policy"] == proposal.POLICY
        and proof["parent_candidate_sha256"] == digest(original)
        and proof["original_fact_sha256"] == candidate["source_result_sha256"]
        and record["core"] == proposal._core(candidate["graph"])
        and proof["view_proof"]["qualification_sha256"] == digest(proof["qualification"])
        and proof["new_source_review_required"] is True
        and proof["historical_verdict_reused_as_new"] is False
        and proof["scientific_acceptance"] is False,
        "unverified_review_projection",
    )
    record["core"][proposal.FIELD] = deepcopy(proof["qualification"])


def attach_contract(case):
    qualification = case["core_to_verify"][proposal.FIELD]
    require(
        qualification["policy"] == proposal.POLICY
        and case["anchors"].get(qualification["source_anchor_id"]) == qualification["source_range"],
        "qualification_anchor_changed",
    )
    case["extraction_field_contract"]["measurement_conditions"].update(
        {
            proposal.FIELD: "An existing extracted relative pressure-error qualification with its original source anchor.",
            "validation": proposal.VALIDATION,
        }
    )


def capsule_for(root, parent_path, parent, compilation, changes, basis):
    return dict(
        schema=SCHEMA,
        policy=proposal.POLICY,
        parent_packet_path=str(parent_path.relative_to(root)),
        parent_packet_sha256=digest(parent),
        historical_audit_basis=deepcopy(basis),
        changes=changes,
        candidates_sha256=digest(compilation),
        compiler=compiler_identity(),
        new_source_review_required=True,
        scientific_acceptance=False,
        published=False,
    )


def packet_for(parent, pin, compilation):
    packet = deepcopy(parent)
    packet["offline_repair"] = pin
    packet["attempts"][0]["candidates_sha256"] = digest(compilation)
    return packet


def build_packet(root, workdir, parent_path, *, historical_basis):
    root, workdir, parent_path = Path(root), Path(workdir), Path(parent_path)
    parent, compilation, changes = derive(root, workdir, parent_path, historical_basis)
    capsule = capsule_for(root, parent_path, parent, compilation, changes, historical_basis)
    pin = digest(capsule)
    folder = workdir / "repairs" / pin
    capacity_write(root, folder / "repair.json", canonical(capsule).encode())
    capacity_write(root, folder / "candidates-0.json", canonical(compilation).encode())
    packet = packet_for(parent, pin, compilation)
    path = parent_path.parent / ("packet-" + digest(packet) + ".json")
    capacity_write(root, path, canonical(packet).encode())
    verify_packet(root, workdir, path, packet)
    return path


def verify_packet(root, workdir, path, packet):
    root, workdir, path = Path(root), Path(workdir), Path(path)
    require(
        path.resolve(strict=True) == path and path.is_relative_to(workdir / "papers"), "packet_path"
    )
    pin = packet.get("offline_repair")
    require(
        isinstance(pin, str) and len(pin) == 64 and all(c in "0123456789abcdef" for c in pin),
        "capsule_pin",
    )
    folder = workdir / "repairs" / pin
    capsule = read_object(checked(root, str((folder / "repair.json").relative_to(root))))
    require(
        digest(capsule) == pin
        and capsule.get("schema") == SCHEMA
        and capsule.get("policy") == proposal.POLICY
        and capsule.get("compiler") == compiler_identity(),
        "capsule_changed",
    )
    parent_path = checked(root, capsule["parent_packet_path"])
    require(parent_path != path and parent_path.parent == path.parent, "parent_scope")
    parent, compilation, changes = derive(
        root, workdir, parent_path, capsule["historical_audit_basis"]
    )
    require(
        capsule
        == capsule_for(
            root, parent_path, parent, compilation, changes, capsule["historical_audit_basis"]
        ),
        "capsule_semantics_changed",
    )
    candidate_path = checked(root, str((folder / "candidates-0.json").relative_to(root)))
    require(read_object(candidate_path) == compilation, "candidates_changed")
    require(
        packet == packet_for(parent, pin, compilation)
        and path.name == "packet-" + digest(packet) + ".json",
        "packet_changed",
    )
    return {0: (candidate_path, compilation)}
