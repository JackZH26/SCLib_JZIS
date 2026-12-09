"""Time spent writing the resource heartbeat can cross the cooldown deadline."""

import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "cooldown", Path(__file__).resolve().parents[1] / "aps_ner_guard_cooldown.py"
)
fix = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fix)


class Clock:
    def __init__(self, time_used_by_write):
        self.now = 0
        self.time_used_by_write = time_used_by_write
        self.sleeps = []

    def monotonic(self):
        return self.now

    def write(self):
        self.now += self.time_used_by_write

    def sleep(self, delay):
        if delay < 0:
            raise ValueError("sleep length must be non-negative")
        self.sleeps.append(delay)
        self.now += delay


def exercise(expression, clock):
    source = (
        "while time.monotonic() < cooldown_until:\n    time.write()\n    "
        + expression.decode()
    )
    exec(source, {"time": clock, "cooldown_until": 3})


def test_original_race_reproduced_when_write_crosses_deadline():
    with pytest.raises(ValueError, match="non-negative"):
        exercise(fix.OLD, Clock(4))


@pytest.mark.parametrize("write_seconds", [0, 0.1, 1, 3, 4])
def test_fixed_wait_preserves_deadline_and_nonnegative_two_second_sleep_cap(
    write_seconds,
):
    clock = Clock(write_seconds)
    exercise(fix.NEW, clock)
    assert clock.now >= 3
    assert all(0 <= delay <= 2 for delay in clock.sleeps)
    assert len(clock.sleeps) <= 2


def test_only_the_sleep_argument_changes():
    raw = b"# unchanged thresholds\n" + fix.OLD + b"\n# unchanged signals\n"
    assert fix.transform(raw).replace(fix.NEW, fix.OLD) == raw


@pytest.mark.parametrize("raw", [b"pass", fix.OLD + b"\n" + fix.OLD, fix.NEW])
def test_unknown_or_already_patched_source_is_rejected(raw):
    with pytest.raises(ValueError, match="unrecognized"):
        fix.transform(raw)
