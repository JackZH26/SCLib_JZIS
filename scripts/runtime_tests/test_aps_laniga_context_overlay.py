"""A source extension must preserve both paid windows and the retired history."""

from copy import deepcopy
from hashlib import sha256
import importlib.util
from pathlib import Path
import sys

import pytest

from ingestion.materials_ner.contract import digest, canonical

SITE = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


overlay = load(
    "ingestion.materials_ner._laniga_overlay_test",
    SITE / "ingestion/ingestion/materials_ner/aps_laniga_context_overlay.py",
)
release = load(
    "laniga_release_test", SITE / "scripts/aps_ner_prepare_laniga_context_release.py"
)


def fixture():
    texts = [
        "Separate upper critical field definition.",
        "A phase diagram at high pressure.",
        "The high-pressure phase diagram. TC is defined as the temperature where resistance drops to 90% of the normal-state value.",
    ]
    blocks = [
        dict(id=k, text=t, sha256=sha256(t.encode()).hexdigest(), locator="/p")
        for k, t in zip(overlay.BLOCKS, texts)
    ]
    bundle = dict(blocks=blocks)
    scope = dict(
        passages=[
            dict(block_id=b["id"], start_char=0, end_char=len(b["text"]))
            for b in blocks
        ]
    )
    core = dict(
        criterion=dict(criterion="unspecified", criterion_raw=None, parameters=[]),
        tc=dict(value=1.98, approximate=True),
        pressure=dict(regime="explicit_ambient"),
    )
    case = dict(
        row_id=overlay.ROW,
        doi=overlay.DOI,
        core_to_verify=core,
        anchors={"anchor": {}},
        original_context=[],
    )
    parent = dict(
        doi=overlay.DOI,
        batch_id="batch",
        capture_id="capture",
        bundle_sha256=digest(bundle),
        member=dict(sha256="xml"),
        total_windows=2,
        attempts=[dict(job_id="paid0"), dict(job_id="paid1")],
    )
    originals = [
        dict(
            records=[
                dict(result_id=r, source_result_sha256=r + "fact", graph=dict(value=r))
                for r in ("r1", "r2")
            ]
        ),
        dict(records=[], no_target_reason="Retain the paid negative window."),
    ]
    candidate = originals[0]["records"][0]
    row = dict(
        row_id=overlay.ROW,
        doi=overlay.DOI,
        result_id="r1",
        window=0,
        candidate_sha256=digest(candidate),
        packet_sha256=digest(parent),
        capture_id="capture",
        bundle_sha256=digest(bundle),
        member_sha256="xml",
        source_result_sha256=candidate["source_result_sha256"],
        core=core,
        evidence=case["anchors"],
    )
    sheet = dict(
        batch_id="batch",
        review_context_policy="aps-source-review-context/4",
        rows=[row],
    )
    source = dict(batch_id="batch", sheet_sha256=digest(sheet), cases=[case])
    part = dict(
        state="retired",
        row_ids=["other", overlay.ROW],
        retirement_sha256="retired",
        binding_failures=[dict(row_id="other", unknown_evidence_ids=["foreign"])],
        unaccepted_original_records=[
            dict(row_id="other", verdict="incorrect", checked_evidence_ids=["foreign"]),
            dict(row_id=overlay.ROW, verdict="correct"),
        ],
    )
    inventory = dict(
        batch_id="batch",
        sheet_sha256=digest(sheet),
        source_input_sha256=digest(source),
        chunks=[part],
    )
    return parent, originals, sheet, source, inventory, bundle, scope


def proof_fixture():
    parent, originals, sheet, source, inventory, bundle, scope = fixture()
    history = overlay.validate_history(parent, originals, sheet, source, inventory)
    proposed, view = overlay.extend(source["cases"][0], bundle, scope)
    proof = dict(
        schema=overlay.PROOF,
        parent_candidate_sha256=digest(originals[0]["records"][0]),
        original_fact_sha256="r1fact",
        history=history,
        view_proof=view,
        source_scope_question=overlay.QUESTION,
        context_blocks=bundle["blocks"],
        new_source_review_required=True,
        historical_verdict_reused_as_new=False,
        scientific_acceptance=False,
    )
    changed = overlay.overlay_compilations(originals, proof)
    record = deepcopy(sheet["rows"][0])
    record.update(candidate_sha256=digest(changed[0]["records"][0]), row_id="new-row")
    return parent, originals, changed, record, proof, bundle, proposed


