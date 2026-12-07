"""Evidence-only projection of seven fixed, still-pending transition records.

This does not accept the finite temperature proof in the native numeric parser,
complete a document, or decide the four ambiguous sample-specific observations.
Publisher text is read from the private, previously verified inspection capsule.
"""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from . import aps_tc_transition_capsule as parent
from .contract import digest, parse_extraction
from .validation import validate_extraction

POLICY = "aps-transition-field-witness-projection/1"
CAPSULE = "88440a0a39b41d69e1ed616d8a4fc2075ddf458de4761ea2f07be2b55e2ea3e0"
BUNDLE = "c0bbc277889454f90d5150e0e68facc66243311838468c6aeb9eea0f2bc9a0e3"
PENDING = tuple(f"r{i}" for i in range(5, 12))
GROUPS = ("samples", "states", "protocols", "results")
REMAINING = [
    dict(code="incomplete_extraction", path="/"),
    dict(code="numeric_raw_requires_review", path="/results/0/quantity"),
]


def require(ok, reason):
    if not ok:
        raise ValueError("aps_transition_fields_" + reason)


def ordered_validation(graph, bundle):
    value = validate_extraction(parse_extraction(graph), bundle)
    for key in ("issues", "resolved_evidence"):
        value[key] = sorted(value[key], key=lambda x: json.dumps(x, sort_keys=True))
    return value


def scientific_graph(graph):
    value = deepcopy(graph)
    for group in GROUPS:
        for item in value[group]:
            item.pop("evidence")
    return value


def evidence_delta(before, after):
    """Reject value changes, removed/reordered old evidence and extra entities."""
    require(scientific_graph(before) == scientific_graph(after), "scientific_change")
    for group in GROUPS:
        for old, new in zip(before[group], after[group], strict=True):
            require(
                new["evidence"][: len(old["evidence"])] == old["evidence"], "old_evidence_changed"
            )


def original_witness(graph, bundle, scope, location):
    block_id, start, end = location
    matches = {
        digest({k: e[k] for k in ("block_id", "start_char", "end_char", "quote")}): e
        for group in GROUPS
        for item in graph[group]
        for e in item["evidence"]
        if (e["block_id"], e["start_char"], e["end_char"]) == location
    }
    require(len(matches) == 1, "unique_original_witness_required")
    source = next(iter(matches.values()))
    value = {k: source[k] for k in ("block_id", "start_char", "end_char", "quote")}
    value["quote_sha256"] = sha256(value["quote"].encode()).hexdigest()
    parent.witness(value, bundle, scope)
    require(block_id in graph["processed_block_ids"], "unprocessed_source")
    return value


def append_witness(graph, group, field, source, proofs):
    item = graph[group][0]
    value = {k: source[k] for k in ("block_id", "start_char", "end_char", "quote")}
    binding = dict(value, field=field)
    require(binding not in item["evidence"], "duplicate_binding")
    item["evidence"].append(binding)
    proofs.append(dict(path=f"/{group}/0{field}", source=deepcopy(source)))


