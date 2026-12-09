from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "mainline_review_subject", Path(__file__).parents[1] / "aps_ner_mainline_review.py"
)
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)


@pytest.fixture
def fixture():
    inventory = [
        dict(doi=f"10.1103/p{i}", capture_id=str(i), sha256="a" * 64) for i in range(3)
    ]
    members = [
        dict(
            doi=e["doi"],
            ordinal=500 + i,
            state="awaiting_source_review",
            complete_ref={"path": "complete"},
            packet_path="original",
            packet_sha256="b" * 64,
        )
        for i, e in enumerate(inventory)
    ]
    members[-1].update(
        state="deferred_exception", exception_task={"task_id": "original-task"}
    )
    manifest = dict(entries=deepcopy(inventory), schema="aps-test-manifest/1")
    scope = dict(
        schema=m.SCHEMA,
        batch_id=m.pin(manifest),
        batch_denominator=3,
        capture_inventory=inventory,
        members=members,
        selected_doi=members[0]["doi"],
        selected_packet_sha256="b" * 64,
        scientific_acceptance=False,
        published=False,
        excluded_members_are_accepted=False,
    )
    return scope, manifest


def test_one_normal_paper_keeps_exception_and_full_denominator(fixture):
    scope, manifest = fixture
    assert m.check_partition(scope, manifest)["ordinal"] == 500
    assert (
        scope["batch_denominator"] == 3
        and scope["members"][-1]["state"] == "deferred_exception"
    )


@pytest.mark.parametrize(
    "change",
    [
        "drop_exception",
        "fake_selected",
        "unprocessed_member",
        "no_task",
        "no_complete",
        "foreign_capture",
        "drop_denominator",
        "implicit_acceptance",
        "historical_ordinal",
        "wrong_packet",
    ],
)
def test_scope_never_silently_drops_or_promotes_other_papers(fixture, change):
    scope, manifest = fixture
    if change == "drop_exception":
        scope["members"].pop()
    elif change == "fake_selected":
        scope["selected_doi"] = "10.1103/foreign"
    elif change == "unprocessed_member":
        scope["members"][1]["state"] = "captured"
    elif change == "no_task":
        scope["members"][-1]["exception_task"] = None
    elif change == "no_complete":
        scope["members"][1]["complete_ref"] = None
    elif change == "foreign_capture":
        manifest["entries"][1]["sha256"] = "changed"
    elif change == "drop_denominator":
        scope["batch_denominator"] = 2
    elif change == "implicit_acceptance":
        scope["excluded_members_are_accepted"] = True
    elif change == "historical_ordinal":
        scope["members"][1]["ordinal"] = 499
    elif change == "wrong_packet":
        scope["selected_packet_sha256"] = "other"
    with pytest.raises(ValueError):
        m.check_partition(scope, manifest)


def test_deferred_paper_cannot_be_selected_as_normal(fixture):
    scope, manifest = fixture
    scope["selected_doi"] = scope["members"][-1]["doi"]
    with pytest.raises(ValueError, match="selected_not_normal"):
        m.check_partition(scope, manifest)


def test_evidence_byte_change_rejected(tmp_path):
    p = tmp_path / "original.json"
    p.write_text('{"negative":true}')
    ref = m.reference(tmp_path, p)
    assert m.read_file(tmp_path, ref) == {"negative": True}
    p.write_text('{"negative":false}')
    with pytest.raises(ValueError, match="bytes_changed"):
        m.read_file(tmp_path, ref)


def test_explicit_projection_restores_original_review_functions_on_error(
    tmp_path, fixture, monkeypatch
):
    review = pytest.importorskip("ingestion.materials_ner.aps_review")
    scope, manifest = fixture
    selected = m.check_partition(scope, manifest)
    monkeypatch.setattr(m, "validate", lambda *args, **kwargs: (manifest, selected))
    original_verify, original_sheet = review.verify_local_batch, review._sheet
    with pytest.raises(RuntimeError, match="synthetic failure"):
        with m.installed(tmp_path, scope):
            filtered = review.verify_local_batch(tmp_path, scope["batch_id"])
            assert len(filtered["entries"]) == 1
            assert manifest["entries"][-1]["doi"] != filtered["entries"][0]["doi"]
            with pytest.raises(ValueError, match="foreign_scope"):
                review.verify_local_batch(tmp_path, "other-batch")
            raise RuntimeError("synthetic failure")
    assert review.verify_local_batch is original_verify
    assert review._sheet is original_sheet


def test_scope_is_part_of_sheet_identity_and_rejects_cross_paper_rows(
    tmp_path, fixture, monkeypatch
):
    review = pytest.importorskip("ingestion.materials_ner.aps_review")
    scope, manifest = fixture
    selected = m.check_partition(scope, manifest)
    monkeypatch.setattr(m, "validate", lambda *args, **kwargs: (manifest, selected))
    base = dict(
        coverage={
            scope["selected_doi"]: {"receipts": [scope["selected_packet_sha256"]]}
        },
        rows=[],
    )
    monkeypatch.setattr(review, "_sheet", lambda *args, **kwargs: deepcopy(base))
    with m.installed(tmp_path, scope):
        sheet = review._sheet()
        assert sheet["mainline_paper_scope"] == scope
        assert m.pin(sheet) != m.pin(base)
        base["rows"].append({"doi": "10.1103/foreign"})
        with pytest.raises(ValueError, match="cross_paper_rows"):
            review._sheet()
