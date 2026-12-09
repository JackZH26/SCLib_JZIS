"""Administrative isolation must not become source acceptance or throughput."""

from contextlib import contextmanager
from copy import deepcopy
import importlib
import os
from pathlib import Path
import sys

import pytest

RELEASE = Path(os.environ["APS_ROW_TEST_RELEASE"])
sys.path[:0] = [str(RELEASE / "site/ingestion"), str(RELEASE / "site/scripts")]
isolation = importlib.import_module("ingestion.materials_ner.aps_incomplete_quarantine")
partial = importlib.import_module("ingestion.materials_ner.aps_partial_audit")
review = importlib.import_module("ingestion.materials_ner.aps_review")
control = importlib.import_module("ingestion.materials_ner.aps_control")
contract = importlib.import_module("ingestion.materials_ner.contract")
canonical, digest = contract.canonical, contract.digest
BATCH = "a" * 64


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(canonical(value))


def fixture(root, monkeypatch, *, held=False):
    sheet = dict(
        batch_id=BATCH,
        sampling={"limit": None},
        review_context_policy="aps-source-review-context/4",
        rows=[
            dict(
                row_id=str(i), status="eligible_for_source_audit" if i < 15 else "held"
            )
            for i in range(17)
        ],
        sample_row_ids=[str(i) for i in range(15)],
        coverage={"10.0000/a": dict(receipts=["packet-pin"], status="candidates")},
    )
    pin = digest(sheet)
    save(root / "reviews" / BATCH / pin / "sheet.json", sheet)
    inventory = dict(
        schema=partial.POLICY,
        batch_id=BATCH,
        sheet_sha256=pin,
        ledger_snapshot_sha256="ledger-global-as-of",
        summary=dict(
            threshold_unreachable=True,
            all_selected_sources_checked=False,
            selected_rows=15,
            fully_reviewed_rows=9,
        ),
        chunks=[
            dict(
                state="malformed_held" if held else "retired",
                ledger_row_sha256="retained-row",
                unaccepted_original_records=[
                    {"verdict": "incorrect", "rationale": "Keep 5% error bars."}
                ],
            )
        ],
    )
    monkeypatch.setattr(partial, "inspect_partial", lambda *args: deepcopy(inventory))
    monkeypatch.setattr(review, "_sheet", lambda *args: deepcopy(sheet))
    ref = root / "frozen-review.json"
    save(ref, {"sheet_sha256": pin})
    return sheet, inventory, ref


def test_all_rows_quarantined_and_missing_reviews_stay_missing(tmp_path, monkeypatch):
    _, _, ref = fixture(tmp_path, monkeypatch)
    record = isolation.build(tmp_path, ref)
    assert record["all_sheet_rows"] == 17
    assert record["unresolved_selected_rows"] == 6
    assert set(record["row_dispositions"].values()) == {"quarantined"}
    assert len(record["row_dispositions"]) == 17
    assert record["scientific_acceptance"] is record["source_review_complete"] is False
    assert (
        record["eligible_for_complete_throughput"]
        is record["eligible_for_publication"]
        is False
    )
    assert (
        record["source_inventory"]["chunks"][0]["unaccepted_original_records"][0][
            "rationale"
        ]
        == "Keep 5% error bars."
    )
    assert not (tmp_path / "state").exists()


def test_held_attempt_cannot_be_registered_or_implicitly_retired(tmp_path, monkeypatch):
    _, _, ref = fixture(tmp_path, monkeypatch, held=True)
    assert isolation.build(tmp_path, ref)["ready_for_registration"] is False
    with pytest.raises(ValueError, match="retirement_required"):
        isolation.register(tmp_path, ref)
    assert not (tmp_path / "state").exists()


