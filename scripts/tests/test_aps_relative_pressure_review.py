"""Review projection must not invent uncertainty or reuse a changed case."""

from copy import deepcopy
from hashlib import sha256
import importlib.util
from pathlib import Path

import pytest

from ingestion.materials_ner.contract import digest

SITE = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "ingestion.materials_ner._relative_pressure_review_test",
    SITE / "ingestion/ingestion/materials_ner/aps_relative_pressure_review.py",
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def fixture(relation="exact"):
    quantity = dict(
        status="reported",
        raw="58.9 GPa",
        relation="exact",
        value=58.9,
        lower=None,
        upper=None,
        unit="GPa",
        approximate=False,
        uncertainty=None,
    )
    if relation == "gt":
        quantity.update(raw="above 25.6 GPa", relation="gt", value=None, lower=25.6)
    tc = {
        **quantity,
        "raw": "2.5 K",
        "relation": "exact",
        "value": 2.5,
        "lower": None,
        "unit": "K",
    }
    block = dict(
        id="main:b1",
        text=module.LITERAL,
        locator="/p[1]",
        sha256=sha256(module.LITERAL.encode()).hexdigest(),
    )
    ev = dict(
        block_id=block["id"],
        start_char=0,
        end_char=len(module.LITERAL),
        quote=module.LITERAL,
        field="/pressure",
    )
    pressure = dict(
        availability="reported",
        condition_id="pressure",
        regime="nonambient",
        basis_raw=quantity["raw"],
    )
    condition = dict(
        id="pressure", kind="pressure", role="measurement", quantity=quantity
    )
    graph = dict(
        work_id="aps:10.0000/test",
        limitations=[module.LIMITATION],
        samples=[
            dict(
                formula_raw="Ta2PdS6",
                label="sample",
                target_kind="bulk",
                substrate_raw=None,
                evidence=[ev],
            )
        ],
        results=[
            dict(
                quantity=tc,
                origin="observed",
                evidence=[ev],
                definition=dict(criterion="zero_resistance", criterion_raw="Tczero"),
            )
        ],
        states=[dict(pressure=pressure, conditions=[condition], evidence=[ev])],
        protocols=[
            dict(
                method="resistance",
                method_class="resistivity",
                details_raw=quantity["raw"],
                parameters=[],
                evidence=[ev],
            )
        ],
    )
    original = dict(
        origin="measured",
        pressure=quantity,
        tc=tc,
        limitations=[module.LIMITATION],
        evidence=[dict(passage_id="p1", quote=module.LITERAL)],
    )
    bundle = dict(work_id=graph["work_id"], blocks=[block])
    scope = dict(
        passages=[dict(block_id=block["id"], start_char=0, end_char=len(block["text"]))]
    )
    candidate = dict(
        result_id="r2",
        status="eligible_for_source_audit",
        graph=graph,
        source_result_sha256=digest(original),
    )
    anchor = dict(
        block_id=block["id"],
        locator=block["locator"],
        block_sha256=block["sha256"],
        start_char=0,
        end_char=len(block["text"]),
        quote=block["text"],
    )
    row = dict(
        result_id="r2",
        doi="10.0000/test",
        status=candidate["status"],
        window=0,
        capture_id="capture",
        member_path="article.xml",
        member_sha256="xml",
        source_result_sha256=digest(original),
        candidate_sha256=digest(candidate),
        bundle_sha256=digest(bundle),
        core=module._core(graph),
        evidence={digest(anchor): anchor},
    )
    row["row_id"] = digest(
        [row["capture_id"], row["member_sha256"], 0, "r2", digest(candidate)]
    )
    case = dict(
        row_id=row["row_id"],
        doi=row["doi"],
        source_member=row["member_path"],
        member_sha256=row["member_sha256"],
        core_to_verify=deepcopy(row["core"]),
        anchors=deepcopy(row["evidence"]),
        original_context=[deepcopy(block)],
        extraction_field_contract=dict(
            measurement_conditions=dict(validation="original contract")
        ),
    )
    return deepcopy((original, candidate, row, case, bundle, scope))


