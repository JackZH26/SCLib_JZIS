"""APS admissions link to the DOI without impersonating an arXiv source/version."""

from copy import deepcopy

import pytest

from services.materials_source_url import source_url


APS = dict(
    paper_source="aps",
    paper_id="aps:10.1103/5qvz-d3vl",
    id_scheme="doi",
    doi="10.1103/5qvz-d3vl",
    external_id="10.1103/5qvz-d3vl",
)


def test_real_ta_identity_uses_public_doi_and_never_a_private_file_or_arxiv_version():
    assert source_url(APS, ["v2"]) == "https://doi.org/10.1103/5qvz-d3vl"


def test_doi_comparison_is_case_insensitive():
    value = {**APS, "doi": "10.1103/5QVZ-D3VL"}
    assert source_url(value, []) == "https://doi.org/10.1103/5QVZ-D3VL"


def test_aps_external_doi_can_supply_missing_duplicate_doi_column():
    assert source_url({**APS, "doi": None}, []) == "https://doi.org/10.1103/5qvz-d3vl"


@pytest.mark.parametrize(
    "change",
    [
        dict(paper_id="arxiv:0504647"),
        dict(external_id="10.1007/BF02769583"),
        dict(id_scheme="arxiv"),
        dict(doi=None, external_id=None),
        dict(doi="https://elsewhere.example/file"),
        dict(doi="10.1103/unsafe\npath"),
        dict(doi="10.1103/unsafe\x00path"),
    ],
)
def test_conflicting_or_invalid_aps_identity_cannot_create_a_source_link(change):
    with pytest.raises(ValueError, match="DOI identity"):
        source_url({**deepcopy(APS), **change}, [])


@pytest.mark.parametrize(
    "paper_id,versions,expected",
    [
        ("arxiv:2306.07275", ["v2"], "https://arxiv.org/pdf/2306.07275v2"),
        ("arxiv:cond-mat/0504647", [], "https://arxiv.org/pdf/cond-mat/0504647"),
        ("arxiv:2306.07275", ["v1", "v2"], "https://arxiv.org/pdf/2306.07275"),
        ("arxiv:2306.07275", ["unresolved"], "https://arxiv.org/pdf/2306.07275"),
    ],
)
def test_existing_arxiv_links_keep_their_version_behavior(paper_id, versions, expected):
    assert (
        source_url(dict(paper_source="arxiv", paper_id=paper_id), versions) == expected
    )


def test_other_sources_are_not_fabricated_as_arxiv_links():
    with pytest.raises(ValueError, match="Unsupported"):
        source_url(dict(paper_source="nims", paper_id="nims:123"), [])


def test_materials_reader_uses_the_queried_aps_identity(monkeypatch):
    """Exercise SQL-result wiring without a database or live source request."""
    import asyncio
    from services import materials_display
    from services.materials_family import classify_material_family
    from services.materials_vnext_read import admitted_tc_page

    claim = "dddddddd-1111-4222-8333-000000000001"
    event = "cccccccc-1111-4222-8333-000000000001"
    representation = "e" * 64
    monkeypatch.setattr(
        materials_display,
        "registry",
        lambda: {
            "records": {
                claim: dict(
                    paper_id=APS["paper_id"],
                    material_id="material-1",
                    source_versions=[],
                    bundle_sha256=representation,
                    fields={
                        "formula": dict(
                            raw_sha256=materials_display.sha256("Ta2S3Se"),
                            text="Ta₂S₃Se",
                        )
                    },
                )
            }
        },
    )

    class Result:
        def __init__(self, rows):
            self.rows = rows

        def mappings(self):
            return self

        def one(self):
            (row,) = self.rows
            return row

        def all(self):
            return self.rows

        def __iter__(self):
            return iter(self.rows)

    class Database:
        async def execute(self, sql, params):
            query = str(sql)
            if query.startswith("SELECT count(*) AS total"):
                return Result([dict(total=1, material_count=1, paper_count=1)])
            if "p.source AS paper_source,p.id_scheme,p.external_id,p.doi" in query:
                admission = dict(
                    policy="production90/1",
                    quality_status="model_source_checked",
                    batch_qualified=True,
                    per_record_checked=True,
                    reviewer_kind="model",
                    independent_expert_review=False,
                    selection_sha256="1" * 64,
                    audit_sha256="2" * 64,
                    source_scope="selected_source_assertion",
                    complete_paper=False,
                )
                return Result(
                    [
                        {
                            **APS,
                            "id": claim,
                            "material_id": "material-1",
                            "event_id": event,
                            "formula": "Ta2S3Se",
                            "family": "chalcogenide",
                            "material_semantics": {
                                "family_classification": classify_material_family(
                                    "Ta2S3Se"
                                )
                            },
                            "title": "Source URL fixture",
                            "compositions": [],
                            "sample_label": "Device 1",
                            "composition_context": {"target_kind": "film"},
                            "value_kelvin": 3.8,
                            "value_lower_kelvin": None,
                            "value_upper_kelvin": None,
                            "value_relation": "exact",
                            "tc_definition": "unknown",
                            "measurement_method": None,
                            "method_raw": None,
                            "details_raw": None,
                            "pressure_gpa": None,
                            "validity_status": "pending",
                            "source_kind": "prose",
                            "conditions": {
                                "pressure": {"regime": "unknown"},
                                "items": [],
                            },
                            "extraction_metadata": {
                                "production_admission": admission,
                                "materials_outcome": {
                                    "quantity": {"approximate": True}
                                },
                            },
                        }
                    ]
                )
            if "FROM event_evidence" in query:
                return Result(
                    [
                        dict(
                            event_id=event,
                            locator=dict(
                                original_locator="xml:paragraph:1",
                                quote_sha256="f" * 64,
                                representation_input={"sha256": representation},
                                field_paths=["tc"],
                            ),
                        )
                    ]
                )
            if "FROM claim_source_occurrences" in query:
                return Result([])
            raise AssertionError("Unexpected reader query")

    page = asyncio.run(admitted_tc_page(Database()))
    (item,) = page.items
    assert item.source_url == "https://doi.org/10.1103/5qvz-d3vl"
    assert item.source_versions == [] and item.quantity["approximate"] is True
    assert item.family == "chalcogenide" and item.formula == "Ta2S3Se"
    assert item.display["formula"] == "Ta₂S₃Se"
    assert (
        item.source_qualifications == [] and item.evidence[0].quote_sha256 == "f" * 64
    )
