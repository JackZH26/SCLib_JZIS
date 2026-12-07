"""Incomplete paid history must remain distinct from scientific acceptance."""

from copy import deepcopy
import importlib.util
from pathlib import Path
import sys

import pytest

from ingestion.materials_ner.contract import digest

SITE = Path(__file__).resolve().parents[2]
sys.path.append(str(SITE / "scripts"))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


proposal = load(
    "ingestion.materials_ner.aps_relative_pressure_review",
    SITE / "ingestion/ingestion/materials_ner/aps_relative_pressure_review.py",
)
overlay = load(
    "ingestion.materials_ner._relative_overlay_test",
    SITE / "ingestion/ingestion/materials_ner/aps_relative_pressure_overlay.py",
)
release = load(
    "relative_release_test",
    SITE / "scripts/aps_ner_prepare_relative_pressure_release.py",
)
partition = load(
    "relative_partition_test", SITE / "scripts/aps_ner_partial_case_partition.py"
).partition


def history():
    parent = dict(
        batch_id="batch",
        doi="10.0000/test",
        capture_id="capture",
        bundle_sha256="bundle",
        member=dict(sha256="xml"),
    )
    original = dict(
        records=[
            dict(result_id=r, source_result_sha256=r + "fact") for r in overlay.RESULTS
        ]
    )
    sheet = dict(
        batch_id="batch",
        review_context_policy="aps-source-review-context/4",
        rows=[
            dict(
                row_id=c["result_id"],
                doi=parent["doi"],
                result_id=c["result_id"],
                window=0,
                packet_sha256=digest(parent),
                candidate_sha256=digest(c),
                capture_id="capture",
                bundle_sha256="bundle",
                member_sha256="xml",
                source_result_sha256=c["source_result_sha256"],
            )
            for c in original["records"]
        ],
    )
    source = dict(
        batch_id="batch",
        sheet_sha256=digest(sheet),
        cases=[dict(row_id=r) for r in overlay.RESULTS],
    )
    chunks = []
    for rid, verdict in overlay.RESULTS.items():
        chunk = dict(row_ids=[rid], job_id=rid + "job")
        if verdict:
            chunk.update(
                state="verified",
                verified_records=[
                    dict(
                        row_id=rid,
                        verdict=verdict,
                        source_checked=True,
                        disposition="accepted"
                        if verdict == "correct"
                        else "quarantined",
                    )
                ],
            )
        else:
            chunk.update(
                state="retired",
                retirement_sha256="retirement",
                binding_failures=["foreign-anchor"],
                unaccepted_original_records=[
                    dict(
                        row_id=rid,
                        verdict="incorrect",
                        checked_evidence_ids=["foreign"],
                    )
                ],
            )
        chunks.append(chunk)
    inventory = dict(
        batch_id="batch",
        sheet_sha256=digest(sheet),
        source_input_sha256=digest(source),
        chunks=chunks,
    )
    return parent, original, sheet, source, inventory


def test_history_preserves_correct_negative_and_retired_without_acceptance():
    args = history()
    before = deepcopy(args)
    value = overlay.validate_history(*args)
    assert args == before
    assert value["r1"]["prior_verified_verdict"]["verdict"] == "correct"
    assert value["r2"]["prior_verified_verdict"]["verdict"] == "incorrect"
    assert value["r4"]["prior_verified_verdict"] is None
    assert value["r4"]["original_part"]["unaccepted_original_records"][0][
        "checked_evidence_ids"
    ] == ["foreign"]
    assert not any(h["prior_verdict_reusable"] for h in value.values())


@pytest.mark.parametrize(
    "field,value",
    [
        ("window", 1),
        ("candidate_sha256", "foreign"),
        ("packet_sha256", "foreign"),
        ("capture_id", "foreign"),
        ("bundle_sha256", "foreign"),
        ("member_sha256", "foreign"),
        ("source_result_sha256", "foreign"),
    ],
)
def test_rehashed_history_cannot_bind_another_candidate(field, value):
    parent, original, sheet, source, inventory = history()
    sheet["rows"][0][field] = value
    source["sheet_sha256"] = inventory["sheet_sha256"] = digest(sheet)
    inventory["source_input_sha256"] = digest(source)
    with pytest.raises(ValueError, match="candidate_history_changed"):
        overlay.validate_history(parent, original, sheet, source, inventory)


