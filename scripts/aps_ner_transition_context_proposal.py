"""Prepare eight exact-source context proposals without activating candidates."""

from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sqlite3
from types import FunctionType

import aps_ner_transition_label_preview as prior

PREVIEW = "372b371ccc17f9b32401db093ee9c03f7d48ce84d3b17e6bb268e13ce8b46f48"
CHANGED = {"r1", "r2", "r3", "r4", "r5", "r7", "r9", "r11"}
FIGURE1 = {"r1", "r2", "r3", "r4"}
UNTOUCHED = {"r6", "r8", "r10"}


def require(ok, reason):
    if not ok:
        raise ValueError("aps_transition_context_proposal_" + reason)


def local_module(name):
    path = (
        Path(__file__).resolve().parents[1]
        / "ingestion/ingestion/materials_ner"
        / (name + ".py")
    )
    spec = importlib.util.spec_from_file_location(
        "ingestion.materials_ner._proposal_" + name, path
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, sha256(path.read_bytes()).hexdigest()


def verify_witness(witness, bundle, scope):
    blocks = {b.id: b for b in bundle.blocks}
    require(witness["block_id"] in blocks, "unknown_source_block")
    block = blocks[witness["block_id"]]
    a, z = witness["start_char"], witness["end_char"]
    require(
        type(a) is int
        and type(z) is int
        and 0 <= a < z <= len(block.text)
        and block.text[a:z] == witness["quote"]
        and sha256(block.text[a:z].encode()).hexdigest() == witness["quote_sha256"]
        and any(
            p["block_id"] == block.id and p["start_char"] <= a < z <= p["end_char"]
            for p in scope["passages"]
        ),
        "witness_outside_original_paid_source",
    )


def source_witness(core, views, bundle, scope, passage, literal):
    selected = [v for v in views if v["passage_id"] == passage]
    require(len(selected) == 1, "single_original_passage")
    view = selected[0]
    require(view["text"].count(literal) == 1, "unique_complete_literal")
    start = view["text"].index(literal)
    witness = core.scope_witness(view, bundle, start, start + len(literal))
    witness["passage_id"] = passage
    verify_witness(witness, bundle, scope)
    return witness


def prepare(root):
    from aps_ner_vp_repair_stage import require_guard, runtime_pin
    from aps_ner_wn_registration_execute import snapshot
    import aps_ner_acceptance_matrix as artifacts
    from ingestion.materials_ner import core_tc, aps_candidate_repair as repair
    from ingestion.materials_ner.aps_transfer import read_local_manifest, _verify_file
    from ingestion.materials_ner.aps_ner_source import build_bundle
    from ingestion.materials_ner.contract import digest

    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(prior.RELEASE)
    before = snapshot(root)
    old_preview = artifacts.read(
        root, f"reports/aps-tc-transition-label-preview-{PREVIEW}.json", PREVIEW
    )
    require(old_preview["parent_packet_sha256"] == prior.PACKET, "preview_parent")
    with sqlite3.connect(
        (root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        entry = dict(
            db.execute("SELECT * FROM papers WHERE doi=?", (prior.DOI,)).fetchone()
        )
    parent = artifacts.read(root, Path(entry["packet_path"]), prior.PACKET)
    require(
        entry["ordinal"] == 444
        and parent["doi"] == prior.DOI
        and parent["total_windows"] == 1,
        "parent_identity",
    )
    selected = [
        x
        for x in read_local_manifest(root, parent["batch_id"])["entries"]
        if x["doi"] == prior.DOI
    ]
    require(len(selected) == 1, "single_target_archive")
    capture = selected[0]
    require(
        capture["sha256"] == parent["bag_sha256"]
        and capture["capture_id"] == parent["capture_id"]
        and parent["member"] in capture["members"]
        and (root / capture["object_path"]).stat().st_size == capture["bytes"],
        "archive_identity",
    )
    _verify_file(
        root / capture["metadata_path"],
        capture["metadata_bytes"],
        capture["metadata_sha256"],
    )
    bundle = build_bundle(root, capture, parent["member"])
    require(
        digest(bundle.model_dump())
        == parent["bundle_sha256"]
        == old_preview["bundle_sha256"],
        "fresh_source_bundle",
    )
    original, output, scope = repair._sources(
        root / "ner/campaign", parent["attempts"][0], parent["bundle_sha256"]
    )
    require(
        digest(original) == old_preview["original_candidates_sha256"]
        and digest(scope) == old_preview["paid_scope_sha256"],
        "retained_paid_source",
    )
    output_before = deepcopy(output)
    context, context_pin = local_module("aps_tc_transition_context")
    label, label_pin = local_module("aps_tc_transition_label")
    require(label_pin == old_preview["binding_sha256"], "original_transition_binding")
    core_pin = sha256(Path(core_tc.__file__).read_bytes()).hexdigest()
    require(core_pin == old_preview["compiler_sha256"], "frozen_compiler")
    views = core_tc.reading_view(bundle, scope)
    expected_context = (
        output["results"][0]["measurement_context_raw"][:-1] + context.SOURCE_SUFFIX
    )
    ambient_view = next(v["text"] for v in views if v["passage_id"] == "p15")
    ambient_literal = ambient_view[: ambient_view.index(".") + 1]
    context_witness = source_witness(
        core_tc, views, bundle, scope, "p12", expected_context
    )
    ambient_witness = source_witness(
        core_tc, views, bundle, scope, "p15", ambient_literal
    )
    original_hook, original_compiler = (
        core_tc.tc_presentation_binding,
        core_tc.compile_fact,
    )

    def finite_hook(q, witnesses, issues, **kwargs):
        result = original_hook(q, witnesses, issues, **kwargs)
        return result if result is not None else label.bind(q, witnesses, issues)

    isolated = FunctionType(
        original_compiler.__code__,
        {**original_compiler.__globals__, "tc_presentation_binding": finite_hook},
        original_compiler.__name__,
        original_compiler.__defaults__,
        original_compiler.__closure__,
    )
    isolated.__kwdefaults__ = deepcopy(original_compiler.__kwdefaults__)
    previous = {r["result_id"]: r for r in old_preview["proposed_records"]}
    require(
        len(original["records"]) == len(output["results"]) == len(previous) == 11
        and set(previous) == CHANGED | UNTOUCHED,
        "finite_eleven_facts",
    )
    proposals = []
    for i, raw in enumerate(output["results"]):
        rid = f"r{i + 1}"
        retained = original["records"][i]
        require(
            retained["result_id"] == rid
            and retained["source_result_sha256"]
            == previous[rid]["source_result_sha256"]
            == digest(raw)
            and retained["holds"] == ["core_tc:numeric_raw_requires_review"],
            "provider_identity",
        )
        if rid in UNTOUCHED:
            proposals.append(
                dict(
                    result_id=rid,
                    changed=False,
                    prior_preview_record=deepcopy(previous[rid]),
                )
            )
            continue
        revised, proof = context.propose(
            raw, context_witness, ambient_witness if rid in FIGURE1 else None
        )
        context.validate_revision(raw, revised, proof)
        for witness in proof["source_witnesses"]:
            verify_witness(witness, bundle, scope)
        fact = core_tc.Fact.model_validate(revised)
        row = isolated(
            fact,
            i,
            views,
            bundle,
            output["limitations"],
            format_binding=True,
            scope_binding=True,
            optional_context_binding=True,
        )
        graph = row["graph"]
        result, sample, state, protocol = (
            graph[k][0] for k in ("results", "samples", "states", "protocols")
        )
        require(
            result["quantity"] == raw["tc"]
            and result["definition"]["criterion"] == raw["tc_criterion"]
            and result["definition"]["criterion_raw"] == raw["criterion_raw"]
            and sample["label"] == raw["sample_context"]
            and sample["target_kind"] == raw["sample_form"]
            and sample["formula_raw"] == raw["material_as_written"]
            and protocol["method_class"] == raw["measurement_method"]
            and protocol["details_raw"] == expected_context,
            "scientific_fields_changed",
        )
        require(
            state["pressure"]["regime"] == raw["pressure_regime"]
            and (
                (
                    raw["pressure"] is None
                    and not state["conditions"]
                    and state["pressure"]["condition_id"] is None
                )
                or (
                    len(state["conditions"]) == 1
                    and state["conditions"][0]["kind"] == "pressure"
                    and state["conditions"][0]["quantity"] == raw["pressure"]
                )
            ),
            "invented_field_or_pressure",
        )
        proofs = [
            p
            for p in row["quantity_evidence_bindings"]
            if p.get("policy") == label.POLICY
        ]
        require(
            proofs == [previous[rid]["retained_transition_binding"]],
            "numeric_binding_changed",
        )
        row.update(
            result_id=rid,
            source_result_sha256=digest(revised),
            status="eligible_for_source_audit",
            holds=[],
        )
        core_tc.hold_unbound_measurement_context(dict(records=[row]))
        require(
            row["status"] == "eligible_for_source_audit" and not row["holds"],
            "residual_literal_hold",
        )
        science_holds = (
            ["mgti2o4_fig1_sample_specific_tc_unresolved"] if rid in FIGURE1 else []
        )
        if science_holds:
            row.update(status="held", holds=list(science_holds))
        proposals.append(
            dict(
                result_id=rid,
                changed=True,
                original_fact=deepcopy(raw),
                revised_fact=revised,
                original_candidate=deepcopy(retained),
                prior_preview_record=deepcopy(previous[rid]),
                original_fact_sha256=digest(raw),
                revised_fact_sha256=digest(revised),
                context_proof=proof,
                recompiled_candidate=row,
                proposal_disposition="retained_scientific_hold"
                if science_holds
                else "requires_new_source_audit",
                scientific_holds=science_holds,
                original_provider_fact_modified=False,
                prior_coverage_verdict_reused=False,
                source_audit_performed=False,
                native_source_worker_verified=False,
                scientific_acceptance=False,
            )
        )
    require(
        output == output_before
        and core_tc.compile_fact is original_compiler
        and core_tc.tc_presentation_binding is original_hook,
        "original_output_or_compiler_changed",
    )
    require(
        core_tc.compile_output(json.dumps(output), bundle, scope) == original,
        "original_candidates_changed",
    )
    require(snapshot(root) == before, "production_changed")
    report = dict(
        schema="aps-tc-transition-context-proposal/1",
        doi=prior.DOI,
        ordinal=444,
        parent_packet_sha256=prior.PACKET,
        prior_preview_sha256=PREVIEW,
        bundle_sha256=digest(bundle.model_dump()),
        paid_scope_sha256=digest(scope),
        original_job_id=parent["attempts"][0]["job_id"],
        original_candidates_sha256=digest(original),
        compiler_sha256=core_pin,
        label_binding_sha256=label_pin,
        context_module_sha256=context_pin,
        proposal_module_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        source_witnesses=[context_witness, ambient_witness],
        proposals=proposals,
        new_context_proposals=8,
        unchanged_prior_preview_records=3,
        retained_sample_attribution_holds=4,
        new_records_ready_for_source_audit=4,
        provider_facts_changed=False,
        active_compiler_changed=False,
        native_source_worker_verified=False,
        source_audit_performed=False,
        new_api_requests=0,
        scientific_acceptance=False,
        published=False,
    )
    path = (
        root / "reports" / f"aps-tc-transition-context-proposal-{digest(report)}.json"
    )
    artifacts.save_artifacts(root, [(path, report)])
    require(snapshot(root) == before, "final_production_changed")
    return dict(
        path=str(path),
        sha256=digest(report),
        proposals=8,
        new_source_audit_candidates=4,
        retained_scientific_holds=4,
        native_source_worker_verified=False,
        new_api_requests=0,
    )
