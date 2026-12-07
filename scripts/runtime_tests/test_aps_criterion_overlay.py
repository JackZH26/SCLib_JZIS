"""Changed correct and incorrect cases must both receive new identities."""

from copy import deepcopy
import importlib.util
from pathlib import Path
import sys

import pytest

from ingestion.materials_ner.contract import digest

SITE = Path(__file__).resolve().parents[2]
sys.path.append(str(SITE / "scripts"))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


load(
    "ingestion.materials_ner.aps_tc_value_not_criterion",
    SITE / "ingestion/ingestion/materials_ner/aps_tc_value_not_criterion.py",
)
overlay = load(
    "ingestion.materials_ner._criterion_overlay_test",
    SITE / "ingestion/ingestion/materials_ner/aps_tc_value_criterion_overlay.py",
)
stage = load(
    "criterion_stage_test", SITE / "scripts/aps_ner_criterion_overlay_stage.py"
)
release = load(
    "criterion_release_test",
    SITE / "scripts/aps_ner_prepare_criterion_overlay_release.py",
)


def history():
    parent = dict(
        batch_id="batch",
        doi="10.0000/fixture",
        capture_id="capture",
        bundle_sha256="bundle",
        member={"sha256": "xml"},
    )
    original = {
        "records": [
            dict(result_id=rid, source_result_sha256=rid + "-fact")
            for rid in ("r1", "r2")
        ]
    }
    sheet = {
        "rows": [
            dict(
                row_id=rid,
                doi=parent["doi"],
                result_id=rid,
                window=0,
                candidate_sha256=digest(row),
                packet_sha256=digest(parent),
                capture_id="capture",
                bundle_sha256="bundle",
                member_sha256="xml",
                source_result_sha256=row["source_result_sha256"],
            )
            for rid, row in zip(("r1", "r2"), original["records"], strict=True)
        ]
    }
    decision = {
        "records": [
            dict(
                row_id=rid,
                verdict=verdict,
                source_checked=True,
                disposition="accepted" if verdict == "correct" else "quarantined",
            )
            for rid, verdict in overlay.RESULTS.items()
        ]
    }
    basis = dict(
        batch_id="batch",
        sheet_sha256=digest(sheet),
        decision_sha256=digest(decision),
        rows={"r1": "r1", "r2": "r2"},
    )
    return parent, original, basis, sheet, decision


def test_correct_history_is_preserved_without_becoming_new_acceptance():
    parent, original, basis, sheet, decision = history()
    before = deepcopy((parent, original, basis, sheet, decision))
    result = overlay.validate_history(parent, original, 0, basis, sheet, decision)
    assert (parent, original, basis, sheet, decision) == before
    assert result["r1"]["prior_verdict"]["verdict"] == "correct"
    assert result["r1"]["prior_verdict"]["disposition"] == "accepted"
    assert result["r2"]["prior_verdict"]["verdict"] == "incorrect"


def test_definition_matches_exact_bound_source_including_publisher_whitespace():
    literal = "The Tc of this sample, named S1NbN, was 11.2\u00a0K [Fig.\u00a03(b)]."
    definition = dict(criterion="unspecified", criterion_raw=literal)
    overlay.validate_definition(definition, {"source_literal": literal})
    with pytest.raises(ValueError, match="original_definition_changed"):
        overlay.validate_definition(
            {**definition, "criterion_raw": literal.replace("\u00a0", " ")},
            {"source_literal": literal},
        )
    with pytest.raises(ValueError, match="original_definition_changed"):
        overlay.validate_definition(
            {**definition, "criterion": "midpoint"}, {"source_literal": literal}
        )


