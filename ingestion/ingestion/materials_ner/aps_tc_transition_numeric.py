"""Explicit source-bound numeric compatibility for a fixed pending projection.

The unchanged native validator remains authoritative and its complete result is
retained. A separate, named resolution accounts for its one finite lexical
rejection. Neither document completeness nor scientific admission is conferred.
"""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from . import aps_tc_transition_capsule as parent
from . import aps_tc_transition_label as label
from . import quantities_v2, validation
from .contract import digest, parse_extraction
from .sources import verify_bundle

POLICY = "aps-transition-source-bound-numeric-compatibility/1"
CAPSULE = "88440a0a39b41d69e1ed616d8a4fc2075ddf458de4761ea2f07be2b55e2ea3e0"
FIELDS = "575c3c1c677aa63094433dec2264747aaa2044c81328c88de98601f825178c4c"
BUNDLE = "c0bbc277889454f90d5150e0e68facc66243311838468c6aeb9eea0f2bc9a0e3"
NUMERIC_ISSUE = dict(code="numeric_raw_requires_review", path="/results/0/quantity")
COVERAGE_ISSUE = dict(code="incomplete_extraction", path="/")


def require(ok, reason):
    if not ok:
        raise ValueError("aps_transition_numeric_" + reason)


def source_bound_quantity(quantity, evidence, bundle, scope, retained_proof):
    """Verify a literal proof against original source and actual field evidence."""
    verify_bundle(bundle)
    original = quantity.model_dump()
    witnesses = []
    for e in evidence:
        if e.field != "/quantity":
            continue
        w = dict(
            block_id=e.block_id,
            start_char=e.start_char,
            end_char=e.end_char,
            quote=e.quote,
            quote_sha256=sha256(e.quote.encode()).hexdigest(),
        )
        parent.witness(w, bundle, scope)
        witnesses.append(w)
    issues = quantities_v2.quantity_source_issues("tc", quantity, evidence, "/quantity")
    require(issues == ["numeric_raw_requires_review"], "exact_original_lexical_issue_required")
    rebuilt = label.bind(quantity, witnesses, issues)
    require(rebuilt is not None and rebuilt == retained_proof, "retained_proof_not_reproduced")
    for witness in rebuilt["witnesses"]:
        parent.witness(witness, bundle, scope)
    normalized = quantities_v2.normalize("tc", quantity)
    require(quantity.model_dump() == original, "original_quantity_changed")
    return dict(
        schema="aps-transition-numeric-field-resolution/1",
        original_quantity=original,
        original_quantity_sha256=digest(original),
        original_source_issue=issues,
        retained_proof=deepcopy(rebuilt),
        retained_proof_sha256=digest(rebuilt),
        normalized=normalized,
        source_scope_sha256=digest(scope),
        bundle_sha256=digest(bundle.model_dump()),
        scientific_acceptance=False,
    )


def ordered_native(graph, bundle):
    value = validation.validate_extraction(parse_extraction(graph), bundle)
    for key in ("issues", "resolved_evidence"):
        value[key] = sorted(value[key], key=lambda x: json.dumps(x, sort_keys=True))
    return value


