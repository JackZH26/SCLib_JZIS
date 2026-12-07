"""Reject unpinned source imports and redirected compatibility artifacts."""

import importlib.util
import json
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / "aps_ner_pressure_source_compatibility.py"
SPEC = importlib.util.spec_from_file_location("pressure_compatibility_test", PATH)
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
