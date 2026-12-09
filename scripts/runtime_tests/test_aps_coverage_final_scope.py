"""Final selection and retained negative evidence must survive coverage replay."""
from copy import deepcopy
import ast
import hashlib
import inspect
import os
from pathlib import Path

import pytest

import aps_ner_coverage_final_scope as scope


@pytest.fixture
def root():
    if not os.environ.get("APS_ACCEPTANCE_MATRIX_ROOT"):
        pytest.skip("requires explicitly selected retained private APS fixtures")
    return Path(os.environ["APS_ACCEPTANCE_MATRIX_ROOT"])


def test_final_failed_batch_wins_over_old_preparation(root):
    sheet, binding = scope.select_final(root, "4a0c0fc497959252f22fe4155f3ce8e26fd0ecc88b4bc5e436a2c07592a66810")
    assert binding["sheet_sha256"] == "27e20816bc209931436eef2692e480e9814042cfa411f2d1b8876844d72254b5"
    assert binding["source_batch_accepted"] is False
    assert sheet["sampling"]["limit"] is None
    assert len(sheet["sample_row_ids"]) == 8


@pytest.fixture
def retained_sheet(root):
    return scope.select_final(root, "532b06b600dec40dfe20f85e6325af2adcd1ea8f1f541a506a270e0503bdd2fb")[0]


def test_retained_indeterminate_forwarded_to_real_validator(root, retained_sheet):
    selected = {d: c["receipts"][0] for d, c in retained_sheet["coverage"].items()}
    def replay(*args):
        assert args[6] == retained_sheet["retained_source_quarantines"]
        assert args[6][0]["source_verdict"]["verdict"] == "indeterminate"
        return retained_sheet
    scope.replay_sheet(root, retained_sheet, selected, replay)


@pytest.mark.parametrize("change", ["drop_quarantine", "change_verdict", "change_source"])
def test_changed_replay_is_never_accepted(root, retained_sheet, change):
    replay = deepcopy(retained_sheet)
    if change == "drop_quarantine":
        del replay["retained_source_quarantines"]
    elif change == "change_verdict":
        replay["retained_source_quarantines"][0]["source_verdict"]["verdict"] = "correct"
    else:
        replay["rows"][0]["source_result_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="coverage_final_source_replay_changed"):
        scope.replay_sheet(root, retained_sheet, {}, lambda *args: replay)


def test_unknown_context_has_no_legacy_fallback(root, retained_sheet):
    retained_sheet["review_context_policy"] = "aps-source-review-context/unknown"
    with pytest.raises(ValueError, match="unknown_coverage_review_context"):
        scope.replay_sheet(root, retained_sheet, {}, lambda *args: retained_sheet)


def test_empty_review_remains_unaccepted(root):
    sheet, binding = scope.select_final(root, "2a17bc4131f8d1e7c19bd5f89f83922270a5af4e29d8b9e38a36e1c6361bc9d4")
    assert not sheet["sample_row_ids"]
    assert binding["source_batch_accepted"] is False


def test_paid_fact_scope_and_context_derivation_unchanged():
    from ingestion.materials_ner import aps_coverage_calibration as original
    module = Path(original.__file__).read_text()
    source = module[module.index("def prepare("):module.index("\n\ndef diagnostic_rows")]
    assert hashlib.sha256(source.encode()).hexdigest() == scope.UPSTREAM_PREPARE_SHA256
    def derivation(text):
        text = text.replace("from .aps_candidate_addition import", "from ingestion.materials_ner.aps_candidate_addition import")
        tree = ast.parse(text)
        loop = next(n for n in ast.walk(tree) if isinstance(n, ast.For) and isinstance(n.target, ast.Name)
                    and n.target.id == "work")
        return ast.dump(loop, include_attributes=False)
    assert derivation(source) == derivation(inspect.getsource(scope.prepare))
