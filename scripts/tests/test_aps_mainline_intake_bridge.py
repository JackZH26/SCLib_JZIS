"""Synthetic pending projection and transport contracts, without live SQL."""

import base64
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys

import pytest

SITE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SITE / x) for x in ("scripts", "api", "ingestion")]
import aps_ner_native_transport as transport  # noqa:E402
import materials_aps_mainline_intake_bridge as bridge  # noqa:E402
import materials_aps_mainline_source_capsule as mainline  # noqa:E402
import materials_aps_source_capsule as capsule  # noqa:E402
import materials_aps_source_sections as sections  # noqa:E402
import materials_aps_ner_projection as projection  # noqa:E402
from test_materials_aps_ner_canonical import native as native  # noqa:E402,F401

MANIFEST = base64.b64decode(
    (
        Path(__file__).with_name("fixtures")
        / "aps-mainline-fresh-source-code-manifest.b64"
    )
    .read_bytes()
    .strip(),
    validate=True,
)


@pytest.fixture
def bound(native):
    verified, bindings, kinds = deepcopy(native)
    row = verified["rows"][0]["native"]
    text = "MgB2 has an onset Tc of 37 K. Magnetization was measured on a bulk sample."
    anchors = {}
    for span in row["evidence"].values():
        updated = dict(span, locator="/article[1]/body[1]/sec[1]/p[1]")
        anchors[mainline.digest(updated)] = updated
    quantity_spans = {
        (e["block_id"], e["start_char"], e["end_char"], e["quote"])
        for e in row["graph"]["results"][0]["evidence"]
        if e["field"].startswith("/quantity")
    }
    primary_key = next(
        key
        for key, span in anchors.items()
        if (span["block_id"], span["start_char"], span["end_char"], span["quote"])
        in quantity_spans
        and "37K" in "".join(c for c in span["quote"] if not c.isspace())
    )
    primary = anchors[primary_key]
    caption = "Caption identifying the same sample; no numerical transition is stated."
    support = dict(
        block_id="caption",
        locator="/article[1]/body[1]/fig[1]/caption[1]/p[1]",
        block_sha256=hashlib.sha256(caption.encode()).hexdigest(),
        start_char=0,
        end_char=len(caption),
        quote=caption,
    )
    support_key = mainline.digest(support)
    row["evidence"] = anchors | {support_key: support}
    row["graph"]["results"][0]["evidence"].append(
        {k: support[k] for k in ("block_id", "start_char", "end_char", "quote")}
        | {"field": "/quantity"}
    )
    blocks = [
        dict(
            id=primary["block_id"],
            locator=primary["locator"],
            sha256=primary["block_sha256"],
            text=text,
        ),
        dict(
            id="caption",
            locator=support["locator"],
            sha256=support["block_sha256"],
            text=caption,
        ),
    ]
    assessed = sections.assess(row, blocks, [primary_key])
    stage = dict(
        verified["staging"],
        schema="aps-private-canonical-staging/1",
        access="restricted",
        canonical_database_committed=False,
        published=False,
        rows=[row],
    )
    staging_raw = mainline.encoded(stage)
    verified.update(
        staging=stage,
        staging_sha256=mainline.digest(stage),
        staging_bytes_sha256=mainline.sha(staging_raw),
    )
    key = row["assertion_key"]
    bindings["samples"][key]["graph_sha256"] = mainline.digest(row["graph"])
    plan = dict(
        source=dict(
            doi=row["doi"],
            staging_sha256=verified["staging_sha256"],
            original_capture_id=row["capture_id"],
            bag_sha256=row["bag_sha256"],
        ),
        source_sample_assignments=[
            dict(assertion_key=key, graph_sha256=mainline.digest(row["graph"]))
        ],
    )
    context = dict(
        schema="aps-mainline-fresh-source-context/1",
        doi=row["doi"],
        approved_source_capsule=False,
        published=False,
        source_completion_ref=dict(
            path="synthetic/source-complete.json", sha256="a" * 64
        ),
        coverage_completion_ref=dict(
            path="synthetic/coverage-complete.json", sha256="b" * 64
        ),
        query_ref=dict(path="synthetic/preparation.json", sha256="c" * 64),
        primary_quantity_anchors_by_review_row={row["review_row_id"]: [primary_key]},
    )
    now = datetime.now(timezone.utc)
    inventory = mainline.code_inventory(json.loads(MANIFEST))
    proof = dict(
        schema="aps-mainline-fresh-source-verification/1",
        code_manifest_sha256=mainline.PROTOCOL,
        context_ref=dict(
            path="reports/mainline-fresh-source-contexts/"
            + mainline.digest(context)
            + ".json",
            sha256=mainline.digest(context),
        ),
        source_completion_ref=context["source_completion_ref"],
        scope_sha256="d" * 64,
        source_started_at=(now - timedelta(seconds=10)).isoformat(),
        source_completed_at=now.isoformat(),
        fresh_source_verification=True,
        production_queue_and_ledger_unchanged=True,
        approved_mainline_source_capsule=False,
        scientific_acceptance=False,
        independent_expert_gold=False,
        full_paper_recall_measured=False,
        published=False,
        provider_calls=0,
        source_http_requests=0,
        database_writes=0,
        verified_staging=verified,
        imported_source_files={
            name: inventory[name] for name in mainline.REQUIRED_IMPORTS
        },
        full_accounting_replay=dict(
            dispatch_authorized=False,
            production_queue_and_ledger_unchanged=True,
            current_ledger_sha256="e" * 64,
            current_queue_sha256="f" * 64,
            full_native_history=dict(
                paid_history_dedup_complete=True,
                new_dispatch_permitted=False,
                ledger_sha256="e" * 64,
            ),
        ),
        source_kind_assessments={key: assessed},
        original_anchor_blocks={key: blocks},
        source_kinds=kinds,
    )
    value = mainline.build(
        mainline.encoded(proof), mainline.encoded(context), MANIFEST, staging_raw, plan
    )
    return value, plan, proof, context, now, bindings, kinds, primary_key, support_key


