"""The new finalized scope must not inherit an old partial gate by accident."""

from copy import deepcopy
import importlib.util
import json
import os
from pathlib import Path
import sqlite3

import pytest

import aps_ner_wn_registration_prepare as p
import aps_ner_wn_registration_execute as executor
import aps_ner_prepare_wn_successor_release as builder
from ingestion.materials_ner import aps_review as review

W = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "ingestion.materials_ner.aps_wn_review_successor",
    W / builder.MODULE,
)
c = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(c)


@pytest.fixture(scope="module")
def inputs():
    root = Path(os.environ["APS_WN_SUCCESSOR_TEST_ROOT"])
    stage, values = p.native.load_stage(root)
    old = json.loads((root / f"reviews/{c.BATCH}/{c.OLD_SHEET}/sheet.json").read_text())
    return root, stage, values, old


@pytest.fixture
def finalized(inputs):
    # Pure evaluation-boundary fixture, not a fabricated production final.
    values = inputs[2]
    sheet, decision = values["sheet"], values["staged-decision"]
    outcomes = {r["row_id"]: r["disposition"] for r in decision["records"]}
    states = {r["row_id"]: outcomes.get(r["row_id"], "quarantined") for r in sheet["rows"]}
    evaluation = dict(batch_id=c.BATCH, sheet_sha256=c.SHEET, decision_sha256=c.DECISION,
                      scientific_acceptance=True, synthetic_only=False, batch_disposition="accepted",
                      published=False, database_committed=False, full_paper_recall_measured=False,
                      independent_expert_gold=False, metric=review._metric(dict(correct=14, incorrect=0, indeterminate=1)),
                      reviewer_provenance=values["verified-reviewer-provenance"], row_dispositions=states)
    rows = {r["row_id"]: r for r in sheet["rows"]}
    handoff = dict(schema="aps-private-reviewed-handoff/1", batch_id=c.BATCH, review_sheet_sha256=c.SHEET,
                   decision_sha256=c.DECISION, evaluation_sha256=c.digest(evaluation), source_class="aps_harvest",
                   destination="local_only", database_committed=False, published=False,
                   rows=[{**rows[rid], "quality_status": status} for rid, status in states.items() if status != "quarantined"])
    return deepcopy((sheet, decision, evaluation, handoff))


def test_finite_disclosed_result_validates(finalized):
    c.validate_final(*finalized)
    assert len(finalized[3]["rows"]) == 14


@pytest.mark.parametrize("field,value", [("scientific_acceptance", False), ("synthetic_only", True),
                                         ("published", True), ("database_committed", True),
                                         ("full_paper_recall_measured", True), ("independent_expert_gold", True)])
def test_final_cannot_claim_larger_acceptance(finalized, field, value):
    finalized[2][field] = value
    with pytest.raises(ValueError, match="finite_source_evaluation"):
        c.validate_final(*finalized)


def test_indeterminate_stays_in_denominator(finalized):
    finalized[2]["metric"].update(n=14, indeterminate=0)
    with pytest.raises(ValueError, match="complete_denominator"):
        c.validate_final(*finalized)


@pytest.mark.parametrize("field,value", [("new_independent_votes", 1), ("source_identity_merged", True),
                                         ("new_provider_calls", 1), ("denominator", 14)])
def test_provenance_cannot_be_promoted(finalized, field, value):
    finalized[2]["reviewer_provenance"]["scoped_claim_reuse"][field] = value
    with pytest.raises(ValueError, match="derived_provenance"):
        c.validate_final(*finalized)


def test_handoff_cannot_drop_other_accepted_rows(finalized):
    finalized[3]["rows"].pop()
    with pytest.raises(ValueError, match="exact_handoff"):
        c.validate_final(*finalized)


def test_negative_or_held_rows_cannot_be_promoted(finalized):
    states = finalized[2]["row_dispositions"]
    states[next(k for k, v in states.items() if v == "quarantined")] = "accepted"
    with pytest.raises(ValueError, match="row_dispositions"):
        c.validate_final(*finalized)


