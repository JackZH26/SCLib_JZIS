"""Completed source review, passing its threshold and coverage are distinct."""

from copy import deepcopy
import json
import os
from pathlib import Path

import pytest

import aps_ner_acceptance_matrix as c


@pytest.fixture
def retained():
    if not os.environ.get("APS_ACCEPTANCE_MATRIX_ROOT"):
        pytest.skip("requires explicitly selected retained private APS fixtures")
    root = Path(os.environ["APS_ACCEPTANCE_MATRIX_ROOT"])
    batch = "4a0c0fc497959252f22fe4155f3ce8e26fd0ecc88b4bc5e436a2c07592a66810"
    ref = json.loads((root / f"state/campaign/audit-current/{batch}.json").read_text())
    report = json.loads(Path(ref["report_path"]).read_text())
    folder = root / "reviews" / batch / report["sheet_sha256"]
    sheet = json.loads((folder / "sheet.json").read_text())
    decision = json.loads((folder / f"decision-{report['decision_sha256']}.json").read_text())
    return sheet, report, decision


def test_complete_quarantined_audit_does_not_become_missing_or_passed(retained):
    result = c.summarize(*retained)
    assert result["source_adjudication_complete"] is True
    assert result["source_gate"] == "completed_but_quarantined"
    assert result["source_batch_threshold_passed"] is False
    assert result["verdict_counts"] == dict(correct=6, incorrect=1, indeterminate=1)
    assert result["full_paper_recall_measured"] is False
    assert result["native_production_admitted"] is False


def test_aggregate_precision_cannot_promote_failed_batch(retained):
    sheet, report, decision = deepcopy(retained)
    report["scientific_acceptance"] = True
    with pytest.raises(ValueError, match="batch_admission"):
        c.summarize(sheet, report, decision)


@pytest.mark.parametrize("mutation", ["drop_indeterminate", "drop_incorrect", "change_denominator"])
def test_every_verdict_remains_in_denominator(retained, mutation):
    sheet, report, decision = deepcopy(retained)
    if mutation == "change_denominator":
        report["metric"]["n"] = 7
    else:
        decision["records"] = [r for r in decision["records"] if r["verdict"] != mutation.removeprefix("drop_")]
        report["decision_sha256"] = c.digest(decision)
    with pytest.raises(ValueError, match="individual_adjudication_incomplete|metric_denominator"):
        c.summarize(sheet, report, decision)


def test_negative_cannot_be_promoted_with_unchanged_metric(retained):
    sheet, report, decision = deepcopy(retained)
    rid = next(r["row_id"] for r in decision["records"] if r["verdict"] == "incorrect")
    report["row_dispositions"][rid] = "accepted"
    with pytest.raises(ValueError, match="negative_promoted"):
        c.summarize(sheet, report, decision)


def test_held_row_cannot_become_accepted(retained):
    sheet, report, decision = deepcopy(retained)
    rid = next(r["row_id"] for r in sheet["rows"] if r["status"] == "held")
    report["row_dispositions"][rid] = "accepted"
    with pytest.raises(ValueError, match="held_promoted"):
        c.summarize(sheet, report, decision)


def test_unreviewed_eligible_row_is_rejected(retained):
    sheet, report, decision = deepcopy(retained)
    sheet["sample_row_ids"].pop()
    with pytest.raises(ValueError, match="incomplete_eligible_scope"):
        c.summarize(sheet, report, decision)


def test_same_diagnostic_cannot_rebill_after_repacking():
    case = dict(doi="10.1103/example", extraction_job_id="j", source_response_sha256="r",
                core_to_verify=dict(review_kind="no_target_window", claim="same claim"),
                row_id="old", anchors={"a": "old"}, original_context=["old"])
    changed = {**case, "row_id": "new", "anchors": {"b": "fragment"}, "context_part": dict(index=1, count=3)}
    assert c.claim_key(case) == c.claim_key(changed)
    assert c.claim_key(case) != c.claim_key({**case, "extraction_job_id": "another actual paid window"})


def test_source_and_coverage_verdicts_are_different_claims():
    base = dict(doi="d", extraction_job_id="j", source_response_sha256="r")
    assert c.claim_key(dict(base, core_to_verify=dict(review_kind="held_candidate", raw_candidate={"Tc": 3}))) != c.claim_key(
        dict(base, core_to_verify=dict(review_kind="no_target_window", claim="No primary measured Tc")))
