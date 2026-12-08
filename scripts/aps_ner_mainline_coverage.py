"""Offline, paper-scoped coverage questions with complete window obligations.

This component prepares and independently verifies existing coverage-policy
requests. It does not dispatch, reconcile, invent diagnostic verdicts or grant
scientific/public admission.
"""

from __future__ import annotations

from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re

POLICY = "responses_coverage_calibration/2"
PACKING = "aps-coverage-source-packing/1"
FIELDS = ("block_id", "block_sha256", "start_char", "end_char")


def encoded(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def pin(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError("aps_mainline_coverage_" + reason)


def diagnostic_cases(packet, packet_pin, sheet, bundle, windows):
    """Preserve raw facts, every window, and the original diagnostic meanings."""
    require(
        pin(packet) == packet_pin
        and packet["state"] == "awaiting_source_review"
        and packet["synthetic_only"] is False,
        "paper_packet_changed",
    )
    require(
        len(windows) == len(packet["attempts"]) == packet["total_windows"] > 0,
        "window_inventory",
    )
    require(
        not packet.get("offline_addition") and not packet.get("offline_repair"),
        "nonoriginal_packet_requires_separate_proof",
    )
    require(
        pin(bundle) == packet["bundle_sha256"]
        and len({b["id"] for b in bundle["blocks"]}) == len(bundle["blocks"]),
        "bundle_changed",
    )
    require(
        packet["parsed_block_chars"] == sum(len(b["text"]) for b in bundle["blocks"]),
        "parsed_character_count",
    )
    require(
        all(
            r["doi"] == packet["doi"] and r["packet_sha256"] == packet_pin
            for r in sheet["rows"]
        ),
        "foreign_sheet_row",
    )
    by_id = {b["id"]: b for b in bundle["blocks"]}
    cases, obligations, extraction_ids = [], [], []
    cursor = offset = 0
    for index, (attempt, window) in enumerate(
        zip(packet["attempts"], windows, strict=True)
    ):
        require(
            attempt["state"] == "candidates_for_source_review"
            and window["job_id"] == attempt["job_id"]
            and window["response_id"] == attempt["response_id"]
            and window["response_sha256"] == attempt["response_sha256"],
            "retained_window_identity",
        )
        context, anchors = [], {}
        passages = window["scope"]["passages"]
        require(
            passages
            and len(bundle["title"])
            + sum(p["end_char"] - p["start_char"] for p in passages)
            == packet["window_source_chars"][index]
            <= packet["input_window_policy"]["max_source_chars"]
            <= 25000,
            "window_character_bound",
        )
        for passage in passages:
            block = by_id[passage["block_id"]]
            start, end = passage["start_char"], passage["end_char"]
            require(
                cursor < len(bundle["blocks"])
                and bundle["blocks"][cursor]["id"] == block["id"]
                and type(start) is int
                and type(end) is int
                and start == offset
                and start < end <= len(block["text"]),
                "source_window_gap_or_overlap",
            )
            offset = end
            if end == len(block["text"]):
                cursor += 1
                offset = 0
            anchor = dict(
                block_id=block["id"],
                block_sha256=block["sha256"],
                start_char=start,
                end_char=end,
            )
            anchors[pin(anchor)] = anchor
            context.append(
                {
                    **anchor,
                    "locator": block["locator"],
                    "text": block["text"][start:end],
                }
            )
        output = window["output"]
        require(isinstance(output.get("results"), list), "retained_results_invalid")
        base = dict(
            doi=packet["doi"],
            original_context=context,
            anchors=anchors,
            extraction_job_id=attempt["job_id"],
            source_response_sha256=window["response_sha256"],
        )
        before = len(cases)
        if not output["results"]:
            cases.append(
                dict(
                    **base,
                    row_id=pin([packet_pin, index, "no_target"]),
                    core_to_verify=dict(
                        review_kind="no_target_window",
                        claim="No primary explicitly numerical measured superconducting Tc in this text window.",
                    ),
                )
            )
        for row in sheet["rows"]:
            if row["window"] != index or row["status"] != "held":
                continue
            require(
                re.fullmatch(r"r[1-9][0-9]*", row["result_id"]) is not None,
                "held_result_identity",
            )
            fact_index = int(row["result_id"][1:]) - 1
            require(fact_index < len(output["results"]), "held_result_missing")
            fact = output["results"][fact_index]
            require(pin(fact) == row["source_result_sha256"], "held_fact_changed")
            cases.append(
                dict(
                    **base,
                    row_id=row["row_id"],
                    core_to_verify=dict(
                        review_kind="held_candidate", raw_candidate=fact
                    ),
                )
            )
        obligations.append(
            dict(
                window=index,
                extraction_job_id=attempt["job_id"],
                source_chars=packet["window_source_chars"][index],
                source_scope_sha256=pin(window["scope"]),
                source_response_sha256=window["response_sha256"],
                diagnostic_case_ids=[c["row_id"] for c in cases[before:]],
                status="diagnostic_review_pending"
                if len(cases) > before
                else "no_diagnostic_case_from_existing_extractor_dispositions",
                full_paper_recall_measured=False,
            )
        )
        extraction_ids.append(window["response_id"])
    require(cursor == len(bundle["blocks"]) and offset == 0, "trailing_source_missing")
    require(
        len({c["row_id"] for c in cases}) == len(cases), "duplicate_diagnostic_case"
    )
    return cases, obligations, extraction_ids


def verify_packing(source, pieces, request_body):
    """Rebuild every expected source range for each case, including split parts."""
    expected = {c["row_id"]: c for c in source["cases"]}
    require(len(expected) == len(source["cases"]), "duplicate_source_case")
    actual, parts, request_pins = defaultdict(list), defaultdict(list), []
    for chunk in pieces:
        ids = [c["row_id"] for c in chunk["cases"]]
        require(
            1 <= len(ids) <= 8
            and len(ids) == len(set(ids))
            and set(ids) <= set(expected),
            "chunk_case_inventory",
        )
        used = {identity for c in chunk["cases"] for identity in c["context_ids"]}
        require(
            used == set(chunk["contexts"])
            and all(pin(v) == k for k, v in chunk["contexts"].items()),
            "context_identity",
        )
        body = request_body(chunk)
        require(
            len(encoded(body)) + 1024 <= 60000
            and sum(len(b["text"]) for b in chunk["contexts"].values()) <= 25000
            and body["max_output_tokens"] == 12000
            and body["store"] is False,
            "request_bound",
        )
        request_pins.append(pin(body))
        for compact in chunk["cases"]:
            case = expected[compact["row_id"]]
            require(
                {
                    k: v
                    for k, v in compact.items()
                    if k not in {"context_ids", "anchors", "context_part"}
                }
                == {
                    k: v
                    for k, v in case.items()
                    if k not in {"original_context", "anchors"}
                },
                "scientific_claim_changed",
            )
            blocks = [chunk["contexts"][i] for i in compact["context_ids"]]
            require(
                compact["anchors"]
                == {
                    pin({k: b[k] for k in FIELDS}): {k: b[k] for k in FIELDS}
                    for b in blocks
                },
                "fragment_anchors_changed",
            )
            actual[case["row_id"]].extend(blocks)
            parts[case["row_id"]].append(
                compact.get("context_part", dict(index=1, count=1))
            )
    require(
        set(actual) == set(expected) and len(request_pins) == len(set(request_pins)),
        "missing_case_or_duplicate_request",
    )
    for identity, case in expected.items():
        require(
            parts[identity]
            == [
                dict(index=i + 1, count=len(parts[identity]))
                for i in range(len(parts[identity]))
            ],
            "part_denominator_changed",
        )
        cursor, offset = 0, 0
        for fragment in actual[identity]:
            require(cursor < len(case["original_context"]), "extra_source_fragment")
            original = case["original_context"][cursor]
            start, end = fragment["start_char"], fragment["end_char"]
            require(
                all(
                    fragment[k] == original[k]
                    for k in ("block_id", "block_sha256", "locator")
                )
                and start == original["start_char"] + offset
                and start < end <= original["end_char"]
                and fragment["text"]
                == original["text"][offset : end - original["start_char"]],
                "packed_source_gap_overlap_or_change",
            )
            offset = end - original["start_char"]
            if end == original["end_char"]:
                cursor += 1
                offset = 0
        require(
            cursor == len(case["original_context"]) and offset == 0,
            "packed_trailing_source_missing",
        )
    return dict(
        cases=len(expected),
        chunks=len(pieces),
        parts=sum(map(len, parts.values())),
        request_sha256=request_pins,
        every_original_case_range_reconstructed=True,
        diagnostic_verdicts_produced=False,
    )


def packed(source):
    from ingestion.materials_ner import aps_ner_audit as audit

    try:
        pieces = audit.chunks(source, policy=POLICY)
    except ValueError as error:
        if str(error) != "aps_packing_candidate_core_needs_review":
            raise
        return [], dict(
            cases=len(source["cases"]),
            chunks=0,
            preparation_held=True,
            reason="original_complete_candidate_cannot_fit_fixed_request_bound",
            unprepared_case_ids=[c["row_id"] for c in source["cases"]],
            every_original_case_range_reconstructed=False,
            diagnostic_verdicts_produced=False,
        )
    return pieces, verify_packing(
        source, pieces, lambda c: audit.request_body(c, policy=POLICY)
    )


def native_held_rows(packet, compilations):
    require(
        len(compilations) == len(packet["attempts"]), "compilation_window_inventory"
    )
    records = []
    for index, (attempt, compilation) in enumerate(
        zip(packet["attempts"], compilations, strict=True)
    ):
        require(
            pin(compilation) == attempt["candidates_sha256"]
            and all(
                r["status"] in {"held", "eligible_for_source_audit"}
                for r in compilation["records"]
            ),
            "compilation_changed",
        )
        records.extend((index, r) for r in compilation["records"])
    if any(record["status"] == "eligible_for_source_audit" for _, record in records):
        return None
    packet_pin = pin(packet)
    return [
        dict(
            doi=packet["doi"],
            packet_sha256=packet_pin,
            window=index,
            status="held",
            row_id=pin(
                [
                    packet["capture_id"],
                    packet["member"]["sha256"],
                    index,
                    r["result_id"],
                    pin(r),
                ]
            ),
            result_id=r["result_id"],
            source_result_sha256=r["source_result_sha256"],
            holds=r["holds"],
        )
        for index, r in records
    ]


def prepare(root, review_path):
    from ingestion.materials_ner import (
        aps_ner_audit as audit,
        aps_coverage_calibration as coverage,
    )
    from ingestion.materials_ner.aps_control import read_object
    from ingestion.materials_ner.aps_capacity import capacity_write
    from aps_ner_continuation import replay_paid
    import aps_ner_mainline_review as scope_module

    root = Path(root)
    report = read_object(review_path)
    scope = scope_module.read_file(root, report["mainline_scope_ref"])
    with scope_module.installed(root, scope) as review:
        sheet = read_object(Path(report["sheet_path"]))
        require(pin(sheet) == report["sheet_sha256"], "frozen_sheet_changed")
        replay = review._sheet(
            root,
            scope["batch_id"],
            {scope["selected_doi"]: scope["selected_packet_sha256"]},
            sheet["coverage"],
            None,
            4,
        )
        require(replay == sheet, "source_sheet_changed")
    selected = next(m for m in scope["members"] if m["doi"] == scope["selected_doi"])
    packet = scope_module.read_file(root, selected["packet_ref"])
    replay_paid(root, packet)
    bundle = read_object(
        root / "ner/campaign/bundles" / (packet["bundle_sha256"] + ".json")
    )
    windows = []
    for attempt in packet["attempts"]:
        directory = root / "ner/campaign/attempts" / attempt["job_id"]
        raw, http = audit.retained_return(
            directory, read_object(directory / "request.json")
        )
        windows.append(
            dict(
                job_id=attempt["job_id"],
                response_id=raw["id"],
                response_sha256=http["response_sha256"],
                output=coverage.provider_output(raw),
                scope=read_object(directory / "scope.json"),
            )
        )
    cases, obligations, ids = diagnostic_cases(
        packet, selected["packet_sha256"], sheet, bundle, windows
    )
    binding = dict(batch_id=sheet["batch_id"], sheet_sha256=pin(sheet))
    source = dict(
        schema="aps-coverage-calibration-input/2",
        batch_id="coverage:" + pin([binding]),
        source_reviews=[binding],
        cases=cases,
        excluded_nonprimary=[],
        extraction_response_ids=ids,
        packing_policy=PACKING,
        mainline_paper_scope_ref=report["mainline_scope_ref"],
        window_obligations=obligations,
    )
    pieces, proof = packed(source)
    requests = [
        dict(
            job_id=audit.job_id(source, c, policy=POLICY),
            chunk_sha256=pin(c),
            chunk=c,
            request=audit.request_body(c, policy=POLICY),
            request_sha256=pin(audit.request_body(c, policy=POLICY)),
        )
        for c in pieces
    ]
    result = dict(
        schema="aps-mainline-coverage-preparation/1",
        doi=scope["selected_doi"],
        review_ref=scope_module.reference(root, review_path),
        source=source,
        source_sha256=pin(source),
        requests=requests,
        packing_proof=proof,
        source_window_count=packet["total_windows"],
        eligible_candidates=report["eligible"],
        no_target_cases=sum(
            c["core_to_verify"]["review_kind"] == "no_target_window" for c in cases
        ),
        held_candidate_cases=sum(
            c["core_to_verify"]["review_kind"] == "held_candidate" for c in cases
        ),
        coverage_review_complete=False,
        full_paper_recall_measured=False,
        scientific_acceptance=False,
        published=False,
        new_api_requests=0,
        dispatch_authorized=False,
        paid_history_dedup_complete=False,
    )
    folder = root / "reports/mainline-coverage-preparations" / pin(result)
    capacity_write(root, folder / "preparation.json", encoded(result))
    return dict(
        state="coverage_preparation_held"
        if proof.get("preparation_held")
        else "coverage_prepared",
        path=str(folder / "preparation.json"),
        sha256=pin(result),
        doi=scope["selected_doi"],
        cases=len(cases),
        requests=len(requests),
        coverage_review_complete=False,
        new_api_requests=0,
    )


def prepare_ner(root, row, cohort_ref):
    """Fast diagnostic-only view for packets with no eligible candidates.

    Held/native facts are never promoted. Any eligible candidate explicitly
    requires the original source-review reader instead. Integrity failures do
    not fall back to another path.
    """
    from ingestion.materials_ner import (
        aps_ner as ner,
        aps_ner_audit as audit,
        aps_coverage_calibration as coverage,
    )
    from ingestion.materials_ner.aps_transfer import verify_local_batch
    from ingestion.materials_ner.aps_ner_source import build_bundle
    from ingestion.materials_ner.aps_capacity import capacity_write
    from aps_ner_continuation import read, replay_paid, rows, verify_scope
    import aps_ner_mainline_review as refs

    root = Path(root)
    cohort = refs.read_file(root, cohort_ref)
    plan = refs.read_file(root, cohort["plan_ref"])
    selected_rows = verify_scope(plan, rows(root))
    require(
        [(m["ordinal"], m["doi"], m["state"]) for m in cohort["members"]]
        == [(r["ordinal"], r["doi"], r["state"]) for r in selected_rows],
        "cohort_queue_changed",
    )
    members = [m for m in cohort["members"] if m["ordinal"] == row["ordinal"]]
    require(
        len(members) == 1
        and members[0]["doi"].lower() == row["doi"].lower()
        and members[0]["state"] == row["state"] == "awaiting_source_review",
        "cohort_member_changed",
    )
    member = members[0]
    complete = refs.read_file(root, member["complete_ref"])
    require(
        complete["ordinal"] == row["ordinal"]
        and complete["doi"].lower() == row["doi"].lower()
        and complete["state"] == row["state"],
        "completion_changed",
    )
    result_packet = refs.read_file(
        root,
        dict(
            path=str(Path(complete["packet"]["path"]).relative_to(root)),
            sha256=complete["packet"]["sha256"],
        ),
    )
    packet_path = Path(row["packet_path"])
    packet = refs.read_file(root, member["packet_ref"])
    packet_pin = pin(packet)
    require(
        result_packet == {**packet, "receipt_path": str(packet_path)}
        and packet_path.name == "packet-" + packet_pin + ".json"
        and packet["doi"].lower() == row["doi"].lower()
        and packet["batch_id"] == row["batch_id"],
        "packet_lineage_changed",
    )
    require(
        packet["state"] == "awaiting_source_review"
        and packet["synthetic_only"] is False
        and packet["total_windows"] == len(packet["attempts"]) > 0,
        "incomplete_native_packet",
    )
    compilations = [
        read(root / "ner/campaign/attempts" / attempt["job_id"] / "candidates.json")
        for attempt in packet["attempts"]
    ]
    sheet_rows = native_held_rows(packet, compilations)
    if sheet_rows is None:
        return dict(
            state="requires_original_review_sheet",
            doi=row["doi"],
            new_api_requests=0,
            dispatch_authorized=False,
        )
    manifest = verify_local_batch(root, row["batch_id"], row["doi"])
    require(
        pin(manifest) == cohort["capture_manifests"][row["batch_id"]],
        "cohort_capture_changed",
    )
    entries = [e for e in manifest["entries"] if e["doi"].lower() == row["doi"].lower()]
    require(len(entries) == 1, "capture_identity")
    entry = entries[0]
    require(
        packet["capture_id"] == entry["capture_id"]
        and packet["bag_sha256"] == entry["sha256"]
        and packet["member"] in entry["members"],
        "capture_changed",
    )
    ner.authorize_paper(root, entry, None)
    bundle = build_bundle(root, entry, packet["member"]).model_dump()
    require(
        pin(bundle) == packet["bundle_sha256"]
        and read(root / "ner/campaign/bundles" / (packet["bundle_sha256"] + ".json"))
        == bundle,
        "original_bundle_changed",
    )
    replay_paid(root, packet)
    view = dict(
        schema="aps-mainline-ner-diagnostic-view/1",
        doi=packet["doi"],
        packet_sha256=packet_pin,
        cohort_ref=cohort_ref,
        rows=sheet_rows,
        source_review_complete=False,
        scientific_acceptance=False,
        published=False,
    )
    windows = []
    for attempt in packet["attempts"]:
        directory = root / "ner/campaign/attempts" / attempt["job_id"]
        raw, http = audit.retained_return(directory, read(directory / "request.json"))
        windows.append(
            dict(
                job_id=attempt["job_id"],
                response_id=raw["id"],
                response_sha256=http["response_sha256"],
                output=coverage.provider_output(raw),
                scope=read(directory / "scope.json"),
            )
        )
    for index, window in enumerate(windows):
        require(
            [r["result_id"] for r in sheet_rows if r["window"] == index]
            == [f"r{i + 1}" for i in range(len(window["output"]["results"]))],
            "native_disposition_inventory",
        )
    cases, obligations, ids = diagnostic_cases(
        packet, packet_pin, view, bundle, windows
    )
    binding = dict(batch_id=row["batch_id"], ner_diagnostic_view_sha256=pin(view))
    source = dict(
        schema="aps-coverage-calibration-input/2",
        batch_id="coverage:" + pin([binding]),
        source_reviews=[],
        ner_disposition_views=[binding],
        cases=cases,
        excluded_nonprimary=[],
        extraction_response_ids=ids,
        packing_policy=PACKING,
        mainline_cohort_ref=cohort_ref,
        window_obligations=obligations,
    )
    pieces, proof = packed(source)
    requests = [
        dict(
            job_id=audit.job_id(source, c, policy=POLICY),
            chunk_sha256=pin(c),
            chunk=c,
            request=audit.request_body(c, policy=POLICY),
            request_sha256=pin(audit.request_body(c, policy=POLICY)),
        )
        for c in pieces
    ]
    result = dict(
        schema="aps-mainline-coverage-preparation/1",
        doi=packet["doi"],
        ner_diagnostic_view=view,
        source=source,
        source_sha256=pin(source),
        requests=requests,
        packing_proof=proof,
        source_window_count=packet["total_windows"],
        eligible_candidates=0,
        no_target_cases=sum(
            c["core_to_verify"]["review_kind"] == "no_target_window" for c in cases
        ),
        held_candidate_cases=sum(
            c["core_to_verify"]["review_kind"] == "held_candidate" for c in cases
        ),
        coverage_review_complete=False,
        full_paper_recall_measured=False,
        scientific_acceptance=False,
        published=False,
        new_api_requests=0,
        dispatch_authorized=False,
        paid_history_dedup_complete=False,
    )
    folder = root / "reports/mainline-coverage-preparations" / pin(result)
    capacity_write(root, folder / "preparation.json", encoded(result))
    return dict(
        state="coverage_preparation_held"
        if proof.get("preparation_held")
        else "coverage_prepared_from_verified_native_dispositions",
        path=str(folder / "preparation.json"),
        sha256=pin(result),
        doi=packet["doi"],
        cases=len(cases),
        requests=len(requests),
        coverage_review_complete=False,
        new_api_requests=0,
    )


def prepare_cohort(root, plan_path, *, recovery_ref=None):
    from aps_ner_continuation import read, rows, verify_scope
    from ingestion.materials_ner.aps_transfer import read_local_manifest
    from ingestion.materials_ner.aps_capacity import capacity_write
    import aps_ner_mainline_review as refs

    plan = read(plan_path)
    selected = verify_scope(plan, rows(root))
    folder = root / "state/campaign/continuations" / pin(plan)
    recovered = None
    if recovery_ref is None:
        require(read(folder / "status.json")["state"] == "completed_extraction_slice", "cohort_not_complete")
    else:
        import aps_ner_continuation as continuation
        from aps_ner_continuation_recovery import validate as validate_recovery

        recovered = validate_recovery(root, recovery_ref, continuation)
        require(refs.reference(root, plan_path)["sha256"] == recovered["original_plan_sha256"], "recovery_plan")
    members = []
    for row in selected:
        require(
            row["state"] in {"awaiting_source_review", "deferred_exception"},
            "unsupported_cohort_paper_state",
        )
        path = folder / "papers" / f"{row['ordinal']}-complete.json"
        if recovered is not None:
            path = root / recovered["member_origins"][row["ordinal"]]["complete_ref"]["path"]
        complete = read(path)
        require(
            complete["ordinal"] == row["ordinal"]
            and complete["doi"] == row["doi"]
            and complete["state"] == row["state"],
            "cohort_completion_changed",
        )
        members.append(
            dict(
                ordinal=row["ordinal"],
                doi=row["doi"],
                state=row["state"],
                batch_id=row["batch_id"],
                complete_ref=refs.reference(root, path),
                packet_ref=refs.reference(root, Path(row["packet_path"]))
                if row["state"] == "awaiting_source_review"
                else None,
                exception_task=complete["exception_task"],
            )
        )
    manifests = {
        batch: read_local_manifest(root, batch)
        for batch in sorted({r["batch_id"] for r in selected})
    }
    require(
        all(
            {r["doi"].lower() for r in selected if r["batch_id"] == batch}
            == {e["doi"].lower() for e in manifest["entries"]}
            for batch, manifest in manifests.items()
        ),
        "partial_capture_cohort",
    )
    result = dict(
        schema="aps-mainline-coverage-cohort/1",
        plan_ref=refs.reference(root, plan_path),
        members=members,
        paper_denominator=len(selected),
        capture_manifests={b: pin(m) for b, m in manifests.items()},
        scientific_acceptance=False,
        published=False,
    )
    if recovered is not None:
        result["continuation_recovery_ref"] = dict(recovery_ref)
    path = root / "reports/mainline-coverage-cohorts" / (pin(result) + ".json")
    capacity_write(root, path, encoded(result))
    return refs.reference(root, path)
