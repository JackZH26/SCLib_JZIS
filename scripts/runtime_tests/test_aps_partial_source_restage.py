"""A new verifier runtime may move receipts, never change paid scientific scope."""

from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / "aps_ner_partial_source_restage.py"
SPEC = importlib.util.spec_from_file_location("partial_restage_test", PATH)
stage = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(stage)


def fixture():
    targets, rows = {}, []
    for kind, count in (("la", 2), ("ta", 7)):
        doi = stage.DOIS[kind]
        t = dict(
            old_packet_path=kind + "/old",
            packet_path=kind + "/new",
            old_packet_sha256=kind + "-old-packet",
            packet_sha256=kind + "-new-packet",
            old_capsule_sha256=kind + "-old-cap",
            capsule_sha256=kind + "-new-cap",
        )
        targets[doi] = t
        for i in range(count):
            rows.append(
                dict(
                    doi=doi,
                    row_id=f"{kind}-{i}",
                    window=0,
                    core={"tc": 2.5},
                    packet_path=t["old_packet_path"],
                    packet_sha256=t["old_packet_sha256"],
                    candidate_path="ner/campaign/repairs/"
                    + t["old_capsule_sha256"]
                    + "/candidates-0.json",
                )
            )
    rows.extend(
        dict(doi="10.1103/unrelated", row_id=str(i), core={"pressure": None})
        for i in range(89)
    )
    old = dict(
        rows=rows,
        coverage={
            doi: {"receipts": [t["old_packet_sha256"]], "all_members_reviewed": False}
            for doi, t in targets.items()
        },
        sampling={"limit": None},
    )
    new = deepcopy(old)
    for row in new["rows"][:9]:
        t = targets[row["doi"]]
        row.update(
            packet_path=t["packet_path"],
            packet_sha256=t["packet_sha256"],
            candidate_path="ner/campaign/repairs/"
            + t["capsule_sha256"]
            + "/candidates-0.json",
        )
    for doi, t in targets.items():
        new["coverage"][doi]["receipts"] = [t["packet_sha256"]]
    return old, new, targets


def test_only_the_nine_source_rows_move():
    old, new, targets = fixture()
    stage.sheet_equivalence(old, new, targets)


@pytest.mark.parametrize(
    "field,value",
    [
        ("row_id", "replacement"),
        ("core", {"tc": 2.6}),
        ("window", 1),
        ("packet_path", "foreign"),
        ("candidate_path", "foreign"),
        ("packet_sha256", "foreign"),
        ("doi", "foreign"),
    ],
)
def test_receipt_migration_cannot_hide_scientific_or_identity_changes(field, value):
    old, new, targets = fixture()
    new["rows"][0][field] = value
    with pytest.raises(ValueError, match="full_sheet_semantics_changed"):
        stage.sheet_equivalence(old, new, targets)


@pytest.mark.parametrize(
    "change", ["unrelated", "sampling", "coverage", "drop", "duplicate"]
)
def test_full_sheet_not_only_selected_cases_is_bound(change):
    old, new, targets = fixture()
    if change == "unrelated":
        new["rows"][10]["core"]["pressure"] = 0
    elif change == "sampling":
        new["sampling"]["limit"] = 15
    elif change == "coverage":
        new["coverage"][stage.DOIS["la"]]["all_members_reviewed"] = True
    elif change == "drop":
        new["rows"].pop()
    else:
        new["rows"][-1] = deepcopy(new["rows"][0])
    with pytest.raises(ValueError, match="full_sheet_semantics_changed"):
        stage.sheet_equivalence(old, new, targets)


def test_unknown_source_target_rejected():
    old, new, targets = fixture()
    targets["10.1103/unrelated"] = targets[stage.DOIS["la"]]
    with pytest.raises(ValueError, match="target_paper_scope"):
        stage.sheet_equivalence(old, new, targets)


def test_packet_keeps_empty_window_and_original_paid_attempt():
    old = dict(
        offline_repair="old", attempts=[{"id": "paid0"}, {"id": "paid1", "records": []}]
    )
    new = {**old, "offline_repair": "new"}
    stage.packet_equivalence(old, new)
    new = deepcopy(new)
    new["attempts"].pop()
    with pytest.raises(ValueError, match="packet_paid_source_changed"):
        stage.packet_equivalence(old, new)


