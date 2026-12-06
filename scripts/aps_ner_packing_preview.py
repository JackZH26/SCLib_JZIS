"""Compare an immutable APS diagnostic input with source-bounded request packing."""

from __future__ import annotations

import argparse
from collections import defaultdict
import importlib.util
import hashlib
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    from ingestion.materials_ner import aps_ner_audit as audit
    from ingestion.materials_ner.contract import digest, canonical

    spec = importlib.util.spec_from_file_location(
        "packing_candidate",
        Path(__file__).resolve().parents[1]
        / "ingestion/ingestion/materials_ner/aps_audit_packing.py",
    )
    packing = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(packing)
    root = args.root
    pointer = json.loads(
        (root / "state/campaign/coverage-phase400-current.json").read_text()
    )
    old = json.loads(Path(pointer["report_path"]).read_text())
    assert digest(old) == pointer["report_sha256"]
    source = json.loads(Path(old["input_path"]).read_text())
    assert digest(source) == old["input_sha256"]
    assert old["schema"] == audit.COVERAGE_ENUM_POLICY

    def body(chunk):
        return audit.request_body(chunk, policy=audit.COVERAGE_ENUM_POLICY)

    pieces = packing.pack(source["cases"], audit.payload, body)
    # Independent range reconstruction for each case, including shared contexts.
    by_row = defaultdict(list)
    for piece in pieces:
        assert len({c["row_id"] for c in piece["cases"]}) == len(piece["cases"])
        for case in piece["cases"]:
            by_row[case["row_id"]].extend(
                piece["contexts"][key] for key in case["context_ids"]
            )
    assert set(by_row) == {c["row_id"] for c in source["cases"]}
    for case in source["cases"]:
        actual = by_row[case["row_id"]]
        # Reconstruction consumes every retained fragment exactly once in order.
        cursor = 0
        for block in case["original_context"]:
            text, offset = "", block["start_char"]
            while cursor < len(actual):
                part = actual[cursor]
                assert (
                    part["block_id"] == block["block_id"]
                    and part["block_sha256"] == block["block_sha256"]
                )
                assert part["start_char"] == offset
                assert {
                    k: v
                    for k, v in part.items()
                    if k not in {"start_char", "end_char", "text"}
                } == {
                    k: v
                    for k, v in block.items()
                    if k not in {"start_char", "end_char", "text"}
                }
                text += part["text"]
                offset = part["end_char"]
                cursor += 1
                if offset == block["end_char"]:
                    break
            assert offset == block["end_char"] and text == block["text"]
        assert cursor == len(actual)
    limits = [packing.bounds(p, body) for p in pieces]
    value = dict(
        schema="aps-source-packing-preview/1",
        prior_diagnostic=pointer,
        input_sha256=digest(source),
        packing_policy=packing.POLICY,
        papers=source["phase_scope"]["new_paper_count"],
        cases=len(source["cases"]),
        old_requests=len(old["chunks"]),
        new_planned_requests=len(pieces),
        request_reduction_fraction=1 - len(pieces) / len(old["chunks"]),
        exact_source_ranges_and_text_preserved=True,
        all_cases_preserved=True,
        max_unique_source_chars=max(x["source_chars"] for x in limits),
        max_input_token_upper_bound=max(x["input_token_upper_bound"] for x in limits),
        max_cases=max(x["cases"] for x in limits),
        planned_request_sha256=[digest(body(p)) for p in pieces],
        source_file_sha256=hashlib.sha256(Path(spec.origin).read_bytes()).hexdigest(),
        prior_verdicts_unchanged=True,
        provider_calls=0,
        source_downloads=0,
        source_deletions=0,
        scientific_acceptance=False,
        published=False,
        limitations=[
            "Offline request planning only; historical paid responses are not reassigned to new requests.",
            "Actual papers per hour and source-audit quality require the next admitted real cohort.",
        ],
    )
    path = root / "reports" / f"aps-source-packing-preview-{digest(value)}.json"
    path.write_text(canonical(value))
    path.chmod(0o600)
    print(
        json.dumps(
            dict(
                report_path=str(path),
                report_sha256=digest(value),
                old_requests=value["old_requests"],
                new_planned_requests=value["new_planned_requests"],
            )
        )
    )


if __name__ == "__main__":
    main()