@pytest.mark.parametrize(
    "kind",
    [
        "promote_retired",
        "erase_foreign",
        "erase_retirement",
        "change_correct",
        "change_negative",
    ],
)
def test_historical_outcomes_cannot_be_relabelled(kind):
    args = history()
    chunks = args[-1]["chunks"]
    if kind == "promote_retired":
        chunks[3]["verified_records"] = [dict(row_id="r4", verdict="correct")]
    elif kind == "erase_foreign":
        chunks[3]["binding_failures"] = []
    elif kind == "erase_retirement":
        chunks[3]["retirement_sha256"] = None
    elif kind == "change_correct":
        chunks[0]["verified_records"][0]["verdict"] = "incorrect"
    else:
        chunks[1]["verified_records"][0]["verdict"] = "correct"
    with pytest.raises(ValueError, match="aps_relative_overlay_"):
        overlay.validate_history(*args)


def partition_fixture():
    old = dict(
        batch_id="batch",
        cases=[
            dict(row_id=r, core_to_verify=dict(value=i))
            for i, r in enumerate(("good", "unknown", "changed", "retired", "new"))
        ],
    )
    new = deepcopy(old)
    new["cases"][2] = dict(
        row_id="replacement", core_to_verify=dict(value=2, qualifier="5%")
    )
    chunks = []
    for rid, state, verdict in [
        ("good", "verified", "correct"),
        ("unknown", "verified", "indeterminate"),
        ("changed", "retired", None),
        ("retired", "retired", None),
        ("new", "unattempted", None),
    ]:
        c = dict(row_ids=[rid], state=state)
        if verdict:
            c["verified_records"] = [
                dict(
                    row_id=rid,
                    verdict=verdict,
                    source_checked=True,
                    disposition="accepted" if verdict == "correct" else "quarantined",
                )
            ]
        if state == "retired":
            c["unaccepted_original_records"] = [dict(row_id=rid, verdict="correct")]
        chunks.append(c)
    inventory = dict(batch_id="batch", source_input_sha256=digest(old), chunks=chunks)
    return old, new, inventory, {"changed": "replacement"}


def test_retired_unchanged_case_is_blocked_not_reused_or_unattempted():
    args = partition_fixture()
    before = deepcopy(args)
    plan = partition(*args)
    assert args == before
    assert [x["aggregate_verdict"] for x in plan["reused_verified_cases"]] == [
        "correct",
        "indeterminate",
    ]
    assert [x["row_id"] for x in plan["blocked_paid_cases"]] == ["retired"]
    assert [x["row_id"] for x in plan["never_attempted_cases"]] == ["new"]
    assert [x["row_id"] for x in plan["changed_cases"]] == ["replacement"]
    assert (
        plan["blocked_paid_cases"][0]["original_parts"][0][
            "unaccepted_original_records"
        ][0]["verdict"]
        == "correct"
    )
    assert not plan["blocked_paid_cases"][0]["prior_verdict_accepted"]
    assert plan["denominator"] == 5 and plan["dispatch_authorized"] is False


@pytest.mark.parametrize(
    "kind",
    [
        "row_only",
        "drop_case",
        "unselected_change",
        "duplicate",
        "provider_hold",
        "no_part",
        "bad_verified",
        "source_identity",
    ],
)
def test_partial_partition_fails_closed(kind):
    old, new, inv, mapping = partition_fixture()
    if kind == "row_only":
        new["cases"][2]["core_to_verify"] = deepcopy(old["cases"][2]["core_to_verify"])
    elif kind == "drop_case":
        new["cases"].pop()
    elif kind == "unselected_change":
        new["cases"][0]["core_to_verify"]["value"] = 9
    elif kind == "duplicate":
        new["cases"][0] = deepcopy(new["cases"][1])
    elif kind == "provider_hold":
        inv["chunks"][3]["state"] = "malformed_held"
    elif kind == "no_part":
        inv["chunks"].pop()
    elif kind == "bad_verified":
        inv["chunks"][1]["verified_records"][0]["disposition"] = "accepted"
    else:
        inv["source_input_sha256"] = "foreign"
    with pytest.raises(ValueError, match="aps_partial_partition_"):
        partition(old, new, inv, mapping)


