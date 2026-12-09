"""Pressure overlay trust boundaries against the explicitly selected frozen runtime."""

from copy import deepcopy
import importlib
import json
import os
from pathlib import Path
import sys

import pytest

RELEASE = Path(os.environ["APS_PRESSURE_TEST_RELEASE"])
sys.path[:0] = [
    str(RELEASE / "site/ingestion"),
    str(Path(__file__).resolve().parents[1]),
]
overlay = importlib.import_module("ingestion.materials_ner.aps_pressure_suffix_overlay")
repair = importlib.import_module("ingestion.materials_ner.aps_candidate_repair")
source = importlib.import_module("ingestion.materials_ner.sources")
builder = importlib.import_module("aps_ner_prepare_pressure_overlay_release")
stage = importlib.import_module("aps_ner_vp_pressure_stage")
core = overlay.core_tc


@pytest.fixture
def sample(tmp_path):
    path = tmp_path / "source.txt"
    path.write_text(
        "MgB2 has an onset Tc of 37 K. At 17.1 GPa and above, the transition was observed. Magnetization was measured."
    )
    bundle = source.parse_local(
        path,
        work_id="arxiv:0000.00001",
        title="Synthetic overlay test",
        source_uri="local:test",
        processing_permission="allowed",
    )
    block = bundle.blocks[0]
    scope = dict(
        passages=[
            dict(
                block_id=block.id, start_char=0, end_char=len(block.text), role="target"
            )
        ]
    )
    views = core.reading_view(bundle, scope)
    fact = dict(
        material_as_written="MgB2",
        sample_context=None,
        sample_form="bulk",
        substrate_raw=None,
        tc=overlay.Quantity(
            status="reported", raw="37 K", relation="exact", value=37.0, unit="K"
        ).model_dump(),
        tc_criterion="onset",
        criterion_raw="onset",
        measurement_method="magnetization",
        method_raw="Magnetization",
        pressure_regime="nonambient",
        pressure=overlay.Quantity(
            status="reported", raw="17.1 GPa", relation="exact", value=17.1, unit="GPa"
        ).model_dump(),
        pressure_statement="At 17.1 GPa and above",
        measurement_context_raw=None,
        origin="measured",
        evidence=[dict(passage_id="p1", quote=views[0]["text"])],
        limitations=[],
    )
    held = deepcopy(fact)
    held["origin"] = "cited"
    compilation = core.compile_output(
        json.dumps(dict(results=[fact, held], no_target_reason=None, limitations=[])),
        bundle,
        scope,
    )
    assert compilation["records"][0]["status"] == "eligible_for_source_audit"
    witnesses = core.resolve_quotes(
        core.Fact.model_validate(fact), views, bundle, format_binding=True, notes=[]
    )
    revised, binding = overlay.suffix.propose(fact, witnesses)
    proof = dict(
        schema=overlay.PROOF, scientific_acceptance=False, source_binding=binding
    )
    return compilation, "r1", fact, revised, binding, proof


def test_only_pressure_changes_with_old_provider_identity_and_held_sibling_retained(
    sample,
):
    before = deepcopy(sample)
    projected = overlay.project(*sample)
    assert sample == before
    old, new = sample[0]["records"][0], projected["records"][0]
    assert projected["records"][1] == sample[0]["records"][1]
    assert old["source_result_sha256"] == new["source_result_sha256"]
    assert new["graph"]["results"] == old["graph"]["results"]
    assert new["graph"]["samples"] == old["graph"]["samples"]
    assert new["graph"]["protocols"] == old["graph"]["protocols"]
    pressure = new["graph"]["states"][0]["conditions"][0]["quantity"]
    assert pressure["relation"] == "ge" and pressure["lower"] == 17.1
    assert pressure["value"] is None and pressure["upper"] is None
    assert new["source_semantic_overlay"]["scientific_acceptance"] is False


