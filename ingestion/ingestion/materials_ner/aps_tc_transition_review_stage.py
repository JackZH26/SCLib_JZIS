"""Offline source-review staging; no review pointer, dispatch or acceptance."""

from collections import defaultdict
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from . import aps_tc_transition_capsule as parent
from . import aps_tc_transition_label as label
from . import quantities_v2, validation
from .contract import canonical, digest, parse_extraction

POLICY = "aps-transition-pending-source-stage/1"
CAPSULE = "88440a0a39b41d69e1ed616d8a4fc2075ddf458de4761ea2f07be2b55e2ea3e0"
FIELDS = "575c3c1c677aa63094433dec2264747aaa2044c81328c88de98601f825178c4c"
NUMERIC = "562b7b7e39d5e55beb45f0dd616fff13be492ec9deaac6f0252111210eeaecec"
BUNDLE = "c0bbc277889454f90d5150e0e68facc66243311838468c6aeb9eea0f2bc9a0e3"
HISTORY = "2072eb64e1064fb918706a3756f12c260d13ce2e2a9a4f4e7a59a83250821fa0"
PREFLIGHT = "84cf33bdb83010b8587ddafcc89d67c3d945f851910abdd74280e27a69367b62"
PRE_DISPATCH = {
    "377081fac552f51a93ae8c611e0e4b438bc0e9b51e944b25cf84dd6986cbfa9c",
    "cbc015db19931f40fbaedf9434c51d9712dfc63303a98490eb49576ceb3a3f1f",
}


def require(ok, reason):
    if not ok:
        raise ValueError("aps_transition_stage_" + reason)


def bounded(path):
    require(
        path.resolve(strict=True) == path and path.is_file() and path.stat().st_size <= 4 * 1024**2,
        "plain_bounded_file",
    )
    return path.read_bytes()


def core(graph):
    s, st, p, r = (graph[g][0] for g in ("samples", "states", "protocols", "results"))
    definition = r["definition"]
    return dict(
        material=s["formula_raw"],
        sample=s["label"],
        tc=r["quantity"],
        origin=r["origin"],
        criterion=definition,
        method=p["method"],
        method_class=p["method_class"],
        pressure=st["pressure"],
        conditions=st["conditions"],
        measurement_context_raw=p["details_raw"],
        protocol_parameters=p["parameters"],
        sample_form=s["target_kind"],
        substrate_raw=s.get("substrate_raw"),
        criterion_classification_status=(
            "reported_literal_without_mapped_enum"
            if definition["criterion"] == "unspecified" and definition["criterion_raw"]
            else "mapped_enum"
            if definition["criterion"] != "unspecified"
            else "no_criterion_literal"
        ),
    )


def scientific_key(case):
    """Conservative exact scientific-core equality, independent of IDs/policy.

    This is not a general equivalence theorem. Related questions with different
    cores remain separately recorded and do not inherit a paid verdict.
    """
    return digest(dict(doi=case["doi"], core_to_verify=case["core_to_verify"]))