def validate(bound):
    value, plan, _, _, now, *_ = bound
    return capsule.validate(value, mainline.digest(value), plan, now)


def test_explicit_schema_dispatch_retains_full_stable_binding_and_private_actual_audit(
    bound,
):
    original = deepcopy(bound)
    verified = validate(bound)
    stable = verified["mainline_source_binding"]
    assert stable["schema"] == bridge.BINDING_VERSION
    audit = verified["mainline_source_verification_receipt"]
    assert stable["protocol_code_manifest_sha256"] == mainline.PROTOCOL
    assert audit["stable_source_binding_sha256"] == mainline.digest(stable)
    assert audit["source_verification_sha256"] == mainline.digest(bound[2])
    assert stable["source_kind_assessments"] == bound[2]["source_kind_assessments"]
    assert audit["scientific_acceptance"] is audit["public_release_authorized"] is False
    verified["mainline_source_binding"]["context_ref"]["sha256"] = "changed"
    assert bound == original


def test_quantity_occurrence_uses_only_selected_primary_but_caption_and_all_fields_survive(
    bound,
):
    verified = validate(bound)
    plan = projection.prepare_rows(verified, bound[5], bound[6])
    assert len(plan["source_registry"]["claim_source_occurrences"]) == 1
    locators = [x["locator"] for x in plan["rows"]["event_evidence"]]
    support = [x for x in locators if x["original_anchor_sha256"] == bound[8]]
    assert support and all(
        x["xml_section"] == "figure_caption"
        and x["quantity_evidence_role"] == "supporting"
        for x in support
    )
    assert {x["original_anchor_sha256"] for x in locators} == set(
        verified["rows"][0]["native"]["evidence"]
    )
    claim = plan["rows"]["material_claims"][0]
    assert claim["source_kind"] == "prose" and claim["validity_status"] == "pending"
    origin = claim["extraction_metadata"]["aps_native_origin"]
    assert origin["original_evidence"] == verified["rows"][0]["native"]["evidence"]
    assert origin["mainline_source_binding"]["quantity_source_assessment"][
        "primary_quantity_anchors"
    ] == [bound[7]]
    assert origin["independent_measurement_count"] is None and not plan["published"]


def test_new_fresh_time_and_accounting_witness_do_not_change_canonical_row_identities(
    bound,
):
    first = validate(bound)
    value, plan, proof, context, now, *_ = deepcopy(bound)
    later = now + timedelta(seconds=30)
    proof["source_started_at"] = (later - timedelta(seconds=10)).isoformat()
    proof["source_completed_at"] = later.isoformat()
    proof["full_accounting_replay"]["current_queue_sha256"] = "1" * 64
    second_cap = mainline.build(
        mainline.encoded(proof),
        mainline.encoded(context),
        MANIFEST,
        base64.b64decode(value["staging_bytes_base64"]),
        plan,
    )
    second = capsule.validate(second_cap, mainline.digest(second_cap), plan, later)
    assert (
        first["mainline_source_verification_receipt"]
        != second["mainline_source_verification_receipt"]
    )
    assert first["mainline_source_binding"] == second["mainline_source_binding"]
    assert projection.prepare_rows(
        first, bound[5], bound[6]
    ) == projection.prepare_rows(second, bound[5], bound[6])


