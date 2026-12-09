"""Versioned pressure-only overlay on a replayed, previously repaired packet.

The paid extraction and its source-result identity remain original. This layer
records its own effective-fact provenance and a finalized negative source audit;
it never relabels an edited Fact as provider output or accepts a scientific row.
"""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from . import aps_pressure_suffix_bound as suffix, core_tc
from .aps_capacity import capacity_write
from .aps_control import read_object
from .contract import Quantity, canonical, digest, parse_extraction
from .quantities import normalize
from .sources import Bundle

SCHEMA = "aps-pressure-suffix-overlay-capsule/1"
PROOF = "aps-pressure-suffix-overlay-source/1"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_pressure_overlay_" + reason)


def checked(root, relative):
    require(isinstance(relative, str), "path_type")
    name = Path(relative)
    path = root / name
    require(
        not name.is_absolute()
        and ".." not in name.parts
        and path.resolve(strict=True) == path
        and path.is_relative_to(root),
        "path_changed",
    )
    return path


def compiler_identity():
    folder = Path(__file__).parent
    return {
        name: sha256((folder / name).read_bytes()).hexdigest()
        for name in (
            "aps_pressure_suffix_overlay.py",
            "aps_pressure_suffix_bound.py",
            "contract.py",
            "quantities.py",
            "core_tc.py",
        )
    }


def project(parent, result_id, effective_fact, revised_fact, binding, proof):
    """Change one condition and add explicit, separate overlay provenance."""
    require(
        set(parent) == {"records", "raw_results", "no_target_reason", "limitations"},
        "compilation_shape",
    )
    result = deepcopy(parent)
    matches = [(i, r) for i, r in enumerate(parent["records"]) if r["result_id"] == result_id]
    require(len(matches) == 1, "result_identity")
    index, old = matches[0]
    require(
        old["status"] == "eligible_for_source_audit"
        and not old["holds"]
        and not old.get("source_semantic_overlay"),
        "parent_not_plain_eligible",
    )
    require(
        {k: v for k, v in effective_fact.items() if k != "pressure"}
        == {k: v for k, v in revised_fact.items() if k != "pressure"},
        "nonpressure_fact_changed",
    )
    graph = old["graph"]
    require(
        len(graph["states"]) == 1 and len(graph["states"][0]["conditions"]) == 1, "condition_scope"
    )
    condition = graph["states"][0]["conditions"][0]
    require(
        condition["kind"] == "pressure"
        and condition["role"] == "measurement"
        and condition["quantity"] == effective_fact["pressure"],
        "parent_pressure_changed",
    )
    quantity = Quantity.model_validate(revised_fact["pressure"])
    expression = suffix.numeric_expression(quantity)
    require(
        expression is not None
        and expression == binding["numeric_expression"]
        and binding["policy"] == suffix.POLICY,
        "bound_syntax_changed",
    )
    expected_quantity = {
        **effective_fact["pressure"],
        "raw": effective_fact["pressure_statement"],
        "relation": "ge",
        "value": None,
        "lower": effective_fact["pressure"]["value"],
    }
    require(quantity.model_dump() == expected_quantity, "pressure_operand_or_qualifier_changed")
    normalize("pressure", quantity)
    new = result["records"][index]
    new["graph"]["states"][0]["conditions"][0]["quantity"] = quantity.model_dump()
    new["quantity_evidence_bindings"] = [
        *old.get("quantity_evidence_bindings", []),
        deepcopy(binding),
    ]
    new["source_semantic_overlay"] = deepcopy(proof)
    # Full graph validation plus exact delta, independently of compiler syntax.
    require(parse_extraction(new["graph"]).model_dump() == new["graph"], "graph_shape_changed")
    expected = deepcopy(new)
    expected["graph"]["states"][0]["conditions"][0]["quantity"] = condition["quantity"]
    if "quantity_evidence_bindings" in old:
        expected["quantity_evidence_bindings"] = old["quantity_evidence_bindings"]
    else:
        del expected["quantity_evidence_bindings"]
    del expected["source_semantic_overlay"]
    require(expected == old, "nonpressure_candidate_changed")
    require(
        all(
            a == b
            for a, b in zip(parent["records"], result["records"], strict=True)
            if a["result_id"] != result_id
        ),
        "sibling_changed",
    )
    return result


