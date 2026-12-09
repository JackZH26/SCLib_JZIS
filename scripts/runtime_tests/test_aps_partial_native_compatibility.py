"""Bind partial-verifier source, retained accepted rows and exact fresh capsule scope."""

from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / "aps_ner_partial_native_compatibility.py"
SPEC = importlib.util.spec_from_file_location("partial_native_test", PATH)
compat = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(compat)


def pair():
    accepted = {
        k: dict(
            handoff_sha256=p, row_count=n, packet_sha256=k, replay_sha256=k + "source"
        )
        for k, (p, n, _) in compat.HANDOFFS.items()
    }
    parents = {
        k: dict(packet_sha256=k + "old", replay_sha256=k + "oldsource", windows=n)
        for k, n in (("la", 2), ("ta", 1))
    }
    a = dict(
        release=compat.ACTIVE,
        accepted=accepted,
        parents=parents,
        revised={},
        staged_source_input_sha256=None,
        replayed_staged_rows=0,
        partial_reuse_plan_sha256=None,
    )
    b = deepcopy(a)
    b.update(
        release=compat.CANDIDATE,
        staged_source_input_sha256="input",
        replayed_staged_rows=9,
        partial_reuse_plan_sha256="new-partial-plan",
        revised={
            k: dict(packet_sha256=k + "new", replay_sha256=k + "newsource", windows=n)
            for k, n in (("la", 2), ("ta", 1))
        },
    )
    return [a, b], dict(
        source_input_sha256="input",
        la_packet_sha256="lanew",
        ta_packet_sha256="tanew",
        partial_reuse_plan_sha256="new-partial-plan",
    )


def test_both_accepted_batches_and_dual_window_source_scope_are_bound():
    values, stage = pair()
    before = deepcopy(values)
    compat.compare_replays(values, stage)
    assert values == before


@pytest.mark.parametrize(
    "kind",
    [
        "release",
        "drop_pair",
        "clbr_handoff",
        "vp_rows",
        "accepted_replay",
        "parent_replay",
        "drop_no_target_window",
        "old_candidate_scope",
        "new_packet",
        "new_input",
        "incomplete_rows",
        "extra_packet",
    ],
)
def test_neither_old_accepted_evidence_nor_new_scope_can_be_substituted(kind):
    values, stage = pair()
    a, b = values
    if kind == "release":
        b["release"] = "foreign"
    elif kind == "drop_pair":
        values.pop()
    elif kind == "clbr_handoff":
        for v in values:
            v["accepted"]["clbr"]["handoff_sha256"] = "old14"
    elif kind == "vp_rows":
        for v in values:
            v["accepted"]["vp"]["row_count"] = 8
    elif kind == "accepted_replay":
        b["accepted"]["clbr"]["replay_sha256"] = "changed"
    elif kind == "parent_replay":
        b["parents"]["la"]["replay_sha256"] = "changed"
    elif kind == "drop_no_target_window":
        for v in values:
            v["parents"]["la"]["windows"] = 1
    elif kind == "old_candidate_scope":
        a["revised"] = {"la": "candidate"}
    elif kind == "new_packet":
        b["revised"]["ta"]["packet_sha256"] = "oldcapsule"
    elif kind == "new_input":
        b["staged_source_input_sha256"] = "oldsource"
    elif kind == "incomplete_rows":
        b["replayed_staged_rows"] = 8
    else:
        b["revised"]["extra"] = {}
    with pytest.raises(ValueError, match="aps_partial_native_"):
        compat.compare_replays(values, stage)


@pytest.mark.parametrize(
    "kind",
    [
        "phase",
        "active",
        "candidate",
        "stage",
        "protected",
        "native_rows",
        "native_source",
        "native_phase",
        "native_count",
    ],
)
def test_new_capsule_pass_cannot_use_a_rehashed_wrong_prior_scope(kind):
    values, stage = pair()
    before = {"state": "current"}
    proof = dict(
        schema="aps-partial-native-source-compatibility/1",
        entrypoint_sha256=compat.hashlib.sha256(PATH.read_bytes()).hexdigest(),
        phase="source-replay",
        active_release=compat.ACTIVE,
        candidate_release=compat.CANDIDATE,
        joint_stage_sha256=compat.STAGE,
        before_state_sha256=compat.digest(before),
        protected_state_unchanged=True,
        source_replays=values,
        native_replays=[
            dict(
                release=p,
                rows=2,
                source_sha256=compat.TA_SEMANTIC,
                imported_files=76,
                fresh_capsule_roundtrip=i == 0,
            )
            for i, p in enumerate((compat.ACTIVE, compat.CANDIDATE))
        ],
    )
    compat.validate_prior(proof, compat.digest(proof), before, stage)
    if kind == "phase":
        proof["phase"] = "capsule"
    elif kind == "active":
        proof["active_release"] = "old3517"
    elif kind == "candidate":
        proof["candidate_release"] = "other"
    elif kind == "stage":
        proof["joint_stage_sha256"] = "oldpressureonly"
    elif kind == "protected":
        proof["protected_state_unchanged"] = False
    elif kind == "native_rows":
        proof["native_replays"][1]["rows"] = 1
    elif kind == "native_source":
        proof["native_replays"][1]["source_sha256"] = "different"
    elif kind == "native_phase":
        proof["native_replays"][1]["fresh_capsule_roundtrip"] = True
    else:
        proof["native_replays"].pop()
    with pytest.raises(ValueError, match="aps_partial_native_"):
        compat.validate_prior(proof, compat.digest(proof), before, stage)


