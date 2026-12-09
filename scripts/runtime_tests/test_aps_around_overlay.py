"""Approximation overlays preserve original identities and negative judgments."""

from copy import deepcopy
import importlib
import json
import os
from pathlib import Path
import sys

import pytest

RELEASE = Path(os.environ["APS_AROUND_TEST_RELEASE"])
sys.path[:0] = [
    str(RELEASE / "site/ingestion"),
    str(Path(__file__).resolve().parents[1]),
]
overlay = importlib.import_module(
    "ingestion.materials_ner.aps_pressure_approximation_overlay"
)
repair = importlib.import_module("ingestion.materials_ner.aps_candidate_repair")
source = importlib.import_module("ingestion.materials_ner.sources")
builder = importlib.import_module("aps_ner_prepare_around_overlay_release")
stage = importlib.import_module("aps_ner_around_pressure_stage")
core = overlay.core_tc


@pytest.fixture
def sample(tmp_path):
    path = tmp_path / "source.txt"
    path.write_text(
        "MgB2 has an onset Tc of 37 K around 28.0 GPa. Magnetization was measured."
    )
    bundle = source.parse_local(
        path,
        work_id="arxiv:0000.00001",
        title="Synthetic approximation",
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
            status="reported", raw="37 K", relation="exact", value=37, unit="K"
        ).model_dump(),
        tc_criterion="onset",
        criterion_raw="onset",
        measurement_method="magnetization",
        method_raw="Magnetization",
        pressure_regime="nonambient",
        pressure=overlay.Quantity(
            status="reported", raw="28.0 GPa", relation="exact", value=28, unit="GPa"
        ).model_dump(),
        pressure_statement="around 28.0 GPa",
        measurement_context_raw=None,
        origin="measured",
        evidence=[dict(passage_id="p1", quote=views[0]["text"])],
        limitations=[],
    )
    held = deepcopy(fact)
    held["origin"] = "cited"
    output = dict(results=[fact, held], no_target_reason=None, limitations=[])
    original = overlay.aps_ner.compile_candidates(json.dumps(output), bundle, scope)
    witnesses = core.resolve_quotes(
        core.Fact.model_validate(fact), views, bundle, format_binding=True, notes=[]
    )
    revised, binding = overlay.around.propose(fact, witnesses)
    output["results"][0] = revised
    compiled = overlay.aps_ner.compile_candidates(json.dumps(output), bundle, scope)
    proof = dict(
        schema=overlay.PROOF, scientific_acceptance=False, source_binding=binding
    )
    return original, compiled, "r1", fact, revised, binding, proof


def test_only_approximation_changes_and_provider_identity_is_retained(sample):
    saved = deepcopy(sample)
    result = overlay.project(*sample)
    assert sample == saved
    old, new = sample[0]["records"][0], result["records"][0]
    assert result["records"][1] == sample[0]["records"][1]
    assert old["source_result_sha256"] == new["source_result_sha256"]
    assert new["graph"]["results"] == old["graph"]["results"]
    assert new["graph"]["samples"] == old["graph"]["samples"]
    assert new["graph"]["protocols"] == old["graph"]["protocols"]
    pressure = new["graph"]["states"][0]["conditions"][0]["quantity"]
    assert pressure == {
        **sample[3]["pressure"],
        "raw": "around 28.0 GPa",
        "approximate": True,
    }
    assert new["source_semantic_overlay"]["scientific_acceptance"] is False


