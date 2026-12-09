"""Private frozen-runtime tests; synthetic receipts never enter the real archive."""

from copy import deepcopy
from hashlib import sha256
import importlib
import json
import os
from pathlib import Path
import sys

import pytest

RELEASE = Path(os.environ["APS_CASE_TEST_RELEASE"])
sys.path[:0] = [str(RELEASE / "site/ingestion"), str(RELEASE / "site/scripts")]
v2 = importlib.import_module("ingestion.materials_ner.aps_case_audit_v2")
audit = v2.audit
review = v2.aps_review
reuse = v2.reuse
retained = importlib.import_module("ingestion.materials_ner.aps_retained_quarantine")
canonical, digest = v2.canonical, v2.digest


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(canonical(value))


def verdict(case, kind="correct"):
    return dict(
        row_id=case["row_id"],
        verdict=kind,
        disposition="accepted" if kind == "correct" else "quarantined",
        source_checked=True,
        checked_evidence_ids=list(case["anchors"]),
        rationale="Synthetic fixture: source ownership remains unresolved."
        if kind != "correct"
        else "Synthetic fixture source matches.",
    )


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    cases = [
        dict(
            row_id=f"{i:064x}",
            doi=f"10.0000/fixture-{i}",
            anchors={f"{i + 10:064x}": {"quote": "own source"}},
            core_to_verify={"pressure": "unknown"},
            original_context=[{"block_id": f"b{i}", "text": "own source " * 20}],
        )
        for i in range(3)
    ]
    source = dict(batch_id="synthetic-batch", cases=cases)
    sheet = dict(
        batch_id=source["batch_id"],
        synthetic_only=True,
        sampling={"limit": None},
        sample_row_ids=[c["row_id"] for c in cases],
        rows=[dict(row_id=c["row_id"], packet_path="packet.json") for c in cases],
    )
    save(tmp_path / "packet.json", dict(attempts=[]))
    old = verdict(cases[0], "indeterminate")
    plan = dict(
        prior_audit=None,
        target_input_sha256=digest(source),
        reused_cases=[dict(row_id=old["row_id"], source_verdict=old)],
        fresh_row_ids=[c["row_id"] for c in cases[1:]],
    )
    monkeypatch.setattr(review, "_audit_input", lambda *args: deepcopy(source))
    monkeypatch.setattr(reuse, "verify", lambda *args: {old["row_id"]: deepcopy(old)})
    monkeypatch.setattr(
        v2, "prior_info", lambda *args: ({"gpt-6-luna"}, {"resp_prior_fixture"})
    )
    monkeypatch.setattr(retained, "capture", lambda *args, **kwargs: [])
    fresh = reuse.fresh_input(source, plan)
    parts = []
    funds = dict(input_usd_per_million="0.10", output_usd_per_million="0.50")
    db = audit.budget.open_ledger(tmp_path / "ner/campaign")
    for n, piece in enumerate(audit.chunks(fresh, audit.ROW_POLICY)):
        job = audit.job_id(fresh, piece, policy=audit.ROW_POLICY)
        body = audit.request_body(piece, policy=audit.ROW_POLICY)
        directory = tmp_path / "ner/campaign/attempts" / job
        records = {c["row_id"]: verdict(c) for c in piece["cases"]}
        raw = dict(
            id=f"resp_fresh_fixture_{n}",
            model="gpt-6-luna",
            status="completed",
            service_tier="default",
            usage={"input_tokens": 100, "output_tokens": 50},
            output=[
                {
                    "type": "message",
                    "content": [
                        {"type": "output_text", "text": canonical({"records": records})}
                    ],
                }
            ],
        )
        http = dict(
            http_status=200,
            request_body_sha256=digest(body),
            response_sha256=digest(raw),
        )
        save(directory / "request.json", body)
        save(directory / "provider-response.json", raw)
        save(directory / "http-receipt.json", http)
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
            job_id=job,
            response_id=raw["id"],
            response_sha256=digest(raw),
            http=http,
        )
        db.execute(
            "INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?)",
            (
                job,
                "source-audit:synthetic",
                "2026-12-06T00:00:00Z",
                "settled",
                1000000,
                audit.budget.usage_cost(funds, raw["usage"]),
                canonical(funds),
                canonical(receipt),
            ),
        )
        parts.append(
            dict(
                job_id=job,
                chunk_sha256=digest(piece),
                response_sha256=digest(raw),
                response_id=raw["id"],
                model=raw["model"],
            )
        )
    db.close()
    return tmp_path, sheet, plan, parts, fresh, old