@pytest.mark.parametrize(
    "kind", ["missing_window", "modified_compilation", "wrong_path"]
)
def test_replay_identity_includes_all_windows_and_full_compilation(tmp_path, kind):
    original = {
        0: (tmp_path / "one.json", dict(records=["candidate"])),
        1: (tmp_path / "two.json", dict(records=[], reason="original negative")),
    }
    pin = compat.replay_identity(tmp_path, original)
    if kind == "missing_window":
        original.pop(1)
    elif kind == "modified_compilation":
        original[1][1]["reason"] = "changed"
    else:
        original[1] = (tmp_path / "other.json", original[1][1])
    assert compat.replay_identity(tmp_path, original) != pin


def restage():
    return dict(
        schema="aps-partial-source-verifier-restaging/1",
        runtime_release=compat.CANDIDATE,
        parent_candidate_release=compat.PARENT,
        active_release=compat.ACTIVE,
        targets={
            doi: dict(
                packet_sha256="new-packet",
                old_packet_sha256="old-packet",
                capsule_sha256="new-cap",
                old_capsule_sha256="old-cap",
            )
            for doi in compat.DOIS.values()
        },
        reused_cases=6,
        changed_cases=5,
        unattempted_cases=4,
        denominator=15,
        request_count=2,
        whole_compilations_unchanged=True,
        all_fifteen_source_cases_unchanged=True,
        complete_ninety_eight_rows_verified=True,
        request_bodies_unchanged=True,
        old_negative_and_retired_history_preserved=True,
        unpaid_completion_rejected=True,
        production_changed=False,
        native_compatibility_verified=False,
        dispatch_authorized=False,
        scientific_acceptance=False,
        published=False,
        provider_calls=0,
    )


def test_rederived_partial_source_stage_is_separate_from_old_ef0():
    compat.validate_stage(restage())


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema", "aps-laniga-context-overlay-staging/1"),
        ("runtime_release", compat.PARENT),
        ("parent_candidate_release", "unknown"),
        ("active_release", "old3517"),
        ("denominator", 14),
        ("reused_cases", 5),
        ("unattempted_cases", 5),
        ("request_count", 3),
        ("whole_compilations_unchanged", False),
        ("all_fifteen_source_cases_unchanged", False),
        ("request_bodies_unchanged", False),
        ("old_negative_and_retired_history_preserved", False),
        ("unpaid_completion_rejected", False),
        ("native_compatibility_verified", True),
        ("dispatch_authorized", True),
        ("scientific_acceptance", True),
        ("published", True),
        ("provider_calls", 1),
    ],
)
def test_wrong_stage_or_claimed_completion_cannot_authorize_native_pair(field, value):
    value_stage = restage()
    value_stage[field] = value
    with pytest.raises(ValueError, match="restage_"):
        compat.validate_stage(value_stage)


@pytest.mark.parametrize("change", ["foreign_target", "old_packet", "old_capsule"])
def test_rehashed_old_overlay_is_not_new_source_proof(change):
    value = restage()
    if change == "foreign_target":
        value["targets"]["foreign"] = {}
    else:
        item = value["targets"][compat.DOIS["la"]]
        key = "packet_sha256" if change == "old_packet" else "capsule_sha256"
        item[key] = item["old_" + key]
    with pytest.raises(ValueError, match="restage_identity|rederived_packet_required"):
        compat.validate_stage(value)


def test_new_partial_plan_cannot_be_replaced_after_source_replay():
    values, scope = pair()
    values[1]["partial_reuse_plan_sha256"] = "old-partial"
    with pytest.raises(ValueError, match="revised_scope_changed"):
        compat.compare_replays(values, scope)