def test_registration_replay_idempotent_separate_from_final_review(
    tmp_path, monkeypatch
):
    _, inventory, ref = fixture(tmp_path, monkeypatch)
    pointer = isolation.register(tmp_path, ref)
    assert isolation.register(tmp_path, ref) == pointer
    first = isolation.replay_if_present(tmp_path, BATCH, {"10.0000/a": "packet-pin"})
    inventory["ledger_snapshot_sha256"] = "other-batch-settled-later"
    assert isolation.replay_if_present(tmp_path, BATCH) == first
    assert not (tmp_path / "state/campaign/audit-current").exists()
    assert not list(tmp_path.rglob("final-decision.json"))
    assert not (tmp_path / "imports").exists()
    inventory["chunks"][0]["ledger_row_sha256"] = "changed-own-charge"
    with pytest.raises(ValueError, match="source_or_receipt_changed"):
        isolation.replay_if_present(tmp_path, BATCH)


@pytest.mark.parametrize(
    "fault", ["reachable", "complete", "sampling", "eligible", "sheet_replay"]
)
def test_quarantine_cannot_replace_other_review_paths(tmp_path, monkeypatch, fault):
    sheet, inventory, ref = fixture(tmp_path, monkeypatch)
    if fault == "reachable":
        inventory["summary"]["threshold_unreachable"] = False
    elif fault == "complete":
        inventory["summary"]["all_selected_sources_checked"] = True
    elif fault == "sheet_replay":
        monkeypatch.setattr(review, "_sheet", lambda *args: {})
    else:
        if fault == "sampling":
            sheet["sampling"]["limit"] = 50
        else:
            sheet["sample_row_ids"].pop()
        inventory["sheet_sha256"] = digest(sheet)
        save(tmp_path / "reviews" / BATCH / digest(sheet) / "sheet.json", sheet)
    with pytest.raises(ValueError, match="aps_incomplete_quarantine_"):
        isolation.build(tmp_path, ref)


@pytest.mark.parametrize("fault", ["record", "pointer_path", "packet", "context"])
def test_stale_or_modified_record_never_skipped_as_completed(
    tmp_path, monkeypatch, fault
):
    _, _, ref = fixture(tmp_path, monkeypatch)
    pointer = isolation.register(tmp_path, ref)
    packets = None
    if fault == "record":
        record = control.read_object(tmp_path / pointer["report_path"])
        record["eligible_for_publication"] = True
        save(tmp_path / pointer["report_path"], record)
    elif fault == "pointer_path":
        save(
            isolation.pointer_path(tmp_path, BATCH),
            {**pointer, "report_path": "../elsewhere"},
        )
    elif fault == "packet":
        packets = {"10.0000/a": "new-packet"}
    else:
        context = importlib.import_module(
            "ingestion.materials_ner.aps_audit_context_upgrade"
        )
        monkeypatch.setattr(context, "required_context", lambda *args: 5)
    with pytest.raises(ValueError):
        isolation.replay_if_present(tmp_path, BATCH, packets)


def test_broken_pointer_blocks_scientific_completion(tmp_path):
    path = isolation.pointer_path(tmp_path, BATCH)
    path.parent.mkdir(parents=True)
    path.symlink_to(tmp_path / "missing")
    with pytest.raises(ValueError, match="blocks_completion"):
        isolation.require_complete(tmp_path, BATCH)
    with pytest.raises(ValueError, match="pointer_symlink"):
        isolation.replay_if_present(tmp_path, BATCH)


@pytest.mark.parametrize(
    "entrypoint",
    [
        "evaluate",
        "completed",
        "calibrate",
        "coverage",
        "prepare",
        "apply",
        "source_milestone",
        "coverage_milestone",
    ],
)
def test_real_downstream_entrypoints_block_before_work(tmp_path, entrypoint):
    save(isolation.pointer_path(tmp_path, BATCH), {"malformed": "still blocks"})
    campaign = importlib.import_module("aps_ner_campaign")
    cohort = importlib.import_module("aps_ner_cohort500")
    coverage = importlib.import_module(
        "ingestion.materials_ner.aps_coverage_calibration"
    )
    calls = {
        "evaluate": lambda: review.evaluate_review(tmp_path, BATCH, {}),
        "completed": lambda: campaign.completed_audit(tmp_path, BATCH, {}),
        "calibrate": lambda: campaign.calibrate(tmp_path),
        "coverage": lambda: coverage.run(
            tmp_path, profile_path=tmp_path / "absent", budget_path=tmp_path / "absent"
        ),
        "prepare": lambda: cohort.prepare(tmp_path),
        "apply": lambda: cohort.apply(tmp_path),
        "source_milestone": lambda: cohort.milestone(
            tmp_path, "source_audit_completed"
        ),
        "coverage_milestone": lambda: cohort.milestone(
            tmp_path, "coverage_diagnostic_completed"
        ),
    }
    with pytest.raises(ValueError, match="incomplete_source_review_blocks_completion"):
        calls[entrypoint]()
    assert not (tmp_path / "state/campaign/cohort500-measurement").exists()


