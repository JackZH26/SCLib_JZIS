"""Real inode/allocation parity and unchanged native reservation boundaries."""

import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location(
    "capacity_scan_subject", Path(__file__).parents[1] / "aps_ner_capacity_scan.py"
)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def reference(root):
    # Independent implementation of the original retained-space contract.
    seen = set()
    total = 0

    def fail(error):
        raise error

    for base, directories, files in os.walk(root, followlinks=False, onerror=fail):
        for name in [*directories, *files]:
            try:
                value = (Path(base) / name).lstat()
            except FileNotFoundError:
                continue
            identity = (value.st_dev, value.st_ino)
            if identity not in seen:
                seen.add(identity)
                total += max(value.st_size, value.st_blocks * 512)
    return total


@pytest.mark.parametrize("kind", ["empty", "nested", "hardlinks", "symlinks", "sparse"])
def test_actual_filesystem_exact_byte_parity_without_writes(tmp_path, kind):
    root = tmp_path / "retained"
    root.mkdir()
    if kind != "empty":
        (root / "sub").mkdir()
        (root / "sub/original").write_bytes(b"retained" * 1000)
        (root / "zero").touch()
    if kind == "hardlinks":
        os.link(root / "sub/original", root / "alias")
        os.link(root / "sub/original", root / "sub/alias2")
    if kind == "symlinks":
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / "excluded").write_bytes(b"x" * 100000)
        (root / "external").symlink_to(outside, target_is_directory=True)
        (root / "loop").symlink_to(root, target_is_directory=True)
        (root / "dangling").symlink_to(tmp_path / "missing")
        (root / "file-link").symlink_to(root / "sub/original")
    if kind == "sparse":
        with (root / "sparse").open("wb") as file:
            file.truncate(8 * 1024**2)

    def retained_metadata():
        return {
            str(p): (s.st_ino, s.st_size, s.st_mtime_ns, s.st_mode)
            for p in root.rglob("*")
            for s in [p.lstat()]
        }

    before = retained_metadata()
    expected = reference(root)
    assert m.project_bytes(root) == m.project_bytes(str(root)) == expected
    assert before == retained_metadata()
    if kind == "empty":
        assert expected == 0


def test_root_descent_error_is_propagated(tmp_path, monkeypatch):
    def denied(path):
        raise PermissionError("synthetic denied scan")

    monkeypatch.setattr(m.os, "scandir", denied)
    with pytest.raises(PermissionError, match="denied scan"):
        m.project_bytes(tmp_path)


def test_disappearing_file_is_tolerated_but_other_stat_errors_propagate(
    tmp_path, monkeypatch
):
    class Entry:
        path = str(tmp_path / "entry")

        def is_dir(self, *, follow_symlinks):
            assert follow_symlinks is False
            return False

        def stat(self, *, follow_symlinks):
            assert follow_symlinks is False
            raise state[0]("synthetic changed entry")

    class Entries:
        def __enter__(self):
            return iter([Entry()])

        def __exit__(self, *_):
            pass

    state = [FileNotFoundError]
    monkeypatch.setattr(m.os, "scandir", lambda _: Entries())
    assert m.project_bytes(tmp_path) == 0
    state[0] = PermissionError
    with pytest.raises(PermissionError):
        m.project_bytes(tmp_path)


def test_disappearing_directory_does_not_silently_reduce_capacity(
    tmp_path, monkeypatch
):
    class Entry:
        path = str(tmp_path / "gone")

        def is_dir(self, *, follow_symlinks):
            return True

        def stat(self, *, follow_symlinks):
            raise FileNotFoundError("directory vanished")

    class Entries:
        def __enter__(self):
            return iter([Entry()])

        def __exit__(self, *_):
            pass

    def scan(path):
        if os.fspath(path) != os.fspath(tmp_path):
            raise FileNotFoundError("failed directory descent")
        return Entries()

    monkeypatch.setattr(m.os, "scandir", scan)
    with pytest.raises(FileNotFoundError, match="failed directory descent"):
        m.project_bytes(tmp_path)


def test_native_adapter_restores_on_failure_and_preserves_write_boundaries(
    tmp_path, monkeypatch
):
    capacity = pytest.importorskip("ingestion.materials_ner.aps_capacity")
    root = tmp_path.resolve()
    original = capacity.project_bytes
    monkeypatch.setattr(capacity, "MAX_PROJECT", 65536)
    monkeypatch.setattr(capacity, "MIN_FREE", 100 * 1024**3)
    free = [200 * 1024**3]
    monkeypatch.setattr(
        capacity.shutil, "disk_usage", lambda _: SimpleNamespace(free=free[0])
    )
    with m.installed(root):
        assert capacity.project_bytes(root) == original(root)
        with capacity.reserve_capacity(root, 8192):
            capacity.write_reserved(root / "retained", b"unchanged native writer")
            with pytest.raises(capacity.CapacityHold, match="reserved capacity"):
                capacity.write_reserved(root / "too-large", b"x" * 12288)
            free[0] = capacity.MIN_FREE
            with pytest.raises(capacity.CapacityHold, match="free"):
                capacity.write_reserved(root / "no-headroom", b"x")
        assert not (root / "too-large").exists()
        assert not (root / "no-headroom").exists()
        free[0] = 200 * 1024**3
        with pytest.raises(capacity.CapacityHold, match="128 GiB"):
            with capacity.reserve_capacity(root, 65536):
                pytest.fail("project cap must still reject admission")
        with pytest.raises(ValueError, match="scan_root_changed"):
            capacity.project_bytes(root.parent)
    assert capacity.project_bytes is original
    with pytest.raises(RuntimeError, match="synthetic failure"):
        with m.installed(root):
            raise RuntimeError("synthetic failure")
    assert capacity.project_bytes is original


def test_changed_native_source_cannot_install_adapter(tmp_path, monkeypatch):
    capacity = pytest.importorskip("ingestion.materials_ner.aps_capacity")
    monkeypatch.setattr(capacity, "project_bytes", lambda _: 0)
    with pytest.raises(ValueError, match="native_scanner_changed"):
        with m.installed(tmp_path):
            pytest.fail("changed accounting source must be rejected")
