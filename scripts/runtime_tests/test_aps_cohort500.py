"""Bounded continuation never changes prior papers, caps, or paid request scope."""

from copy import deepcopy
import importlib.util
import json
import os
from pathlib import Path
import sys

import pytest

RELEASE = Path(os.environ["APS_COHORT_TEST_RELEASE"])
sys.path[:0] = [str(RELEASE / "site/scripts"), str(RELEASE / "site/ingestion")]
spec = importlib.util.spec_from_file_location(
    "aps_ner_cohort500", RELEASE / "site/scripts/aps_ner_cohort500.py"
)
cohort = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = cohort
spec.loader.exec_module(cohort)
import aps_ner_campaign as campaign  # noqa: E402
from ingestion.materials_ner import aps_coverage_calibration as coverage  # noqa: E402


def fixtures():
    config = dict(
        schema="aps-campaign-execution/1",
        campaign_id="aps-full-20261204",
        phase_papers=400,
        papers=28307,
        key_slot="key-03",
        source_scope="full_text",
        automatic_deletion=False,
        automatic_key_switch=False,
        profile_path="same-profile",
    )
    funds = dict(
        schema="aps-ner-campaign-budget/1",
        full_cap_usd="400",
        phase_cap_usd="25",
        daily_cap_usd="40",
        daily_timezone="Asia/Singapore",
        automatic_key_switch=False,
        period_end="2027-01-01T00:00:00+00:00",
    )
    money = dict(
        hold=None,
        reserved_nanodollars=0,
        settled_nanodollars=4_755_523_025,
        committed_nanodollars=4_755_523_025,
    )
    return config, funds, money


def test_next_config_opens_exactly_100_and_preserves_every_original_field():
    config, funds, money = fixtures()
    before = deepcopy((config, funds, money))
    result = cohort.next_config(config, funds, money)
    assert (config, funds, money) == before
    assert result == {
        **config,
        "phase_papers": 500,
        "cohort_checkpoint_sha256": cohort.CHECKPOINT,
        "coverage_packing_policy": cohort.PACKING,
    }
    assert cohort.runtime_release() == RELEASE.name


@pytest.mark.parametrize(
    "field,value",
    [
        ("phase_papers", 200),
        ("papers", 28308),
        ("key_slot", "key-02"),
        ("source_scope", "abstract"),
        ("automatic_deletion", True),
        ("automatic_key_switch", True),
    ],
)
def test_different_scope_or_key_is_not_admitted(field, value):
    config, funds, money = fixtures()
    config[field] = value
    with pytest.raises(ValueError, match="control_contract_changed"):
        cohort.next_config(config, funds, money)


@pytest.mark.parametrize(
    "field,value",
    [
        ("full_cap_usd", "401"),
        ("phase_cap_usd", "40"),
        ("daily_cap_usd", "41"),
        ("daily_timezone", "UTC"),
        ("period_end", "2027-02-01T00:00:00+00:00"),
        ("automatic_key_switch", True),
    ],
)
def test_budget_increase_reset_or_expiry_extension_is_rejected(field, value):
    config, funds, money = fixtures()
    funds[field] = value
    with pytest.raises(ValueError, match="budget_contract_changed"):
        cohort.next_config(config, funds, money)


@pytest.mark.parametrize(
    "change",
    [
        {"hold": "provider_unknown"},
        {"reserved_nanodollars": 1},
        {"committed_nanodollars": 4_755_523_026},
        {
            "committed_nanodollars": 25_000_000_000,
            "settled_nanodollars": 25_000_000_000,
        },
    ],
)
def test_unknown_or_inflight_cost_blocks_the_transition(change):
    config, funds, money = fixtures()
    with pytest.raises(ValueError, match="unsettled_or_exhausted_budget"):
        cohort.next_config(config, funds, {**money, **change})


def capacity():
    return dict(
        local_dois=200,
        max_local_dois=200,
        mac_floor=100 * cohort.GIB,
        vps_floor=64 * cohort.GIB,
        mac_free=110 * cohort.GIB,
        vps_free=200 * cohort.GIB,
        additional_bytes_each_host=4 * cohort.GIB,
        local_project_bytes=cohort.GIB,
    )


@pytest.mark.parametrize(
    "change",
    [
        {"local_dois": 201},
        {"max_local_dois": 201},
        {"mac_floor": 80 * cohort.GIB},
        {"mac_free": 103 * cohort.GIB},
        {"vps_free": 67 * cohort.GIB},
        {"local_project_bytes": 125 * cohort.GIB},
        {"additional_bytes_each_host": 0},
    ],
)
def test_paper_count_and_both_byte_floors_are_required(change):
    cohort.validate_capacity(capacity())
    with pytest.raises(ValueError, match="capacity_forecast_failed"):
        cohort.validate_capacity({**capacity(), **change})


@pytest.mark.parametrize(
    "action,ordinal",
    [(a, n) for a in ("ner", "audit", "review", "collect") for n in (399, 500)],
)
def test_real_controller_worker_rejects_old_or_future_paper_before_io(
    monkeypatch, tmp_path, action, ordinal
):
    cfg = cohort.next_config(*fixtures())
    monkeypatch.setattr(campaign, "admission", lambda root: cfg)
    monkeypatch.setattr(campaign.resources, "before_dispatch", lambda: None)
    monkeypatch.setattr(cohort, "supervised", lambda root: None)
    monkeypatch.setattr(cohort, "active_scope", lambda root, config: ({}, {}))
    with pytest.raises(ValueError, match="worker_outside_new_cohort"):
        campaign.worker(tmp_path, action, ordinal)
    assert not list(tmp_path.iterdir())