@pytest.mark.parametrize(
    "field,value",
    [
        ("doi", "10.0000/foreign"),
        ("result_id", "r9"),
        ("window", 1),
        ("candidate_sha256", "foreign"),
        ("packet_sha256", "foreign"),
        ("capture_id", "foreign"),
        ("bundle_sha256", "foreign"),
        ("member_sha256", "foreign"),
        ("source_result_sha256", "foreign"),
    ],
)
def test_history_cannot_be_rebound_to_another_source(field, value):
    parent, original, basis, sheet, decision = history()
    sheet["rows"][0][field] = value
    basis["sheet_sha256"] = digest(sheet)
    with pytest.raises(ValueError, match="history_does_not_cover"):
        overlay.validate_history(parent, original, 0, basis, sheet, decision)


@pytest.mark.parametrize(
    "field,value",
    [
        ("verdict", "incorrect"),
        ("verdict", "indeterminate"),
        ("disposition", "quarantined"),
        ("source_checked", False),
    ],
)
def test_old_correct_cannot_be_rewritten_to_fit_a_negative_repair(field, value):
    parent, original, basis, sheet, decision = history()
    decision["records"][0][field] = value
    basis["decision_sha256"] = digest(decision)
    with pytest.raises(ValueError, match="history_does_not_cover"):
        overlay.validate_history(parent, original, 0, basis, sheet, decision)


def partition():
    return dict(
        reused_cases=[
            dict(
                row_id=f"old{i}",
                source_verdict=dict(verdict="correct", source_checked=True),
            )
            for i in range(5)
        ]
        + [
            dict(
                row_id=stage.INDETERMINATE,
                source_verdict=dict(verdict="indeterminate", source_checked=True),
            )
        ],
        fresh_row_ids=["new-r1", "new-r2"],
    )


def test_changed_old_correct_is_fresh_and_indeterminate_stays_in_denominator():
    plan = partition()
    stage.check_partition(plan, ["new-r1", "new-r2"])
    assert (
        sum(r["source_verdict"]["verdict"] == "correct" for r in plan["reused_cases"])
        + 2
        == 7
    )


@pytest.mark.parametrize(
    "fault",
    [
        "old_correct_reused",
        "missing_old",
        "duplicate_old",
        "missing_fresh",
        "duplicate_fresh",
        "foreign_fresh",
        "overlap",
        "indeterminate_promoted",
        "unchecked",
    ],
)
def test_false_passes_or_incomplete_six_plus_two_partition_are_rejected(fault):
    plan = partition()
    if fault == "old_correct_reused":
        plan["reused_cases"].append(
            dict(
                row_id="old-r1",
                source_verdict=dict(verdict="correct", source_checked=True),
            )
        )
        plan["fresh_row_ids"].pop()
    elif fault == "missing_old":
        plan["reused_cases"].pop()
    elif fault == "duplicate_old":
        plan["reused_cases"][0] = plan["reused_cases"][1]
    elif fault == "missing_fresh":
        plan["fresh_row_ids"].pop()
    elif fault == "duplicate_fresh":
        plan["fresh_row_ids"][-1] = "new-r1"
    elif fault == "foreign_fresh":
        plan["fresh_row_ids"][-1] = "foreign"
    elif fault == "overlap":
        plan["reused_cases"][0]["row_id"] = "new-r1"
    elif fault == "indeterminate_promoted":
        plan["reused_cases"][-1]["source_verdict"]["verdict"] = "correct"
    else:
        plan["reused_cases"][0]["source_verdict"]["source_checked"] = False
    with pytest.raises(ValueError):
        stage.check_partition(plan, ["new-r1", "new-r2"])


def test_candidate_router_retains_parent_and_only_adds_explicit_new_schema():
    content = {
        release.ROUTER: b"def verify():\n    capsule = read_object(folder/'repair.json')\n    return 'old-route'\n",
        "untouched.py": b"pass\n",
    }
    before = deepcopy(content)
    modules = {n: b"pass\n" for n in release.MODULES}
    changed = release.transform(content, modules)
    assert content == before and changed["untouched.py"] == content["untouched.py"]
    assert b"aps-tc-value-criterion-overlay-capsule/1" in changed[release.ROUTER]
    assert b"return 'old-route'" in changed[release.ROUTER]
    with pytest.raises(ValueError):
        release.transform(changed, modules)
