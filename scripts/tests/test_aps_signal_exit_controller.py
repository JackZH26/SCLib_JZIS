"""The integration is one import substitution, never a paid worker rewrite."""

import hashlib
import importlib.util
import inspect
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location(
    "signal_controller", Path(__file__).parents[1] / "aps_ner_signal_exit_controller.py"
)
subject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(subject)


def test_unknown_controller_source_fails_before_any_execution(tmp_path):
    path = tmp_path / "foreign.py"
    path.write_text("raise AssertionError('not executed')")
    with pytest.raises(ValueError, match="source_changed"):
        subject.controller(SimpleNamespace(__file__=str(path)))


def test_exact_frozen_controller_keeps_worker_source_and_parent_identity():
    path = os.environ.get("SCLIB_APS_CONTINUATION_SOURCE")
    if not path:
        pytest.skip("exact continuation is a runtime-only fixture")
    spec = importlib.util.spec_from_file_location("native_continuation_fixture", path)
    native = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(native)
    raw = Path(path).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == subject.CONTROLLER_SHA256
    original_worker = inspect.getsource(native.worker)
    original_prepare = inspect.getsource(native.prepare)
    original_run = native.run
    bound = subject.controller(native)
    assert bound is not original_run and native.run is original_run
    assert bound.__globals__["__file__"] == native.__file__
    assert bound.__globals__["worker"] is native.worker
    assert bound.__globals__["admission"] is native.admission
    assert bound.__globals__["once"] is native.once
    assert inspect.getsource(native.worker) == original_worker
    assert inspect.getsource(native.prepare) == original_prepare
    assert Path(path).read_bytes() == raw
