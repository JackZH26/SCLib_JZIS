"""APS export scope, private-evidence boundaries and typed training provenance."""

from copy import deepcopy
import json
from pathlib import Path
import sys

import pytest

SITE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SITE / "api"), str(SITE / "scripts"), str(SITE / "ingestion")]
from services.materials_aps_export import (  # noqa: E402
    project_source,
    strip_private_envelope,
    validate_public_source,
)  # noqa:E402
from services.materials_scope_qualifications import PINNED_METADATA, metadata_digest  # noqa:E402
from materials_ner_tc_training_view import build  # noqa:E402
from test_materials_graphical_evidence import figure as figure  # noqa:E402,F401
from test_materials_aps_ner_canonical import (  # noqa:E402,F401
    isolated as isolated,
    native as native,
    seeded,
    run_case,
)
import materials_ner_tc_export as exporter  # noqa:E402
import materials_aps_ner_canonical as writer  # noqa:E402
import materials_aps_ner_projection as canonical  # noqa:E402


def admission():
    return dict(
        policy="production90/1",
        quality_status="model_source_checked",
        batch_qualified=True,
        per_record_checked=True,
        reviewer_kind="model",
        independent_expert_review=False,
        selection_sha256="a" * 64,
        audit_sha256="b" * 64,
        source_scope="selected_source_assertion",
        complete_paper=False,
    )


@pytest.fixture
def public_figure(figure, monkeypatch):
    row, locator = deepcopy(figure)
    quantity = row["extraction_metadata"]["materials_outcome"]["quantity"]
    quantity.update(
        raw="around 3.8 K (original text extraction)",
        relation="exact",
        lower=None,
        upper=None,
        uncertainty=None,
    )
    scope = row["extraction_metadata"]["figure_scope_qualification"]
    scope["tc_quantity_sha256"] = metadata_digest(quantity)
    policy, kind, _ = PINNED_METADATA["figure_scope_qualification"]
    monkeypatch.setitem(
        PINNED_METADATA,
        "figure_scope_qualification",
        (policy, kind, {metadata_digest(scope)}),
    )
    locator["qualification_sha256"] = metadata_digest(scope)
    row["extraction_metadata"].update(
        production_admission=admission(),
        aps_native_origin=dict(
            limitations=["No zero field or ambient pressure is assigned."],
            original_evidence={"quote": "PRIVATE LICENSED EVIDENCE"},
            cache_path="/Users/private/source.zip",
            api_key="PRIVATE-KEY-SENTINEL",
        ),
    )
    row.update(
        id="fixture-claim",
        work_id="fixture-work",
        sample_id="fixture-sample",
        validity_status="pending",
        paper_status="published",
        publication_status="unknown",
        raw_record={"origin": "observed", "source_role": "primary"},
        value_kelvin=3.8,
        value_lower_kelvin=None,
        value_upper_kelvin=None,
        value_relation="exact",
        tc_definition="unspecified",
        measurement_method="resistivity",
        quantity=deepcopy(quantity),
        compositions=[{"formula_raw": "2H-Ta2S3Se"}],
        conditions={"pressure": {"regime": "unknown"}, "items": []},
        composition_context={"target_kind": "device"},
        pressure_gpa=None,
        pressure_status="not_reported",
        magnetic_field_t=None,
        split_group="fixture-work",
        sample_group="fixture-sample",
        cross_paper_reused_sample_group="unresolved",
        publication_versions=[],
    )
    identity = dict(
        id_scheme="doi", doi="10.1103/5qvz-d3vl", external_id="10.1103/5qvz-d3vl"
    )
    revisions = [
        dict(
            paper_id=row["paper_id"],
            work_id=row["work_id"],
            provider_revision=None,
            version_status="unresolved",
            source_version_public_at=None,
            availability_status="unknown",
        )
    ]
    locators = [locator, {**locator, "image_sha256": "3" * 64}]
    source = project_source({**row, **identity}, locators, revisions)
    private = {k: v for k, v in row.items() if k != "paper_source"}
    public = strip_private_envelope(private, source)
    return row, identity, locators, revisions, public


def test_public_projection_keeps_image_scope_without_original_quoted_text(
    public_figure,
):
    *_, row = public_figure
    text = json.dumps(row)
    assert (
        "PRIVATE" not in text
        and "/Users/" not in text
        and "original_evidence" not in text
    )
    assert row["source_url"] == "https://doi.org/10.1103/5qvz-d3vl"
    assert row["quantity"]["approximate"] is True and row["value_kelvin"] == 3.8
    assert row["publication_versions"] == []
    source = row["source_projection"]
    assert source["source_revision_states"][0]["version_status"] == "unresolved"
    assert {e["image_role"] for e in row["evidence"]} == {"full_page", "detail"}
    assert all("quote" not in e and e["quote_sha256"] is None for e in row["evidence"])
    assert source["source_qualifications"][0]["prior_source_judgments"] == [
        {"generation": "original_text", "verdict": "indeterminate"},
        {"generation": "superseded_zero", "verdict": "incorrect"},
    ]


def test_private_pending_ner_without_public_admission_is_not_exportable(public_figure):
    row, identity, locators, revisions, _ = public_figure
    del row["extraction_metadata"]["production_admission"]
    with pytest.raises(ValueError, match="admission_required"):
        project_source({**row, **identity}, locators, revisions)


