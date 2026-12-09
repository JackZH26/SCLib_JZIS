"""Question deduplication uses original sources and disposable retained returns."""

from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
spec = importlib.util.spec_from_file_location(
    "coverage_admission_subject",
    Path(__file__).parents[1] / "aps_ner_mainline_coverage_admission.py",
)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def case(kind="held_candidate"):
    core = (
        dict(review_kind=kind, raw_candidate=dict(tc="13 K", origin="cited"))
        if kind == "held_candidate"
        else dict(
            review_kind=kind, claim="No primary measured numerical Tc in this window."
        )
    )
    return dict(
        row_id="a" * 64,
        doi="10.1103/synthetic",
        extraction_job_id="b" * 64,
        source_response_sha256="c" * 64,
        core_to_verify=core,
        anchors={"d" * 64: {}},
        context_ids=["e" * 64],
    )


@pytest.mark.parametrize("kind", ["held_candidate", "no_target_window"])
def test_row_policy_part_and_packing_changes_do_not_create_new_question(kind):
    old = case(kind)
    changed = dict(
        old,
        row_id="f" * 64,
        context_ids=["0" * 64],
        anchors={"1" * 64: {}},
        context_part=dict(index=2, count=7),
        doi=old["doi"].upper(),
    )
    assert m.question(old) == m.question(changed)


def test_reworded_empty_window_claim_is_still_the_original_question():
    a = case("no_target_window")
    b = deepcopy(a)
    b["core_to_verify"]["claim"] = "Rephrased: this original window has no primary Tc."
    assert m.question(a) == m.question(b)


def test_original_fact_is_bound_without_claiming_scientific_equivalence():
    a = case()
    b = deepcopy(a)
    b["core_to_verify"]["raw_candidate"]["tc"] = "14 K"
    assert m.question(a) != m.question(b)
    assert m.question(a) != m.question(case("no_target_window"))


@pytest.mark.parametrize(
    "field,value",
    [
        ("extraction_job_id", "missing"),
        ("source_response_sha256", None),
        ("doi", "foreign"),
        ("core_to_verify", {}),
    ],
)
def test_missing_source_identity_or_question_never_passes(field, value):
    with pytest.raises(ValueError):
        m.question({**case(), field: value})


def test_duplicate_original_questions_with_different_row_ids_are_not_paid_twice():
    a = case()
    with pytest.raises(ValueError, match="duplicate_or_empty"):
        m.proposed_questions(dict(cases=[a, {**a, "row_id": "f" * 64}]))


def test_one_prior_split_part_blocks_repacking_the_whole_question():
    instructions = "Synthetic coverage instructions."
    old = {**case(), "context_part": dict(index=1, count=3)}
    body = dict(input=instructions + json.dumps(dict(cases=[old], contexts={})))
    assert m.historical_questions(
        body, "responses_coverage_calibration/1", instructions
    ) == {m.question(case())}
    assert m.historical_questions(body, "renamed-policy", instructions) == {
        m.question(case())
    }


def test_positive_row4_and_visual_review_are_not_coverage_questions():
    assert (
        m.historical_questions(
            dict(input="positive source review"),
            "responses_chunked_source_audit/4",
            "coverage",
        )
        == set()
    )
    assert (
        m.historical_questions(
            dict(input=[{"type": "image"}]), "visual-audit", "coverage"
        )
        == set()
    )
    with pytest.raises(ValueError, match="unrecognized_historical"):
        m.historical_questions(
            dict(input="unknown"), "responses_coverage_calibration/3", "coverage"
        )


