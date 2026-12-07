"""Batch report reservations must retain immutable bytes and capacity gates."""
from pathlib import Path
from types import SimpleNamespace

import pytest

import aps_ner_acceptance_matrix as reports
from ingestion.materials_ner import aps_capacity as capacity


def test_many_reports_use_one_real_inventory_scan(tmp_path, monkeypatch):
    original, calls = capacity.project_bytes, []
    def scan(root):
        calls.append(root)
        return original(root)
    monkeypatch.setattr(capacity, "project_bytes", scan)
    artifacts = [(tmp_path / "reports" / "chunks" / f"{i}.json", {"index": i}) for i in range(25)]
    reports.save_artifacts(tmp_path, artifacts)
    assert calls == [tmp_path]
    assert all(path.is_file() for path, _ in artifacts)
    assert not list((tmp_path / "state/capacity").glob("*.lease"))


def test_existing_evidence_cannot_be_overwritten(tmp_path):
    target = tmp_path / "report.json"
    target.write_bytes(b"retained exact evidence")
    with pytest.raises(ValueError, match="immutable Mac APS file changed"):
        reports.save_artifacts(tmp_path, [(target, {"changed": True})])
    assert target.read_bytes() == b"retained exact evidence"


def test_project_cap_rejects_before_report_write(tmp_path, monkeypatch):
    monkeypatch.setattr(capacity, "MAX_PROJECT", 1)
    target = tmp_path / "report.json"
    with pytest.raises(capacity.CapacityHold, match="128 GiB cap"):
        reports.save_artifacts(tmp_path, [(target, {"new": True})])
    assert not target.exists()


def test_outside_root_is_rejected(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    target = tmp_path / "outside.json"
    with pytest.raises(ValueError, match="outside the Mac APS archive"):
        reports.save_artifacts(root, [(target, {})])
    assert not target.exists()


def test_live_disk_floor_still_checked_during_each_write(tmp_path, monkeypatch):
    original = capacity.shutil.disk_usage
    calls = []
    def usage(root):
        calls.append(Path(root))
        return original(root) if len(calls) == 1 else SimpleNamespace(free=capacity.MIN_FREE - 1)
    monkeypatch.setattr(capacity.shutil, "disk_usage", usage)
    target = tmp_path / "report.json"
    with pytest.raises(capacity.CapacityHold, match="free"):
        reports.save_artifacts(tmp_path, [(target, {})])
    assert not target.exists()