@pytest.mark.parametrize(
    "change",
    [
        "kind",
        "native",
        "support",
        "missing_primary",
        "caption_primary",
        "capture",
        "protocol",
        "missing_binding",
    ],
)
def test_projection_rejects_changed_or_downgraded_trusted_bindings(bound, change):
    verified = validate(bound)
    row = verified["rows"][0]["native"]
    k = row["assertion_key"]
    stable = verified["mainline_source_binding"]
    assessed = stable["source_kind_assessments"][k]
    kinds = deepcopy(bound[6])
    if change == "kind":
        kinds[k] = "table"
    elif change == "native":
        row["graph"]["results"][0]["quantity"]["value"] = 38
    elif change == "support":
        assessed["complete_anchor_sections"].pop(bound[8])
    elif change == "missing_primary":
        assessed["primary_quantity_anchors"] = []
    elif change == "caption_primary":
        assessed["primary_quantity_anchors"] = [bound[8]]
    elif change == "capture":
        stable["source"]["original_capture_id"] = "0" * 64
    elif change == "protocol":
        stable["protocol_code_manifest_sha256"] = "0" * 64
    else:
        verified["mainline_source_binding"] = None
    with pytest.raises((ValueError, KeyError, TypeError)):
        projection.prepare_rows(verified, bound[5], kinds)


def test_legacy_projection_has_no_new_metadata_or_implicit_prose_admission(native):
    plan = projection.prepare_rows(*native)
    assert (
        "mainline_source_binding"
        not in plan["rows"]["material_claims"][0]["extraction_metadata"][
            "aps_native_origin"
        ]
    )
    assert all(
        "xml_section" not in row["locator"] for row in plan["rows"]["event_evidence"]
    )
    assert all(pin != mainline.PROTOCOL for pin in capsule.RELEASE_WORKERS)
    assert (
        "de97638916678753c49a307060d123014d51e14fb5b73357ad6171d415950f58"
        not in capsule.RELEASE_WORKERS
    )


def test_mainline_transport_always_requests_a_fresh_child_instead_of_making_prose_flags(
    bound, tmp_path, monkeypatch
):
    calls = []

    def unavailable(*args):
        calls.append(args)
        raise RuntimeError("Synthetic child refusal")

    monkeypatch.setattr(mainline, "prepare", unavailable)
    with pytest.raises(RuntimeError, match="Synthetic child refusal"):
        transport.source_capsule_for_plan(tmp_path, bound[1], "a" * 64)
    assert calls == [(tmp_path, bound[1], "a" * 64)]
    assert {
        "materials_aps_mainline_source_capsule.py",
        "materials_aps_mainline_intake_bridge.py",
        "materials_aps_source_sections.py",
    } <= set(transport.SCRIPTS)


@pytest.mark.parametrize(
    "which", ["context_only", "plan_only", "context_invalid", "plan_invalid"]
)
def test_mainline_dispatch_requires_paired_explicit_plan_before_any_bundle_or_network(
    which, monkeypatch
):
    def forbidden(*args):
        pytest.fail("Incomplete explicit mainline scope cannot dispatch")

    monkeypatch.setattr(transport, "bundle", forbidden)
    kwargs = (
        {"mainline_context_sha256": "a" * 64}
        if which == "context_only"
        else {"catalogue_plan_sha256": "b" * 64}
    )
    if which == "context_invalid":
        kwargs = dict(mainline_context_sha256="../bad", catalogue_plan_sha256="b" * 64)
    elif which == "plan_invalid":
        kwargs = dict(mainline_context_sha256="a" * 64, catalogue_plan_sha256="../bad")
    with pytest.raises(ValueError, match="mainline_context_and_explicit_plan_required"):
        transport.worker("verify", **kwargs)


@pytest.mark.parametrize("change", [None, "path", "content", "public"])
def test_explicit_plan_is_pinned_without_overwriting_or_reusing_the_old_current_pointer(
    tmp_path, monkeypatch, change
):
    (tmp_path / "reports").mkdir()
    (tmp_path / "state/campaign").mkdir(parents=True)
    pointer = tmp_path / "state/campaign/catalogue-registration-plan-current.json"
    pointer.write_text('"original pointer"')
    value = dict(
        schema="aps-catalogue-registration-plan/1",
        scientific_acceptance=False,
        published=False,
    )
    pin = mainline.digest(value)
    path = tmp_path / "reports" / ("aps-catalogue-registration-plan-" + pin + ".json")
    path.write_bytes(mainline.encoded(value))

    def forbidden(*args):
        pytest.fail("Explicit plan cannot reuse the current pointer")

    monkeypatch.setattr(transport, "load_plan", forbidden)
    if change == "path":
        pin = "../bad"
    elif change == "content":
        path.write_text("{}")
    elif change == "public":
        value["published"] = True
        pin = mainline.digest(value)
        path = (
            tmp_path / "reports" / ("aps-catalogue-registration-plan-" + pin + ".json")
        )
        path.write_bytes(mainline.encoded(value))
    if change:
        with pytest.raises((ValueError, KeyError)):
            transport.selected_plan(tmp_path, pin)
    else:
        ref, actual = transport.selected_plan(tmp_path, pin)
        assert actual == value and ref["report_sha256"] == pin
    assert pointer.read_text() == '"original pointer"'
