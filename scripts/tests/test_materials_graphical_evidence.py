"""Image coordinates must match reviewed provenance, without invented text witnesses."""

import asyncio
from copy import deepcopy

import pytest
from models.materials_vnext import TcEvidenceLocation
from services.materials_evidence import evidence_locations
from services.materials_scope_qualifications import PINNED_METADATA, metadata_digest


@pytest.fixture
def figure(monkeypatch):
    quantity = dict(status="reported", value=3.8, unit="K", approximate=True)
    scope = dict(
        policy="aps-ta-original-figure-formal-tc-qualification/1",
        tc_quantity_sha256=metadata_digest(quantity),
        original_pdf_member={"sha256": "1" * 64},
        full_page={"page": 2, "sha256": "2" * 64},
        detail={"sha256": "3" * 64},
        figure_panel="Figure1(b)",
        original_text_negative_verdict={"verdict": "indeterminate"},
        prior_zero_source_negative={"verdict": "incorrect"},
    )
    policy, kind, _ = PINNED_METADATA["figure_scope_qualification"]
    monkeypatch.setitem(
        PINNED_METADATA,
        "figure_scope_qualification",
        (policy, kind, {metadata_digest(scope)}),
    )
    row = dict(
        source_kind="figure",
        paper_source="aps",
        paper_id="aps:10.1103/5qvz-d3vl",
        extraction_metadata=dict(
            materials_outcome={"quantity": quantity},
            source_scope_preservation_required=True,
            figure_scope_qualification=scope,
        ),
    )
    locator = dict(
        evidence_kind="figure",
        page=2,
        figure="Figure1(b)",
        document_sha256="1" * 64,
        image_sha256="2" * 64,
        qualification_sha256=metadata_digest(scope),
        field_paths=["/results/0/quantity/value", "/results/0/quantity/approximate"],
        private_uri="/Users/private/source.pdf",
        private_http_response={"secret": "DO-NOT-EXPOSE"},
    )
    return row, locator


def test_full_page_and_detail_remain_images_without_quotation_hashes(figure):
    row, locator = figure
    views = evidence_locations(row, [locator, {**locator, "image_sha256": "3" * 64}])
    assert [v.image_role for v in views] == ["full_page", "detail"]
    assert all(v.quote_sha256 is None and v.evidence_kind == "figure" for v in views)
    assert all(v.locator == "pdf_page:2:Figure1(b)" for v in views)
    assert "/Users/" not in str([v.model_dump() for v in views])
    assert "DO-NOT-EXPOSE" not in str([v.model_dump() for v in views])


@pytest.mark.parametrize(
    "change",
    [
        {"document_sha256": "a" * 64},
        {"image_sha256": "b" * 64},
        {"qualification_sha256": "c" * 64},
        {"page": 1},
        {"page": True},
        {"figure": "Figure1(c)"},
        {"image_role": "detail"},
    ],
)
def test_changed_source_coordinates_do_not_match_the_reviewed_figure(figure, change):
    row, locator = figure
    with pytest.raises(ValueError):
        evidence_locations(row, [{**locator, **change}])


@pytest.mark.parametrize(
    "change",
    [
        {"quote_sha256": "a" * 64},
        {"quote": "3.8 K"},
        {"char_start": 0, "char_end": 5},
        {"span_start": None},
        {"block_sha256": "a" * 64},
        {"field_paths": ["/results/0/quantity/raw"]},
        {"field_paths": []},
    ],
)
def test_graph_points_cannot_receive_fabricated_text_witnesses(figure, change):
    row, locator = figure
    with pytest.raises(ValueError):
        evidence_locations(row, [{**locator, **change}])


@pytest.mark.parametrize("paths", [None, "value", [None], [{}], ["x" * 513]])
def test_invalid_field_path_shapes_fail_closed(figure, paths):
    row, locator = figure
    with pytest.raises(ValueError, match="field paths"):
        evidence_locations(row, [{**locator, "field_paths": paths}])


def test_original_text_can_witness_raw_wording_but_not_the_formal_figure_value(figure):
    row, locator = figure
    text = dict(
        original_locator="pdf_page:2:body",
        quote_sha256="a" * 64,
        field_paths=["/results/0/quantity/raw"],
    )
    views = evidence_locations(row, [text, locator])
    assert views[0].evidence_kind == "text" and views[0].quote_sha256 == "a" * 64
    assert views[1].evidence_kind == "figure" and views[1].quote_sha256 is None
    for path in [
        "tc",
        "/results/0",
        "/results/0/quantity",
        "/results/0/quantity/value",
    ]:
        with pytest.raises(ValueError, match="cannot stand in"):
            evidence_locations(row, [{**text, "field_paths": [path]}, locator])