@pytest.mark.parametrize(
    "fault",
    [
        "held",
        "existing_overlay",
        "duplicate",
        "provider_id",
        "ownership",
        "tc",
        "lower_bound",
        "wrong_operand",
        "wrong_unit",
        "unqualified",
        "error_bar",
        "binding_policy",
        "binding_hash",
        "binding_span",
        "binding_literal",
        "preparation_condition",
        "extra_condition",
        "sibling",
        "criterion",
    ],
)
def test_unrelated_or_unproven_changes_fail(sample, fault):
    original, compiled, _, fact, revised, binding, _ = sample
    row = original["records"][0]
    if fault == "held":
        row["status"] = "held"
    elif fault == "existing_overlay":
        row["source_semantic_overlay"] = {"previous": True}
    elif fault == "duplicate":
        original["records"].append(deepcopy(row))
    elif fault == "provider_id":
        row["source_result_sha256"] = "0" * 64
    elif fault == "ownership":
        revised["origin"] = "cited"
    elif fault == "tc":
        revised["tc"]["value"] = 99
    elif fault == "lower_bound":
        revised["pressure"].update(relation="ge", lower=28, value=None)
    elif fault == "wrong_operand":
        revised["pressure"]["value"] = 34.4
    elif fault == "wrong_unit":
        revised["pressure"]["unit"] = "MPa"
    elif fault == "unqualified":
        revised["pressure"]["approximate"] = False
    elif fault == "error_bar":
        revised["pressure"]["uncertainty"] = {"minus": 1, "plus": 1}
    elif fault == "binding_policy":
        binding["policy"] = "unknown"
    elif fault == "binding_hash":
        binding["quote_sha256"] = "0" * 64
    elif fault == "binding_span":
        binding["end_char"] += 1
    elif fault == "binding_literal":
        binding["source_literal"] = "around 34.4 GPa"
    elif fault == "preparation_condition":
        row["graph"]["states"][0]["conditions"][0]["role"] = "preparation"
    elif fault == "extra_condition":
        row["graph"]["states"][0]["conditions"] *= 2
    elif fault == "sibling":
        compiled["records"][1]["holds"] = []
    else:
        compiled["records"][0]["graph"]["results"][0]["definition"]["criterion"] = (
            "zero_resistance"
        )
    with pytest.raises(ValueError):
        overlay.project(*sample)


def reuse_plan():
    return dict(
        reused_cases=[
            dict(
                row_id=str(i),
                source_verdict=dict(verdict="correct", source_checked=True),
            )
            for i in range(14)
        ]
        + [
            dict(
                row_id=stage.INDETERMINATE,
                source_verdict=dict(verdict="indeterminate", source_checked=True),
            )
        ],
        fresh_row_ids=["new"],
    )


@pytest.mark.parametrize(
    "fault",
    [
        None,
        "missing",
        "duplicate",
        "fresh_reused",
        "lost_indeterminate",
        "wrong_indeterminate",
        "unchecked",
        "extra_fresh",
    ],
)
def test_fifteen_reused_cases_include_the_same_indeterminate(fault):
    plan = reuse_plan()
    stage.check_partition(plan, "new")
    if fault is None:
        return
    if fault == "missing":
        plan["reused_cases"].pop()
    elif fault == "duplicate":
        plan["reused_cases"][0]["row_id"] = "1"
    elif fault == "fresh_reused":
        plan["fresh_row_ids"] = ["1"]
    elif fault == "lost_indeterminate":
        plan["reused_cases"][-1]["source_verdict"]["verdict"] = "correct"
    elif fault == "wrong_indeterminate":
        plan["reused_cases"][-1]["source_verdict"]["verdict"] = "correct"
        plan["reused_cases"][0]["source_verdict"]["verdict"] = "indeterminate"
    elif fault == "unchecked":
        plan["reused_cases"][0]["source_verdict"]["source_checked"] = False
    else:
        plan["fresh_row_ids"].append("extra")
    with pytest.raises(ValueError):
        stage.check_partition(plan, "new")


def test_router_selects_only_exact_schema_and_keeps_vp_route(monkeypatch, tmp_path):
    for module in (
        overlay,
        importlib.import_module("ingestion.materials_ner.aps_pressure_suffix_overlay"),
    ):
        capsule = dict(schema=module.SCHEMA)
        pin = overlay.digest(capsule)
        folder = tmp_path / "repairs" / pin
        folder.mkdir(parents=True)
        (folder / "repair.json").write_text(overlay.canonical(capsule))
        calls = []
        monkeypatch.setattr(
            module, "verify_packet", lambda *a: calls.append(a) or {"verified": True}
        )
        assert repair.verify_packet(
            tmp_path, tmp_path, tmp_path / "packet.json", {"offline_repair": pin}
        ) == {"verified": True}
        assert len(calls) == 1
    capsule = dict(schema=overlay.SCHEMA + "-unknown")
    pin = overlay.digest(capsule)
    folder = tmp_path / "repairs" / pin
    folder.mkdir()
    (folder / "repair.json").write_text(overlay.canonical(capsule))
    with pytest.raises(ValueError):
        repair.verify_packet(
            tmp_path, tmp_path, tmp_path / "packet.json", {"offline_repair": pin}
        )