def project(capsule, fields, bundle, *, policy=POLICY):
    require(policy == POLICY, "unknown_policy")
    require(digest(capsule) == CAPSULE and digest(fields) == FIELDS, "fixed_lineage_required")
    require(
        digest(bundle.model_dump()) == BUNDLE and bundle.work_id == "aps:" + parent.DOI,
        "fixed_source_required",
    )
    require(capsule["compiler"] == parent.compiler_identity(), "frozen_compiler_changed")
    original = deepcopy((capsule, fields, bundle.model_dump()))
    function_before = validation.validate_extraction
    snapshots = {
        name: sha256((Path(parent.__file__).parent / name).read_bytes()).hexdigest()
        for name in (
            "validation.py",
            "quantities.py",
            "quantities_v2.py",
            "aps_tc_transition_label.py",
        )
    }
    records = fields["candidate_compilation"]["records"]
    require(
        [r["result_id"] for r in records] == [f"r{i}" for i in range(1, 12)],
        "all_eleven_rows_required",
    )
    require(records[:4] == capsule["candidate_compilation"]["records"][:4], "sample_holds_changed")
    for row in records[:4]:
        require(
            row["status"] == "held" and row["holds"] == [parent.HOLD], "four_sample_holds_required"
        )
    prior = {r["result_id"]: r for r in fields["projections"]}
    facts = {r["result_id"]: r for r in capsule["proposals"]}
    resolutions = []
    for row in records[4:]:
        rid = row["result_id"]
        graph = row["graph"]
        require(
            row["status"] == "eligible_for_source_audit" and row["holds"] == [],
            "pending_row_required",
        )
        require(
            digest(graph) == prior[rid]["graph_sha256"]
            and row["source_result_sha256"] == facts[rid]["original_fact_sha256"],
            "row_fact_identity_changed",
        )
        parsed = parse_extraction(graph)
        require(
            len(parsed.results) == 1
            and parsed.results[0].id == rid
            and parsed.results[0].quantity_kind == "tc",
            "exact_result_path_required",
        )
        result = parsed.results[0]
        native = ordered_native(graph, bundle)
        require(
            native == prior[rid]["validation"]
            and native["issues"] == [COVERAGE_ISSUE, NUMERIC_ISSUE]
            and native["valid"] is False,
            "original_native_diagnostic_changed",
        )
        finite = source_bound_quantity(
            result.quantity,
            result.evidence,
            bundle,
            capsule["original_paid_scope"],
            facts[rid]["label_proof"],
        )
        require(
            finite["normalized"] == native["normalized"]["/results/0/quantity"],
            "native_normalization_changed",
        )
        # Accounting is separate: no mutation, filtering or replacement of the
        # native result. The exact resolved issue and proof remain inspectable.
        resolution = dict(
            result_id=rid,
            path="/results/0/quantity",
            graph_sha256=digest(graph),
            original_fact_sha256=row["source_result_sha256"],
            parent_capsule_sha256=CAPSULE,
            field_projection_sha256=FIELDS,
            original_paid_source_files=deepcopy(capsule["original_source_files"]),
            numeric=finite,
            resolved_issue=deepcopy(NUMERIC_ISSUE),
        )
        resolutions.append(
            dict(
                result_id=rid,
                native_validation=deepcopy(native),
                explicit_resolution=resolution,
                explicit_resolution_sha256=digest(resolution),
                residual_obligations=[deepcopy(COVERAGE_ISSUE)],
                compatibility_valid=False,
                source_bound_numeric_compatible=True,
                document_complete=False,
                source_audit_accepted=False,
                scientific_acceptance=False,
                native_intake_authorized=False,
            )
        )
    require(
        (capsule, fields, bundle.model_dump()) == original
        and validation.validate_extraction is function_before,
        "originals_or_validator_mutated",
    )
    require(
        snapshots
        == {
            name: sha256((Path(parent.__file__).parent / name).read_bytes()).hexdigest()
            for name in snapshots
        },
        "original_validator_source_changed",
    )
    return dict(
        schema=POLICY,
        parent_capsule_sha256=CAPSULE,
        field_projection_sha256=FIELDS,
        bundle_sha256=BUNDLE,
        unchanged_validator_sources=snapshots,
        module_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        denominator=11,
        pending_records=7,
        retained_sample_holds=4,
        records=resolutions,
        numeric_resolutions=7,
        original_native_issue_count=14,
        explicitly_accounted_numeric_issues=7,
        residual_coverage_obligations=7,
        original_native_valid_count=0,
        compatibility_valid_count=0,
        unchanged_graphs_sha256=digest(fields["candidate_compilation"]),
        ordinary_packet=False,
        installable=False,
        dispatch_authorized=False,
        native_intake_authorized=False,
        global_parser_changed=False,
        scientific_acceptance=False,
        published=False,
        new_api_requests=0,
    )


def derive(root):
    """Verify the current original inputs for this explicit compatibility check."""
    from .aps_transfer import read_local_manifest, _verify_file
    from .aps_ner_source import build_bundle
    from . import aps_candidate_repair as repair

    root = Path(root).resolve(strict=True)
    capsule = parent.checked(root, f"reports/transition-capsules/{CAPSULE}.json", CAPSULE)
    fields = parent.checked(root, f"reports/transition-field-projections/{FIELDS}.json", FIELDS)
    packet = parent.checked(root, capsule["parent_packet_path"], parent.PACKET)
    require(
        packet == capsule["original_packet"]
        and fields["original_source_files"] == capsule["original_source_files"],
        "source_lineage_changed",
    )
    with sqlite3.connect(
        (root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        row = db.execute("SELECT doi,state,packet_path FROM papers WHERE ordinal=444").fetchone()
    require(
        row == (parent.DOI, "awaiting_source_review", str(root / capsule["parent_packet_path"])),
        "queue_changed",
    )
    entries = [
        e
        for e in read_local_manifest(root, packet["batch_id"])["entries"]
        if e["doi"] == parent.DOI
    ]
    require(len(entries) == 1, "capture_identity")
    capture = entries[0]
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
    return project(capsule, fields, bundle)