def test_composition_replays_two_fresh_cases_and_keeps_prior_negative(prepared):
    root, sheet, plan, parts, fresh, old = prepared
    response = v2.compose(root, sheet, plan, parts)
    assert response["provider_generated"] is False
    assert (
        response["schema"] == v2.POLICY and response["fresh_policy"] == audit.ROW_POLICY
    )
    assert response["case_reuse"] == dict(
        reused_cases=1,
        fresh_cases=2,
        new_provider_calls=1,
        model_versions=["gpt-6-luna"],
    )
    assert response["audit"]["records"][0] == old
    assert response["audit"]["batch_disposition"] == "quarantined"
    assert v2.verify_response(root, sheet, response) == response["audit"]
    assert len(v2.preflight_attempts(root, fresh)) == 1


@pytest.mark.parametrize(
    "fault",
    [
        "missing_part",
        "foreign_anchor",
        "sampled_sheet",
        "forged_correct",
        "wrong_fresh_policy",
        "reused_response",
        "retained_missing",
    ],
)
def test_incomplete_scope_or_forged_science_is_rejected(prepared, monkeypatch, fault):
    root, sheet, plan, parts, fresh, old = prepared
    if fault == "missing_part":
        parts = []
    elif fault == "sampled_sheet":
        sheet["sampling"]["limit"] = 50
    elif fault == "retained_missing":
        monkeypatch.setattr(
            retained,
            "capture",
            lambda *args, **kwargs: [{"row_id": "retained-negative"}],
        )
    elif fault in {"forged_correct", "wrong_fresh_policy"}:
        response = v2.compose(root, sheet, plan, parts)
        if fault == "forged_correct":
            response["audit"]["records"][0]["verdict"] = "correct"
        else:
            response["fresh_policy"] = audit.ENUM_POLICY
        with pytest.raises(ValueError):
            v2.verify_response(root, sheet, response)
        return
    else:
        piece = audit.chunks(fresh, audit.ROW_POLICY)[0]
        raw, http = v2.replay_part(root, fresh, piece)
        if fault == "foreign_anchor":
            data = json.loads(raw["output"][0]["content"][0]["text"])
            rows = list(data["records"].values())
            rows[0]["checked_evidence_ids"] += rows[1]["checked_evidence_ids"]
            raw["output"][0]["content"][0]["text"] = canonical(data)
        else:
            raw["id"] = "resp_prior_fixture"
            parts[0]["response_id"] = raw["id"]
        # Isolate semantic checks after the separately tested retained receipt gate.
        monkeypatch.setattr(v2, "replay_part", lambda *args: (raw, http))
    with pytest.raises(ValueError):
        v2.compose(root, sheet, plan, parts)


@pytest.mark.parametrize(
    "fault",
    ["charge", "hold", "unknown", "retired", "job", "request", "dispatch", "receipt"],
)
def test_fresh_return_requires_unchanged_settled_accounting(prepared, fault):
    root, sheet, plan, parts, fresh, old = prepared
    piece = audit.chunks(fresh, audit.ROW_POLICY)[0]
    directory = root / "ner/campaign/attempts" / parts[0]["job_id"]
    if fault in {"charge", "hold", "unknown", "retired", "receipt"}:
        db = audit.budget.open_ledger(root / "ner/campaign")
        if fault == "charge":
            db.execute("UPDATE attempts SET assessed=assessed+1")
        elif fault in {"hold", "unknown"}:
            db.execute(
                "UPDATE attempts SET state=?",
                ("provider_hold" if fault == "hold" else fault,),
            )
        else:
            receipt = json.loads(
                db.execute("SELECT receipt_json FROM attempts").fetchone()[0]
            )
            receipt["state" if fault == "retired" else "response_id"] = (
                "provider_failed" if fault == "retired" else "foreign"
            )
            db.execute("UPDATE attempts SET receipt_json=?", (canonical(receipt),))
        db.close()
    else:
        name = {
            "job": "job.json",
            "request": "request.json",
            "dispatch": "dispatch-intent.json",
        }[fault]
        data = json.loads((directory / name).read_text())
        data["unexpected"] = True
        if fault == "job":
            data["kind"] = audit.ENUM_POLICY
        save(directory / name, data)
    with pytest.raises(ValueError):
        v2.replay_part(root, fresh, piece)


