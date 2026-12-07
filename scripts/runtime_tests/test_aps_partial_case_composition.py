"""Retained paid parts, complete denominators, and append-only source resolution."""

from copy import deepcopy
import importlib.util
import json
import os
from pathlib import Path
import sys
import types

import pytest

from ingestion.materials_ner import aps_case_audit_v2, aps_ner_audit as audit
from ingestion.materials_ner.contract import canonical, digest

PATH = (
    Path(__file__).resolve().parents[2]
    / "ingestion/ingestion/materials_ner/aps_partial_case_audit.py"
)
SPEC = importlib.util.spec_from_file_location(
    "ingestion.materials_ner.partial_composition_test", PATH
)
partial = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(partial)


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(canonical(value))


def verdict(case, value="correct"):
    return dict(
        row_id=case["row_id"],
        verdict=value,
        disposition="accepted" if value == "correct" else "quarantined",
        source_checked=True,
        checked_evidence_ids=list(case["anchors"]),
        rationale="Check the original source and preserve its uncertainty.",
    )


def fixture(root, monkeypatch, fresh_verdict="correct"):
    cases = [
        dict(
            row_id=f"{i:064x}",
            doi=f"10.1103/fixture-{i}",
            anchors={f"{i + 50:064x}": {"quote": "Tc 2 K"}},
            core_to_verify={"temperature": 2},
            original_context=[dict(block_id=str(i), text="Sample Tc 2 K.")],
        )
        for i in range(15)
    ]
    sheet = dict(
        batch_id=partial.BATCH, rows=[dict(packet_path="packet.json") for _ in cases]
    )
    source = dict(batch_id=partial.BATCH, sheet_sha256=digest(sheet), cases=cases)
    entries = [dict(row_id=c["row_id"], case_sha256=digest(c)) for c in cases]
    reused = [
        {
            **e,
            "aggregate_verdict": "correct" if i < 5 else "indeterminate",
            "verified_parts": [
                verdict(cases[i], "correct" if i < 5 else "indeterminate")
            ],
            "original_parts": [dict(state="verified")],
        }
        for i, e in enumerate(entries[:6])
    ]
    partition = dict(
        denominator=15,
        target_input_sha256=digest(source),
        reused_verified_cases=reused,
        changed_cases=entries[6:11],
        never_attempted_cases=entries[11:],
        blocked_paid_cases=[],
    )
    reference = dict(
        report_path=f"state/campaign/incomplete-audits/{partial.BATCH}/{partial.PARTIAL}.json",
        report_sha256=partial.PARTIAL,
    )
    plan = dict(
        schema=partial.PLAN_SCHEMA, prior_partial=reference, partition=partition
    )
    inventory = dict(
        chunks=[
            dict(
                state="retired",
                unaccepted_original_records=[
                    dict(verdict="incorrect", foreign_anchor="retained")
                ],
            )
        ]
    )
    monkeypatch.setattr(partial, "verify_plan", lambda *args: deepcopy(partition))
    monkeypatch.setattr(
        partial,
        "historical_metadata",
        lambda *args: (deepcopy(inventory), {"gpt-6-luna"}, {"old_audit"}),
    )
    monkeypatch.setattr(partial.review, "_audit_input", lambda *args: deepcopy(source))
    save(root / "packet.json", dict(attempts=[dict(response_id="extraction")]))
    fresh = partial.fresh_input(source, partition)
    pieces = audit.chunks(fresh, policy=audit.ROW_POLICY)
    parts, directories = [], []
    config = dict(
        input_usd_per_million=".1", output_usd_per_million=".5", price_version="fixture"
    )
    for index, piece in enumerate(pieces):
        job = audit.job_id(fresh, piece, policy=audit.ROW_POLICY)
        directory = root / "ner/campaign/attempts" / job
        body = audit.request_body(piece, policy=audit.ROW_POLICY)
        records = {
            c["row_id"]: verdict(c, fresh_verdict if i == 0 else "correct")
            for i, c in enumerate(piece["cases"])
        }
        raw = dict(
            id="fresh_" + str(index),
            model="gpt-6-luna",
            status="completed",
            service_tier="default",
            usage=dict(input_tokens=100, output_tokens=20),
            output=[
                dict(
                    type="message",
                    content=[
                        dict(type="output_text", text=canonical(dict(records=records)))
                    ],
                )
            ],
        )
        save(directory / "provider-response.json", raw)
        http = dict(
            http_status=200,
            response_sha256=digest(raw),
            request_body_sha256=digest(body),
        )
        save(directory / "http-receipt.json", http)
        save(directory / "request.json", body)
        save(
            directory / "job.json",
            dict(
                kind=audit.ROW_POLICY,
                job_id=job,
                input_sha256=digest(fresh),
                chunk_sha256=digest(piece),
            ),
        )
        save(
            directory / "dispatch-intent.json",
            dict(job_id=job, request_body_sha256=digest(body)),
        )
        receipt = dict(
            state="audit_completed",
            response_id=raw["id"],
            response_sha256=digest(raw),
            http=http,
            job_id=job,
        )
        with audit.budget.open_ledger(root / "ner/campaign") as db:
            db.execute(
                "INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?)",
                (
                    job,
                    "source-audit:" + partial.BATCH,
                    "2026-12-07T00:00:00Z",
                    "settled",
                    100000,
                    audit.budget.usage_cost(config, raw["usage"]),
                    canonical(config),
                    canonical(receipt),
                ),
            )
        parts.append(
            dict(
                job_id=job,
                response_sha256=digest(raw),
                response_id=raw["id"],
                model=raw["model"],
                chunk_sha256=digest(piece),
            )
        )
        directories.append(directory)
    return sheet, source, plan, parts, directories


