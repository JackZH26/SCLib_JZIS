"""Finite historical route checks against guarded private retained artifacts."""

from copy import deepcopy
import importlib
import json
import os
from pathlib import Path
import sqlite3
import sys

import pytest

ROOT = os.environ.get("APS_E59_PRIVATE_TEST_ROOT")
if not ROOT:
    pytest.skip("requires guarded APS retained sources", allow_module_level=True)

from ingestion.materials_ner import aps_e59_history_route as m  # noqa: E402
from ingestion.materials_ner import aps_candidate_repair as repair  # noqa: E402
from ingestion.materials_ner.contract import digest  # noqa: E402


@pytest.fixture(scope="module")
def packets():
    root = Path(ROOT)
    with sqlite3.connect((root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
        paths = [root / row[0] for row in db.execute("SELECT packet_path FROM papers WHERE ordinal IN (468,469) ORDER BY ordinal")]
    return [(path, json.loads(path.read_bytes())) for path in paths]


@pytest.mark.parametrize("index", [0, 1])
def test_real_original_compiler_replays_all_windows(packets, index):
    root = Path(ROOT)
    path, packet = packets[index]
    before = deepcopy(packet)
    compiler = repair.compiler_identity()
    modules = {n: v for n, v in sys.modules.items() if n.startswith("ingestion.")}
    search_path = list(sys.path)
    found, proof = m.verify_packet(root, root / "ner/campaign", path, packet, with_evidence=True)
    assert packet == before and repair.compiler_identity() == compiler
    assert all(sys.modules.get(n) is v for n, v in modules.items()) and sys.path == search_path
    assert not any(n.startswith(m.PREFIX) for n in sys.modules)
    assert len(found) == (2 if index == 0 else 1)
    if index == 0:
        assert found[1][1]["records"] == []
    assert all(json.loads(p.read_bytes()) == c for p, c in found.values())
    assert proof["historical_release"] == m.RELEASE and proof["new_source_verdict"] is None
    assert proof["current_compiler_relabelled"] is False
    assert proof["historical_capsule_rewritten"] is False
    assert proof["packet_sha256"] == digest(packet)


@pytest.mark.parametrize("pin", [None, "0" * 64, "aaebf4b901047dff77b9b4e3dad896b224afbafaed9e22fa56d86ee8de85c0fc"])
def test_unknown_capsules_cannot_use_legacy_route(packets, pin):
    path, original = packets[0]
    packet = {**original, "offline_repair": pin}
    with pytest.raises(ValueError, match="unknown_capsule"):
        m.verify_packet(Path(ROOT), Path(ROOT) / "ner/campaign", path, packet)


@pytest.mark.parametrize("field,value", [("doi", "10.1103/cjqb-59d6"), ("state", "accepted"), ("synthetic_only", True), ("total_windows", 1)])
def test_known_pin_does_not_authorize_changed_packet(packets, field, value):
    path, original = packets[0]
    packet = {**original, field: value}
    with pytest.raises(ValueError, match="fixed_historical_packet_required"):
        m.verify_packet(Path(ROOT), Path(ROOT) / "ner/campaign", path, packet)


def test_other_packet_path_cannot_borrow_known_identity(packets):
    with pytest.raises(ValueError, match="fixed_historical_packet_required"):
        m.verify_packet(Path(ROOT), Path(ROOT) / "ner/campaign", packets[1][0], packets[0][1])


def test_preexisting_alias_is_rejected_and_preserved():
    sentinel = object()
    sys.modules[m.PREFIX] = sentinel
    try:
        with pytest.raises(ValueError, match="namespace_occupied"), m._runtime(Path(ROOT)):
            pytest.fail("occupied namespace accepted")
        assert sys.modules[m.PREFIX] is sentinel
    finally:
        del sys.modules[m.PREFIX]


def test_unlisted_import_is_blocked_and_cleanup_happens():
    before = tuple(sys.meta_path)
    with pytest.raises(ValueError, match="unlisted_history_module"), m._runtime(Path(ROOT)):
        importlib.import_module(m.PREFIX + ".unlisted_history_module")
    assert tuple(sys.meta_path) == before
    assert not any(n.startswith(m.PREFIX) for n in sys.modules)


def test_reentrant_runtime_is_rejected_without_losing_outer_namespace():
    with m._runtime(Path(ROOT)):
        old = importlib.import_module(m.PREFIX + ".materials_ner.contract")
        with pytest.raises(ValueError, match="concurrent_history_route"), m._runtime(Path(ROOT)):
            pytest.fail("nested route accepted")
        assert sys.modules[old.__name__] is old
    assert not any(n.startswith(m.PREFIX) for n in sys.modules)


def test_historical_files_remain_original_paths():
    with m._runtime(Path(ROOT)) as runtime:
        old = importlib.import_module(m.PREFIX + ".materials_ner.aps_candidate_repair")
        assert old is not repair
        assert Path(old.__file__).is_relative_to(runtime.site)
        assert old.compiler_identity()["aps_candidate_repair.py"] == runtime.files["ingestion/ingestion/materials_ner/aps_candidate_repair.py"]


def test_loader_checks_source_again_before_execution(tmp_path):
    site = tmp_path / "site"
    init = site / "ingestion/ingestion/__init__.py"
    init.parent.mkdir(parents=True)
    init.write_bytes(b"sentinel = 1\n")
    finder = m._PinnedModules(tmp_path, {"files": {"ingestion/ingestion/__init__.py": m.sha256(init.read_bytes()).hexdigest()}})
    spec = finder.find_spec(m.PREFIX)
    module = importlib.util.module_from_spec(spec)
    init.write_bytes(b"sentinel = 2\n")
    with pytest.raises(ValueError, match="loaded_source_changed"):
        finder.exec_module(module)
    assert "sentinel" not in module.__dict__


def test_symlink_source_is_rejected(tmp_path):
    real = tmp_path / "real.py"
    real.write_text("sentinel=1\n")
    link = tmp_path / "link.py"
    link.symlink_to(real)
    with pytest.raises(ValueError, match="artifact_path"):
        m.checked(tmp_path, link)