@pytest.mark.parametrize(
    "fault", ["other_policy", "orphan", "global_hold", "unsettled"]
)
def test_new_dispatch_preflight_rejects_rebilling_or_ambiguous_accounting(
    prepared, fault
):
    root, sheet, plan, parts, fresh, old = prepared
    directory = root / "ner/campaign/attempts" / parts[0]["job_id"]
    if fault == "other_policy":
        job = json.loads((directory / "job.json").read_text())
        job["kind"] = audit.ENUM_POLICY
        save(directory / "job.json", job)
    elif fault == "orphan":
        (directory.parent / "orphan").mkdir()
    else:
        db = audit.budget.open_ledger(root / "ner/campaign")
        if fault == "global_hold":
            db.execute("INSERT INTO campaign_hold VALUES(1,'fixture','fixture')")
        else:
            db.execute("UPDATE attempts SET state='reserved'")
        db.close()
    with pytest.raises(ValueError):
        v2.preflight_attempts(root, fresh)


@pytest.mark.parametrize(
    "method,schema",
    [
        (v2.POLICY, v2.POLICY),
        (v2.OLD_POLICY, v2.POLICY),
        (v2.POLICY, v2.OLD_POLICY),
        (
            "responses_case_reuse_source_audit/99",
            "responses_case_reuse_source_audit/99",
        ),
        ("unknown", v2.POLICY),
    ],
)
def test_reviewer_uses_strict_composite_version_route(prepared, method, schema):
    root, sheet, plan, parts, fresh, old = prepared
    response = v2.compose(root, sheet, plan, parts)
    response["schema"] = schema
    folder = root / "review-fixture"
    source = review._audit_input(root, sheet, digest(sheet))
    save(folder / "source-audit-input.json", source)
    save(folder / "audit-runs/fixture.json", response)
    output = response["audit"]
    decision = {
        **output,
        "schema": "aps-source-review/2",
        "reviewer": "synthetic fixture",
        "reviewer_kind": "model_assisted",
        "reviewer_provenance": dict(
            model="gpt-6-luna",
            version=response["model"],
            method=method,
            run_id=response["id"],
            input_sha256=digest(source),
            response_filename="fixture.json",
            response_sha256=digest(response),
        ),
    }
    if method == schema == v2.POLICY:
        assert (
            review._reviewer(root, folder, sheet, decision)[1]["case_reuse"]
            == response["case_reuse"]
        )
    else:
        with pytest.raises(ValueError):
            review._reviewer(root, folder, sheet, decision)


@pytest.mark.parametrize("state", ["held", "auditing"])
def test_new_route_cannot_dispatch_from_held_or_inactive_runtime(
    prepared, monkeypatch, state
):
    root, *_ = prepared
    save(root / "state/campaign/status.json", dict(state=state, action="audit"))
    save(root / "review-reference.json", dict(audit_request_policy=v2.POLICY))
    monkeypatch.setattr(
        audit,
        "load_runtime",
        lambda *args: pytest.fail("Credentials must not be opened"),
    )
    with pytest.raises(ValueError, match="controller_not_auditing|inactive_runtime"):
        audit.run_audit(
            root,
            root / "review-reference.json",
            profile_path="unused",
            budget_path="unused",
        )


def test_old_composite_and_repair_modules_remain_byte_identical():
    parent = (
        RELEASE.parent
        / "7d6e1bcac6546d3266d459343f11d9f26befcec3b9ce9c0345d400c819ef0cef"
    )
    for name in ["aps_case_audit.py", "aps_case_reuse.py", "aps_candidate_repair.py"]:
        relative = Path("site/ingestion/ingestion/materials_ner") / name
        assert (
            sha256((RELEASE / relative).read_bytes()).digest()
            == sha256((parent / relative).read_bytes()).digest()
        )
