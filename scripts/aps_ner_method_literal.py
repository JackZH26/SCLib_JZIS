"""Preview exact method binding and a source-qualified VP protocol expansion.

Both proposals still require source review. This does not register a repair,
replace a review, issue a request or resume NER.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path

POLICY = "aps-unique-method-literal-proposal/1"
RELEASE = "ce799db48b3c3964458bb3bbd60ca1f04d469d953b6cd4b1b2711ab664ec0545"
TRACE = "e2c8182824c2596dc2943caf786c49ea850530dcfe8ac78d60fa1302d845391e"
BATCH = "2f478ad9f2f1d4eb5dc02d8a24a2db703cdc0ac017fe646824f43920d44afe3a"
SHEET = "ce33d841ba34e1029526d4db3b49a442f29e3811df61db6fe668d9904ae5a8ca"
DECISION = "f0a26c3d1615bc9a0d122502b9365cbde0c18f50fcc471a86d1e23ff0a482a10"
DOI = "10.1103/9xpr-52xx"
VP_BLOCK = "c17bbd1dc3218f7b2d5036446a31be4b53338bc83e67625658c8d7dbca51fd06"
VP_START = "High-pressure electrical resistance and Raman spectra were collected"
VP_END = "A ruby ball was used to calibrate the pressure at room temperature before and after the experiments."
VP_METHOD = "The standard van der Pauw method was adopted to measure the resistance by four-probe configuration on the ab plane of the sample."
VP_QUALIFIERS = (
    "no pressure-transmitting medium was used",
    "Upon compression, the lattice can be shrunk along c axis for a quasiuniaxial pressure-transmitting condition.",
)


def require(ok, reason):
    if not ok:
        raise ValueError("aps_method_literal_" + reason)


def unique_quote(fact, views):
    """Conservative exact matching within only the supplied reading window."""
    literal = fact.get("method_raw")
    require(fact.get("origin") == "measured", "primary_fact_required")
    require(
        isinstance(literal, str) and bool(literal.strip()), "declared_method_required"
    )
    require(
        not any(literal in e["quote"] for e in fact["evidence"]),
        "method_already_quoted",
    )
    require(len({v["passage_id"] for v in views}) == len(views), "duplicate_passage_id")
    hits = []
    for view in views:
        text, pos = view["text"], 0
        while (start := text.find(literal, pos)) >= 0:
            end = start + len(literal)
            pos = start + 1
            if (
                start
                and literal[0].isalnum()
                and (text[start - 1].isalnum() or text[start - 1] == "_")
            ):
                continue
            if (
                end < len(text)
                and literal[-1].isalnum()
                and (text[end].isalnum() or text[end] == "_")
            ):
                continue
            hits.append((view["passage_id"], start, end))
    require(len(hits) == 1, "missing_or_ambiguous_supplied_method")
    passage, start, end = hits[0]
    return dict(passage_id=passage, quote=literal), (start, end)


def append_only(original, revised, quote):
    require(set(original) == set(revised), "fact_shape_changed")
    require(
        {k: v for k, v in original.items() if k != "evidence"}
        == {k: v for k, v in revised.items() if k != "evidence"},
        "scientific_or_literal_fact_changed",
    )
    require(
        quote not in original["evidence"]
        and revised["evidence"] == original["evidence"] + [quote],
        "original_evidence_changed",
    )


def graph_delta(before, after, witness):
    """Only method text and source-bound evidence additions may differ."""
    left, right = deepcopy(before), deepcopy(after)
    require(left["protocols"][0]["method"] is None, "method_was_not_missing")
    require(
        right["protocols"][0]["method"] == witness["quote"],
        "method_not_original_literal",
    )
    right["protocols"][0]["method"] = None
    evidence_delta(left, right, witness)


def evidence_delta(left, after, witness):
    right = deepcopy(after)
    pin = {k: witness[k] for k in ("block_id", "start_char", "end_char", "quote")}
    for group in ("samples", "states", "protocols", "results"):
        require(len(left[group]) == len(right[group]) == 1, "graph_scope_changed")
        old, new = left[group][0]["evidence"], right[group][0]["evidence"]
        fields = {e["field"] for e in old}
        added = [e for e in new if {k: e[k] for k in pin} == pin]
        require(
            added
            and len(added) == len(fields)
            and {e["field"] for e in added} == fields,
            "added_evidence_fields_changed",
        )
        require(
            all(set(e) == {*pin, "field"} for e in added),
            "added_evidence_shape_changed",
        )
        require(
            [e for e in new if e not in added] == old, "prior_graph_evidence_changed"
        )
        right[group][0]["evidence"] = old
    require(left == right, "nonmethod_graph_fact_changed")


def vp_protocol_quote(views):
    matches = []
    for view in views:
        text = view["text"]
        if (
            view["block_id"] != "main:b00011"
            or text.count(VP_START) != 1
            or text.count(VP_END) != 1
        ):
            continue
        start = text.index(VP_START)
        end = text.index(VP_END) + len(VP_END)
        if end <= start:
            continue
        quote = text[start:end]
        if (
            all(quote.count(s) == 1 for s in (*VP_QUALIFIERS, VP_METHOD))
            and "silicone oil" not in quote
            and "High-pressure PL spectra" not in quote
        ):
            matches.append(
                (view, dict(passage_id=view["passage_id"], quote=quote), (start, end))
            )
    require(len(matches) == 1, "finite_resistance_protocol_required")
    return matches[0]


def expand_protocol(original, revised, quote):
    allowed = {"method_raw", "measurement_context_raw", "evidence"}
    require(
        set(original) == set(revised)
        and {k: v for k, v in original.items() if k not in allowed}
        == {k: v for k, v in revised.items() if k not in allowed},
        "protocol_expansion_changed_facts",
    )
    require(
        revised["method_raw"] == VP_METHOD
        and revised["measurement_context_raw"] == quote["quote"],
        "protocol_literals_changed",
    )
    old_context = original.get("measurement_context_raw")
    require(
        isinstance(old_context, str)
        and old_context
        and " ".join(old_context.split()) in quote["quote"],
        "original_context_not_preserved",
    )
    require(
        revised["evidence"] == original["evidence"] + [quote],
        "protocol_evidence_changed",
    )


def protocol_graph_delta(before, after, witness):
    expected = deepcopy(before)
    require(
        " ".join(expected["protocols"][0]["details_raw"].split())
        in " ".join(witness["quote"].split()),
        "original_graph_context_not_preserved",
    )
    expected["protocols"][0].update(method=VP_METHOD, details_raw=witness["quote"])
    evidence_delta(expected, after, witness)


def preview(root):
    from ingestion.materials_ner import aps_ner, aps_review as review, core_tc
    from ingestion.materials_ner import aps_candidate_repair as repair
    from ingestion.materials_ner.aps_control import read_object
    from ingestion.materials_ner.contract import digest
    from ingestion.materials_ner.sources import Bundle

    root = Path(root).resolve(strict=True)
    release = Path(core_tc.__file__).resolve().parents[4]
    require(release.name == RELEASE, "original_compiler_required")
    manifest_bytes = (release / "manifest.json").read_bytes()
    require(hashlib.sha256(manifest_bytes).hexdigest() == RELEASE, "manifest_changed")
    for name, pin in json.loads(manifest_bytes)["files"].items():
        require(
            hashlib.sha256((release / "site" / name).read_bytes()).hexdigest() == pin,
            "frozen_file_changed",
        )
    trace = read_object(
        root / "reports" / ("aps-negative-source-trace-" + TRACE + ".json")
    )
    require(digest(trace) == TRACE, "trace_changed")
    traced = {r["row_id"]: r for r in trace["rows"] if r["doi"] == DOI}
    require(
        len(traced) == 3
        and all(r["audit_return_source_bound"] for r in traced.values()),
        "finite_negative_scope_required",
    )
    folder = root / "reviews" / BATCH / SHEET
    sheet, decision = (
        read_object(folder / "sheet.json"),
        read_object(folder / ("decision-" + DECISION + ".json")),
    )
    require(
        digest(sheet) == SHEET and digest(decision) == DECISION,
        "negative_review_changed",
    )
    pointer = read_object(root / "state/campaign/audit-current" / (BATCH + ".json"))
    report = review.evaluate_review(root, BATCH, decision)
    require(
        digest(report) == pointer["report_sha256"]
        and report["scientific_acceptance"] is False,
        "negative_review_not_replayed",
    )
    rows = [r for r in sheet["rows"] if r["row_id"] in traced]
    require(
        len(rows) == 3
        and len({(r["packet_path"], r["candidate_path"], r["window"]) for r in rows})
        == 1,
        "one_original_window_required",
    )
    first = rows[0]
    base = read_object(root / first["packet_path"])
    require(
        digest(base) == first["packet_sha256"] and base["doi"] == DOI, "packet_changed"
    )
    bundle_data = read_object(root / first["bundle_path"])
    require(
        digest(bundle_data) == first["bundle_sha256"] == base["bundle_sha256"],
        "bundle_changed",
    )
    bundle = Bundle.model_validate(bundle_data)
    with (root / first["archive_path"]).open("rb") as stream:
        require(
            hashlib.file_digest(stream, "sha256").hexdigest() == first["bag_sha256"],
            "original_archive_changed",
        )
    window = first["window"]
    original, output, scope = repair._sources(
        root / "ner/campaign", base["attempts"][window], digest(bundle_data)
    )
    raw_response = read_object(
        root
        / "ner/campaign/attempts"
        / base["attempts"][window]["job_id"]
        / "provider-response.json"
    )
    original_text = "".join(
        c["text"]
        for m in raw_response["output"]
        if m.get("type") == "message"
        for c in m.get("content", [])
        if c.get("type") == "output_text"
    )
    require(json.loads(original_text) == output, "original_output_changed")
    # Preserve source key order too: an unselected malformed sibling's retained
    # validation error can include the original dict representation.
    require(
        aps_ner.compile_candidates(original_text, bundle, scope) == original,
        "original_compilation_not_replayed",
    )
    views = core_tc.reading_view(bundle, scope)
    changes, bindings = {}, {}
    for row in rows:
        rid = row["result_id"]
        old = next(r for r in original["records"] if r["result_id"] == rid)
        fact = output["results"][int(rid[1:]) - 1]
        require(
            digest(old)
            == row["candidate_sha256"]
            == traced[row["row_id"]]["candidate_sha256"],
            "candidate_changed",
        )
        require(
            digest(fact) == row["source_result_sha256"]
            and old["graph"]["protocols"][0]["method"] is None,
            "original_fact_or_method_changed",
        )
        quote, span = unique_quote(fact, views)
        view = next(v for v in views if v["passage_id"] == quote["passage_id"])
        witness = core_tc.scope_witness(view, bundle, *span)
        require(
            core_tc.token_span(quote["quote"], witness["quote"])
            == (0, len(witness["quote"])),
            "original_method_is_not_whitespace_equivalent",
        )
        revised = deepcopy(fact)
        revised["evidence"].append(quote)
        append_only(fact, revised, quote)
        bindings[rid] = dict(reading_quote=quote, original_source=witness)
        changes[rid] = dict(
            policy=repair.POLICY,
            fact=revised,
            reason="Bind the unchanged declared method at its sole exact location in the original supplied window; pressure qualifications and the negative source verdict remain unresolved.",
            audit_basis=dict(
                batch_id=BATCH,
                sheet_sha256=SHEET,
                decision_sha256=DECISION,
                row_id=row["row_id"],
            ),
        )
    audited = repair.negative_audit_basis(root, base, window, original, changes)
    require(audited == set(changes), "negative_source_basis_incomplete")
    compiled = repair.compile_repair(original, output, bundle, scope, changes, audited)
    for old, new in zip(original["records"], compiled["records"], strict=True):
        rid = old["result_id"]
        if rid not in changes:
            require(new == old, "unselected_sibling_changed")
            continue
        graph_delta(old["graph"], new["graph"], bindings[rid]["original_source"])
        expected_omissions = [
            f for f in old["omitted_fields"] if f["path"] != "method_raw"
        ]
        require(
            new["omitted_fields"] == expected_omissions, "other_omitted_fields_changed"
        )
        for field in (
            "status",
            "holds",
            "result_id",
            "source_result_sha256",
            "structural_normalizations",
            "quantity_evidence_bindings",
            "evidence_binding_notes",
        ):
            require(
                new[field] == old[field], "other_candidate_metadata_changed:" + field
            )
    block = next(b for b in bundle.blocks if b.id == "main:b00011")
    require(block.sha256 == VP_BLOCK, "finite_protocol_source_changed")
    view, protocol_quote, span = vp_protocol_quote(views)
    protocol_witness = core_tc.scope_witness(view, bundle, *span)
    require(
        core_tc.token_span(protocol_quote["quote"], protocol_witness["quote"])
        == (0, len(protocol_witness["quote"])),
        "protocol_original_literal_not_bound",
    )
    expanded_changes = deepcopy(changes)
    for rid, change in expanded_changes.items():
        base_fact = changes[rid]["fact"]
        revised = change["fact"]
        revised.update(
            method_raw=VP_METHOD, measurement_context_raw=protocol_quote["quote"]
        )
        revised["evidence"].append(protocol_quote)
        expand_protocol(base_fact, revised, protocol_quote)
        change["reason"] = (
            "Preserve the original resistance-method paragraph, including no pressure medium, c-axis quasiuniaxial compression, van der Pauw/four-probe geometry and pressure calibration; stop before the separate PL setup with silicone oil. All numerical quantities, ownership, pressure statements and old evidence remain unchanged; new source review is still required."
        )
    expanded = repair.compile_repair(
        original, output, bundle, scope, expanded_changes, audited
    )
    for narrow, full in zip(compiled["records"], expanded["records"], strict=True):
        if narrow["result_id"] in expanded_changes:
            protocol_graph_delta(narrow["graph"], full["graph"], protocol_witness)
        else:
            require(narrow == full, "expanded_unselected_sibling_changed")
    return dict(
        schema=POLICY,
        original_release=RELEASE,
        source_trace_sha256=TRACE,
        original_sheet_sha256=SHEET,
        original_decision_sha256=DECISION,
        original_packet_path=first["packet_path"],
        original_packet_sha256=digest(base),
        original_candidates_sha256=digest(original),
        window=window,
        doi=DOI,
        changes=changes,
        original_source_bindings=bindings,
        proposed_candidates=compiled,
        proposed_candidates_sha256=digest(compiled),
        unchanged_sibling_results=[
            r["result_id"] for r in original["records"] if r["result_id"] not in changes
        ],
        retained_negative_judgments=[
            r for r in decision["records"] if r["row_id"] in traced
        ],
        method_literals_bound=len(changes),
        narrow_raw_fact_values_changed=False,
        source_qualified_protocol_proposal=dict(
            policy="aps-vp-original-protocol-expansion-proposal/1",
            changes=expanded_changes,
            original_source=protocol_witness,
            proposed_candidates=expanded,
            proposed_candidates_sha256=digest(expanded),
            changed_raw_literal_fields=["method_raw", "measurement_context_raw"],
            original_context_preserved=True,
            numerical_quantities_and_ownership_unchanged=True,
            separate_pl_setup_excluded=True,
            new_source_audit_required=True,
            provider_calls=0,
            repair_registered=False,
            scientific_acceptance=False,
        ),
        original_verdicts_replaced=False,
        pressure_qualification_scientifically_accepted=False,
        repair_registered=False,
        execution_ready=False,
        provider_calls=0,
        source_downloads=0,
        source_deletions=0,
        scientific_acceptance=False,
        published=False,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    result = preview(args.root)
    from ingestion.materials_ner.aps_control import put_once
    from ingestion.materials_ner.contract import canonical, digest

    path = (
        args.root
        / "reports"
        / ("aps-method-literal-preview-" + digest(result) + ".json")
    )
    put_once(path, canonical(result).encode())
    print(
        json.dumps(
            dict(
                report_path=str(path),
                report_sha256=digest(result),
                methods_bound=result["method_literals_bound"],
                repair_registered=False,
                provider_calls=0,
            )
        )
    )
