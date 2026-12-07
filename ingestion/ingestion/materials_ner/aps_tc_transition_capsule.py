"""Source-replayed inspection capsule; not a repair packet or native admission."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from types import FunctionType

SCHEMA = "aps-tc-transition-inspection-capsule/1"
DOI = "10.1103/blwl-l16s"
PACKET = "46aa0515d8e85fcc8e15467b0ebded68d9112b21b0c97d539f626cea8f5d2cee"
LABEL_PREVIEW = "372b371ccc17f9b32401db093ee9c03f7d48ce84d3b17e6bb268e13ce8b46f48"
CONTEXT_PROPOSAL = "78a4c701724dcf29e10d56da010390684d3e3134c0f3089f5a3f898a52fefa5a"
CHANGED = {"r1", "r2", "r3", "r4", "r5", "r7", "r9", "r11"}
HELD = {"r1", "r2", "r3", "r4"}
HOLD = "mgti2o4_fig1_sample_specific_tc_unresolved"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_transition_capsule_" + reason)


def checked(root, path, pin):
    from .aps_control import read_object
    from .contract import digest

    path = root / path
    require(path.resolve(strict=True) == path and path.is_relative_to(root), "source_path")
    value = read_object(path)
    require(digest(value) == pin, "source_bytes_changed")
    return value


def witness(w, bundle, scope):
    blocks = {b.id: b for b in bundle.blocks}
    require(w["block_id"] in blocks, "source_block")
    block = blocks[w["block_id"]]
    a, z = w["start_char"], w["end_char"]
    quote = w.get("quote", w.get("source_literal"))
    require(
        type(a) is int
        and type(z) is int
        and 0 <= a < z <= len(block.text)
        and block.text[a:z] == quote
        and sha256(quote.encode()).hexdigest() == w["quote_sha256"]
        and any(
            p["block_id"] == block.id and p["start_char"] <= a < z <= p["end_char"]
            for p in scope["passages"]
        ),
        "witness_not_in_paid_source",
    )


def compiler_identity():
    folder = Path(__file__).parent
    return {
        name: sha256((folder / name).read_bytes()).hexdigest()
        for name in (
            "aps_tc_transition_capsule.py",
            "aps_tc_transition_label.py",
            "aps_tc_transition_context.py",
            "aps_candidate_repair.py",
            "aps_ner.py",
            "aps_ner_audit.py",
            "aps_ner_source.py",
            "core_tc.py",
            "contract.py",
            "quantities.py",
            "validation.py",
        )
    }


def derive(root):
    from . import core_tc, aps_candidate_repair as repair
    from . import aps_tc_transition_label as label, aps_tc_transition_context as context
    from .aps_transfer import read_local_manifest, _verify_file
    from .aps_ner_source import build_bundle
    from .contract import digest, parse_extraction
    from .validation import validate_extraction

    root = Path(root).resolve(strict=True)
    old = checked(
        root, f"reports/aps-tc-transition-label-preview-{LABEL_PREVIEW}.json", LABEL_PREVIEW
    )
    proposal = checked(
        root,
        f"reports/aps-tc-transition-context-proposal-{CONTEXT_PROPOSAL}.json",
        CONTEXT_PROPOSAL,
    )
    require(
        old["parent_packet_sha256"] == proposal["parent_packet_sha256"] == PACKET
        and old["doi"] == proposal["doi"] == DOI
        and proposal["prior_preview_sha256"] == LABEL_PREVIEW,
        "finite_proposal_identity",
    )
    with sqlite3.connect(
        (root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        entry = dict(db.execute("SELECT * FROM papers WHERE ordinal=444").fetchone())
    require(entry["doi"] == DOI and entry["state"] == "awaiting_source_review", "original_queue")
    parent_path = Path(entry["packet_path"])
    parent = checked(root, parent_path, PACKET)
    workdir = root / "ner/campaign"
    require(
        parent_path.is_relative_to(workdir / "papers")
        and parent_path.name == f"packet-{PACKET}.json"
        and parent["doi"] == DOI
        and parent["total_windows"] == len(parent["attempts"]) == 1
        and parent["synthetic_only"] is False
        and not parent.get("offline_repair")
        and not parent.get("offline_addition"),
        "plain_original_packet",
    )
    entries = [
        e for e in read_local_manifest(root, parent["batch_id"])["entries"] if e["doi"] == DOI
    ]
    require(len(entries) == 1, "single_original_capture")
    capture = entries[0]
    require(
        capture["sha256"] == parent["bag_sha256"]
        and capture["capture_id"] == parent["capture_id"]
        and parent["member"] in capture["members"]
        and (root / capture["object_path"]).stat().st_size == capture["bytes"],
        "capture_identity",
    )
    _verify_file(
        root / capture["metadata_path"], capture["metadata_bytes"], capture["metadata_sha256"]
    )
    bundle = build_bundle(root, capture, parent["member"])
    require(
        digest(bundle.model_dump())
        == parent["bundle_sha256"]
        == proposal["bundle_sha256"]
        == old["bundle_sha256"],
        "fresh_bundle",
    )
    original, output, scope = repair._sources(
        workdir, parent["attempts"][0], parent["bundle_sha256"]
    )
    require(
        digest(original)
        == old["original_candidates_sha256"]
        == proposal["original_candidates_sha256"]
        and digest(scope) == proposal["paid_scope_sha256"] == old["paid_scope_sha256"],
        "paid_source_changed",
    )
    identity = compiler_identity()
    require(
        identity["core_tc.py"] == old["compiler_sha256"] == proposal["compiler_sha256"]
        and identity["aps_tc_transition_label.py"]
        == old["binding_sha256"]
        == proposal["label_binding_sha256"]
        and identity["aps_tc_transition_context.py"] == proposal["context_module_sha256"],
        "proposed_compiler_changed",
    )
    require(
        core_tc.compile_output(json.dumps(output), bundle, scope) == original,
        "original_compilation_changed",
    )
    original_snapshot = deepcopy((original, output, scope))
    views = core_tc.reading_view(bundle, scope)
    witnesses = proposal["source_witnesses"]
    require(
        len(witnesses) == 2 and [w["passage_id"] for w in witnesses] == ["p12", "p15"],
        "context_witness_set",
    )
    for w in witnesses:
        witness(w, bundle, scope)
        view = next(v for v in views if v["passage_id"] == w["passage_id"])
        require(
            view["block_id"] == w["block_id"] and view["text"].count(w["reading_quote"]) == 1,
            "original_reading_view",
        )
        start = view["text"].index(w["reading_quote"])
        rebuilt = core_tc.scope_witness(view, bundle, start, start + len(w["reading_quote"]))
        rebuilt["passage_id"] = w["passage_id"]
        require(rebuilt == w, "original_context_range_changed")
    original_hook, original_compiler = core_tc.tc_presentation_binding, core_tc.compile_fact

    def finite_hook(q, supplied, issues, **kwargs):
        prior = original_hook(q, supplied, issues, **kwargs)
        return prior if prior is not None else label.bind(q, supplied, issues)

    isolated = FunctionType(
        original_compiler.__code__,
        {**original_compiler.__globals__, "tc_presentation_binding": finite_hook},
        original_compiler.__name__,
        original_compiler.__defaults__,
        original_compiler.__closure__,
    )
    isolated.__kwdefaults__ = deepcopy(original_compiler.__kwdefaults__)
    old_rows = {r["result_id"]: r for r in old["proposed_records"]}
    proposed = {r["result_id"]: r for r in proposal["proposals"]}
    ids = {f"r{i}" for i in range(1, 12)}
    require(
        len(output["results"])
        == len(original["records"])
        == len(old["proposed_records"])
        == len(proposal["proposals"])
        == 11
        and set(old_rows) == set(proposed) == ids,
        "all_eleven_rows_required",
    )
    compilation = deepcopy(original)
    facts, native = [], {}
    for i, raw in enumerate(output["results"]):
        rid = f"r{i + 1}"
        old_candidate = original["records"][i]
        saved = proposed[rid]
        require(
            old_candidate["result_id"] == rid
            and digest(raw)
            == old_candidate["source_result_sha256"]
            == old_rows[rid]["source_result_sha256"]
            and old_candidate["holds"] == ["core_tc:numeric_raw_requires_review"],
            "original_fact_changed",
        )
        revised, proof = (
            context.propose(raw, witnesses[0], witnesses[1] if rid in HELD else None)
            if rid in CHANGED
            else (deepcopy(raw), None)
        )
        if rid in CHANGED:
            context.validate_revision(raw, revised, proof)
            require(
                saved["changed"] is True
                and saved["original_fact"] == raw
                and saved["revised_fact"] == revised
                and saved["context_proof"] == proof
                and saved["original_candidate"] == old_candidate
                and saved["prior_preview_record"] == old_rows[rid],
                "separate_revision_changed",
            )
        else:
            require(
                saved == dict(result_id=rid, changed=False, prior_preview_record=old_rows[rid]),
                "unchanged_preview_changed",
            )
        row = isolated(
            core_tc.Fact.model_validate(revised),
            i,
            views,
            bundle,
            output["limitations"],
            format_binding=True,
            scope_binding=True,
            optional_context_binding=True,
        )
        finite = [p for p in row["quantity_evidence_bindings"] if p.get("policy") == label.POLICY]
        require(
            finite == [old_rows[rid]["retained_transition_binding"]], "finite_label_binding_changed"
        )
        for w in finite[0]["witnesses"]:
            witness(w, bundle, scope)
        row.update(
            result_id=rid,
            source_result_sha256=digest(revised),
            status="eligible_for_source_audit",
            holds=[],
        )
        core_tc.hold_unbound_measurement_context(dict(records=[row]))
        require(not row["holds"], "remaining_literal_hold")
        if rid in HELD:
            row.update(status="held", holds=[HOLD])
        if rid in CHANGED:
            require(
                row == saved["recompiled_candidate"]
                and saved["scientific_holds"] == ([HOLD] if rid in HELD else []),
                "proposed_graph_or_hold_changed",
            )
        else:
            compared = deepcopy(old_rows[rid])
            for key in ("retained_transition_binding", "original_hold"):
                compared.pop(key)
            require(row == compared, "prior_numeric_preview_changed")
        row["source_result_sha256"] = digest(raw)
        compilation["records"][i].update(row)
        facts.append(
            dict(
                result_id=rid,
                original_fact=deepcopy(raw),
                original_fact_sha256=digest(raw),
                revised_view=revised,
                revised_view_sha256=digest(revised),
                context_proof=proof,
                label_proof=finite[0],
                new_source_verdict=None,
            )
        )
        native[rid] = validate_extraction(parse_extraction(row["graph"]), bundle)
        for key in ("issues", "resolved_evidence"):
            native[rid][key] = sorted(
                native[rid][key], key=lambda item: json.dumps(item, sort_keys=True)
            )
    require(
        (original, output, scope) == original_snapshot
        and core_tc.compile_fact is original_compiler
        and core_tc.tc_presentation_binding is original_hook,
        "original_mutated",
    )
    require(
        {r["result_id"] for r in compilation["records"] if r["status"] == "held"} == HELD
        and sum(r["status"] == "eligible_for_source_audit" for r in compilation["records"]) == 7,
        "four_holds_seven_pending_required",
    )
    attempt_folder = workdir / "attempts" / parent["attempts"][0]["job_id"]
    source_files = {
        name: sha256((attempt_folder / name).read_bytes()).hexdigest()
        for name in (
            "job.json",
            "scope.json",
            "request.json",
            "dispatch-intent.json",
            "provider-response.json",
            "http-receipt.json",
            "candidates.json",
        )
    }
    return dict(
        schema=SCHEMA,
        doi=DOI,
        parent_packet_path=str(parent_path.relative_to(root)),
        parent_packet_sha256=PACKET,
        original_packet=parent,
        original_candidates=original,
        original_paid_scope=scope,
        original_source_files=source_files,
        label_preview_sha256=LABEL_PREVIEW,
        context_proposal_sha256=CONTEXT_PROPOSAL,
        compiler=identity,
        proposals=facts,
        candidate_compilation=compilation,
        native_validation=native,
        denominator=11,
        retained_sample_holds=sorted(HELD),
        pending_source_audit_count=7,
        ordinary_packet=False,
        installable=False,
        dispatch_authorized=False,
        native_intake_authorized=False,
        provider_facts_changed=False,
        source_verdicts_reused=False,
        new_api_requests=0,
        scientific_acceptance=False,
        published=False,
    )


def prepare(root):
    from .aps_capacity import capacity_write
    from .contract import canonical, digest

    root = Path(root).resolve(strict=True)
    capsule = derive(root)
    pin = digest(capsule)
    path = root / "reports/transition-capsules" / (pin + ".json")
    capacity_write(root, path, canonical(capsule).encode())
    return path, capsule


def verify(root, pin):
    root = Path(root).resolve(strict=True)
    require(
        isinstance(pin, str) and len(pin) == 64 and all(c in "0123456789abcdef" for c in pin),
        "capsule_pin",
    )
    path = root / "reports/transition-capsules" / (pin + ".json")
    saved = checked(root, path, pin)
    require(saved == derive(root), "fresh_replay_changed")
    return path, saved