def test_dual_window_replay_and_scope_question_do_not_change_scientific_fields():
    parent, originals, changed, record, proof, bundle, proposed = proof_fixture()
    before = deepcopy((parent, originals, changed))
    overlay.attach_row(changed[0]["records"][0], record, {"offline_repair": "proof"}, 4)
    case = {**deepcopy(proof["history"]["case"]), "row_id": record["row_id"]}
    actual = overlay.attach_context(
        case, record, bundle["blocks"], "aps-source-review-context/4"
    )
    assert {**actual, "row_id": overlay.ROW} == proposed
    assert (
        actual["core_to_verify"] == case["core_to_verify"]
        and actual["anchors"] == case["anchors"]
    )
    assert (
        changed[1] == originals[1]
        and changed[0]["records"][1] == originals[0]["records"][1]
    )
    assert (parent, originals, changed) == before
    assert proof["history"]["original_part"]["unaccepted_original_records"][0][
        "checked_evidence_ids"
    ] == ["foreign"]
    assert proof["history"]["prior_verified_verdict"] is None
    assert not proof["history"]["prior_verdict_reusable"]


@pytest.mark.parametrize(
    "kind",
    [
        "drop_window",
        "drop_negative",
        "foreign_candidate",
        "wrong_packet",
        "wrong_fact",
        "promote_retired",
        "erase_failure",
        "erase_other_row",
    ],
)
def test_history_and_negative_window_cannot_be_discarded(kind):
    parent, originals, sheet, source, inventory, _, _ = fixture()
    if kind == "drop_window":
        originals.pop()
    elif kind == "drop_negative":
        originals[1]["records"] = [{"result_id": "new"}]
    elif kind == "foreign_candidate":
        sheet["rows"][0]["candidate_sha256"] = "foreign"
    elif kind == "wrong_packet":
        sheet["rows"][0]["packet_sha256"] = "foreign"
    elif kind == "wrong_fact":
        sheet["rows"][0]["source_result_sha256"] = "foreign"
    elif kind == "promote_retired":
        inventory["chunks"][0]["verified_records"] = [{"verdict": "correct"}]
    elif kind == "erase_failure":
        inventory["chunks"][0]["binding_failures"] = []
    else:
        inventory["chunks"][0]["unaccepted_original_records"].pop(0)
    source["sheet_sha256"] = inventory["sheet_sha256"] = digest(sheet)
    inventory["source_input_sha256"] = digest(source)
    with pytest.raises(ValueError, match="aps_laniga_overlay_"):
        overlay.validate_history(parent, originals, sheet, source, inventory)


@pytest.mark.parametrize(
    "kind",
    [
        "legacy_context",
        "changed_tc",
        "changed_anchor",
        "foreign_source",
        "missing_source",
        "changed_question",
        "promote_verdict",
        "same_row",
    ],
)
def test_review_route_requires_the_verified_case_and_exact_source(kind):
    _, _, changed, row, proof, bundle, _ = proof_fixture()
    overlay.attach_row(changed[0]["records"][0], row, {"offline_repair": "pin"}, 4)
    case = {**deepcopy(proof["history"]["case"]), "row_id": row["row_id"]}
    policy = "aps-source-review-context/4"
    if kind == "legacy_context":
        policy = "aps-source-review-context/3"
    elif kind == "changed_tc":
        case["core_to_verify"]["tc"]["value"] = 3.2
    elif kind == "changed_anchor":
        case["anchors"]["foreign"] = {}
    elif kind == "foreign_source":
        bundle["blocks"][0] = {**bundle["blocks"][0], "text": "other"}
    elif kind == "missing_source":
        row[overlay.FIELD]["context_blocks"].pop()
    elif kind == "changed_question":
        row[overlay.FIELD]["source_scope_question"] = "Treat as correct."
    elif kind == "promote_verdict":
        row[overlay.FIELD]["history"]["prior_verified_verdict"] = {"verdict": "correct"}
    else:
        case["row_id"] = row["row_id"] = overlay.ROW
    with pytest.raises(ValueError, match="aps_laniga_overlay_"):
        overlay.attach_context(case, row, bundle["blocks"], policy)


