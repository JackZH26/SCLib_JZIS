"""Reject unpinned source imports and redirected compatibility artifacts."""

import importlib.util
import json
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / "aps_ner_around_source_compatibility.py"
SPEC = importlib.util.spec_from_file_location("around_compatibility_test", PATH)
compat = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(compat)


@pytest.mark.parametrize("imports", [{}, {"outside.py": "a"}, {"source.py": "wrong"}])
def test_all_loaded_source_identities_are_required(imports):
    with pytest.raises(ValueError):
        compat.check_imports(imports, {"files": {"source.py": "a"}})


def test_manifest_subset_is_verified_without_claiming_unloaded_files():
    compat.check_imports(
        {"source.py": "a"}, {"files": {"source.py": "a", "other.py": "b"}}
    )


def test_replay_identity_preserves_full_compilation_and_relative_location(tmp_path):
    value = {0: (tmp_path / "candidate.json", {"records": ["synthetic"]})}
    pin = compat.replay_identity(tmp_path, value)
    assert pin == compat.digest(
        {
            "0": {
                "candidate_path": "candidate.json",
                "compilation": {"records": ["synthetic"]},
            }
        }
    )
    value[0][1]["records"].append("changed")
    assert compat.replay_identity(tmp_path, value) != pin


def test_replay_identity_rejects_candidate_path_outside_archive(tmp_path):
    with pytest.raises(ValueError):
        compat.replay_identity(tmp_path / "archive", {0: (tmp_path / "outside", {})})


@pytest.mark.parametrize("fault", ["changed", "symlink", "outside"])
def test_artifacts_cannot_be_replaced_or_redirected(tmp_path, fault):
    root = tmp_path / "root"
    root.mkdir()
    value = {"private": "synthetic"}
    actual = root / "actual.json"
    actual.write_text(json.dumps(value))
    relative, pin = "actual.json", compat.digest(value)
    if fault == "changed":
        actual.write_text("{}")
    elif fault == "symlink":
        (root / "link.json").symlink_to(actual)
        relative = "link.json"
    else:
        outside = tmp_path / "outside.json"
        outside.write_text(json.dumps(value))
        relative = "../outside.json"
    with pytest.raises(ValueError):
        compat.checked(root, relative, pin)


def pair():
    common = dict(
        vp_accepted=dict(
            handoff_sha256=compat.VP_HANDOFF,
            packet_sha256="vp",
            replay_sha256="accepted-source",
        ),
        packets=[dict(packet_sha256="original", replay_sha256="paid-original")],
    )
    from copy import deepcopy

    a, b = deepcopy(common), deepcopy(common)
    a["release"], b["release"] = compat.PARENT, compat.CANDIDATE
    b["packets"].append(dict(packet_sha256="new", replay_sha256="new-source"))
    return [a, b]


@pytest.mark.parametrize(
    "fault",
    [
        None,
        "release",
        "missing",
        "vp_source",
        "vp_handoff",
        "parent_source",
        "extra_scope",
    ],
)
def test_real_pair_preserves_accepted_vp_and_plain_clbr_parent(fault):
    values = pair()
    compat.compare_replays(values)
    if fault is None:
        return
    if fault == "release":
        values[1]["release"] = "other"
    elif fault == "missing":
        values.pop()
    elif fault == "vp_source":
        values[1]["vp_accepted"]["replay_sha256"] = "different"
    elif fault == "vp_handoff":
        for v in values:
            v["vp_accepted"]["handoff_sha256"] = "other"
    elif fault == "parent_source":
        values[1]["packets"][0]["replay_sha256"] = "different"
    else:
        values[1]["packets"].append(dict(packet_sha256="extra", replay_sha256="extra"))
    with pytest.raises(ValueError):
        compat.compare_replays(values)


@pytest.mark.parametrize(
    "field,value",
    [
        ("phase", "capsule"),
        ("active_release", "other"),
        ("candidate_release", "other"),
        ("pressure_stage_sha256", "other"),
        ("before_state_sha256", "other"),
        ("protected_state_unchanged", False),
    ],
)
def test_rehashed_prior_proof_cannot_change_state_runtime_or_scope(field, value):
    before = {"state": "unchanged"}
    proof = dict(
        phase="source-replay",
        active_release=compat.PARENT,
        candidate_release=compat.CANDIDATE,
        pressure_stage_sha256=compat.STAGE,
        before_state_sha256=compat.digest(before),
        protected_state_unchanged=True,
        pressure_replays=pair(),
    )
    compat.validate_prior(proof, compat.digest(proof), before)
    proof[field] = value
    with pytest.raises(ValueError):
        compat.validate_prior(proof, compat.digest(proof), before)
