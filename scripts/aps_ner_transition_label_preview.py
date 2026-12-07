"""Offline compilation of the eleven retained MgTi2O4 Facts; no active hook."""

from copy import deepcopy
from hashlib import sha256
import importlib.util
from pathlib import Path
import sqlite3
from types import FunctionType

RELEASE = "de97638916678753c49a307060d123014d51e14fb5b73357ad6171d415950f58"
FOLLOWUP = "5d24364e3c23401da8ef403d191df448d9cc3703ef624c8ed93b305ee2c754bc"
PACKET = "46aa0515d8e85fcc8e15467b0ebded68d9112b21b0c97d539f626cea8f5d2cee"
DOI = "10.1103/blwl-l16s"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_transition_preview_" + reason)


def preview(root):
    from aps_ner_vp_repair_stage import require_guard, runtime_pin
    from aps_ner_wn_registration_execute import snapshot
    import aps_ner_acceptance_matrix as prepared
    from ingestion.materials_ner import core_tc, aps_candidate_repair as repair
    from ingestion.materials_ner.aps_transfer import read_local_manifest, _verify_file
    from ingestion.materials_ner.aps_ner_source import build_bundle
    from ingestion.materials_ner.contract import digest

    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(RELEASE)
    before = snapshot(root)
    followup = prepared.read(
        root, f"reports/aps-coverage-followup-inventory-{FOLLOWUP}.json", FOLLOWUP
    )
    require(
        followup["total_cases"] == 300 and followup["new_api_requests"] == 0,
        "followup_identity",
    )
    with sqlite3.connect(
        (root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        entry = dict(db.execute("SELECT * FROM papers WHERE doi=?", (DOI,)).fetchone())
    parent_path = Path(entry["packet_path"])
    parent = prepared.read(root, parent_path, PACKET)
    require(
        entry["ordinal"] == 444
        and parent["doi"] == DOI
        and parent["total_windows"] == 1,
        "parent_identity",
    )
    manifest = read_local_manifest(root, parent["batch_id"])
    selected = [x for x in manifest["entries"] if x["doi"] == DOI]
    require(len(selected) == 1, "single_archive")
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
    require(digest(bundle.model_dump()) == parent["bundle_sha256"], "fresh_bundle")
    original, output, scope = repair._sources(
        root / "ner/campaign", parent["attempts"][0], parent["bundle_sha256"]
    )
    require(
        len(original["records"]) == len(output["results"]) == 11,
        "eleven_original_facts",
    )
    module_path = (
        Path(__file__).resolve().parents[1]
        / "ingestion/ingestion/materials_ner/aps_tc_transition_label.py"
    )
    spec = importlib.util.spec_from_file_location(
        "ingestion.materials_ner._transition_label_preview", module_path
    )
    binding = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(binding)
    original_hook = core_tc.tc_presentation_binding
    original_compiler = core_tc.compile_fact
    used = []

    def finite_hook(q, witnesses, issues, **kwargs):
        known = original_hook(q, witnesses, issues, **kwargs)
        proposed = known if known is not None else binding.bind(q, witnesses, issues)
        if proposed is not None and proposed.get("policy") == binding.POLICY:
            used.append(proposed)
        return proposed

    # Only this private function has the extra hook. No module/global is patched.
    isolated = FunctionType(
        original_compiler.__code__,
        {**original_compiler.__globals__, "tc_presentation_binding": finite_hook},
        original_compiler.__name__,
        original_compiler.__defaults__,
        original_compiler.__closure__,
    )
    isolated.__kwdefaults__ = deepcopy(original_compiler.__kwdefaults__)
    views = core_tc.reading_view(bundle, scope)
    blocks = {b.id: b for b in bundle.blocks}
    compiled = []
    findings = {v["result_id"]: v for v in followup["mgti2o4"]["findings"]}
    for i, raw in enumerate(output["results"]):
        retained = original["records"][i]
        rid = f"r{i + 1}"
        require(
            retained["source_result_sha256"]
            == digest(raw)
            == findings[rid]["source_fact_sha256"]
            and retained["holds"] == ["core_tc:numeric_raw_requires_review"],
            "original_fact_or_hold",
        )
        raw_before = deepcopy(raw)
        fact = core_tc.Fact.model_validate(raw)
        used.clear()
        row = dict(
            result_id=rid,
            source_result_sha256=digest(raw),
            original_hold=retained["holds"],
        )
        try:
            projected = isolated(
                fact,
                i,
                views,
                bundle,
                output["limitations"],
                format_binding=True,
                scope_binding=True,
                optional_context_binding=True,
            )
        except ValueError as error:
            row.update(status="held", holds=[str(error)])
        else:
            graph = projected["graph"]
            result, sample, state, protocol = (
                graph[k][0] for k in ("results", "samples", "states", "protocols")
            )
            require(
                result["quantity"] == fact.tc.model_dump()
                and result["definition"]["criterion"] == fact.tc_criterion
                and sample["label"] == fact.sample_context
                and sample["target_kind"] == fact.sample_form
                and sample["formula_raw"] == fact.material_as_written
                and protocol["method_class"] == fact.measurement_method,
                "scientific_fields_changed",
            )
            require(
                (fact.pressure is None and not state["conditions"])
                or (
                    len(state["conditions"]) == 1
                    and state["conditions"][0]["quantity"] == fact.pressure.model_dump()
                ),
                "pressure_changed",
            )
            proofs = [
                v
                for v in projected["quantity_evidence_bindings"]
                if v.get("policy") == binding.POLICY
            ]
            require(len(proofs) == 1, "exactly_one_transition_binding")
            require(proofs == used, "compiled_binding_changed")
            row.update(projected, status="eligible_for_source_audit", holds=[])
        require(len(used) == 1, "held_or_compiled_binding_required")
        for witness in used[0]["witnesses"]:
            b = blocks[witness["block_id"]]
            a, z = witness["start_char"], witness["end_char"]
            require(
                b.text[a:z] == witness["source_literal"]
                and sha256(b.text[a:z].encode()).hexdigest() == witness["quote_sha256"]
                and any(
                    p["block_id"] == b.id and p["start_char"] <= a < z <= p["end_char"]
                    for p in scope["passages"]
                ),
                "original_paid_scope_literal",
            )
        row["retained_transition_binding"] = deepcopy(used[0])
        require(raw == raw_before, "provider_fact_changed")
        compiled.append(row)
    projected = core_tc.hold_unbound_measurement_context(dict(records=compiled))
    require(
        core_tc.tc_presentation_binding is original_hook
        and core_tc.compile_fact is original_compiler,
        "active_compiler_mutated",
    )
    require(
        core_tc.compile_output(__import__("json").dumps(output), bundle, scope)
        == original,
        "old_compiler_replay_changed",
    )
    require(snapshot(root) == before, "production_changed")
    report = dict(
        schema="aps-tc-transition-label-preview/1",
        doi=DOI,
        parent_packet_sha256=PACKET,
        source_followup_sha256=FOLLOWUP,
        original_job_id=parent["attempts"][0]["job_id"],
        bundle_sha256=parent["bundle_sha256"],
        paid_scope_sha256=digest(scope),
        compiler_sha256=sha256(Path(core_tc.__file__).read_bytes()).hexdigest(),
        binding_sha256=sha256(module_path.read_bytes()).hexdigest(),
        preview_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        proposed_records=projected["records"],
        original_candidates_sha256=digest(original),
        active_compiler_changed=False,
        provider_facts_changed=False,
        native_source_worker_verified=False,
        source_audit_performed=False,
        new_api_requests=0,
        scientific_acceptance=False,
        published=False,
    )
    path = root / "reports" / f"aps-tc-transition-label-preview-{digest(report)}.json"
    prepared.save_artifacts(root, [(path, report)])
    require(snapshot(root) == before, "final_production_changed")
    return dict(
        path=str(path),
        sha256=digest(report),
        rows=[
            dict(result_id=x["result_id"], status=x["status"], holds=x["holds"])
            for x in compiled
        ],
    )
