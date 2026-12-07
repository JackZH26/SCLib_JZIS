"""Source-backed approximation overlay on one plain, paid extraction packet.

Original provider facts and verdicts remain immutable. The revised fact and its
source witness have separate identities; no scientific acceptance is conferred.
"""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from . import aps_pressure_approximation as around, aps_ner, core_tc
from .aps_capacity import capacity_write
from .aps_control import read_object
from .aps_ner_source import build_bundle
from .aps_pressure_suffix_overlay import checked
from .aps_transfer import read_local_manifest
from .contract import Quantity, canonical, digest, parse_extraction

SCHEMA = "aps-pressure-approximation-overlay-capsule/1"
PROOF = "aps-pressure-approximation-overlay-source/1"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_pressure_approximation_overlay_" + reason)


def compiler_identity():
    folder = Path(__file__).parent
    return {
        name: sha256((folder / name).read_bytes()).hexdigest()
        for name in (
            "aps_pressure_approximation_overlay.py",
            "aps_pressure_approximation.py",
            "aps_pressure_suffix_overlay.py",
            "aps_ner.py",
            "aps_ner_source.py",
            "contract.py",
            "quantities.py",
            "core_tc.py",
        )
    }


def project(original, recompiled, result_id, fact, revised, binding, proof):
    """Validate the full real recompile, then retain its original provider ID."""
    require(
        set(original)
        == set(recompiled)
        == {"records", "raw_results", "no_target_reason", "limitations"},
        "compilation_shape",
    )
    matches = [i for i, row in enumerate(original["records"]) if row["result_id"] == result_id]
    require(len(matches) == 1, "result_identity")
    index = matches[0]
    old = original["records"][index]
    require(
        old["status"] == "eligible_for_source_audit"
        and not old["holds"]
        and not old.get("source_semantic_overlay")
        and old["source_result_sha256"] == digest(fact),
        "plain_primary_parent_required",
    )
    require(
        fact.get("origin") == "measured"
        and {k: v for k, v in fact.items() if k != "pressure"}
        == {k: v for k, v in revised.items() if k != "pressure"},
        "nonpressure_fact_changed",
    )
    require(
        binding["policy"] == around.POLICY
        and sha256(binding["source_literal"].encode()).hexdigest() == binding["quote_sha256"]
        and binding["end_char"] - binding["start_char"] == len(binding["source_literal"])
        and binding["source_literal"].split() == fact["pressure_statement"].split(),
        "source_binding_changed",
    )
    # Recheck the finite grammar and unique source phrase. Source-to-archive
    # identity is independently established by derive, not by this projection.
    proposed, rebound = around.propose(
        fact,
        [
            dict(
                block_id=binding["block_id"],
                start_char=binding["start_char"],
                quote=binding["source_literal"],
            )
        ],
    )
    require(proposed == revised and rebound == binding, "approximation_delta_changed")
    graph = old["graph"]
    require(
        len(graph["states"]) == 1 and len(graph["states"][0]["conditions"]) == 1, "condition_scope"
    )
    condition = graph["states"][0]["conditions"][0]
    require(
        condition["kind"] == "pressure"
        and condition["role"] == "measurement"
        and condition["quantity"] == fact["pressure"],
        "original_pressure_changed",
    )
    expected = deepcopy(original)
    new = expected["records"][index]
    new["graph"]["states"][0]["conditions"][0]["quantity"] = Quantity.model_validate(
        revised["pressure"]
    ).model_dump()
    new["source_result_sha256"] = digest(revised)
    require(expected == recompiled, "recompile_changed_unselected_fields")
    require(parse_extraction(new["graph"]).model_dump() == new["graph"], "graph_shape_changed")
    new["source_result_sha256"] = old["source_result_sha256"]
    new["quantity_evidence_bindings"] = [
        *old.get("quantity_evidence_bindings", []),
        deepcopy(binding),
    ]
    new["source_semantic_overlay"] = deepcopy(proof)
    return expected