@pytest.mark.parametrize(
    "relative", ["../outside.json", "/tmp/outside.json", "link.json"]
)
def test_paths_remain_inside_original_archive(tmp_path, relative):
    tmp_path = tmp_path.resolve()
    (tmp_path / "actual.json").write_text("{}")
    (tmp_path / "link.json").symlink_to(tmp_path / "actual.json")
    with pytest.raises((ValueError, FileNotFoundError)):
        overlay.checked(tmp_path, relative)


def test_release_changes_only_new_modules_and_router():
    parent = RELEASE.parent / builder.PARENT
    manifest = json.loads((parent / "manifest.json").read_text())
    content = {
        name: (parent / "site" / name).read_bytes() for name in manifest["files"]
    }
    modules = {name: (RELEASE / "site" / name).read_bytes() for name in builder.MODULES}
    changed = builder.transform(content, modules)
    assert {name for name in content if content[name] != changed[name]} == {
        builder.ROUTER
    }
    assert set(changed) - set(content) == set(builder.MODULES)
    assert (
        content[builder.PACKAGE + "aps_pressure_suffix_overlay.py"]
        == changed[builder.PACKAGE + "aps_pressure_suffix_overlay.py"]
    )
    with pytest.raises(ValueError):
        builder.transform(changed, modules)


@pytest.mark.parametrize(
    "fault",
    [
        None,
        "proof",
        "revised_fact",
        "candidate_pin",
        "extra_field",
        "compiler",
        "published",
        "candidate_bytes",
        "packet_fields",
    ],
)
def test_capsule_replay_rejects_rehashed_semantic_and_storage_tampering(
    tmp_path, monkeypatch, sample, fault
):
    root = tmp_path.resolve()
    workdir = root / "ner/campaign"
    parent = dict(
        attempts=[dict(candidates_sha256="original", eligible_rows=1)], published=False
    )
    parent_path = (
        workdir / "papers/paper" / ("packet-" + overlay.digest(parent) + ".json")
    )
    parent_path.parent.mkdir(parents=True)
    parent_path.write_text(overlay.canonical(parent))
    compilation = overlay.project(*sample)
    proof, revised = sample[-1], sample[4]
    # Isolate the storage boundary; real original-source derive is exercised by
    # the subsequent guarded staging run, never replaced in production.
    monkeypatch.setattr(
        overlay, "derive", lambda *a: (parent, compilation, proof, revised)
    )
    capsule = overlay.capsule_for(
        parent_path,
        root,
        parent,
        compilation,
        proof,
        revised,
        0,
        "r1",
        {"negative": "retained"},
    )
    capsule = deepcopy(capsule)
    if fault == "proof":
        capsule["semantic_proof"]["scientific_acceptance"] = True
    elif fault == "revised_fact":
        capsule["revised_fact"]["pressure"]["value"] = 34.4
    elif fault == "candidate_pin":
        capsule["candidates_sha256"] = "0" * 64
    elif fault == "extra_field":
        capsule["new_permission"] = True
    elif fault == "compiler":
        capsule["compiler"]["core_tc.py"] = "0" * 64
    elif fault == "published":
        capsule["published"] = True
    pin = overlay.digest(capsule)
    folder = workdir / "repairs" / pin
    folder.mkdir(parents=True)
    (folder / "repair.json").write_text(overlay.canonical(capsule))
    stored = deepcopy(compilation)
    if fault == "candidate_bytes":
        stored["records"][0]["source_result_sha256"] = "0" * 64
    (folder / "candidates-0.json").write_text(overlay.canonical(stored))
    packet = overlay.packet_for(parent, pin, compilation, 0)
    if fault == "packet_fields":
        packet["published"] = True
    path = parent_path.parent / ("packet-" + overlay.digest(packet) + ".json")
    path.write_text(overlay.canonical(packet))
    if fault is None:
        assert overlay.verify_packet(root, workdir, path, packet)[0][1] == compilation
    else:
        with pytest.raises(ValueError):
            overlay.verify_packet(root, workdir, path, packet)