def derive(root, workdir, parent_path, window, result_id, negative_basis):
    from . import aps_candidate_repair as repair

    root, workdir, parent_path = Path(root).resolve(strict=True), Path(workdir), Path(parent_path)
    require(workdir == root / "ner/campaign", "campaign_required")
    require(
        parent_path.resolve(strict=True) == parent_path
        and parent_path.is_relative_to(workdir / "papers"),
        "parent_path",
    )
    parent = read_object(parent_path)
    require(
        parent_path.name == "packet-" + digest(parent) + ".json"
        and parent.get("offline_repair")
        and not parent["synthetic_only"],
        "repaired_parent_required",
    )
    parent_folder = workdir / "repairs" / parent["offline_repair"]
    parent_capsule = read_object(parent_folder / "repair.json")
    require(
        parent_capsule["schema"] != SCHEMA and digest(parent_capsule) == parent["offline_repair"],
        "overlay_parent_or_cycle",
    )
    # This version requires the previously applied presentation repair, not
    # arbitrary nested overlays, additions or other semantic qualifications.
    require(
        parent_capsule["schema"] == repair.POLICY
        and type(window) is int
        and window >= 0
        and str(window) in parent_capsule["windows"],
        "presentation_parent_window_required",
    )
    require(
        all(
            c.get("policy", repair.POLICY) == repair.POLICY
            for c in parent_capsule["windows"][str(window)]["changes"].values()
        ),
        "parent_policy_changed",
    )
    replayed = repair.verify_packet(root, workdir, parent_path, parent)
    require(
        window in replayed and len(replayed) == len(parent_capsule["windows"]),
        "parent_replay_changed",
    )
    candidate_path, candidates = replayed[window]
    require(
        digest(candidates) == parent["attempts"][window]["candidates_sha256"],
        "parent_candidates_changed",
    )
    base_path = checked(root, parent_capsule["base_packet_path"])
    base = read_object(base_path)
    require(digest(base) == parent_capsule["base_packet_sha256"], "original_packet_changed")
    original, output, scope = repair._sources(
        workdir, base["attempts"][window], parent["bundle_sha256"]
    )
    matches = [(i, r) for i, r in enumerate(original["records"]) if r["result_id"] == result_id]
    require(len(matches) == 1, "original_result_missing")
    index, original_row = matches[0]
    old = next(r for r in candidates["records"] if r["result_id"] == result_id)
    require(
        original_row["source_result_sha256"]
        == old["source_result_sha256"]
        == digest(output["results"][index]),
        "provider_fact_identity_changed",
    )
    previous_change = parent_capsule["windows"][str(window)]["changes"].get(result_id)
    require(previous_change is not None, "effective_parent_fact_required")
    fact = deepcopy(previous_change["fact"])
    bundle_data = read_object(workdir / "bundles" / (parent["bundle_sha256"] + ".json"))
    require(digest(bundle_data) == parent["bundle_sha256"], "bundle_changed")
    bundle = Bundle.model_validate(bundle_data)
    witnesses = core_tc.resolve_quotes(
        core_tc.Fact.model_validate(fact),
        core_tc.reading_view(bundle, scope),
        bundle,
        format_binding=True,
        notes=[],
    )
    revised, binding = suffix.propose(fact, witnesses)
    block = next(b for b in bundle.blocks if b.id == binding["block_id"])
    require(
        block.text[binding["start_char"] : binding["end_char"]] == binding["source_literal"],
        "original_range_changed",
    )
    audited = repair.negative_audit_basis(
        root,
        parent,
        window,
        candidates,
        {result_id: dict(policy=suffix.POLICY, audit_basis=negative_basis)},
    )
    require(audited == {result_id}, "final_negative_required")
    proof = dict(
        schema=PROOF,
        policy=suffix.POLICY,
        parent_packet_sha256=digest(parent),
        parent_candidate_sha256=digest(old),
        original_source_result_sha256=old["source_result_sha256"],
        effective_parent_fact_sha256=digest(fact),
        revised_fact_sha256=digest(revised),
        paid_scope_sha256=digest(scope),
        source_block_sha256=block.sha256,
        source_binding=binding,
        negative_audit_basis=deepcopy(negative_basis),
        scientific_acceptance=False,
    )
    compilation = project(candidates, result_id, fact, revised, binding, proof)
    return parent, parent_capsule, candidate_path, compilation, proof, revised