def test_figure_claim_requires_an_actual_image_location(figure):
    row, _ = figure
    with pytest.raises(ValueError, match="requires original image"):
        evidence_locations(row, [])


def test_finite_figure_cannot_be_assigned_to_another_paper(figure):
    row, locator = figure
    with pytest.raises(ValueError, match="another paper"):
        evidence_locations({**row, "paper_id": "aps:10.1103/another"}, [locator])


def test_nonfigure_claim_cannot_hide_figure_coordinates(figure):
    _, locator = figure
    with pytest.raises(ValueError, match="qualified figure claim"):
        evidence_locations({"source_kind": "prose"}, [locator])
    with pytest.raises(ValueError, match="hide graphical"):
        evidence_locations(
            {"source_kind": "prose"}, [{**locator, "evidence_kind": "text"}]
        )


def test_legacy_text_keeps_its_hash_page_and_private_locator_filter():
    views = evidence_locations(
        {"source_kind": "prose"},
        [
            dict(
                original_locator="pdf_page:3", quote_sha256="a" * 64, field_paths=["tc"]
            ),
            dict(original_locator="/Users/private/file.pdf", quote_sha256="b" * 64),
        ],
    )
    assert views[0].page == 3 and views[0].quote_sha256 == "a" * 64
    assert views[1].locator == "Original source" and views[1].image_sha256 is None


@pytest.mark.parametrize(
    "record",
    [
        dict(locator="source"),
        dict(locator="source", quote_sha256="bad"),
        dict(locator="figure", evidence_kind="figure", quote_sha256="a" * 64),
        dict(locator="source", quote_sha256="a" * 64, image_role="detail"),
    ],
)
def test_typed_response_rejects_ambiguous_text_and_image_shapes(record):
    with pytest.raises(ValueError):
        TcEvidenceLocation.model_validate(record)


def test_materials_reader_carries_both_real_image_roles_without_a_quote(figure):
    from services.materials_vnext_read import admitted_tc_page

    row, locator = deepcopy(figure)
    admission = dict(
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
    row["extraction_metadata"]["production_admission"] = admission
    row.update(
        id="dddddddd-1111-4222-8333-000000000001",
        material_id="material1",
        event_id="cccccccc-1111-4222-8333-000000000001",
        formula="2H-Ta2S3Se",
        family=None,
        material_semantics={},
        title="Graphical fixture",
        id_scheme="doi",
        doi="10.1103/5qvz-d3vl",
        external_id="10.1103/5qvz-d3vl",
        sample_label="Device 1",
        composition_context={"target_kind": "device"},
        value_kelvin=3.8,
        value_lower_kelvin=None,
        value_upper_kelvin=None,
        value_relation="exact",
        tc_definition="unspecified",
        measurement_method=None,
        method_raw=None,
        details_raw=None,
        pressure_gpa=None,
        validity_status="pending",
        conditions={"pressure": {"regime": "unknown"}, "items": []},
        compositions=[],
    )

    class Result:
        def __init__(self, rows):
            self.rows = rows

        def mappings(self):
            return self

        def all(self):
            return self.rows

        def one(self):
            return self.rows[0]

        def __iter__(self):
            return iter(self.rows)

    class Database:
        async def execute(self, sql, params):
            query = str(sql)
            if query.startswith("SELECT count(*) AS total"):
                return Result([dict(total=1, material_count=1, paper_count=1)])
            if "p.source AS paper_source" in query:
                return Result([row])
            if "FROM event_evidence" in query:
                return Result(
                    [
                        dict(
                            event_id="cccccccc-1111-4222-8333-000000000001",
                            locator=locator,
                        ),
                        dict(
                            event_id="cccccccc-1111-4222-8333-000000000001",
                            locator={**locator, "image_sha256": "3" * 64},
                        ),
                    ]
                )
            if "FROM claim_source_occurrences" in query:
                return Result([])
            raise AssertionError("Unexpected SQL")

    page = asyncio.run(admitted_tc_page(Database()))
    (item,) = page.items
    assert len(item.evidence) == 2 and item.source_versions == []
    assert all(e.quote_sha256 is None for e in item.evidence)
    assert item.source_qualifications[0].approximate_value_only is True