@pytest.mark.parametrize(
    "kind",
    [
        "scope_cut",
        "source_changed",
        "criterion_transplant",
        "criterion_parameter",
        "not_ambient",
    ],
)
def test_context_extension_does_not_infer_a_measurement_definition(kind):
    *_, source, inventory, bundle, scope = fixture()
    case = source["cases"][0]
    if kind == "scope_cut":
        scope["passages"][0]["end_char"] -= 1
    elif kind == "source_changed":
        bundle["blocks"][0]["text"] += " altered"
    elif kind == "criterion_transplant":
        case["core_to_verify"]["criterion"]["criterion_raw"] = "90%"
    elif kind == "criterion_parameter":
        case["core_to_verify"]["criterion"]["parameters"] = [{"value": 90}]
    else:
        case["core_to_verify"]["pressure"]["regime"] = "unspecified"
    with pytest.raises(ValueError, match="aps_laniga_overlay_"):
        overlay.extend(case, bundle, scope)


def test_new_router_preserves_pressure_path_and_global_parser():
    content = {
        release.ROUTER: b"def verify():\n    capsule = read_object(folder/'repair.json')\n    if capsule.get('schema') == 'aps-relative-pressure-review-overlay-capsule/1':\n        return pressure()\n",
        release.PACKAGE
        + "aps_review.py": b"def read():\n    if True:\n        if True:\n            if True:\n                if row.get('relative_pressure_review_overlay'):\n                    pressure()\ndef audit():\n    figure_evidence=None\n",
        release.PACKAGE + "quantities.py": b"VALUE = 42\n",
    }
    changed = release.transform(content, {release.MODULES[0]: b"VALUE = 1\n"})
    assert (
        changed[release.PACKAGE + "quantities.py"]
        == content[release.PACKAGE + "quantities.py"]
    )
    assert b"aps-relative-pressure-review-overlay-capsule/1" in changed[release.ROUTER]
    assert (
        b"cases[index] = attach_context" in changed[release.PACKAGE + "aps_review.py"]
    )
    with pytest.raises(ValueError):
        release.transform(changed, {release.MODULES[0]: b"VALUE = 2\n"})


@pytest.mark.parametrize(
    "kind", ["window_count", "packet_attempt", "candidate_graph", "capsule_proof"]
)
def test_rehashed_capsule_still_requires_complete_rederivation(
    tmp_path, monkeypatch, kind
):
    root = tmp_path
    workdir = root / "ner/campaign"
    folder = workdir / "papers/paper"
    folder.mkdir(parents=True)
    parent, _, changed, _, proof, _, _ = proof_fixture()
    parent_path = folder / ("packet-" + digest(parent) + ".json")
    parent_path.write_text(canonical(parent))
    basis = {"report_path": "history", "report_sha256": "pin"}
    monkeypatch.setattr(overlay, "compiler_identity", lambda: {"module": "pin"})
    monkeypatch.setattr(overlay, "derive", lambda *a: (parent, changed, proof))
    capsule = overlay.capsule_for(root, parent_path, parent, changed, proof, basis)
    if kind == "capsule_proof":
        capsule["proof"] = {**proof, "scientific_acceptance": True}
    pin = digest(capsule)
    repair_folder = workdir / "repairs" / pin
    repair_folder.mkdir(parents=True)
    (repair_folder / "repair.json").write_text(canonical(capsule))
    for i, c in enumerate(changed):
        copy = deepcopy(c)
        if kind == "candidate_graph" and i == 0:
            copy["records"][0]["graph"]["value"] = "forged"
        (repair_folder / f"candidates-{i}.json").write_text(canonical(copy))
    packet = overlay.packet_for(parent, pin, changed)
    if kind == "window_count":
        packet["attempts"].pop()
        packet["total_windows"] = 1
    elif kind == "packet_attempt":
        packet["attempts"][1]["job_id"] = "different-paid-job"
    path = folder / ("packet-" + digest(packet) + ".json")
    path.write_text(canonical(packet))
    with pytest.raises(ValueError, match="aps_laniga_overlay_"):
        overlay.verify_packet(root, workdir, path, packet)
