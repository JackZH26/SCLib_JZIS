"""Keep source compatibility separate from acceptance and fresh native authority."""

from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

PATH = (
    Path(__file__).resolve().parents[1] / "aps_ner_wn_reviewed_native_compatibility.py"
)
SPEC = importlib.util.spec_from_file_location("wn_native_test", PATH)
c = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(c)


def proof():
    before = {"production": "unchanged"}
    source = dict(
        release=c.CANDIDATE,
        wn_row=c.TARGET,
        denominator=15,
        wn_rows=11,
        new_verdict=None,
        staged_verdicts=dict(correct=14, incorrect=0, indeterminate=1),
        staged_decision_sha256="e44d41659c91199129c9934d3e80fdbcb556952b860dbbcba1fc5fd3cbd3cc86",
        reviewer_provenance_sha256="d57b83a0084517a5c078c720c319191a201f363bacfac7ebbe202084203ca712",
        provider_generated=False,
        new_independent_votes=0,
        final_evaluation_registered=False,
        accepted_handoff_present=False,
        reused_verdicts=dict(correct=13, incorrect=0, indeterminate=1),
        accepted={
            k: dict(handoff_sha256=p, row_count=n)
            for k, (p, n, _) in c.HANDOFFS.items()
        },
    )
    value = dict(
        schema="aps-wn-reviewed-native-source-compatibility/1",
        phase="source-replay",
        entrypoint_sha256=c.hashlib.sha256(PATH.read_bytes()).hexdigest(),
        active_release=c.ACTIVE,
        candidate_release=c.CANDIDATE,
        wn_stage_sha256=c.STAGE,
        before_state_sha256=c.digest(before),
        source_replay=source,
        native_replays=[
            dict(release=r, source_sha256=c.TA_SEMANTIC, rows=2, imported_files=5)
            for r in (c.CANDIDATE,)
        ],
        protected_state_unchanged=True,
        history_unchanged=True,
        transferable_capsule_saved=False,
        provider_calls=0,
        sql_connections=0,
    )
    return value, before


def test_prior_proof_retains_pending_and_accepted_scopes():
    value, before = proof()
    original = deepcopy(value)
    c.validate_source(value, before)
    assert value == original


@pytest.mark.parametrize(
    "field",
    [
        "phase",
        "candidate",
        "stage",
        "production",
        "verdict",
        "denominator",
        "accepted_wn",
        "retained_indeterminate",
        "vp_count",
        "clbr_pin",
        "native_source",
        "native_pair",
        "native_rows",
        "transferable",
        "calls",
        "sql",
        "history",
    ],
)
def test_wrong_or_promoted_scope_is_rejected_even_if_rehashed(field):
    value, before = proof()
    if field == "phase":
        value["phase"] = "capsule"
    elif field == "candidate":
        value["candidate_release"] = "unknown"
    elif field == "stage":
        value["wn_stage_sha256"] = "different"
    elif field == "production":
        before["production"] = "changed"
    elif field == "verdict":
        value["source_replay"]["new_verdict"] = "correct"
    elif field == "denominator":
        value["source_replay"]["denominator"] = 14
    elif field == "accepted_wn":
        value["source_replay"]["accepted_handoff_present"] = True
    elif field == "retained_indeterminate":
        value["source_replay"]["reused_verdicts"]["indeterminate"] = 0
    elif field == "vp_count":
        value["source_replay"]["accepted"]["vp"]["row_count"] = 8
    elif field == "clbr_pin":
        value["source_replay"]["accepted"]["clbr"]["handoff_sha256"] = "old"
    elif field == "native_source":
        value["native_replays"][0]["source_sha256"] = "changed"
    elif field == "native_pair":
        value["native_replays"].pop()
    elif field == "native_rows":
        value["native_replays"][0]["rows"] = 3
    elif field == "transferable":
        value["transferable_capsule_saved"] = True
    elif field == "calls":
        value["provider_calls"] = 1
    elif field == "sql":
        value["sql_connections"] = 1
    else:
        value["history_unchanged"] = False
    c.digest(value)
    with pytest.raises(ValueError, match="aps_wn_reviewed_native_"):
        c.validate_source(value, before)


@pytest.mark.parametrize(
    "key,value",
    [
        ("staged_verdicts", dict(correct=15, incorrect=0, indeterminate=0)),
        ("staged_decision_sha256", "old"),
        ("reviewer_provenance_sha256", "old"),
        ("provider_generated", True),
        ("new_independent_votes", 1),
        ("final_evaluation_registered", True),
    ],
)
def test_derived_review_cannot_be_promoted_or_lose_its_origin(key, value):
    artifact, before = proof()
    artifact["source_replay"][key] = value
    with pytest.raises(ValueError, match="prior_scoped_review_provenance"):
        c.validate_source(artifact, before)
