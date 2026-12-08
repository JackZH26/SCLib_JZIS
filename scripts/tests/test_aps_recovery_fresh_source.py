"""The new worker adds explicit recovery; the old native replay stays exact."""

from copy import deepcopy
import hashlib
import inspect
import json
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import aps_ner_mainline_fresh_source as fresh

REF = dict(
    path="state/campaign/continuation-recoveries/" + "a" * 64 + ".json", sha256="a" * 64
)


def test_legacy_context_does_not_implicitly_select_a_recovery():
    assert fresh.recovery_reference({}) is None


def test_explicit_reference_is_exact_and_returned_as_a_copy():
    context = dict(continuation_recovery_ref=deepcopy(REF))
    assert fresh.recovery_reference(context) == REF
    value = fresh.recovery_reference(context)
    value["sha256"] = "changed"
    assert context["continuation_recovery_ref"] == REF


@pytest.mark.parametrize(
    "ref",
    [
        None,
        [],
        {"sha256": "a" * 64},
        {"path": "x"},
        {**REF, "authority": True},
        {**REF, "sha256": "A" * 64},
        {**REF, "sha256": "a" * 63},
        {**REF, "path": "/" + REF["path"]},
        {**REF, "path": "../" + REF["path"]},
        {**REF, "path": REF["path"].replace("a" * 64, "b" * 64)},
        {**REF, "sha256": 1},
    ],
)
def test_malformed_or_aliased_recovery_is_never_a_legacy_fallback(ref):
    with pytest.raises(ValueError, match="recovery_reference"):
        fresh.recovery_reference(dict(continuation_recovery_ref=ref))


def test_all_original_fresh_source_helpers_remain_byte_exact():
    raw = Path(fresh.__file__).read_text()
    addition = inspect.getsource(fresh.recovery_reference) + "\n\n"
    assert raw.count(addition) == 1 and raw.count("import re\n") == 1
    original = raw.replace(addition, "").replace("import re\n", "")
    assert (
        hashlib.sha256(original.encode()).hexdigest()
        == "5c3ca78d1453c6fb511a7f81b5d111c99d34840df4e56226f22f582bd55d9d2c"
    )


def test_worker_only_adds_explicit_recovery_scope_argument_and_receipt():
    raw = (
        Path(fresh.__file__)
        .with_name("aps_ner_mainline_fresh_source_worker.py")
        .read_text()
    )
    additions = [
        "    recovery_reference,\n",
        """    recovery_ref = recovery_reference(context)
    require(
        recovery_ref is not None and context.get("source_protocol_sha256") == cap.name,
        "explicit_recovery_protocol_scope",
    )
""",
        "        native_completed_queue_recovery_ref=recovery_ref,\n",
    ]
    for value in additions:
        assert raw.count(value) == 1
        raw = raw.replace(value, "")
    added = """        root,
        rows(root),
        context["original_queue_end"],
        continuation,
        recovery_ref=recovery_ref,
"""
    assert raw.count(added) == 1
    raw = raw.replace(
        added, '        root, rows(root), context["original_queue_end"], continuation\n'
    )
    assert (
        hashlib.sha256(raw.encode()).hexdigest()
        == "fa77b7fe082663ce57fd21b57944ab09273a6cad8d886062f122375558b9a6dd"
    )


def test_actual_manifest_uses_the_unchanged_native_proof_basename_contract():
    configured = os.environ.get("SCLIB_APS_SOURCE_MANIFEST")
    if not configured:
        pytest.skip("actual private protocol manifest is a runtime fixture")
    manifest = json.loads(Path(configured).read_bytes())
    name = manifest["test_proof_basename"]
    assert isinstance(name, str) and Path(name).name == name
    assert name.startswith("aps-mainline-fresh-source-tests-proof-") and name.endswith(
        ".json"
    )
