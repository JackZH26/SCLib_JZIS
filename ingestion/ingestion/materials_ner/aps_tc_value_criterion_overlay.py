"""Replay two source-backed criterion corrections, preserving both old verdicts.

A prior correct verdict is history, not permission to reuse a changed case.
The separate capsule never changes provider output or grants acceptance.
"""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from . import aps_tc_value_not_criterion as criterion, aps_ner, core_tc
from .aps_capacity import capacity_write
from .aps_control import read_object
from .aps_ner_source import build_bundle
from .aps_pressure_suffix_overlay import checked
from .aps_review import _reviewer
from .aps_transfer import read_local_manifest
from .contract import canonical, digest, parse_extraction

SCHEMA = "aps-tc-value-criterion-overlay-capsule/1"
PROOF = "aps-tc-value-criterion-overlay-source/1"
RESULTS = {"r1": "correct", "r2": "incorrect"}


def require(ok, reason):
    if not ok:
        raise ValueError("aps_tc_value_overlay_" + reason)


def compiler_identity():
    folder = Path(__file__).parent
    return {
        name: sha256((folder / name).read_bytes()).hexdigest()
        for name in (
            "aps_tc_value_criterion_overlay.py",
            "aps_tc_value_not_criterion.py",
            "aps_pressure_suffix_overlay.py",
            "aps_candidate_repair.py",
            "aps_ner.py",
            "aps_ner_source.py",
            "aps_review.py",
            "contract.py",
            "quantities.py",
            "core_tc.py",
        )
    }


def validate_history(parent, original, window, basis, sheet, decision):
    """Bind exact finalized history; never relabel an old correct as incorrect."""
    require(
        set(basis) == {"batch_id", "sheet_sha256", "decision_sha256", "rows"}
        and basis["batch_id"] == parent["batch_id"]
        and digest(sheet) == basis["sheet_sha256"]
        and digest(decision) == basis["decision_sha256"]
        and set(basis["rows"]) == set(RESULTS),
        "historical_scope_changed",
    )
    history = {}
    for rid, prior_verdict in RESULTS.items():
        rows = [r for r in sheet["rows"] if r["row_id"] == basis["rows"][rid]]
        verdicts = [r for r in decision["records"] if r["row_id"] == basis["rows"][rid]]
        candidates = [r for r in original["records"] if r["result_id"] == rid]
        require(len(rows) == len(verdicts) == len(candidates) == 1, "history_row_identity")
        row, verdict, candidate = rows[0], verdicts[0], candidates[0]
        require(
            row["doi"] == parent["doi"]
            and row["result_id"] == rid
            and row["window"] == window
            and row["candidate_sha256"] == digest(candidate)
            and row["packet_sha256"] == digest(parent)
            and row["capture_id"] == parent["capture_id"]
            and row["bundle_sha256"] == parent["bundle_sha256"]
            and row["member_sha256"] == parent["member"]["sha256"]
            and row["source_result_sha256"] == candidate["source_result_sha256"]
            and verdict["verdict"] == prior_verdict
            and verdict["source_checked"] is True
            and verdict["disposition"]
            == ("accepted" if prior_verdict == "correct" else "quarantined"),
            "history_does_not_cover_original_candidate",
        )
        history[rid] = dict(
            reference={k: basis[k] for k in basis if k != "rows"},
            row_id=row["row_id"],
            prior_verdict=deepcopy(verdict),
        )
    require(len({h["row_id"] for h in history.values()}) == 2, "duplicate_history_row")
    return history


def validate_definition(definition, binding):
    # The compiler restores exact publisher whitespace, including NBSP, while
    # the retained provider Fact can contain normalized spaces.
    require(
        definition["criterion"] == "unspecified"
        and definition["criterion_raw"] == binding["source_literal"],
        "original_definition_changed",
    )


def project(original, recompiled, changes):
    """Check the entire real recompile before adding separate correction evidence."""
    require(
        set(original)
        == set(recompiled)
        == {"records", "raw_results", "no_target_reason", "limitations"}
        and set(changes) == set(RESULTS),
        "compilation_shape",
    )
    expected = deepcopy(original)
    selected = {}
    for rid, change in changes.items():
        matches = [r for r in expected["records"] if r["result_id"] == rid]
        require(len(matches) == 1, "result_identity")
        row = matches[0]
        fact, revised, proof = change["original_fact"], change["revised_fact"], change["proof"]
        require(
            row["status"] == "eligible_for_source_audit"
            and not row["holds"]
            and not row.get("source_semantic_overlay")
            and not row.get("offline_repair")
            and row["source_result_sha256"] == digest(fact),
            "plain_provider_candidate_required",
        )
        proposed, binding = criterion.propose(fact, change["witnesses"])
        require(
            proposed == revised and binding == proof["source_binding"], "criterion_delta_changed"
        )
        require(
            proof["schema"] == PROOF
            and proof["policy"] == criterion.POLICY
            and proof["original_source_result_sha256"] == digest(fact)
            and proof["revised_fact_sha256"] == digest(revised)
            and proof["parent_candidate_sha256"] == digest(row)
            and proof["history"]["prior_verdict"]["verdict"] == RESULTS[rid]
            and proof["new_source_review_required"] is True
            and proof["historical_verdict_reused_as_new"] is False
            and proof["scientific_acceptance"] is False,
            "separate_provenance_required",
        )
        require(len(row["graph"]["results"]) == 1, "single_tc_result_required")
        definition = row["graph"]["results"][0]["definition"]
        validate_definition(definition, binding)
        definition["criterion_raw"] = None
        row["source_result_sha256"] = digest(revised)
        require(
            parse_extraction(row["graph"]).model_dump() == row["graph"], "invalid_revised_graph"
        )
        selected[rid] = row
    require(expected == recompiled, "recompile_changed_unselected_fields")
    for rid, row in selected.items():
        row["source_result_sha256"] = digest(changes[rid]["original_fact"])
        row["source_semantic_overlay"] = deepcopy(changes[rid]["proof"])
    return expected


