"""Trace retained audit concerns through provider facts and the unchanged graph.

This diagnostic performs no repair, model request, scientific re-vote or release.
Only message/output_text is parsed; provider reasoning content is never emitted.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

RELEASE = "ce799db48b3c3964458bb3bbd60ca1f04d469d953b6cd4b1b2711ab664ec0545"
PLAN = "e7f91cc5408fba08b38439853ac525d5d376f6941bbf783d6790a42ae0a65bd4"
PARTIAL = "e6b950d40dcb0d351d5e6b25fce58f06afe47fa563952d67500f90ecff9fb6eb"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_quality_trace_" + reason)


def trace(root):
    from ingestion.materials_ner import aps_ner, core_tc
    from ingestion.materials_ner.aps_control import read_object
    from ingestion.materials_ner.contract import digest
    from ingestion.materials_ner.sources import Bundle

    root = Path(root)
    release = Path(core_tc.__file__).resolve().parents[4]
    require(release.name == RELEASE, "wrong_frozen_runtime")
    require(
        hashlib.sha256((release / "manifest.json").read_bytes()).hexdigest() == RELEASE,
        "manifest_changed",
    )
    plan_path = root / "reports" / ("aps-cohort500-recovery-plan-" + PLAN + ".json")
    plan = read_object(plan_path)
    require(digest(plan) == PLAN, "recovery_plan_changed")
    partial_path = root / "reports" / ("aps-partial-audit-preview-" + PARTIAL + ".json")
    require(
        hashlib.sha256(partial_path.read_bytes()).hexdigest() == PARTIAL,
        "partial_proof_changed",
    )
    partial = read_object(partial_path)
    selected = []
    for item in plan["completed_audits"]:
        pointer = item["pointer"]
        report = read_object(Path(pointer["report_path"]))
        require(digest(report) == pointer["report_sha256"], "audit_report_changed")
        if "decision_sha256" not in report:
            continue
        folder = root / "reviews" / report["batch_id"] / report["sheet_sha256"]
        sheet = read_object(folder / "sheet.json")
        decision = read_object(
            folder / ("decision-" + report["decision_sha256"] + ".json")
        )
        require(
            digest(sheet) == report["sheet_sha256"]
            and digest(decision) == report["decision_sha256"],
            "frozen_review_changed",
        )
        selected.extend(
            (sheet, row, True)
            for row in decision["records"]
            if row["verdict"] != "correct"
        )
    folder = root / "reviews" / partial["batch_id"] / partial["sheet_sha256"]
    sheet = read_object(folder / "sheet.json")
    require(digest(sheet) == partial["sheet_sha256"], "partial_sheet_changed")
    for chunk in partial["chunks"]:
        selected.extend(
            (sheet, row, True)
            for row in chunk.get("verified_records", [])
            if row["verdict"] != "correct"
        )
        selected.extend(
            (sheet, row, False) for row in chunk.get("unaccepted_original_records", [])
        )
    artifacts, rows, seen = {}, [], set()
    for sheet, judgment, source_bound in selected:
        row = next(r for r in sheet["rows"] if r["row_id"] == judgment["row_id"])
        require(row["row_id"] not in seen, "duplicate_trace_row")
        seen.add(row["row_id"])
        candidate_path = root / row["candidate_path"]
        directory = candidate_path.parent
        require(
            directory.parent == root / "ner/campaign/attempts",
            "versioned_repair_needs_own_trace",
        )
        if str(directory) not in artifacts:
            job = read_object(directory / "job.json")
            request = read_object(directory / "request.json")
            http = read_object(directory / "http-receipt.json")
            raw_bytes = (directory / "provider-response.json").read_bytes()
            raw = json.loads(raw_bytes)
            require(
                job["logical_job_id"] == directory.name == aps_ner.logical_job_id(job),
                "job_identity",
            )
            require(
                http["http_status"] == 200
                and raw["status"] == "completed"
                and raw["service_tier"] == "default"
                and raw["model"] == "gpt-6-luna"
                and hashlib.sha256(raw_bytes).hexdigest() == http["response_sha256"]
                and digest(request)
                == http["request_body_sha256"]
                == job["request_body_sha256"],
                "response_or_request_changed",
            )
            text = "".join(
                c["text"]
                for m in raw["output"]
                if m.get("type") == "message"
                for c in m.get("content", [])
                if c.get("type") == "output_text"
            )
            output = json.loads(text)
            bundle_data = read_object(root / row["bundle_path"])
            require(
                digest(bundle_data) == row["bundle_sha256"] == job["bundle_sha256"],
                "bundle_identity",
            )
            archive = root / row["archive_path"]
            with archive.open("rb") as stream:
                archive_pin = hashlib.file_digest(stream, "sha256").hexdigest()
            require(
                archive_pin == row["bag_sha256"] == job["bag_sha256"],
                "original_archive_changed",
            )
            bundle = Bundle.model_validate(bundle_data)
            scope = read_object(directory / "scope.json")
            require(digest(scope) == job["scope_sha256"], "scope_changed")
            compiled = aps_ner.compile_candidates(text, bundle, scope)
            require(compiled == read_object(candidate_path), "candidate_replay_changed")
            artifacts[str(directory)] = dict(
                job=job,
                request_sha256=digest(request),
                response_sha256=http["response_sha256"],
                output=output,
                compiled=compiled,
                views=core_tc.reading_view(bundle, scope),
            )
        data = artifacts[str(directory)]
        compiled = next(
            r for r in data["compiled"]["records"] if r["result_id"] == row["result_id"]
        )
        raw_fact = data["output"]["results"][int(row["result_id"][1:]) - 1]
        require(
            digest(compiled) == row["candidate_sha256"]
            and digest(raw_fact)
            == compiled["source_result_sha256"]
            == row["source_result_sha256"],
            "result_identity_changed",
        )
        normalized, changes = core_tc.canonical_fact_shape(raw_fact)
        fact = core_tc.Fact.model_validate(normalized)
        fact, empty_pressure = core_tc.canonical_empty_pressure(fact)
        if empty_pressure is not None:
            changes.append(empty_pressure)
        graph = compiled["graph"]
        pressure = graph["states"][0]["conditions"]
        pressure = pressure[0]["quantity"] if pressure else None
        require(
            pressure == (fact.pressure.model_dump() if fact.pressure else None),
            "quantity_changed_during_projection",
        )
        fields = {}
        projected = dict(
            method_raw=graph["protocols"][0]["method"],
            measurement_context_raw=graph["protocols"][0]["details_raw"],
            pressure_statement=graph["states"][0]["pressure"]["basis_raw"],
            criterion_raw=graph["results"][0]["definition"]["criterion_raw"],
        )
        for name, value in projected.items():
            original = raw_fact.get(name)
            fields[name] = dict(
                raw_model_value=original,
                graph_value=value,
                exact_occurrences_in_supplied_reading_view=sum(
                    v["text"].count(original) for v in data["views"]
                )
                if isinstance(original, str) and original
                else 0,
                exact_occurrences_in_model_evidence=sum(
                    e["quote"].count(original) for e in raw_fact["evidence"]
                )
                if isinstance(original, str) and original
                else 0,
                projection_equal_ignoring_whitespace=(
                    " ".join(original.split()) == " ".join(value.split())
                )
                if isinstance(original, str) and isinstance(value, str)
                else original == value,
            )
        packet = read_object(root / row["packet_path"])
        require(
            digest(packet) == row["packet_sha256"]
            and packet["attempts"][row["window"]]["candidates_sha256"]
            == digest(data["compiled"]),
            "packet_changed",
        )
        rows.append(
            dict(
                row_id=row["row_id"],
                doi=row["doi"],
                extraction_job_id=directory.name,
                request_sha256=data["request_sha256"],
                response_sha256=data["response_sha256"],
                source_result_sha256=digest(raw_fact),
                candidate_sha256=digest(compiled),
                retained_audit_judgment=judgment,
                audit_return_source_bound=source_bound,
                original_verdict_replaced=False,
                prompt_policy=data["job"]["prompt_policy"],
                raw_pressure=raw_fact.get("pressure"),
                fact_pressure=fact.pressure.model_dump() if fact.pressure else None,
                graph_pressure=pressure,
                quantity_preserved=True,
                literal_fields=fields,
                raw_origin=raw_fact["origin"],
                graph_origin=graph["results"][0]["origin"],
                raw_method_class=raw_fact["measurement_method"],
                graph_method_class=graph["protocols"][0]["method_class"],
                structural_normalizations=changes,
                omitted_fields=compiled["omitted_fields"],
            )
        )
    return dict(
        schema="aps-negative-source-provenance-trace/1",
        frozen_release=RELEASE,
        recovery_plan_sha256=PLAN,
        partial_report_sha256=PARTIAL,
        rows=rows,
        row_count=len(rows),
        extraction_windows_replayed=len(artifacts),
        source_bound_negative_rows=sum(r["audit_return_source_bound"] for r in rows),
        malformed_return_rows=sum(not r["audit_return_source_bound"] for r in rows),
        provider_calls=0,
        source_deletions=0,
        source_downloads=0,
        repairs_applied=False,
        scientific_acceptance=False,
        published=False,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    result = trace(args.root)
    from ingestion.materials_ner.aps_control import put_once
    from ingestion.materials_ner.contract import canonical, digest

    output = (
        args.root
        / "reports"
        / ("aps-negative-source-trace-" + digest(result) + ".json")
    )
    put_once(output, canonical(result).encode())
    print(
        json.dumps(
            dict(
                report_path=str(output),
                report_sha256=digest(result),
                rows=result["row_count"],
                windows_replayed=result["extraction_windows_replayed"],
                provider_calls=0,
            )
        )
    )
