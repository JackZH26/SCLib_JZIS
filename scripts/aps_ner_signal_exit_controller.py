"""Bind the tested signal supervisor to the unchanged continuation controller.

Workers, logical paid identities, queue mutations and admission remain the
original frozen source. This module does not change a failed controller intent.
"""

import hashlib
import inspect

OLD = "    import aps_ner_guard_cooldown\n"
NEW = "    import aps_ner_guard_signal_exit as aps_ner_guard_cooldown\n"
CONTROLLER_SHA256 = "ba9fe26c229f6ded4af609e9eb24ef7f910ca53dfb2560b7e2cc9448804eaa22"


def controller(continuation):
    from pathlib import Path

    raw = Path(continuation.__file__).read_bytes()
    if hashlib.sha256(raw).hexdigest() != CONTROLLER_SHA256:
        raise ValueError("aps_signal_controller_source_changed")
    source = inspect.getsource(continuation.run)
    if source.count(OLD) != 1 or NEW in source:
        raise ValueError("aps_signal_controller_shape_changed")
    fixed = source.replace(OLD, NEW)
    if fixed.replace(NEW, OLD) != source:
        raise ValueError("aps_signal_controller_non_supervisor_change")
    namespace = dict(continuation.__dict__)
    exec(compile(fixed, "<exact-continuation-signal-supervisor>", "exec"), namespace)
    return namespace["run"]