def derive(root, workdir, parent_path, window, basis):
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
        and parent["state"] == "awaiting_source_review"
        and type(window) is int
        and window == 0
        and parent["total_windows"] == len(parent["attempts"]) == 1,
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
    for key in ("batch_id", "sheet_sha256", "decision_sha256"):
        require(
            isinstance(basis.get(key), str)
            and len(basis[key]) == 64
            and all(c in "0123456789abcdef" for c in basis[key]),
            "history_reference_invalid",
        )
    folder = checked(root, "reviews/" + basis["batch_id"] + "/" + basis["sheet_sha256"])
    sheet = read_object(checked(root, str((folder / "sheet.json").relative_to(root))))
    decision = read_object(
        checked(
            root,
            str((folder / ("decision-" + basis["decision_sha256"] + ".json")).relative_to(root)),
        )
    )
    require(
        read_object(checked(root, str((folder / "final-decision.json").relative_to(root))))
        == {k: basis[k] for k in ("sheet_sha256", "decision_sha256")},
        "history_not_finalized",
    )
    history = validate_history(parent, original, window, basis, sheet, decision)
    require(
        _reviewer(root, folder, sheet, decision)[0] == "model_assisted",
        "source_audit_required",
    )
    views, changes, updated = core_tc.reading_view(bundle, scope), {}, deepcopy(output)
    for index, old in enumerate(original["records"]):
        rid = old["result_id"]
        if rid not in RESULTS:
            continue
        fact = output["results"][index]
        require(digest(fact) == old["source_result_sha256"], "provider_fact_changed")
        typed, notes = core_tc.Fact.model_validate(fact), []
        witnesses = core_tc.resolve_quotes(typed, views, bundle, format_binding=True, notes=notes)
        witnesses = core_tc.supplement_optional_literals(typed, witnesses, views, bundle, notes)
        revised, binding = criterion.propose(fact, witnesses)
        block = next(b for b in bundle.blocks if b.id == binding["block_id"])
        require(
            block.text[binding["start_char"] : binding["end_char"]] == binding["source_literal"],
            "original_source_range_changed",
        )
        proof = dict(
            schema=PROOF,
            policy=criterion.POLICY,
            parent_packet_sha256=digest(parent),
            parent_candidate_sha256=digest(old),
            original_source_result_sha256=digest(fact),
            revised_fact_sha256=digest(revised),
            paid_scope_sha256=digest(scope),
            source_block_sha256=block.sha256,
            source_binding=binding,
            history=history[rid],
            new_source_review_required=True,
            historical_verdict_reused_as_new=False,
            scientific_acceptance=False,
        )
        changes[rid] = dict(
            original_fact=fact,
            revised_fact=revised,
            witnesses=witnesses,
            original_context_binding_notes=notes,
            proof=proof,
        )
        updated["results"][index] = revised
    require(set(changes) == set(RESULTS), "two_source_changes_required")
    recompiled = aps_ner.compile_candidates(canonical(updated), bundle, scope)
    compilation = project(original, recompiled, changes)
    return parent, compilation, changes


def capsule_for(root, parent_path, parent, compilation, changes, window, basis):
    return dict(
        schema=SCHEMA,
        policy=criterion.POLICY,
        parent_packet_path=str(parent_path.relative_to(root)),
        parent_packet_sha256=digest(parent),
        window=window,
        historical_audit_basis=deepcopy(basis),
        changes=changes,
        candidates_sha256=digest(compilation),
        compiler=compiler_identity(),
        new_source_review_required=True,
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


def build_packet(root, workdir, parent_path, *, window, historical_basis):
    root, workdir, parent_path = Path(root), Path(workdir), Path(parent_path)
    parent, compilation, changes = derive(root, workdir, parent_path, window, historical_basis)
    capsule = capsule_for(root, parent_path, parent, compilation, changes, window, historical_basis)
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
        and capsule.get("policy") == criterion.POLICY
        and capsule.get("compiler") == compiler_identity()
        and capsule.get("new_source_review_required") is True
        and capsule.get("scientific_acceptance") is False
        and capsule.get("published") is False,
        "capsule_changed",
    )
    parent_path = checked(root, capsule["parent_packet_path"])
    require(parent_path != path and parent_path.parent == path.parent, "parent_scope")
    parent, compilation, changes = derive(
        root, workdir, parent_path, capsule["window"], capsule["historical_audit_basis"]
    )
    require(
        capsule
        == capsule_for(
            root,
            parent_path,
            parent,
            compilation,
            changes,
            capsule["window"],
            capsule["historical_audit_basis"],
        ),
        "semantic_replay_changed",
    )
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