def project(capsule, bundle, *, policy=POLICY):
    require(policy == POLICY, "unknown_policy")
    require(digest(capsule) == CAPSULE, "fixed_capsule_required")
    require(digest(bundle.model_dump()) == BUNDLE, "fixed_bundle_required")
    require(capsule["compiler"] == parent.compiler_identity(), "frozen_compiler_changed")
    snapshot = deepcopy(capsule)
    compilation = deepcopy(capsule["candidate_compilation"])
    rows = compilation["records"]
    require([r["result_id"] for r in rows] == [f"r{i}" for i in range(1, 12)], "denominator")
    projections = []
    for row in rows:
        rid = row["result_id"]
        if rid not in PENDING:
            require(row["status"] == "held" and row["holds"] == [parent.HOLD], "sample_hold")
            continue
        require(row["status"] == "eligible_for_source_audit" and not row["holds"], "pending_only")
        before = deepcopy(row["graph"])
        original_validation = ordered_validation(before, bundle)
        require(
            original_validation == capsule["native_validation"][rid], "prior_diagnostic_changed"
        )
        graph = row["graph"]
        proofs = []
        locations = {
            "growth": ("main:b00010", 0, 82),
            "measurement": ("main:b00017", 1032, 1126)
            if rid == "r11"
            else ("main:b00017", 672, 942),
            "procedure": ("main:b00011", 255, 357)
            if rid in {"r6", "r8", "r10"}
            else ("main:b00011", 0, 254),
            "definition": ("main:b00014", 526, 635)
            if rid in {"r6", "r8", "r10"}
            else ("main:b00019", 397, 554),
        }
        sources = {
            k: original_witness(before, bundle, capsule["original_paid_scope"], v)
            for k, v in locations.items()
        }
        sample, state, protocol, result = (graph[g][0] for g in GROUPS)
        require(sample["substrate_raw"] in sources["growth"]["quote"], "substrate_literal")
        require(protocol["details_raw"] in sources["procedure"]["quote"], "procedure_literal")
        require(
            state["pressure"]["basis_raw"] in sources["measurement"]["quote"], "pressure_literal"
        )
        require(
            result["definition"]["criterion_raw"] in sources["definition"]["quote"],
            "definition_literal",
        )
        # These are evidence bindings for existing assertions, not new values.
        # The label is a source-scoped paraphrase supported by the growth,
        # numbered sample/pressure passage, and retained experimental procedure.
        plan = [
            ("samples", "/target_kind", "growth"),
            ("samples", "/substrate_raw", "growth"),
            ("samples", "/label", "growth"),
            ("samples", "/label", "measurement"),
            ("samples", "/label", "procedure"),
            ("states", "/pressure/basis_raw", "measurement"),
            ("protocols", "/details_raw", "procedure"),
            ("results", "/definition/criterion_raw", "definition"),
            ("results", "/quantity_kind", "measurement"),
            ("results", "/quantity_kind", "definition"),
            ("results", "/state_id", "measurement"),
            ("results", "/protocol_id", "measurement"),
            ("results", "/protocol_id", "procedure"),
            ("results", "/origin", "measurement"),
            ("results", "/origin", "procedure"),
            ("results", "/source_role", "measurement"),
            ("results", "/source_role", "procedure"),
        ]
        if result["definition"]["criterion"] == "onset":
            plan.append(("results", "/definition/criterion", "definition"))
        else:
            require(result["definition"]["criterion"] == "unspecified", "offset_not_zero")
        if state["conditions"]:
            require(
                len(state["conditions"]) == 1 and state["conditions"][0]["kind"] == "pressure",
                "pressure_only",
            )
            plan.append(("states", "/conditions/0", "measurement"))
        for group, field, name in plan:
            append_witness(graph, group, field, sources[name], proofs)
        evidence_delta(before, graph)
        require(parse_extraction(graph).model_dump() == graph, "typed_graph_changed")
        validation = ordered_validation(graph, bundle)
        require(
            validation["valid"] is False and validation["issues"] == REMAINING,
            "remaining_obligations",
        )
        resolved = {
            (x["path"], x["block_id"], x["start_char"], x["end_char"])
            for x in validation["resolved_evidence"]
        }
        for proof in proofs:
            s = proof["source"]
            require(
                (proof["path"], s["block_id"], s["start_char"], s["end_char"]) in resolved,
                "unresolved_added_witness",
            )
        projections.append(
            dict(
                result_id=rid,
                parent_graph_sha256=digest(before),
                graph_sha256=digest(graph),
                added_field_witnesses=proofs,
                original_validation=original_validation,
                validation=validation,
            )
        )
    require(
        capsule == snapshot and rows[:4] == capsule["candidate_compilation"]["records"][:4],
        "original_or_holds_mutated",
    )
    return dict(
        schema=POLICY,
        parent_capsule_sha256=CAPSULE,
        bundle_sha256=BUNDLE,
        candidate_compilation=compilation,
        projections=projections,
        denominator=11,
        projected_records=7,
        retained_sample_holds=4,
        original_provider_facts_changed=False,
        scientific_fields_changed=False,
        native_numeric_parser_changed=False,
        incomplete_coverage_retained=True,
        native_numeric_proof_accepted=False,
        native_graphs_valid=0,
        original_paid_scope_sha256=digest(capsule["original_paid_scope"]),
        original_source_files=capsule["original_source_files"],
        module_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        installable=False,
        dispatch_authorized=False,
        native_intake_authorized=False,
        new_api_requests=0,
        scientific_acceptance=False,
        published=False,
    )


def derive(root):
    """Recheck actual retained source/paid artifacts for this new projection."""
    from .aps_transfer import read_local_manifest, _verify_file
    from .aps_ner_source import build_bundle
    from . import aps_candidate_repair as repair

    root = Path(root).resolve(strict=True)
    capsule = parent.checked(root, f"reports/transition-capsules/{CAPSULE}.json", CAPSULE)
    packet = parent.checked(root, capsule["parent_packet_path"], parent.PACKET)
    require(packet == capsule["original_packet"], "packet_changed")
    with sqlite3.connect(
        (root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        row = db.execute("SELECT doi,state,packet_path FROM papers WHERE ordinal=444").fetchone()
    require(
        row == (parent.DOI, "awaiting_source_review", str(root / capsule["parent_packet_path"])),
        "queue_changed",
    )
    captures = [
        e
        for e in read_local_manifest(root, packet["batch_id"])["entries"]
        if e["doi"] == parent.DOI
    ]
    require(len(captures) == 1, "capture_identity")
    capture = captures[0]
    require(
        capture["sha256"] == packet["bag_sha256"] and capture["capture_id"] == packet["capture_id"],
        "capture_changed",
    )
    _verify_file(
        root / capture["metadata_path"], capture["metadata_bytes"], capture["metadata_sha256"]
    )
    bundle = build_bundle(root, capture, packet["member"])
    original, output, scope = repair._sources(root / "ner/campaign", packet["attempts"][0], BUNDLE)
    require(
        original == capsule["original_candidates"]
        and scope == capsule["original_paid_scope"]
        and output["results"] == [p["original_fact"] for p in capsule["proposals"]],
        "original_paid_artifacts_changed",
    )
    folder = root / "ner/campaign/attempts" / packet["attempts"][0]["job_id"]
    for name, pin in capsule["original_source_files"].items():
        require(sha256((folder / name).read_bytes()).hexdigest() == pin, "paid_file_changed")
    return project(capsule, bundle)
