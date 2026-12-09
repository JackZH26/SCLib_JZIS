"""Registration cannot silently move a historically resolved packet scope."""

from copy import deepcopy
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import sqlite3

import pytest

PATH = Path(__file__).resolve().parents[1] / "aps_ner_wn_registration_prepare.py"
SPEC = importlib.util.spec_from_file_location("wn_registration_test", PATH)
c = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(c)


@pytest.fixture(scope="module")
def inputs():
    root = Path(os.environ["APS_WN_REGISTRATION_TEST_ROOT"])
    stage, values = c.native.load_stage(root)
    with sqlite3.connect(
        (root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        queue = [dict(r) for r in db.execute("SELECT * FROM papers ORDER BY ordinal")]
    with sqlite3.connect(
        (root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        ledger = [dict(r) for r in db.execute("SELECT * FROM attempts ORDER BY job_id")]
    return (
        root,
        stage,
        values,
        queue,
        ledger,
        json.loads((root / "control/campaign-budget.json").read_text()),
    )


def test_only_the_target_packet_path_is_proposed(inputs):
    root, stage, _, queue, _, _ = inputs
    old = c.digest(queue)
    plan = c.queue_plan(queue, str(root / stage["packet_path"]))
    assert plan["other_queue_rows_unchanged"] == 28306
    assert {k: v for k, v in plan["after"].items() if k != "packet_path"} == {
        k: v for k, v in plan["before"].items() if k != "packet_path"
    }
    assert c.digest(queue) == old


@pytest.mark.parametrize(
    "field,value",
    [
        ("ordinal", 478),
        ("state", "accepted"),
        ("batch_id", "foreign"),
        ("packet_path", "/unknown.json"),
    ],
)
def test_unexpected_queue_baseline_is_rejected(inputs, field, value):
    root, stage, _, original, _, _ = inputs
    queue = [dict(r) if r["doi"] == c.DOI else r for r in original]
    next(r for r in queue if r["doi"] == c.DOI)[field] = value
    with pytest.raises(ValueError, match="queue_target_scope"):
        c.queue_plan(queue, str(root / stage["packet_path"]))


def test_zero_provider_budget_has_no_reservation_or_balance_claim(inputs):
    *_, ledger, funds = inputs
    money = c.zero_budget(ledger, funds, datetime.now(timezone.utc))
    assert (
        money["proposed_cost_nanodollars"] == money["proposed_reserve_nanodollars"] == 0
    )
    assert money["provider_calls"] == 0 and money["balance_claimed"] is False


@pytest.mark.parametrize(
    "field,value",
    [
        ("daily_cap_usd", "400"),
        ("phase_cap_usd", "400"),
        ("automatic_key_switch", True),
        ("period_end", "2028-01-01T00:00:00+00:00"),
    ],
)
def test_registration_cannot_change_budget_contract(inputs, field, value):
    *_, ledger, funds = inputs
    with pytest.raises(ValueError, match="budget_contract"):
        c.zero_budget(ledger, {**funds, field: value}, datetime.now(timezone.utc))


def test_unknown_attempt_blocks_even_zero_cost_registration(inputs):
    *_, ledger, funds = inputs
    altered = [{**ledger[0], "state": "unknown"}, *ledger[1:]]
    with pytest.raises(ValueError, match="exact_settled_ledger"):
        c.zero_budget(altered, funds, datetime.now(timezone.utc))


def test_decision_is_reconstructed_with_explicit_disclosure(inputs):
    values = inputs[2]
    result = c.decision(values["scoped-review-manifest"], values["source-audit-input"])
    assert result == values["staged-decision"]
    assert len(result["records"]) == 15
    assert sum(v["verdict"] == "indeterminate" for v in result["records"]) == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("new_provider_calls", 1),
        ("new_independent_votes", 1),
        ("denominator", 14),
        ("exact_reused_cases", 15),
        ("source_identity_merged", True),
        ("target_row_id", "old"),
    ],
)
def test_cannot_promote_the_derived_review(inputs, field, value):
    response = deepcopy(inputs[2]["scoped-review-manifest"])
    response["scoped_claim_reuse"][field] = value
    with pytest.raises(ValueError, match="review_scope"):
        c.decision(response, inputs[2]["source-audit-input"])


def test_packet_gate_probe_preserves_the_exact_historical_rejection():
    old, new = {c.DOI: c.OLD_PACKET}, {c.DOI: c.PACKET}

    def resolve(packets):
        if packets == old:
            return True
        raise ValueError(c.MISMATCH)

    result = c.probe_resolution(resolve, old, new)
    assert result["queue_activation_ready"] is False
    assert result["original_resolution_must_remain"] is True


@pytest.mark.parametrize("behavior", ["unexpected", "accepted", "missing_history"])
def test_unrelated_error_or_gate_bypass_is_not_a_resolution_proof(behavior):
    old, new = {c.DOI: c.OLD_PACKET}, {c.DOI: c.PACKET}

    def resolve(packets):
        if behavior == "accepted":
            return True
        if packets == old:
            return behavior != "missing_history"
        raise ValueError("unrelated failure")

    with pytest.raises(ValueError, match="aps_wn_registration_"):
        c.probe_resolution(resolve, old, new)