@pytest.mark.parametrize(
    "fault",
    [
        "held",
        "existing_overlay",
        "duplicate",
        "nonpressure",
        "point",
        "strict",
        "endpoint",
        "unit",
        "approximate",
        "policy",
        "syntax_none",
        "parent_condition",
        "second_condition",
    ],
)
def test_unrelated_or_unproven_changes_rejected(sample, fault):
    compilation, _, fact, revised, binding, _ = sample
    row = compilation["records"][0]
    if fault == "held":
        row["status"] = "held"
    elif fault == "existing_overlay":
        row["source_semantic_overlay"] = {"previous": True}
    elif fault == "duplicate":
        compilation["records"].append(deepcopy(row))
    elif fault == "nonpressure":
        revised["tc"]["value"] = 99.0
    elif fault in {"point", "syntax_none"}:
        revised["pressure"] = deepcopy(fact["pressure"])
        if fault == "syntax_none":
            binding["numeric_expression"] = None
    elif fault == "strict":
        revised["pressure"]["relation"] = "gt"
    elif fault == "endpoint":
        revised["pressure"].update(lower=32.0, raw="At 32.0 GPa and above")
        binding["numeric_expression"] = "≥ 32.0 GPa"
    elif fault == "unit":
        revised["pressure"].update(unit="MPa", raw="At 17.1 MPa and above")
        binding["numeric_expression"] = "≥ 17.1 MPa"
    elif fault == "approximate":
        revised["pressure"]["approximate"] = True
    elif fault == "policy":
        binding["policy"] = "unknown"
    elif fault == "parent_condition":
        row["graph"]["states"][0]["conditions"][0]["role"] = "preparation"
    else:
        row["graph"]["states"][0]["conditions"] *= 2
    with pytest.raises(ValueError):
        overlay.project(*sample)


@pytest.mark.parametrize(
    "relative", ["../outside.json", "/tmp/outside.json", "link.json"]
)
def test_capsule_paths_cannot_escape_archive(tmp_path, relative):
    target = tmp_path / "actual.json"
    target.write_text("{}")
    (tmp_path / "link.json").symlink_to(target)
    with pytest.raises((ValueError, FileNotFoundError)):
        overlay.checked(tmp_path, relative)


def test_router_replays_exact_version_and_rejects_unknown(monkeypatch, tmp_path):
    capsule = dict(schema=overlay.SCHEMA)
    pin = overlay.digest(capsule)
    folder = tmp_path / "repairs" / pin
    folder.mkdir(parents=True)
    (folder / "repair.json").write_text(overlay.canonical(capsule))
    calls = []
    monkeypatch.setattr(
        overlay, "verify_packet", lambda *a: calls.append(a) or {"verified": True}
    )
    assert repair.verify_packet(
        tmp_path, tmp_path, tmp_path / "packet.json", {"offline_repair": pin}
    ) == {"verified": True}
    assert len(calls) == 1
    capsule["schema"] += "-unknown"
    pin = overlay.digest(capsule)
    folder = tmp_path / "repairs" / pin
    folder.mkdir()
    (folder / "repair.json").write_text(overlay.canonical(capsule))
    with pytest.raises(ValueError):
        repair.verify_packet(
            tmp_path, tmp_path, tmp_path / "packet.json", {"offline_repair": pin}
        )
    assert len(calls) == 1


@pytest.mark.parametrize(
    "fault", ["fewer", "duplicate", "fresh_reused", "negative", "unchecked"]
)
def test_old_negative_cannot_become_reused_positive(fault):
    plan = dict(
        reused_cases=[
            dict(
                row_id=str(i),
                source_verdict=dict(verdict="correct", source_checked=True),
            )
            for i in range(8)
        ],
        fresh_row_ids=["new"],
    )
    stage.check_partition(plan, "new")
    if fault == "fewer":
        plan["reused_cases"].pop()
    elif fault == "duplicate":
        plan["reused_cases"][0]["row_id"] = "1"
    elif fault == "fresh_reused":
        plan["fresh_row_ids"] = ["1"]
    elif fault == "negative":
        plan["reused_cases"][0]["source_verdict"]["verdict"] = "incorrect"
    else:
        plan["reused_cases"][0]["source_verdict"]["source_checked"] = False
    with pytest.raises(ValueError):
        stage.check_partition(plan, "new")


def test_frozen_parent_changes_only_router_and_two_modules():
    parent = RELEASE.parent / builder.PARENT
    manifest = json.loads((parent / "manifest.json").read_text())
    content = {
        name: (parent / "site" / name).read_bytes() for name in manifest["files"]
    }
    modules = {name: (RELEASE / "site" / name).read_bytes() for name in builder.MODULES}
    result = builder.transform(content, modules)
    assert {n for n in content if content[n] != result[n]} == {builder.ROUTER}
    assert set(result) - set(content) == set(builder.MODULES)
    with pytest.raises(ValueError):
        builder.transform(result, modules)
