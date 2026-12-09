"""No provider calls: test live denials and the own-child exit boundary."""

import ast
import importlib.util
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location(
    "signal_exit_subject", Path(__file__).parents[1] / "aps_ner_guard_signal_exit.py"
)
fix = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fix)


@pytest.fixture
def subject():
    # An independent namespace prevents injected unit denials affecting os.
    namespace = dict(os=SimpleNamespace(killpg=None), subprocess=subprocess)
    exec(
        "def signal_group(pgid, value, process):\n"
        "    try:\n        os.killpg(pgid, value)\n"
        "    except ProcessLookupError:\n        pass\n" + fix.NEW.decode(),
        namespace,
    )
    return SimpleNamespace(call=namespace["signal_group"], os=namespace["os"])


class Child:
    def __init__(self, polled=None, waited=0, wait_error=None):
        self.polled, self.waited, self.wait_error = polled, waited, wait_error
        self.waits = []

    def poll(self):
        return self.polled

    def wait(self, *, timeout):
        self.waits.append(timeout)
        if self.wait_error:
            raise self.wait_error
        self.polled = self.waited
        return self.waited


def denying(subject, error):
    def denied(*_):
        raise error
    subject.os.killpg = denied


@pytest.mark.parametrize("sig", [signal.SIGSTOP, signal.SIGCONT, signal.SIGTERM, signal.SIGKILL])
def test_live_denial_remains_the_original_fatal_error(subject, sig):
    denial = PermissionError(1, "synthetic live denial")
    denying(subject, denial)
    child = Child(wait_error=subprocess.TimeoutExpired("owned-child", 0.25))
    with pytest.raises(PermissionError) as caught:
        subject.call(1234, sig, child)
    assert caught.value is denial
    assert child.waits == [0.25]


@pytest.mark.parametrize("exit_code", [0, 2, -15])
def test_only_observed_own_child_exit_resolves_the_denial(subject, exit_code):
    denying(subject, PermissionError(1, "synthetic exit race"))
    child = Child(waited=exit_code)
    subject.call(1234, signal.SIGSTOP, child)
    assert child.poll() == exit_code  # nonzero must survive for guarded_process
    assert child.waits == [0.25]


def test_already_reaped_child_needs_no_wait(subject):
    denying(subject, PermissionError(1, "already exited"))
    child = Child(polled=0)
    subject.call(1234, signal.SIGTERM, child)
    assert child.waits == []


def test_missing_group_behavior_is_unchanged(subject):
    denying(subject, ProcessLookupError())
    child = Child()
    subject.call(1234, signal.SIGSTOP, child)
    assert child.waits == []


def test_successful_signal_does_not_wait(subject):
    calls = []
    subject.os.killpg = lambda *args: calls.append(args)
    child = Child()
    subject.call(1234, signal.SIGSTOP, child)
    assert calls == [(1234, signal.SIGSTOP)] and child.waits == []


@pytest.mark.parametrize("error", [OSError(5, "io"), RuntimeError("unexpected")])
def test_other_signal_errors_are_never_suppressed(subject, error):
    denying(subject, error)
    with pytest.raises(type(error)) as caught:
        subject.call(1234, signal.SIGTERM, Child())
    assert caught.value is error


def test_unknown_reap_error_is_never_suppressed(subject):
    denying(subject, PermissionError(1, "denied"))
    with pytest.raises(RuntimeError, match="reap failed"):
        subject.call(1234, signal.SIGTERM, Child(wait_error=RuntimeError("reap failed")))


@pytest.mark.parametrize("raw", [b"pass", fix.OLD, fix.OLD + fix.OLD, fix.NEW])
def test_unknown_or_already_modified_supervisor_is_rejected(raw):
    with pytest.raises(ValueError, match="unrecognized_supervisor"):
        fix.transform(raw)


def test_full_runtime_diff_changes_only_the_own_child_denial_handler():
    configured = os.environ.get("SCLIB_APS_SIGNAL_BASE")
    if not configured:
        pytest.skip("exact runtime supervisor is a runtime-only fixture")
    raw = Path(configured).read_bytes()
    fixed = fix.transform(raw)
    assert fixed.replace(fix.NEW, fix.OLD) == raw
    def without_signal(blob):
        tree = ast.parse(blob)
        tree.body = [n for n in tree.body if not isinstance(n, ast.FunctionDef) or n.name != "signal_group"]
        return ast.dump(tree)
    assert without_signal(raw) == without_signal(fixed)


def owned_child():
    argv = [sys.executable, "-B", "-c", "import time; time.sleep(30)"]
    if sys.platform == "darwin":
        argv = ["/usr/bin/nice", "-n", "19", "/usr/sbin/taskpolicy", "-b", *argv]
    return subprocess.Popen(argv, start_new_session=True, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def cleanup(child):
    if child.poll() is None:
        # Only this test's Popen child, never a discovered process or group.
        child.send_signal(signal.SIGCONT)
        child.terminate()
    child.wait(timeout=3)


def test_real_owned_group_can_be_stopped_continued_and_terminated(subject):
    child = owned_child()
    try:
        assert os.getpgid(child.pid) == child.pid != os.getpgrp()
        subject.os.killpg = os.killpg
        subject.call(child.pid, signal.SIGSTOP, child)
        deadline = time.monotonic() + 2
        while True:
            state = subprocess.check_output(["/bin/ps", "-p", str(child.pid), "-o", "state="], text=True).strip()
            if "T" in state:
                break
            assert time.monotonic() < deadline
            time.sleep(0.01)
        subject.call(child.pid, signal.SIGCONT, child)
        subject.call(child.pid, signal.SIGTERM, child)
        assert child.wait(timeout=3) != 0
    finally:
        cleanup(child)


def test_real_owned_child_exit_after_denial_is_reaped(subject):
    child = owned_child()
    timer = threading.Timer(0.03, child.terminate)
    try:
        denying(subject, PermissionError(1, "injected exit boundary"))
        timer.start()
        subject.call(child.pid, signal.SIGSTOP, child)
        assert child.returncode is not None and child.returncode != 0
    finally:
        timer.join(timeout=1)
        cleanup(child)


def test_real_live_child_denial_does_not_turn_into_success(subject):
    child = owned_child()
    try:
        denying(subject, PermissionError(1, "injected live denial"))
        with pytest.raises(PermissionError, match="live denial"):
            subject.call(child.pid, signal.SIGSTOP, child)
        assert child.poll() is None
    finally:
        cleanup(child)
