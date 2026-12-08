"""Native absolute refs are normalized locally; source readers stay strict."""

import hashlib
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "recovery_reference",
    Path(__file__).parents[1] / "aps_ner_continuation_recovery_rehearsal.py",
)
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)


@pytest.mark.parametrize("absolute", [False, True])
def test_known_local_ref_is_normalized_without_changing_bytes(tmp_path, absolute):
    path = tmp_path / "scope.json"
    path.write_bytes(b'{"scientific_acceptance":false}')
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    ref = dict(path=str(path) if absolute else "scope.json", sha256=digest)
    assert subject.bounded_reference(tmp_path, ref) == dict(
        path="scope.json", sha256=digest
    )


def test_changed_ref_hash_is_rejected(tmp_path):
    path = tmp_path / "scope.json"
    path.write_bytes(b"{}")
    with pytest.raises(ValueError, match="reference_changed"):
        subject.bounded_reference(tmp_path, dict(path=str(path), sha256="f" * 64))


@pytest.mark.parametrize("kind", ["outside", "symlink", "parent"])
def test_alias_or_outside_scope_is_rejected(tmp_path, kind):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "scope.json"
    outside.write_bytes(b"{}")
    if kind == "symlink":
        path = root / "alias.json"
        path.symlink_to(outside)
    elif kind == "parent":
        path = root / ".." / "scope.json"
    else:
        path = outside
    with pytest.raises(ValueError, match="reference_path"):
        subject.bounded_reference(
            root, dict(path=str(path), sha256=hashlib.sha256(b"{}").hexdigest())
        )