def verify_parts(source, pieces):
    """Reconstruct every case's full context, rejecting holes and overlaps."""
    expected = {c["row_id"]: c for c in source["cases"]}
    require(len(expected) == len(source["cases"]), "duplicate_source_case")
    grouped = defaultdict(list)
    for piece in pieces:
        for compact in piece["cases"]:
            require(compact["row_id"] in expected, "foreign_case")
            expanded = {k: deepcopy(v) for k, v in compact.items() if k != "context_ids"}
            expanded["original_context"] = [piece["contexts"][i] for i in compact["context_ids"]]
            grouped[compact["row_id"]].append(expanded)
    require(set(grouped) == set(expected), "missing_case")
    for rid, original in expected.items():
        parts = grouped[rid]
        if len(parts) == 1 and "context_part" not in parts[0]:
            require(parts[0] == original, "unsplit_case_changed")
            continue
        require(
            [p.get("context_part") for p in parts]
            == [dict(index=i + 1, count=len(parts)) for i in range(len(parts))],
            "part_inventory",
        )
        base = {k: v for k, v in original.items() if k != "original_context"}
        require(
            all(
                {k: v for k, v in part.items() if k not in {"context_part", "original_context"}}
                == base
                for part in parts
            ),
            "part_science_changed",
        )
        fragments = [b for p in parts for b in p["original_context"]]
        cursor = 0
        for block in original["original_context"]:
            position = 0
            while position < len(block["text"]):
                require(cursor < len(fragments), "truncated_context")
                f = fragments[cursor]
                require(
                    f["original_block_sha256"] == digest(block)
                    and f["original_block"] == {k: v for k, v in block.items() if k != "text"},
                    "fragment_identity",
                )
                a, z = f["start_char"], f["end_char"]
                require(
                    type(a) is int
                    and type(z) is int
                    and a == position
                    and a < z <= len(block["text"])
                    and f["text"] == block["text"][a:z],
                    "fragment_gap_overlap_or_text",
                )
                position = z
                cursor += 1
        require(cursor == len(fragments), "extra_context")