def compilers():
    return {"aps_review.py": "old", "core_tc.py": "same"}, {
        "aps_review.py": "new",
        "core_tc.py": "same",
    }


def test_capsule_rederived_proof_and_original_history_unchanged():
    a, b = compilers()
    old = dict(
        compiler=a, proof={"question": "original question", "old_negative": True}
    )
    new = {**old, "compiler": b}
    stage.capsule_equivalence(old, new, a, b)
    new = deepcopy(new)
    new["proof"]["old_negative"] = False
    with pytest.raises(ValueError, match="capsule_source_semantics_changed"):
        stage.capsule_equivalence(old, new, a, b)


@pytest.mark.parametrize("change", ["extra", "parser", "nochange", "foreign"])
def test_manifest_change_scope_is_not_a_general_compatibility_bypass(change):
    a, b = compilers()
    old = dict(compiler=a, proof={})
    if change == "extra":
        b["unknown.py"] = "unknown"
    elif change == "parser":
        b["core_tc.py"] = "changed"
    elif change == "nochange":
        b = deepcopy(a)
    new = dict(compiler=deepcopy(b), proof={})
    if change == "foreign":
        new["compiler"]["aps_review.py"] = "unbound"
    with pytest.raises(ValueError, match="compiler_"):
        stage.capsule_equivalence(old, new, a, b)


@pytest.mark.parametrize(
    "change", ["context", "question", "pressure", "anchor", "drop"]
)
def test_every_source_case_retains_full_scientific_scope(change):
    old_sheet, new_sheet, _ = fixture()
    old = dict(
        sheet_sha256=stage.digest(old_sheet),
        cases=[
            dict(
                row_id=str(i),
                original_context=["first", "last"],
                source_scope_question="applicability?",
                core_to_verify={"pressure": {"relative_error": 5}},
                anchors={"e": "quote"},
            )
            for i in range(15)
        ],
    )
    new = {**deepcopy(old), "sheet_sha256": stage.digest(new_sheet)}
    stage.source_equivalence(old, new, old_sheet, new_sheet)
    if change == "context":
        new["cases"][0]["original_context"].pop()
    elif change == "question":
        new["cases"][0]["source_scope_question"] = "assume criterion applies"
    elif change == "pressure":
        new["cases"][0]["core_to_verify"]["pressure"] = {"absolute_error": 2.945}
    elif change == "anchor":
        new["cases"][0]["anchors"]["foreign"] = "quote"
    else:
        new["cases"].pop()
    with pytest.raises(ValueError, match="full_source_cases_changed"):
        stage.source_equivalence(old, new, old_sheet, new_sheet)


def test_historical_partition_cannot_drop_indeterminate_or_retired_record():
    source = {"cases": []}
    old = dict(
        target_input_sha256="old",
        reused=["correct", "indeterminate"],
        retired=["foreign"],
    )
    new = {**old, "target_input_sha256": stage.digest(source)}
    stage.partition_equivalence(old, new, source)
    for key in ("reused", "retired"):
        changed = {**new, key: []}
        with pytest.raises(ValueError, match="partial_history_partition_changed"):
            stage.partition_equivalence(old, changed, source)


@pytest.mark.parametrize("change", ["body", "cost", "job", "drop"])
def test_new_source_identity_cannot_expand_or_repeat_request(change):
    old = [
        dict(
            job_id=str(i),
            request={"input": "original", "store": False},
            worst_nanodollars=100,
        )
        for i in range(2)
    ]
    new = [{**deepcopy(r), "job_id": "new" + r["job_id"]} for r in old]
    stage.requests_equivalence(old, new)
    if change == "body":
        new[0]["request"]["input"] = "expanded"
    elif change == "cost":
        new[0]["worst_nanodollars"] = 1
    elif change == "job":
        new[0]["job_id"] = old[0]["job_id"]
    else:
        new.pop()
    with pytest.raises(ValueError, match="request_count|serialized_paid_scope_changed"):
        stage.requests_equivalence(old, new)