@pytest.mark.parametrize("relation", ["exact", "gt"])
def test_existing_qualification_is_visible_without_changing_quantities(relation):
    args = fixture(relation)
    before = deepcopy(args)
    proposed, proof = module.propose(*args)
    assert args == before
    q = proposed["core_to_verify"].pop(module.FIELD)
    assert proposed["core_to_verify"] == args[3]["core_to_verify"]
    assert q["relative_percent"] == 5 and not q["absolute_error_assigned"]
    assert not q["tc_error_assigned"] and not q["confidence_level_assigned"]
    assert args[0]["pressure"]["uncertainty"] is None
    assert args[0]["pressure"]["relation"] == relation
    assert proof["audit_case_changed"] and proof["requires_fresh_review"]
    assert proof["proposed_case_sha256"] != proof["original_case_sha256"]
    assert proof["candidate_identity_changed"] is False
    for flag in (
        "prior_verdict_reusable",
        "dispatch_authorized",
        "production_integrated",
        "provider_fact_changed",
        "quantity_changed",
        "source_added",
        "scientific_acceptance",
        "published",
    ):
        assert proof[flag] is False
    assert proposed["anchors"] == args[3]["anchors"]
    assert proposed["original_context"] == args[3]["original_context"]


@pytest.mark.parametrize(
    "index,path,value",
    [
        (0, ("limitations",), []),
        (0, ("origin",), "computed"),
        (0, ("origin",), "cited"),
        (1, ("source_result_sha256",), "foreign"),
        (2, ("candidate_sha256",), "foreign"),
        (2, ("bundle_sha256",), "foreign"),
        (2, ("capture_id",), "foreign"),
        (2, ("window",), 1),
        (3, ("row_id",), "foreign"),
        (3, ("doi",), "10.0000/foreign"),
        (3, ("member_sha256",), "foreign"),
        (3, ("source_member",), "foreign.xml"),
        (3, ("core_to_verify", "tc", "value"), 9.9),
        (3, ("anchors",), {}),
        (3, ("original_context",), []),
        (4, ("work_id",), "aps:foreign"),
        (5, ("passages",), []),
    ],
)
def test_changed_identity_or_source_is_rejected(index, path, value):
    args = fixture()
    item = args[index]
    for key in path[:-1]:
        item = item[key]
    item[path[-1]] = value
    with pytest.raises(ValueError, match="aps_relative_pressure_"):
        module.propose(*args)


def repin(args):
    original, candidate, row, case, bundle, _ = args
    candidate["source_result_sha256"] = row["source_result_sha256"] = digest(original)
    row["candidate_sha256"] = digest(candidate)
    row["bundle_sha256"] = digest(bundle)
    row["row_id"] = digest(
        [
            row["capture_id"],
            row["member_sha256"],
            row["window"],
            row["result_id"],
            digest(candidate),
        ]
    )
    case["row_id"] = row["row_id"]


@pytest.mark.parametrize(
    "kind",
    [
        "computed",
        "cited",
        "missing_fact_limit",
        "missing_graph_limit",
        "duplicate_limit",
        "simulation",
        "absolute_error",
        "different_pressure",
        "missing_provider_anchor",
        "wrong_provider_passage",
        "foreign_source_text",
        "stale_context",
        "partial_paid_scope",
        "already_projected",
    ],
)
def test_repinning_cannot_invent_a_qualification(kind):
    args = fixture()
    original, candidate, row, case, bundle, scope = args
    if kind in {"computed", "cited"}:
        original["origin"] = kind
    elif kind == "missing_fact_limit":
        original["limitations"] = []
    elif kind == "missing_graph_limit":
        candidate["graph"]["limitations"] = []
    elif kind == "duplicate_limit":
        original["limitations"].append(module.LIMITATION)
    elif kind == "simulation":
        candidate["graph"]["states"][0]["conditions"][0]["role"] = "simulation"
    elif kind == "absolute_error":
        original["pressure"]["uncertainty"] = dict(minus=2.945, plus=2.945)
    elif kind == "different_pressure":
        original["pressure"] = {**original["pressure"], "value": 60}
    elif kind == "missing_provider_anchor":
        original["evidence"] = []
    elif kind == "wrong_provider_passage":
        original["evidence"][0]["passage_id"] = "p999"
    elif kind == "foreign_source_text":
        bundle["blocks"][0]["text"] = "Different source."
    elif kind == "stale_context":
        case["original_context"][0]["text"] += " altered"
    elif kind == "partial_paid_scope":
        scope["passages"][0]["end_char"] -= 1
    elif kind == "already_projected":
        case["extraction_field_contract"]["measurement_conditions"][module.FIELD] = (
            "old"
        )
    repin(args)
    with pytest.raises(ValueError, match="aps_relative_pressure_"):
        module.propose(*args)
