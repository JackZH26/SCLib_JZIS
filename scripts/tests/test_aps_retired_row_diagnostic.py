"""A clean sibling binding is not a successful whole response or acceptance."""

from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
from pathlib import Path

import pytest

from ingestion.materials_ner.contract import digest

SITE = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


module = load(
    "ingestion.materials_ner._retired_row_test",
    SITE / "ingestion/ingestion/materials_ner/aps_retired_row_diagnostic.py",
)
preview = load(
    "laniga_preview_test", SITE / "scripts/aps_ner_laniga_retired_preview.py"
)


def fixture():
    first, second, a, b = [
        digest(s) for s in ("first", "second", "anchor-a", "anchor-b")
    ]
    context = dict(id="main:b1", text="original source")
    pin = digest(context)
    chunk = dict(
        cases=[
            dict(row_id=first, anchors={a: {}}, context_ids=[pin]),
            dict(row_id=second, anchors={b: {}}, context_ids=[pin]),
        ],
        contexts={pin: context},
    )
    records = [
        dict(
            row_id=first,
            verdict="incorrect",
            disposition="quarantined",
            source_checked=True,
            checked_evidence_ids=[a, b],
            rationale="Keep the foreign anchor.",
        ),
        dict(
            row_id=second,
            verdict="correct",
            disposition="accepted",
            source_checked=True,
            checked_evidence_ids=[b],
            rationale="Original source supports this candidate.",
        ),
    ]
    raw = dict(
        id="response",
        model="gpt-6-luna",
        status="completed",
        service_tier="default",
        output=[
            dict(
                type="message",
                content=[
                    dict(type="output_text", text=json.dumps(dict(records=records)))
                ],
            )
        ],
    )
    failures = [dict(row_id=first, unknown_evidence_ids=[b])]
    return raw, chunk, failures


def mutate_output(raw, function):
    content = raw["output"][0]["content"][0]
    output = json.loads(content["text"])
    function(output)
    content["text"] = json.dumps(output)


def test_every_original_record_and_foreign_id_is_preserved():
    args = fixture()
    before = deepcopy(args)
    result = module.diagnose(*args)
    assert args == before
    assert result["rows"][0]["local_binding_valid"] is False
    assert result["rows"][1]["local_binding_valid"] is True
    assert result["rows"][0]["foreign_anchor_owners"][
        args[2][0]["unknown_evidence_ids"][0]
    ] == [args[1]["cases"][1]["row_id"]]
    assert (
        result["retained_records"]
        == json.loads(args[0]["output"][0]["content"][0]["text"])["records"]
    )
    for row in result["rows"]:
        assert (
            row["scientific_verdict_accepted"] is False
            and row["prior_verdict_reusable"] is False
        )
    for flag in (
        "whole_response_valid",
        "response_rewritten",
        "scientific_verdict_accepted",
        "dispatch_authorized",
        "scientific_acceptance",
        "published",
    ):
        assert result[flag] is False


@pytest.mark.parametrize(
    "kind",
    [
        "drop_bad_row",
        "duplicate_row",
        "unknown_row",
        "drop_foreign_id",
        "alter_failure",
        "extra_field",
        "empty_evidence",
        "unchecked",
        "invalid_verdict",
        "negative_accepted",
        "empty_rationale",
        "duplicate_evidence",
        "bad_context",
        "split_case",
        "no_id",
        "incomplete",
        "wrong_model",
        "wrong_tier",
        "refusal",
        "duplicate_json",
    ],
)
def test_global_failure_cannot_be_hidden_by_selecting_the_clean_row(kind):
    raw, chunk, failures = fixture()
    if kind == "drop_bad_row":
        mutate_output(raw, lambda o: o["records"].pop(0))
    elif kind == "duplicate_row":
        mutate_output(
            raw, lambda o: o["records"].__setitem__(0, deepcopy(o["records"][1]))
        )
    elif kind == "unknown_row":
        mutate_output(raw, lambda o: o["records"][1].update(row_id=digest("foreign")))
    elif kind == "drop_foreign_id":
        mutate_output(raw, lambda o: o["records"][0]["checked_evidence_ids"].pop())
    elif kind == "alter_failure":
        failures[0]["unknown_evidence_ids"] = [digest("other")]
    elif kind == "extra_field":
        mutate_output(raw, lambda o: o.update(accepted=True))
    elif kind == "empty_evidence":
        mutate_output(raw, lambda o: o["records"][1].update(checked_evidence_ids=[]))
    elif kind == "unchecked":
        mutate_output(raw, lambda o: o["records"][1].update(source_checked=False))
    elif kind == "invalid_verdict":
        mutate_output(raw, lambda o: o["records"][1].update(verdict="unknown"))
    elif kind == "negative_accepted":
        mutate_output(raw, lambda o: o["records"][0].update(disposition="accepted"))
    elif kind == "empty_rationale":
        mutate_output(raw, lambda o: o["records"][1].update(rationale=" "))
    elif kind == "duplicate_evidence":
        mutate_output(
            raw,
            lambda o: o["records"][1]["checked_evidence_ids"].append(
                o["records"][1]["checked_evidence_ids"][0]
            ),
        )
    elif kind == "bad_context":
        next(iter(chunk["contexts"].values()))["text"] += " altered"
    elif kind == "split_case":
        chunk["cases"][1]["context_part"] = dict(index=1, count=2)
    elif kind == "no_id":
        raw["id"] = None
    elif kind == "incomplete":
        raw["status"] = "incomplete"
    elif kind == "wrong_model":
        raw["model"] = "other"
    elif kind == "wrong_tier":
        raw["service_tier"] = "flex"
    elif kind == "refusal":
        raw["output"][0]["content"].append(dict(type="refusal"))
    else:
        raw["output"][0]["content"][0]["text"] = '{"records":[],"records":[]}'
    with pytest.raises(ValueError, match="aps_retired_row_"):
        module.diagnose(raw, chunk, failures)