def test_private_handoff_replay_cannot_bypass_quarantine(tmp_path):
    save(isolation.pointer_path(tmp_path, BATCH), {})
    pin, decision = "b" * 64, "c" * 64
    evaluation = dict(scientific_acceptance=True, synthetic_only=False)
    handoff = dict(
        schema="aps-private-reviewed-handoff/1",
        batch_id=BATCH,
        review_sheet_sha256=pin,
        decision_sha256=decision,
        evaluation_sha256=digest(evaluation),
        source_class="aps_harvest",
        destination="local_only",
        database_committed=False,
        published=False,
    )
    save(tmp_path / "imports/reviewed-handoffs" / (digest(handoff) + ".json"), handoff)
    folder = tmp_path / "reviews" / BATCH / pin
    save(
        folder / "final-decision.json", dict(sheet_sha256=pin, decision_sha256=decision)
    )
    save(folder / ("evaluation-" + decision + ".json"), evaluation)
    with pytest.raises(ValueError, match="incomplete_source_review_blocks_completion"):
        review.verify_reviewed_handoff(tmp_path, digest(handoff))


@pytest.mark.parametrize("has_partial", [False, True])
def test_controller_preserves_complete_path_but_never_marks_partial_complete(
    tmp_path, monkeypatch, has_partial
):
    campaign = importlib.import_module("aps_ner_campaign")
    cohort = importlib.import_module("aps_ner_cohort500")
    other = "d" * 64
    folder = tmp_path / "state/campaign"
    save(folder / "status.json", dict(state="awaiting_source_review"))
    rows = [dict(ordinal=400, batch_id=BATCH), dict(ordinal=420, batch_id=other)]

    class DB:
        def execute(self, query, args):
            return self if "COUNT" in query else rows

        def fetchone(self):
            return [0]

    @contextmanager
    def queue(root):
        yield DB()

    monkeypatch.setattr(campaign, "queue", queue)
    monkeypatch.setattr(campaign, "admission", lambda root: dict(phase_papers=500))
    monkeypatch.setattr(campaign, "batch_packets", lambda *args: {})
    monkeypatch.setattr(campaign, "status", lambda root: {"budget": {}})
    milestones, workers = [], []
    monkeypatch.setattr(cohort, "milestone", lambda root, name: milestones.append(name))
    record = dict(batch_id=BATCH, sheet_sha256="e" * 64, unresolved_selected_rows=6)
    monkeypatch.setattr(
        isolation,
        "replay_if_present",
        lambda root, batch, packets: record if has_partial and batch == BATCH else None,
    )

    def guarded(root, argv, **kwargs):
        ordinal = int(argv[-1])
        workers.append(ordinal)
        batch = next(r["batch_id"] for r in rows if r["ordinal"] == ordinal)
        report = dict(batch_id=batch)
        path = folder / (batch + ".json")
        save(path, report)
        save(
            folder / "audit-current" / (batch + ".json"),
            dict(report_path=str(path), report_sha256=digest(report)),
        )
        return {"exit_code": 0}

    monkeypatch.setattr(campaign.resources, "guarded_process", guarded)
    campaign.audit(tmp_path)
    result = control.read_object(folder / "status.json")
    if has_partial:
        assert result["state"] == isolation.STATE
        assert result["incomplete_batch_count"] == 1
        assert result["complete_pipeline_papers_per_hour"] is None
        assert workers == [420] and milestones == []
    else:
        assert result["state"] == "awaiting_phase_calibration"
        assert workers == [400, 420] and milestones == ["source_audit_completed"]