@pytest.fixture
def retained(tmp_path, monkeypatch):
    audit = pytest.importorskip("ingestion.materials_ner.aps_ner_audit")
    root = tmp_path

    def save(job, body, folder=None):
        folder = folder or root / "ner/campaign/attempts" / job
        folder.mkdir(parents=True)
        raw = dict(
            id="resp-" + job,
            status="completed",
            model="gpt-6-luna",
            service_tier="default",
            usage=dict(input_tokens=1, output_tokens=1),
        )
        http = dict(
            http_status=200, request_body_sha256=m.pin(body), response_sha256=m.pin(raw)
        )
        for name, value in [
            ("request.json", body),
            ("provider-response.json", raw),
            ("http-receipt.json", http),
        ]:
            (folder / name).write_bytes(m.canonical(value))
        return dict(
            job_id=job,
            response_id=raw["id"],
            response_sha256=http["response_sha256"],
            http=http,
        )

    old = case()
    body = dict(
        input=audit.COVERAGE_INSTRUCTIONS
        + m.canonical(dict(cases=[old], contexts={})).decode()
    )
    receipt = save("old", body)
    (root / "ner/campaign/attempts/old/job.json").write_bytes(
        m.canonical(dict(kind=audit.COVERAGE_ENUM_POLICY))
    )
    baselines = [
        dict(
            job_id="baseline:" + str(i),
            doi="synthetic-connectivity:" + str(i),
            receipt_json=json.dumps(dict(original=i)),
        )
        for i in range(2)
    ]
    receipt_pilot = save(
        "pilot", dict(input="original pilot"), root / "ner/pilot/attempts/pilot"
    )
    baselines.append(
        dict(
            job_id="baseline:pilot",
            doi="10.1103/pilot",
            receipt_json=json.dumps(receipt_pilot),
        )
    )
    baseline_path = root / "original-ledger.json"
    baseline_path.write_bytes(m.canonical(baselines))
    initial = dict(
        ledger_baseline=dict(path=str(baseline_path), sha256=m.pin(baselines))
    )
    plan_pin = m.pin(initial)
    monkeypatch.setattr(m, "FIRST_PLAN", plan_pin)
    folder = root / "control/continuations"
    folder.mkdir(parents=True)
    (folder / (plan_pin + ".json")).write_bytes(m.canonical(initial))
    entries = baselines + [
        dict(job_id="old", doi="coverage:old", receipt_json=json.dumps(receipt))
    ]
    future = {**case(), "extraction_job_id": "f" * 64}
    source = dict(cases=[future])
    requests = [dict(request_sha256=m.pin(dict(input="new future request")))]
    return root, entries, source, requests, body


def test_complete_history_retains_baseline_omissions_and_paid_return_proofs(retained):
    root, entries, source, requests, _ = retained
    before = deepcopy(entries)
    result = m.history(root, entries, source, requests)
    assert result["new_dispatch_permitted"] is True
    assert result["retained_request_files"] == 2
    assert result["coverage_request_files"] == 1
    assert len(result["original_synthetic_request_omissions"]) == 2
    assert entries == before


def test_history_returns_collision_evidence_without_repairing_or_retrying(retained):
    root, entries, source, requests, _ = retained
    source["cases"] = [{**case(), "row_id": "9" * 64}]
    result = m.history(root, entries, source, requests)
    assert result["new_dispatch_permitted"] is False
    assert result["partial_prior_question_requires_read_only_resolution"] is True
    assert result["collisions"][0]["job_id"] == "old"


@pytest.mark.parametrize(
    "mutation", ["request", "raw", "receipt", "baseline", "missing", "orphan"]
)
def test_changed_paid_history_is_global_and_never_repaired(retained, mutation):
    root, entries, source, requests, _ = retained
    folder = root / "ner/campaign/attempts/old"
    if mutation in {"request", "raw"}:
        path = folder / (
            "request.json" if mutation == "request" else "provider-response.json"
        )
        body = json.loads(path.read_text())
        body["changed"] = True
        path.write_bytes(m.canonical(body))
    elif mutation == "receipt":
        body = json.loads(entries[-1]["receipt_json"])
        body["response_id"] = "foreign"
        entries[-1]["receipt_json"] = json.dumps(body)
    elif mutation == "baseline":
        entries[0]["changed"] = True
    elif mutation == "missing":
        (folder / "request.json").unlink()
    else:
        folder = root / "ner/campaign/attempts/orphan"
        folder.mkdir()
        (folder / "request.json").write_text('{"input":"not dispatched"}')
        (folder / "dispatch-intent.json").write_text("{}")
    with pytest.raises(ValueError):
        m.history(root, entries, source, requests)