@pytest.mark.parametrize(
    "case", ["quantity", "qualification", "detail", "quote", "version"]
)
def test_exported_scope_cannot_silently_change(public_figure, case):
    row = deepcopy(public_figure[-1])
    source = row["source_projection"]
    if case == "quantity":
        row["quantity"]["value"] = 9
    if case == "qualification":
        source["source_qualifications"] = []
    if case == "detail":
        source["evidence"] = source["evidence"][:1]
    if case == "quote":
        source["evidence"][0]["quote"] = "3.8 K"
    if case == "version":
        source["source_versions"] = ["v1"]
    with pytest.raises(ValueError):
        validate_public_source(source, row["quantity"])


def test_training_preserves_qualifications_outside_features_and_does_not_impute_conditions(
    public_figure, tmp_path
):
    row = public_figure[-1]
    source = tmp_path / "source.jsonl"
    source.write_text(json.dumps(row) + "\n")
    manifest = build(source, tmp_path / "training")
    trained = json.loads((tmp_path / "training/TRAINING_ROWS.jsonl").read_text())
    assert manifest["schema"] == "materials-reported-tc-training-view/3"
    assert trained["features"] == dict(
        formula_as_written="2H-Ta2S3Se",
        specimen_form="device",
        pressure_regime="unknown",
    )
    assert (
        trained["target"]["tc_kelvin"] == 3.8
        and trained["target_context"]["approximate"] is True
    )
    assert (
        trained["target_context"]["source_qualifications"]
        == row["source_projection"]["source_qualifications"]
    )
    assert trained["provenance"]["source_projection"] == row["source_projection"]
    assert (
        trained["provenance"]["publication_status"] == "unknown"
        and trained["provenance"]["source_versions"] == []
    )
    assert "original_text" not in json.dumps(trained["features"])


def test_aps_training_cannot_omit_the_entire_source_envelope(public_figure, tmp_path):
    row = deepcopy(public_figure[-1])
    del row["source_projection"]
    path = tmp_path / "source.jsonl"
    path.write_text(json.dumps(row) + "\n")
    with pytest.raises(ValueError, match="public_source_shape"):
        build(path, tmp_path / "training")


@pytest.mark.parametrize(
    "case", ["source_url", "source_kind", "review", "metadata_quantity"]
)
def test_training_rejects_conflicting_repeated_public_scope(
    public_figure, tmp_path, case
):
    row = deepcopy(public_figure[-1])
    if case == "source_url":
        row["source_url"] = "https://doi.org/10.1103/another-paper"
    elif case == "source_kind":
        row["source_kind"] = "prose"
    elif case == "review":
        row["quality"]["independent_expert_review"] = True
    else:
        row["extraction_metadata"]["materials_outcome"]["quantity"]["value"] = 9
    path = tmp_path / "source.jsonl"
    path.write_text(json.dumps(row) + "\n")
    with pytest.raises(ValueError, match="public_row_projection_changed"):
        build(path, tmp_path / "training")


def test_aps_export_cannot_reconcile_the_arxiv_ledger(monkeypatch, tmp_path):
    async def exported(*args, **kwargs):
        return {"rows": 1}, [{"paper_id": "aps:10.1103/fixture"}]

    def forbidden(*args):
        raise AssertionError("APS export reached the arXiv corpus ledger")

    monkeypatch.setattr(exporter, "export", exported)
    monkeypatch.setattr(exporter, "inventory", forbidden)
    with pytest.raises(ValueError, match="require --export-only"):
        exporter.main(
            [
                "--database-url",
                "test-database",
                "--output",
                str(tmp_path),
                "--campaign",
                "arxiv-campaign",
                "--queue-root",
                "arxiv-queue",
            ]
        )


def test_postgres_export_is_readonly_and_does_not_reopen_or_quote_aps_originals(
    isolated, native, monkeypatch, tmp_path
):
    async def scenario(factory):
        async with factory() as db, db.begin():
            verified, request = await seeded(db, native)

            def admitted_fixture(root, req):
                plan = canonical.prepare_rows(
                    verified, req["bindings"], req["source_kinds"]
                )
                # Synthetic admission precedes INSERT. Historical claim metadata
                # remains immutable, including in this disposable database.
                for claim in plan["rows"]["material_claims"]:
                    claim["extraction_metadata"]["production_admission"] = admission()
                return plan

            monkeypatch.setattr(
                writer,
                "prepare",
                admitted_fixture,
            )
            await writer.apply(db, None, request, dry_run=False)

        def forbidden(*args, **kwargs):
            raise AssertionError(
                "APS export reopened an original source representation"
            )

        monkeypatch.setattr(exporter, "read_source_representation", forbidden)
        report, rows = await exporter.export(
            isolated.render_as_string(hide_password=False), tmp_path / "export"
        )
        assert report["schema"] == "materials-production90-export/3" and len(rows) == 1
        row = rows[0]
        assert (
            row["quantity"]["value"] == 37
            and row["magnetic_field_t"] is None
            and row["pressure_gpa"] is None
        )
        assert row["source_url"].startswith("https://doi.org/10.1103/")
        assert (
            row["publication_versions"] == []
            and row["source_projection"]["source_qualifications"] == []
        )
        assert all("quote" not in item for item in row["evidence"])
        assert "aps_native_origin" not in row["extraction_metadata"]
        assert (
            report["evidence_files_read"] == 0
            and report["aps_source_quotes_redistributed"] is False
        )

    run_case(isolated, scenario)