def test_release_patches_only_explicit_capsule_and_review_routes():
    content = {
        release.ROUTER: b"def verify_packet(root, workdir, path, packet):\n    folder = workdir\n    capsule = read_object(folder/'repair.json')\n    return capsule\n",
        release.PACKAGE
        + "aps_review.py": b"def f():\n    for row in []:\n        if True:\n            if True:\n                if row.get('field_scope_qualification'):\n                    pass\n    figure_evidence=None\n",
        "unrelated.py": b"x = 1\n",
    }
    modules = {name: b"x = 1\n" for name in release.MODULES}
    changed = release.transform(content, modules)
    assert changed["unrelated.py"] == content["unrelated.py"]
    assert b"aps-relative-pressure-review-overlay-capsule/1" in changed[release.ROUTER]
    assert (
        b"attach_core(row, record, packet, context_version)"
        in changed[release.PACKAGE + "aps_review.py"]
    )
    assert b"attach_contract(case)" in changed[release.PACKAGE + "aps_review.py"]
    with pytest.raises(ValueError):
        release.transform(changed, modules)


def core_fixture():
    helper = load(
        "relative_fixture_only",
        SITE / "scripts/tests/test_aps_relative_pressure_review.py",
    )
    original, candidate, row, case, bundle, scope = helper.fixture()
    proposed, view_proof = proposal.propose(
        original, candidate, row, case, bundle, scope
    )
    candidate[overlay.FIELD] = dict(
        schema=overlay.PROOF,
        policy=proposal.POLICY,
        parent_candidate_sha256=digest(candidate),
        original_fact_sha256=digest(original),
        view_proof=view_proof,
        qualification=proposed["core_to_verify"][proposal.FIELD],
        new_source_review_required=True,
        historical_verdict_reused_as_new=False,
        scientific_acceptance=False,
    )
    return candidate, row, case, proposed


def test_real_core_and_contract_projection_match_the_offline_proposal():
    candidate, row, case, proposed = core_fixture()
    overlay.attach_core(candidate, row, {"offline_repair": "capsule"}, 4)
    case["core_to_verify"] = row["core"]
    overlay.attach_contract(case)
    assert case == proposed


@pytest.mark.parametrize(
    "kind",
    [
        "wrong_parent",
        "wrong_fact",
        "changed_qualification",
        "accepted",
        "old_reuse",
        "no_capsule",
        "old_context",
        "foreign_anchor",
    ],
)
def test_unverified_projection_routes_reject_changes(kind):
    candidate, row, case, _ = core_fixture()
    proof = candidate[overlay.FIELD]
    packet, context = {"offline_repair": "capsule"}, 4
    if kind == "wrong_parent":
        proof["parent_candidate_sha256"] = "foreign"
    elif kind == "wrong_fact":
        proof["original_fact_sha256"] = "foreign"
    elif kind == "changed_qualification":
        proof["qualification"]["relative_percent"] = 6
    elif kind == "accepted":
        proof["scientific_acceptance"] = True
    elif kind == "old_reuse":
        proof["historical_verdict_reused_as_new"] = True
    elif kind == "no_capsule":
        packet = {}
    elif kind == "old_context":
        context = 3
    elif kind == "foreign_anchor":
        overlay.attach_core(candidate, row, packet, context)
        case["core_to_verify"] = row["core"]
        case["anchors"] = {}
        with pytest.raises(ValueError, match="qualification_anchor_changed"):
            overlay.attach_contract(case)
        return
    with pytest.raises(ValueError, match="unverified_review_projection"):
        overlay.attach_core(candidate, row, packet, context)