def prepare_input(root, capsule, fields, numeric, bundle):
    require(
        digest(capsule) == CAPSULE
        and digest(fields) == FIELDS
        and digest(numeric) == NUMERIC
        and digest(bundle.model_dump()) == BUNDLE,
        "fixed_lineage",
    )
    from . import aps_ner_audit as audit, aps_review as review

    require(capsule["compiler"] == parent.compiler_identity(), "frozen_compiler_changed")
    packet = capsule["original_packet"]
    saved = root / "ner/campaign/bundles" / (BUNDLE + ".json")
    require(
        parent.checked(root, str(saved.relative_to(root)), BUNDLE) == bundle.model_dump(),
        "saved_bundle_changed",
    )
    records = fields["candidate_compilation"]["records"]
    require(
        [r["result_id"] for r in records] == [f"r{i}" for i in range(1, 12)]
        and records[:4] == capsule["candidate_compilation"]["records"][:4],
        "denominator_or_sample_holds",
    )
    proofs = {r["result_id"]: r for r in numeric["records"]}
    rows = []
    blocks = {b.id: b for b in bundle.blocks}
    for index, record in enumerate(records):
        graph, rid = record["graph"], record["result_id"]
        row = dict(
            row_id=digest(
                [packet["capture_id"], packet["member"]["sha256"], 0, rid, digest(record)]
            ),
            result_id=rid,
            doi=parent.DOI,
            window=0,
            status=record["status"],
            holds=deepcopy(record["holds"]),
            original_fact_sha256=record["source_result_sha256"],
            candidate_view_sha256=digest(record),
            original_packet_sha256=parent.PACKET,
            field_projection_sha256=FIELDS,
            numeric_compatibility_sha256=NUMERIC,
            bundle_sha256=BUNDLE,
            bundle_path=str(saved.relative_to(root)),
            member_path=packet["member"]["path"],
            member_sha256=packet["member"]["sha256"],
        )
        if index < 4:
            require(row["status"] == "held" and row["holds"] == [parent.HOLD], "retained_hold")
        else:
            require(
                row["status"] == "eligible_for_source_audit" and not row["holds"], "seven_pending"
            )
            typed = parse_extraction(graph)
            native = validation.validate_extraction(typed, bundle)
            for key in ("issues", "resolved_evidence"):
                native[key] = sorted(native[key], key=lambda x: json.dumps(x, sort_keys=True))
            proof = proofs[rid]
            require(
                native == proof["native_validation"]
                and native["valid"] is False
                and proof["compatibility_valid"] is False
                and proof["residual_obligations"] == [dict(code="incomplete_extraction", path="/")],
                "native_obligations_changed",
            )
            resolution = proof["explicit_resolution"]
            require(
                digest(resolution) == proof["explicit_resolution_sha256"]
                and resolution["graph_sha256"] == digest(graph)
                and resolution["result_id"] == rid
                and resolution["original_fact_sha256"] == record["source_result_sha256"]
                and resolution["original_paid_source_files"] == capsule["original_source_files"],
                "numeric_identity_changed",
            )
            q = typed.results[0].quantity
            witnesses = [
                dict(
                    block_id=e.block_id,
                    start_char=e.start_char,
                    end_char=e.end_char,
                    quote=e.quote,
                    quote_sha256=sha256(e.quote.encode()).hexdigest(),
                )
                for e in typed.results[0].evidence
                if e.field == "/quantity"
            ]
            for witness in witnesses:
                parent.witness(witness, bundle, capsule["original_paid_scope"])
            actual = label.bind(
                q,
                witnesses,
                quantities_v2.quantity_source_issues(
                    "tc", q, typed.results[0].evidence, "/quantity"
                ),
            )
            require(
                actual is not None
                and actual == resolution["numeric"]["retained_proof"]
                and resolution["numeric"]["original_quantity"] == q.model_dump(),
                "finite_numeric_proof_changed",
            )
            row.update(core=core(graph), evidence=review._anchors(graph, blocks))
        rows.append(row)
    sheet = dict(
        schema="aps-transition-pending-review-view/1",
        batch_id="transition:" + digest([parent.PACKET, FIELDS, NUMERIC]),
        rows=rows,
        sample_row_ids=[r["row_id"] for r in rows if r["status"] == "eligible_for_source_audit"],
        review_context_policy="aps-source-review-context/4",
        denominator=11,
        original_packet_sha256=parent.PACKET,
        ordinary_review_sheet=False,
    )
    require(len(sheet["sample_row_ids"]) == 7, "seven_review_rows")
    source = review._audit_input(root, sheet, digest(sheet))
    for case in source["cases"]:
        for block in case["original_context"]:
            require(
                block == blocks[block["id"]].model_dump()
                and any(
                    p["block_id"] == block["id"]
                    and p["start_char"] == 0
                    and p["end_char"] >= len(block["text"])
                    for p in capsule["original_paid_scope"]["passages"]
                ),
                "review_context_outside_paid_scope",
            )
    pieces = audit.chunks(source, policy=audit.ROW_POLICY)
    verify_parts(source, pieces)
    requests = []
    for piece in pieces:
        body = audit.request_body(piece, policy=audit.ROW_POLICY)
        size = len(canonical(body).encode())
        chars = sum(len(b["text"]) for b in piece["contexts"].values())
        require(
            size + 1024 <= 60000 and chars <= 25000 and len(piece["cases"]) <= 8, "request_bounds"
        )
        requests.append(
            dict(
                job_id=audit.job_id(source, piece, policy=audit.ROW_POLICY),
                chunk_sha256=digest(piece),
                request_sha256=digest(body),
                request_bytes=size,
                unique_source_chars=chars,
                chunk=piece,
                request=body,
            )
        )
    return sheet, source, requests