def build_packet(root, workdir, parent_path, *, window, result_id, negative_basis):
    root, workdir, parent_path = Path(root), Path(workdir), Path(parent_path)
    parent, parent_capsule, _, compilation, proof, revised = derive(
        root, workdir, parent_path, window, result_id, negative_basis
    )
    capsule = dict(
        schema=SCHEMA,
        policy=suffix.POLICY,
        parent_packet_path=str(parent_path.relative_to(root)),
        parent_packet_sha256=digest(parent),
        parent_repair_sha256=digest(parent_capsule),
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
    folder = workdir / "repairs" / digest(capsule)
    capacity_write(root, folder / "repair.json", canonical(capsule).encode())
    capacity_write(root, folder / f"candidates-{window}.json", canonical(compilation).encode())
    packet = deepcopy(parent)
    packet["offline_repair"] = digest(capsule)
    packet["attempts"][window]["candidates_sha256"] = digest(compilation)
    packet["attempts"][window]["eligible_rows"] = sum(
        r["status"] == "eligible_for_source_audit" for r in compilation["records"]
    )
    path = parent_path.parent / ("packet-" + digest(packet) + ".json")
    capacity_write(root, path, canonical(packet).encode())
    verify_packet(root, workdir, path, packet)
    return path


def verify_packet(root, workdir, path, packet):
    from . import aps_candidate_repair as repair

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
        set(capsule)
        == {
            "schema",
            "policy",
            "parent_packet_path",
            "parent_packet_sha256",
            "parent_repair_sha256",
            "window",
            "result_id",
            "negative_audit_basis",
            "semantic_proof",
            "revised_fact",
            "candidates_sha256",
            "compiler",
            "scientific_acceptance",
            "published",
        }
        and digest(capsule) == pin
        and capsule["schema"] == SCHEMA
        and capsule["policy"] == suffix.POLICY
        and capsule["scientific_acceptance"] is False
        and capsule["published"] is False,
        "capsule_changed",
    )
    require(capsule["compiler"] == compiler_identity(), "overlay_compiler_changed")
    parent_path = checked(root, capsule["parent_packet_path"])
    require(parent_path != path and parent_path.parent == path.parent, "parent_scope")
    parent, parent_capsule, _, compilation, proof, revised = derive(
        root,
        workdir,
        parent_path,
        capsule["window"],
        capsule["result_id"],
        capsule["negative_audit_basis"],
    )
    require(
        digest(parent) == capsule["parent_packet_sha256"]
        and digest(parent_capsule) == capsule["parent_repair_sha256"]
        and proof == capsule["semantic_proof"]
        and revised == capsule["revised_fact"]
        and digest(compilation) == capsule["candidates_sha256"],
        "semantic_replay_changed",
    )
    candidate_path = checked(
        root, str((folder / f"candidates-{capsule['window']}.json").relative_to(root))
    )
    require(read_object(candidate_path) == compilation, "candidates_changed")
    expected = deepcopy(parent)
    expected["offline_repair"] = pin
    expected["attempts"][capsule["window"]]["candidates_sha256"] = digest(compilation)
    expected["attempts"][capsule["window"]]["eligible_rows"] = sum(
        r["status"] == "eligible_for_source_audit" for r in compilation["records"]
    )
    require(
        packet == expected and path.name == "packet-" + digest(packet) + ".json", "packet_changed"
    )
    # Inherit all previously repaired windows; a one-window overlay must not
    # drop repairs elsewhere in the same paid paper.
    found = repair.verify_packet(root, workdir, parent_path, parent)
    found[capsule["window"]] = (candidate_path, compilation)
    return found