def test_old_phase_review_selection_remains_unchanged():
    for phase in (20, 100, 200, 400):
        assert cohort.review_floor({"phase_papers": phase}) == 0
    assert cohort.review_floor({"phase_papers": 500}) == 400


def test_new_coverage_requires_new_packing_before_source_or_provider_access(tmp_path):
    for packing in (None, "unknown"):
        with pytest.raises(ValueError, match="coverage_phase500_packing_required"):
            coverage.run(
                tmp_path,
                profile_path=tmp_path / "no-key",
                budget_path=tmp_path / "no-budget",
                phase500=True,
                packing_policy=packing,
            )
    with pytest.raises(ValueError, match="coverage_conflicting_phase_flags"):
        coverage.run(
            tmp_path,
            profile_path=tmp_path / "no-key",
            budget_path=tmp_path / "no-budget",
            phase500=True,
            phase400=True,
            packing_policy=cohort.PACKING,
        )
    assert not list(tmp_path.iterdir())


def test_coverage_selects_only_100_new_papers_and_rejects_shared_batches(
    monkeypatch, tmp_path
):
    rows = []
    for i in range(500):
        p = tmp_path / f"packet-{i}.json"
        p.write_text(json.dumps({"i": i}))
        rows.append(
            dict(
                ordinal=i,
                doi=f"10.0000/{i}",
                state="awaiting_source_review",
                batch_id=f"batch-{i // 20}",
                packet_path=str(p),
            )
        )
    cfg = cohort.next_config(*fixtures())
    monkeypatch.setattr(campaign, "policy", lambda root: cfg)
    monkeypatch.setattr(
        cohort,
        "active_scope",
        lambda root, config: ({"report_sha256": "verified"}, {"checkpoint": {}}),
    )
    monkeypatch.setattr(cohort.checkpoint, "queue_rows", lambda root: rows)
    scope = cohort.coverage_scope(tmp_path)
    assert scope["new_paper_count"] == 100 and len(scope["new_papers"]) == 100
    assert set(scope["new_papers"]) == {r["doi"] for r in rows[400:]}
    assert scope["batch_ids"] == [f"batch-{i}" for i in range(20, 25)]
    rows[-1]["state"] = "captured"
    with pytest.raises(ValueError, match="coverage_extraction_incomplete"):
        cohort.coverage_scope(tmp_path)
    rows[-1]["state"] = "awaiting_source_review"
    rows[-1]["batch_id"] = rows[0]["batch_id"]
    with pytest.raises(ValueError, match="coverage_batch_boundary_changed"):
        cohort.coverage_scope(tmp_path)


def test_hand_editing_phase_does_not_create_a_valid_admission(tmp_path):
    (tmp_path / "control").mkdir()
    cfg = cohort.next_config(*fixtures())
    (tmp_path / "control/campaign.json").write_text(json.dumps(cfg))
    with pytest.raises(FileNotFoundError):
        campaign.policy(tmp_path)


def test_activation_requires_live_supervision_before_reading_or_writing(
    tmp_path, monkeypatch
):
    monkeypatch.delenv("SCLIB_APS_RESOURCE_ROOT", raising=False)
    for operation in (cohort.prepare, cohort.apply):
        with pytest.raises(ValueError, match="supervisor_required"):
            operation(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "fault", ["prior_profile", "after_profile", "budget", "checkpoint", "packing"]
)
def test_active_policy_reconstructs_original_authorized_control(
    monkeypatch, tmp_path, fault
):
    original, funds, money = fixtures()
    after = cohort.next_config(original, funds, money)
    report = dict(
        schema=cohort.SCHEMA,
        phase500_ready=True,
        checkpoint={"report_sha256": cohort.CHECKPOINT},
        before_config=deepcopy(original),
        after_config=deepcopy(after),
        before_funds=deepcopy(funds),
        after_funds=deepcopy(funds),
        budget=money,
    )
    monkeypatch.setattr(
        cohort,
        "reference",
        lambda root, name: ({"report_sha256": "transition"}, report),
    )
    monkeypatch.setattr(
        cohort.checkpoint,
        "read_reference",
        lambda root, ref: (
            {"after_config": original}
            if ref == "prior"
            else {"unchanged_prior200_admission": "prior"}
        ),
    )
    monkeypatch.setattr(cohort, "read", lambda path: funds)
    cohort.validate_active_config(tmp_path, after)
    if fault == "prior_profile":
        report["before_config"]["profile_path"] = "different-profile"
        report["after_config"]["profile_path"] = "different-profile"
    elif fault == "after_profile":
        report["after_config"]["profile_path"] = "different-profile"
    elif fault == "budget":
        report["after_funds"]["phase_cap_usd"] = "40"
    elif fault == "checkpoint":
        report["checkpoint"]["report_sha256"] = "different"
    else:
        report["after_config"]["coverage_packing_policy"] = None
    with pytest.raises(ValueError, match="active_scope_changed"):
        cohort.validate_active_config(tmp_path, report["after_config"])