def derive(root, workdir, parent_path, window, result_id, negative_basis):
    from . import aps_candidate_repair as repair

    root, workdir, parent_path = Path(root).resolve(strict=True), Path(workdir), Path(parent_path)
    require(
        workdir == root / "ner/campaign"
        and parent_path.resolve(strict=True) == parent_path
        and parent_path.is_relative_to(workdir / "papers"),
        "campaign_parent_path",
    )
    parent = read_object(parent_path)
    require(
        parent_path.name == "packet-" + digest(parent) + ".json"
        and not parent.get("offline_repair")
        and not parent.get("offline_addition")
        and parent["synthetic_only"] is False
        and parent["state"] == "awaiting_source_review",
        "plain_original_parent_required",
    )
    require(
        type(window) is int
        and 0 <= window < len(parent["attempts"])
        and parent["total_windows"] == len(parent["attempts"]),
        "window_scope",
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
        "capture_changed",
    )
    bundle = build_bundle(root, entries[0], parent["member"])
    require(
        digest(bundle.model_dump()) == parent["bundle_sha256"]
        and read_object(workdir / "bundles" / (parent["bundle_sha256"] + ".json"))
        == bundle.model_dump(),
        "bundle_changed",
    )
    original, output, scope = repair._sources(
        workdir, parent["attempts"][window], parent["bundle_sha256"]
    )
    require(
        aps_ner.compile_candidates(canonical(output), bundle, scope) == original,
        "original_compilation_changed",
    )
    matches = [(i, r) for i, r in enumerate(original["records"]) if r["result_id"] == result_id]
    require(len(matches) == 1, "original_result_identity")
    index, old = matches[0]
    fact = output["results"][index]
    require(digest(fact) == old["source_result_sha256"], "provider_fact_identity_changed")
    witnesses = core_tc.resolve_quotes(
        core_tc.Fact.model_validate(fact),
        core_tc.reading_view(bundle, scope),
        bundle,
        format_binding=True,
        notes=[],
    )
    revised, binding = around.propose(fact, witnesses)
    block = next(b for b in bundle.blocks if b.id == binding["block_id"])
    require(
        block.text[binding["start_char"] : binding["end_char"]] == binding["source_literal"],
        "original_range_changed",
    )
    audited = repair.negative_audit_basis(
        root,
        parent,
        window,
        original,
        {result_id: dict(policy=around.POLICY, audit_basis=negative_basis)},
    )
    require(audited == {result_id}, "final_negative_required")
    decision = read_object(
        root
        / "reviews"
        / negative_basis["batch_id"]
        / negative_basis["sheet_sha256"]
        / ("decision-" + negative_basis["decision_sha256"] + ".json")
    )
    require(
        next(r for r in decision["records"] if r["row_id"] == negative_basis["row_id"])["verdict"]
        == "incorrect",
        "incorrect_verdict_required",
    )
    proof = dict(
        schema=PROOF,
        policy=around.POLICY,
        parent_packet_sha256=digest(parent),
        parent_candidate_sha256=digest(old),
        original_source_result_sha256=digest(fact),
        revised_fact_sha256=digest(revised),
        paid_scope_sha256=digest(scope),
        source_block_sha256=block.sha256,
        source_binding=binding,
        negative_audit_basis=deepcopy(negative_basis),
        scientific_acceptance=False,
    )
    updated = deepcopy(output)
    updated["results"][index] = revised
    recompiled = aps_ner.compile_candidates(canonical(updated), bundle, scope)
    compilation = project(original, recompiled, result_id, fact, revised, binding, proof)
    return parent, compilation, proof, revised


def capsule_for(
    parent_path, root, parent, compilation, proof, revised, window, result_id, negative_basis
):
    return dict(
        schema=SCHEMA,
        policy=around.POLICY,
        parent_packet_path=str(parent_path.relative_to(root)),
        parent_packet_sha256=digest(parent),
        window=window,
        result_id=result_id,
        negative_audit_basis=deepcopy(negative_basis),
        semantic_proof=proof,
        revised_fact=revised,
        candidates_sha256=digest(compilation),
        compiler=compiler_identity(),
        scientific_acceptance=False,
        published=False,
    )


def packet_for(parent, pin, compilation, window):
    packet = deepcopy(parent)
    packet["offline_repair"] = pin
    packet["attempts"][window]["candidates_sha256"] = digest(compilation)
    packet["attempts"][window]["eligible_rows"] = sum(
        r["status"] == "eligible_for_source_audit" for r in compilation["records"]
    )
    return packet


def build_packet(root, workdir, parent_path, *, window, result_id, negative_basis):
    root, workdir, parent_path = Path(root), Path(workdir), Path(parent_path)
    parent, compilation, proof, revised = derive(
        root, workdir, parent_path, window, result_id, negative_basis
    )
    capsule = capsule_for(
        parent_path, root, parent, compilation, proof, revised, window, result_id, negative_basis
    )
    folder = workdir / "repairs" / digest(capsule)
    capacity_write(root, folder / "repair.json", canonical(capsule).encode())
    capacity_write(root, folder / f"candidates-{window}.json", canonical(compilation).encode())
    packet = packet_for(parent, digest(capsule), compilation, window)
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
        and capsule.get("policy") == around.POLICY
        and capsule.get("scientific_acceptance") is False
        and capsule.get("published") is False
        and capsule.get("compiler") == compiler_identity(),
        "capsule_changed",
    )
    parent_path = checked(root, capsule["parent_packet_path"])
    require(parent_path != path and parent_path.parent == path.parent, "parent_scope")
    parent, compilation, proof, revised = derive(
        root,
        workdir,
        parent_path,
        capsule["window"],
        capsule["result_id"],
        capsule["negative_audit_basis"],
    )
    expected = capsule_for(
        parent_path,
        root,
        parent,
        compilation,
        proof,
        revised,
        capsule["window"],
        capsule["result_id"],
        capsule["negative_audit_basis"],
    )
    require(capsule == expected, "semantic_replay_changed")
    candidate_path = checked(
        root, str((folder / f"candidates-{capsule['window']}.json").relative_to(root))
    )
    require(read_object(candidate_path) == compilation, "candidates_changed")
    require(
        packet == packet_for(parent, pin, compilation, capsule["window"])
        and path.name == "packet-" + digest(packet) + ".json",
        "packet_changed",
    )
    return {capsule["window"]: (candidate_path, compilation)}