def context_fixture():
    texts = [
        "The upper critical field has a separate definition.",
        "The phase diagram of LaNiGa2 at high pressure.",
        "The high-pressure phase diagram. TC is defined as the temperature where resistance drops to 90% of the normal-state value.",
    ]
    blocks = [
        dict(id=k, text=t, locator="/p", sha256=sha256(t.encode()).hexdigest())
        for k, t in zip(preview.BLOCKS, texts)
    ]
    case = dict(
        row_id=preview.ROW,
        doi="10.1103/cbbg-r8ns",
        original_context=[],
        anchors={},
        core_to_verify=dict(
            criterion=dict(criterion="unspecified", criterion_raw=None),
            tc=dict(approximate=True, value=1.98),
            pressure=dict(regime="explicit_ambient"),
        ),
    )
    bundle = dict(blocks=blocks)
    scope = dict(
        passages=[
            dict(block_id=b["id"], start_char=0, end_char=len(b["text"]))
            for b in blocks
        ]
    )
    return case, bundle, scope


def test_new_context_preserves_candidate_without_assigning_the_criterion():
    args = context_fixture()
    before = deepcopy(args)
    changed, proof = preview.extend_case(*args)
    assert args == before
    assert changed["core_to_verify"] == args[0]["core_to_verify"]
    assert changed["anchors"] == args[0]["anchors"]
    assert len(changed["original_context"]) == 3
    assert digest(changed) != digest(args[0])
    assert (
        not proof["definition_applied_to_ambient_candidate"]
        and not proof["applicability_resolved"]
    )
    assert not proof["original_verdict_reusable"] and not proof["dispatch_authorized"]


@pytest.mark.parametrize(
    "kind",
    [
        "foreign_row",
        "already_defined",
        "exact_tc",
        "not_ambient",
        "already_present",
        "outside_scope",
        "changed_text",
        "wrong_definition",
    ],
)
def test_context_extension_requires_a_real_paid_source_gap(kind):
    case, bundle, scope = context_fixture()
    if kind == "foreign_row":
        case["row_id"] = "foreign"
    elif kind == "already_defined":
        case["core_to_verify"]["criterion"]["criterion_raw"] = "90%"
    elif kind == "exact_tc":
        case["core_to_verify"]["tc"]["approximate"] = False
    elif kind == "not_ambient":
        case["core_to_verify"]["pressure"]["regime"] = "nonambient"
    elif kind == "already_present":
        case["original_context"].append(bundle["blocks"][0])
    elif kind == "outside_scope":
        scope["passages"][0]["end_char"] -= 1
    elif kind == "changed_text":
        bundle["blocks"][0]["text"] += " altered"
    else:
        bundle["blocks"][2]["text"] = "Unrelated source."
        bundle["blocks"][2]["sha256"] = sha256(
            bundle["blocks"][2]["text"].encode()
        ).hexdigest()
        scope["passages"][2]["end_char"] = len(bundle["blocks"][2]["text"])
    with pytest.raises(ValueError, match="aps_laniga_preview_"):
        preview.extend_case(case, bundle, scope)