def rebind_return(root, part, directory, raw):
    save(directory / "provider-response.json", raw)
    http = json.loads((directory / "http-receipt.json").read_text())
    http["response_sha256"] = digest(raw)
    save(directory / "http-receipt.json", http)
    with audit.budget.open_ledger(root / "ner/campaign") as db:
        receipt = json.loads(
            db.execute(
                "SELECT receipt_json FROM attempts WHERE job_id=?", (part["job_id"],)
            ).fetchone()[0]
        )
        receipt.update(response_id=raw["id"], response_sha256=digest(raw), http=http)
        db.execute(
            "UPDATE attempts SET receipt_json=? WHERE job_id=?",
            (canonical(receipt), part["job_id"]),
        )
    part.update(response_id=raw["id"], response_sha256=digest(raw), model=raw["model"])


@pytest.mark.parametrize("value", ["correct", "incorrect", "indeterminate"])
def test_complete_real_parts_keep_old_uncertainty_and_entire_retired_evidence(
    tmp_path, monkeypatch, value
):
    sheet, source, plan, parts, _ = fixture(tmp_path, monkeypatch, value)
    before = {str(p): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    response = partial.compose(tmp_path, sheet, plan, parts)
    assert partial.verify_response(tmp_path, sheet, response) == response["audit"]
    assert len(response["audit"]["records"]) == 15
    assert response["audit"]["records"][5]["verdict"] == "indeterminate"
    assert response["audit"]["batch_disposition"] == (
        "accepted" if value == "correct" else "quarantined"
    )
    assert response["provider_generated"] is False
    assert (
        response["retained_partial_inventory"]["chunks"][0][
            "unaccepted_original_records"
        ][0]["foreign_anchor"]
        == "retained"
    )
    assert before == {
        str(p): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()
    }


@pytest.mark.parametrize(
    "fault",
    [
        "missing_part",
        "duplicate_part",
        "request",
        "intent",
        "held",
        "charge",
        "unknown_model",
        "extract_reused",
        "old_reused",
        "duplicate_response",
        "foreign_anchor",
    ],
)
def test_source_bound_real_receipt_is_required_for_every_new_part(
    tmp_path, monkeypatch, fault
):
    sheet, _, plan, parts, directories = fixture(tmp_path, monkeypatch)
    directory = directories[0]
    if fault == "missing_part":
        parts.pop()
    elif fault == "duplicate_part":
        parts[-1] = deepcopy(parts[0])
    elif fault == "request":
        body = json.loads((directory / "request.json").read_text())
        body["input"] += "changed"
        save(directory / "request.json", body)
    elif fault == "intent":
        save(
            directory / "dispatch-intent.json",
            dict(job_id=parts[0]["job_id"], request_body_sha256="wrong"),
        )
    elif fault in {"held", "charge"}:
        with audit.budget.open_ledger(tmp_path / "ner/campaign") as db:
            if fault == "held":
                db.execute(
                    "UPDATE attempts SET state='provider_hold' WHERE job_id=?",
                    (parts[0]["job_id"],),
                )
            else:
                db.execute(
                    "UPDATE attempts SET assessed=assessed+1 WHERE job_id=?",
                    (parts[0]["job_id"],),
                )
    else:
        raw = json.loads((directory / "provider-response.json").read_text())
        if fault == "unknown_model":
            raw["model"] = "unverified-model"
        elif fault == "extract_reused":
            raw["id"] = "extraction"
        elif fault == "old_reused":
            raw["id"] = "old_audit"
        elif fault == "duplicate_response":
            raw["id"] = parts[1]["response_id"]
        else:
            output = json.loads(raw["output"][0]["content"][0]["text"])
            next(iter(output["records"].values()))["checked_evidence_ids"] = ["f" * 64]
            raw["output"][0]["content"][0]["text"] = canonical(output)
        rebind_return(tmp_path, parts[0], directory, raw)
    with pytest.raises(ValueError):
        partial.compose(tmp_path, sheet, plan, parts)


@pytest.mark.parametrize(
    "fault",
    [
        "promote_indeterminate",
        "drop_retired",
        "raw_correct",
        "denominator",
        "new_part",
        "provider_generated",
        "unknown_policy",
    ],
)
def test_manifest_cannot_rewrite_history_or_relabel_locally_composed_output(
    tmp_path, monkeypatch, fault
):
    sheet, _, plan, parts, _ = fixture(tmp_path, monkeypatch)
    response = partial.compose(tmp_path, sheet, plan, parts)
    if fault == "promote_indeterminate":
        response["audit"]["records"][5].update(
            verdict="correct", disposition="accepted"
        )
    elif fault == "drop_retired":
        response["retained_partial_inventory"]["chunks"] = []
    elif fault == "raw_correct":
        response["retained_partial_inventory"]["chunks"][0][
            "unaccepted_original_records"
        ][0]["verdict"] = "correct"
    elif fault == "denominator":
        response["audit"]["records"].pop()
    elif fault == "new_part":
        response["partial_fresh_chunks"].pop()
    elif fault == "provider_generated":
        response["provider_generated"] = True
    else:
        response["schema"] = partial.POLICY + "-unknown"
    with pytest.raises(ValueError):
        partial.verify_response(tmp_path, sheet, response)


def resolution_fixture(root, monkeypatch):
    sheet, _, plan, parts, _ = fixture(root, monkeypatch)
    response = partial.compose(root, sheet, plan, parts)
    folder = root / "reviews" / partial.BATCH / digest(sheet)
    source_path = folder / "sheet.json"
    response_path = folder / "audit-runs" / (digest(response) + ".json")
    save(source_path, sheet)
    save(response_path, response)
    old_pointer = (
        root / "state/campaign/incomplete-audit-current" / (partial.BATCH + ".json")
    )
    save(old_pointer, plan["prior_partial"])
    record = partial.resolution_record(root, source_path, response_path)
    relative = f"state/campaign/incomplete-audit-resolutions/{partial.BATCH}/{digest(record)}.json"
    save(root / relative, record)
    pointer = (
        root
        / "state/campaign/incomplete-audit-resolved-current"
        / (partial.BATCH + ".json")
    )
    save(pointer, dict(report_path=relative, report_sha256=digest(record)))
    return old_pointer, pointer, root / relative, record, source_path, response_path


def test_real_complete_resolution_keeps_original_pointer_and_is_not_scientific_acceptance(
    tmp_path, monkeypatch
):
    old, _, _, record, _, _ = resolution_fixture(tmp_path, monkeypatch)
    raw = old.read_bytes()
    partial.require_complete(tmp_path, partial.BATCH)
    partial.require_complete(tmp_path)
    assert partial.resolved(tmp_path, partial.BATCH)
    assert old.read_bytes() == raw
    assert record["source_review_complete"] is True
    assert record["scientific_acceptance"] is record["published"] is False


@pytest.mark.parametrize(
    "fault",
    [
        "unresolved",
        "bad_reference",
        "changed_record",
        "source_changed",
        "old_pointer",
        "symlink",
        "unrelated_marker",
        "unsettled",
    ],
)
def test_incomplete_gate_never_clears_from_a_marker_or_changed_receipt(
    tmp_path, monkeypatch, fault
):
    old, pointer, path, record, source_path, _ = resolution_fixture(
        tmp_path, monkeypatch
    )
    if fault == "unresolved":
        pointer.unlink()
    elif fault == "bad_reference":
        save(pointer, dict(report_path="foreign", report_sha256=digest(record)))
    elif fault == "changed_record":
        record["scientific_acceptance"] = True
        save(path, record)
    elif fault == "source_changed":
        value = json.loads(source_path.read_text())
        value["extra"] = "changed"
        save(source_path, value)
    elif fault == "old_pointer":
        save(old, dict(report_path="changed", report_sha256="changed"))
    elif fault == "symlink":
        pointer.rename(pointer.with_suffix(".saved"))
        pointer.symlink_to(pointer.with_suffix(".saved"))
    elif fault == "unrelated_marker":
        save(old.parent / "unknown.json", {})
    else:
        with audit.budget.open_ledger(tmp_path / "ner/campaign") as db:
            db.execute("UPDATE attempts SET state='provider_hold'")
    with pytest.raises((ValueError, FileNotFoundError)):
        partial.require_complete(tmp_path)


def test_resolution_registration_requires_live_dispatch_context_before_any_write(
    tmp_path, monkeypatch
):
    def reject(root):
        raise ValueError("inactive_or_unsupervised")

    monkeypatch.setattr(aps_case_audit_v2, "require_dispatch_context", reject)
    with pytest.raises(ValueError, match="inactive_or_unsupervised"):
        partial.register_resolution(
            tmp_path, tmp_path / "sheet.json", tmp_path / "response.json"
        )
    assert not list(tmp_path.iterdir())


def test_a_correct_but_quarantined_fresh_row_is_not_promoted(tmp_path, monkeypatch):
    sheet, _, plan, parts, directories = fixture(tmp_path, monkeypatch)
    raw = json.loads((directories[0] / "provider-response.json").read_text())
    output = json.loads(raw["output"][0]["content"][0]["text"])
    first = next(iter(output["records"].values()))
    first["disposition"] = "quarantined"
    raw["output"][0]["content"][0]["text"] = canonical(output)
    rebind_return(tmp_path, parts[0], directories[0], raw)
    response = partial.compose(tmp_path, sheet, plan, parts)
    assert (
        next(r for r in response["audit"]["records"] if r["row_id"] == first["row_id"])[
            "disposition"
        ]
        == "quarantined"
    )


def mapping_fixture():
    pairs = sorted(partial.CHANGED) + [
        (f"10.1103/unchanged-{i}", "r1") for i in range(93)
    ]
    old = [
        dict(
            doi=d,
            result_id=r,
            window=0,
            capture_id="capture",
            bundle_sha256=d,
            member_sha256=d,
            source_result_sha256=str(i),
            row_id=f"{i:064x}",
            core={},
        )
        for i, (d, r) in enumerate(pairs)
    ]
    new = deepcopy(old)
    for i in range(5):
        new[i]["row_id"] = f"{i + 1000:064x}"
        if new[i]["doi"] == "10.1103/cbbg-r8ns":
            new[i]["laniga_criterion_context_overlay"] = {"source_proof": "bound"}
        else:
            new[i]["core"]["reported_pressure_uncertainty"] = {
                "policy": "aps-retained-relative-pressure-review-proposal/1"
            }
    return {"rows": old}, {"rows": new}


@pytest.mark.parametrize(
    "fault",
    [
        None,
        "drop",
        "duplicate",
        "source_result",
        "window",
        "extra_change",
        "missing_change",
        "proof",
        "pressure_missing",
        "pressure_policy",
    ],
)
def test_only_five_source_preserving_changes_can_reuse_partial_history(fault):
    old, new = mapping_fixture()
    if fault == "drop":
        new["rows"].pop()
    elif fault == "duplicate":
        new["rows"][-1] = deepcopy(new["rows"][-2])
    elif fault == "source_result":
        new["rows"][0]["source_result_sha256"] = "changed"
    elif fault == "window":
        new["rows"][0]["window"] = 1
    elif fault == "extra_change":
        new["rows"][-1]["row_id"] = "f" * 64
    elif fault == "missing_change":
        new["rows"][0]["row_id"] = old["rows"][0]["row_id"]
    elif fault == "proof":
        new["rows"][0].pop("laniga_criterion_context_overlay")
    elif fault == "pressure_missing":
        new["rows"][1]["core"] = {}
    elif fault == "pressure_policy":
        new["rows"][1]["core"]["reported_pressure_uncertainty"]["policy"] = "unbound"
    if fault is None:
        assert len(partial.changed_mapping(old, new)) == 5
    else:
        with pytest.raises(ValueError):
            partial.changed_mapping(old, new)


def transformed():
    path = PATH.parents[3] / "scripts/aps_ner_prepare_partial_case_release.py"
    spec = importlib.util.spec_from_file_location("prepare_partial_test", path)
    prepare = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prepare)
    release = Path(os.environ["APS_PARTIAL_TEST_RELEASE"])
    manifest = json.loads((release / "manifest.json").read_text())
    content = {
        name: (release / "site" / name).read_bytes() for name in manifest["files"]
    }
    site = PATH.parents[3]
    result = prepare.transform(
        content, {name: (site / name).read_bytes() for name in prepare.MODULES}
    )
    return result, prepare