def test_exact_single_packet_relation(inputs):
    c.scope(c.packets(inputs[3]), c.packets(inputs[2]["sheet"]))


def test_other_doi_changes_are_rejected(inputs):
    old, new = c.packets(inputs[3]), c.packets(inputs[2]["sheet"])
    new[next(k for k in new if k != c.DOI)] = "0" * 64
    with pytest.raises(ValueError, match="only_fixed_wn_packet"):
        c.scope(old, new)


def test_old_and_unrelated_scopes_keep_original_entry(inputs, monkeypatch):
    calls = []
    monkeypatch.setattr(c.incomplete, "replay_if_present", lambda *args: calls.append(args) or "original")
    root = inputs[0]
    old = c.packets(inputs[3])
    assert c.replay_if_present(root, c.BATCH, old) == "original"
    assert c.replay_if_present(root, "other", {}) == "original"
    assert calls == [(root, c.BATCH, old), (root, "other", {})]


def test_staged_review_cannot_satisfy_missing_successor(tmp_path, inputs):
    with pytest.raises(FileNotFoundError):
        c.replay_if_present(tmp_path, c.BATCH, c.packets(inputs[2]["sheet"]))


def test_unknown_scope_is_rejected_before_replay(tmp_path):
    with pytest.raises(ValueError, match="unknown_revised_scope"):
        c.replay_if_present(tmp_path, c.BATCH, {c.DOI: "foreign"})


def test_candidate_changes_only_control_and_preserves_all_compilers(inputs):
    root = inputs[0]
    parent = root.parent / "materials-aps-ner-software/releases" / builder.PARENT / "site"
    manifest = json.loads((parent.parent / "manifest.json").read_text())
    content = {k: (parent / k).read_bytes() for k in manifest["files"]}
    new = builder.transform(content, (W / builder.MODULE).read_bytes())
    assert [k for k in content if new[k] != content[k]] == [builder.CAMPAIGN]
    assert set(new) - set(content) == {builder.MODULE}
    assert new[builder.CAMPAIGN].count(b"pending_source_audit(") == 3
    assert b"incomplete.replay_if_present(" not in new[builder.CAMPAIGN]
    with pytest.raises(ValueError, match="parent_control_changed"):
        builder.transform(new, new[builder.MODULE])


def queue_fixture(tmp_path, inputs):
    original = p.rows(inputs[0], "state/campaign/queue.sqlite3", "papers", "ordinal")
    path = tmp_path / "state/campaign/queue.sqlite3"
    path.parent.mkdir(parents=True)
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE papers (ordinal INTEGER PRIMARY KEY, doi TEXT, state TEXT, batch_id TEXT, packet_path TEXT, details TEXT)")
        db.executemany("INSERT INTO papers VALUES (:ordinal,:doi,:state,:batch_id,:packet_path,:details)", original)
    new_path = str(inputs[0] / inputs[1]["packet_path"])
    return original, p.queue_plan(original, new_path)


def test_sqlite_one_row_change_and_new_session_readback(tmp_path, inputs):
    before, replacement = queue_fixture(tmp_path, inputs)
    executor.install_queue(tmp_path, before, replacement)
    after = p.rows(tmp_path, "state/campaign/queue.sqlite3", "papers", "ordinal")
    assert sum(a != b for a, b in zip(before, after, strict=True)) == 1
    assert c.digest(after) == replacement["proposed_queue_sha256"]


def test_sqlite_concurrent_change_aborts_without_partial_update(tmp_path, inputs):
    before, replacement = queue_fixture(tmp_path, inputs)
    with sqlite3.connect(tmp_path / "state/campaign/queue.sqlite3") as db:
        db.execute("UPDATE papers SET state='foreign' WHERE ordinal=478")
    with pytest.raises(ValueError, match="queue_compare_and_swap"):
        executor.install_queue(tmp_path, before, replacement)
    after = p.rows(tmp_path, "state/campaign/queue.sqlite3", "papers", "ordinal")
    assert next(r for r in after if r["ordinal"] == 477) == replacement["before"]