def historical(root, source, requests):
    """Scan current retained requests; never replay or dispatch an old job."""
    from . import aps_ner_audit as audit

    with sqlite3.connect(
        (root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        rows = [dict(r) for r in db.execute("SELECT * FROM attempts ORDER BY job_id")]
        require(not db.execute("SELECT * FROM campaign_hold").fetchall(), "campaign_hold")
    require(
        len(rows) == 3883
        and all(r["state"] == "settled" and type(r["assessed"]) is int for r in rows),
        "settled_history_required",
    )
    by_id = {r["job_id"]: r for r in rows}
    old = parent.checked(
        root, f"reports/phase500-acceptance-coverage/{PREFLIGHT}/history.json", HISTORY
    )
    baseline = old["imported_baseline_proofs"]
    require(
        {r["job_id"] for r in rows if r["job_id"].startswith("baseline:")}
        == {r["job_id"] for r in baseline}
        and len(baseline) == 3,
        "baseline_inventory",
    )
    for proof in baseline:
        require(digest(by_id[proof["job_id"]]) == proof["ledger_row_sha256"], "baseline_changed")
    jobs = {r["job_id"] for r in requests}
    bodies = {r["request_sha256"] for r in requests}
    require(
        len(jobs) == len(bodies) == len(requests) and not jobs.intersection(by_id),
        "repeated_request_identity",
    )
    with sqlite3.connect((root / "ner/pilot/budget.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
        pilot = db.execute("SELECT job_id FROM attempts").fetchall()
    require(len(pilot) == 1, "pilot_inventory")
    raw = bounded(root / "ner/pilot/attempts" / pilot[0][0] / "request.json")
    pilot_proof = next(p for p in baseline if p["raw_request_available"])
    require(
        sha256(raw).hexdigest() == pilot_proof["request_bytes_sha256"]
        and digest(json.loads(raw)) not in bodies,
        "pilot_request_changed_or_repeated",
    )
    folder = root / "ner/campaign/attempts"
    entries = sorted(folder.iterdir())
    require(
        {p.name for p in entries} == (set(by_id) - {p["job_id"] for p in baseline}) | PRE_DISPATCH
        and all(p.is_dir() and not p.is_symlink() for p in entries),
        "attempt_inventory_changed",
    )
    source_keys = {scientific_key(c): c["row_id"] for c in source["cases"]}
    require(len(source_keys) == 7, "duplicate_scientific_core")
    pins, same, related, diagnostics, extractions = [], [], [], [], []
    byte_count = len(raw)
    policies = {
        audit.LEGACY_POLICY,
        audit.POLICY,
        audit.ENUM_POLICY,
        audit.ROW_POLICY,
        audit.COVERAGE_POLICY,
        audit.COVERAGE_ENUM_POLICY,
    }
    for path in entries:
        raw = bounded(path / "request.json")
        body = json.loads(raw)
        byte_pin = sha256(raw).hexdigest()
        require(byte_pin not in bodies and digest(body) not in bodies, "repeated_request_bytes")
        byte_count += len(raw)
        if path.name in PRE_DISPATCH:
            require(
                set(p.name for p in path.iterdir()) == {"lock", "request.json"},
                "pre_dispatch_changed",
            )
            job, kind = None, "retained_pre_dispatch_only"
        else:
            raw_job = bounded(path / "job.json")
            job = json.loads(raw_job)
            kind = job.get("kind", "extraction")
        pin = dict(
            job_id=path.name,
            kind=kind,
            request_bytes_sha256=byte_pin,
            request_sha256=digest(body),
            request_bytes=len(raw),
            ledger_row_sha256=digest(by_id[path.name]) if path.name in by_id else None,
            job_sha256=sha256(raw_job).hexdigest() if job is not None else None,
        )
        pins.append(pin)
        if parent.DOI not in canonical(body):
            continue
        if kind == "extraction":
            require(
                path.name == "bad8ab0017d91d9c6458d5edfa73ebe008ba467a2a1bf611cf3bad6c108eee17",
                "unknown_target_extraction",
            )
            extractions.append(pin)
            continue
        require(kind in policies, "unknown_target_request_kind")
        text = body.get("input")
        require(isinstance(text, str) and text.find('{"cases":') >= 0, "target_request_shape")
        piece = json.loads(text[text.find('{"cases":') :])
        require(
            audit.request_body(piece, model=body["model"], policy=kind) == body
            and job["chunk_sha256"] == digest(piece)
            and job["job_id"] == path.name,
            "historical_target_serializer_changed",
        )
        require(
            json.loads(bounded(path / "dispatch-intent.json"))
            == dict(job_id=path.name, request_body_sha256=digest(body)),
            "target_dispatch_identity",
        )
        for c in piece["cases"]:
            if c["doi"] != parent.DOI:
                continue
            require(
                all(i in piece["contexts"] for i in c["context_ids"]), "historical_context_missing"
            )
            item = dict(
                job_id=path.name,
                row_id=c["row_id"],
                policy=kind,
                case_sha256=digest(c),
                scientific_core_sha256=scientific_key(c),
                context_ids=c["context_ids"],
            )
            if kind in {audit.COVERAGE_POLICY, audit.COVERAGE_ENUM_POLICY}:
                item["review_kind"] = c["core_to_verify"]["review_kind"]
                item["raw_candidate_sha256"] = digest(c["core_to_verify"].get("raw_candidate"))
                diagnostics.append(item)
            else:
                related.append(item)
                if scientific_key(c) in source_keys:
                    same.append(dict(item, pending_row_id=source_keys[scientific_key(c)]))
    return dict(
        ledger_sha256=digest(rows),
        ledger_rows=len(rows),
        settled_nanodollars=sum(r["assessed"] for r in rows),
        all_campaign_request_pins=pins,
        retained_request_files_checked=len(pins) + 1,
        request_bytes_checked=byte_count,
        current_baseline_ledger_matches_original_proof=True,
        retained_baseline_proof_sha256=HISTORY,
        imported_baseline_proofs=baseline,
        synthetic_probe_requests_not_retained=2,
        retained_pre_dispatch_requests=len(PRE_DISPATCH),
        related_original_extractions=extractions,
        related_coverage_diagnostic_parts=diagnostics,
        related_positive_source_audit_cases=related,
        same_scientific_core_matches=same,
        exact_request_matches=0,
        no_global_scientific_equivalence_claim=True,
        coverage_verdicts_not_reused_as_candidate_acceptance=True,
        dispatch_authorized=False,
    )


def derive(root):
    from .aps_transfer import read_local_manifest, _verify_file
    from .aps_ner_source import build_bundle
    from . import aps_candidate_repair as repair
    from . import aps_ner_audit as audit

    root = Path(root).resolve(strict=True)
    capsule = parent.checked(root, f"reports/transition-capsules/{CAPSULE}.json", CAPSULE)
    fields = parent.checked(root, f"reports/transition-field-projections/{FIELDS}.json", FIELDS)
    numeric = parent.checked(
        root, f"reports/transition-numeric-projections/{NUMERIC}.json", NUMERIC
    )
    packet = parent.checked(root, capsule["parent_packet_path"], parent.PACKET)
    require(packet == capsule["original_packet"], "parent_packet_changed")
    with sqlite3.connect(
        (root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        entry = db.execute("SELECT doi,state,packet_path FROM papers WHERE ordinal=444").fetchone()
    require(
        entry == (parent.DOI, "awaiting_source_review", str(root / capsule["parent_packet_path"])),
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
        "original_paid_inputs_changed",
    )
    directory = root / "ner/campaign/attempts" / packet["attempts"][0]["job_id"]
    for name, pin in capsule["original_source_files"].items():
        require(sha256(bounded(directory / name)).hexdigest() == pin, "paid_file_changed")
    sheet, source, requests = prepare_input(root, capsule, fields, numeric, bundle)
    history = historical(root, source, requests)
    return dict(
        schema=POLICY,
        parent_capsule_sha256=CAPSULE,
        field_projection_sha256=FIELDS,
        numeric_compatibility_sha256=NUMERIC,
        sheet=sheet,
        sheet_sha256=digest(sheet),
        source=source,
        source_sha256=digest(source),
        requests=requests,
        request_policy=audit.ROW_POLICY,
        history=history,
        denominator=11,
        pending_source_rows=7,
        retained_sample_holds=4,
        original_packet_changed=False,
        prior_review_or_verdict_changed=False,
        original_native_issues_retained=14,
        residual_coverage_obligations=7,
        source_only_input_verified=True,
        ordinary_packet=False,
        ordinary_review_sheet=False,
        installable=False,
        dispatch_authorized=False,
        execution_ready=False,
        native_intake_authorized=False,
        scientific_acceptance=False,
        published=False,
        new_api_requests=0,
        module_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
    )