@pytest.mark.parametrize(
    "fault",
    [None, "unknown_policy", "wrong_schema", "generic_audit_fallback", "wrong_model"],
)
def test_frozen_review_route_demands_partial_verifier_not_generic_audit_payload(
    tmp_path, monkeypatch, fault
):
    result, prepare = transformed()
    module = types.ModuleType("ingestion.materials_ner.partial_review_route_test")
    module.__package__ = "ingestion.materials_ner"
    exec(
        compile(
            result[prepare.PACKAGE + "aps_review.py"], "partial-review-fixture", "exec"
        ),
        module.__dict__,
    )
    source = dict(cases=[], sheet_sha256="sheet")
    output = dict(
        sheet_sha256="sheet",
        input_sha256=digest(source),
        records=[],
        extra_quarantines=[],
        batch_disposition="accepted",
    )
    response = dict(
        id="partial",
        model="gpt-6-luna",
        schema=partial.POLICY,
        audit=output,
        partial_case_reuse=dict(denominator=15),
    )
    provenance = dict(
        model="gpt-6-luna",
        version="gpt-6-luna",
        method=partial.POLICY,
        run_id="partial",
        input_sha256=digest(source),
        response_filename="response.json",
    )
    if fault == "unknown_policy":
        provenance["method"] += "-unknown"
    elif fault == "wrong_schema":
        response["schema"] = "unknown"
    elif fault == "generic_audit_fallback":
        provenance["method"] = "arbitrary_local_payload"
    elif fault == "wrong_model":
        provenance["model"] = "unverified"
    provenance["response_sha256"] = digest(response)
    folder = tmp_path / "review"
    save(folder / "audit-runs/response.json", response)
    save(folder / "source-audit-input.json", source)
    monkeypatch.setattr(module, "_audit_input", lambda *args: source)
    calls = []

    def verifier(*args):
        calls.append(1)
        raise ValueError("real_partial_source_verifier_required")

    monkeypatch.setattr(partial, "verify_response", verifier)
    monkeypatch.setitem(
        sys.modules, "ingestion.materials_ner.aps_partial_case_audit", partial
    )
    decision = dict(
        schema="aps-source-review/2",
        reviewer="Source audit",
        reviewer_kind="model_assisted",
        reviewer_provenance=provenance,
        sheet_sha256="sheet",
        records=[],
        batch_disposition="accepted",
    )
    with pytest.raises(
        ValueError,
        match="real_partial_source_verifier_required"
        if fault is None
        else "partial source audit policy mismatch",
    ):
        module._reviewer(
            tmp_path, folder, dict(rows=[], synthetic_only=False), decision
        )
    assert calls == ([1] if fault is None else [])


def test_generic_dispatch_cannot_run_new_partial_policy(tmp_path):
    result, prepare = transformed()
    module = types.ModuleType("ingestion.materials_ner.partial_dispatch_route_test")
    module.__package__ = "ingestion.materials_ner"
    exec(
        compile(
            result[prepare.PACKAGE + "aps_ner_audit.py"],
            "partial-dispatch-fixture",
            "exec",
        ),
        module.__dict__,
    )
    path = tmp_path / "review.json"
    save(path, dict(audit_request_policy=partial.POLICY))
    with pytest.raises(ValueError, match="requires_one_shot_transaction"):
        module.run_audit(
            tmp_path,
            path,
            profile_path=tmp_path / "no-key",
            budget_path=tmp_path / "no-budget",
        )
