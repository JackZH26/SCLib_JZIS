"""Quantity-source kind and every supporting XML anchor remain distinct."""

from copy import deepcopy
import hashlib
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import materials_aps_source_sections as sections  # noqa:E402


@pytest.mark.parametrize(
    ("locator", "expected"),
    [
        ("/article[1]/body[1]/sec[2]/p[1]#itertext[0:441]", "prose"),
        ("/article[1]/body[1]/sec[2]/p[1]/fig[1]/caption[1]/p[1]", "figure_caption"),
        ("/article[1]/body[1]/sec[2]/fig[1]", "figure"),
        ("/article[1]/body[1]/table-wrap[1]/table[1]/tbody[1]/tr[1]/td[1]", "table"),
        ("/article[1]/body[1]/table-wrap[1]/caption[1]/p[1]", "table_caption"),
        ("/article[1]/body[1]/fig[1]/table[1]/tr[1]/td[1]", "mixed_figure_table"),
        ("/article[1]/front[1]/article-meta[1]/abstract[1]/p[1]", "abstract"),
        ("/article[1]/body[1]/sec[3]/title[1]", "section_heading"),
        (
            "/article[1]/front[1]/article-meta[1]/title-group[1]/article-title[1]",
            "document_title",
        ),
        ("/article[1]/back[1]/ref-list[1]/ref[1]/p[1]", "reference_or_subarticle"),
        ("/article[1]/body[1]/caption[1]/p[1]", "unclassified_caption"),
        ("/article[1]/body[1]/disp-formula[1]/p[1]", "equation"),
        ("/article[1]/back[1]/ack[1]/p[1]", "other_xml_text"),
    ],
)
def test_full_xpath_classification_distinguishes_caption_table_and_prose(
    locator, expected
):
    assert sections.section(locator) == expected


@pytest.mark.parametrize(
    "locator",
    [
        None,
        "pdf_page:1",
        "/article[0]/body[1]",
        "/article[1]//p[1]",
        "/article[1]/p[1]#invented",
        "/article[1]/p[1]#itertext[1:1]",
        "/book[1]/body[1]/p[1]",
    ],
)
def test_unknown_locator_syntax_is_not_assumed_to_be_prose(locator):
    with pytest.raises(ValueError):
        sections.section(locator)


@pytest.fixture
def evidence():
    text = "The observed transition is Tc=9.3\u00a0K."
    caption = "(a) Resistance of the single crystals."
    blocks = []
    for number, literal, locator in [
        (0, text, "/article[1]/body[1]/sec[1]/p[1]"),
        (1, caption, "/article[1]/body[1]/sec[1]/p[1]/fig[1]/caption[1]/p[1]"),
    ]:
        blocks.append(
            dict(
                id=f"main:b{number:05}",
                locator=locator,
                text=literal,
                sha256=hashlib.sha256(literal.encode()).hexdigest(),
            )
        )
    anchors = {}
    graph_evidence = []
    for block in blocks:
        span = dict(
            block_id=block["id"],
            locator=block["locator"],
            block_sha256=block["sha256"],
            start_char=0,
            end_char=len(block["text"]),
            quote=block["text"],
        )
        anchors[sections.digest(span)] = span
        graph_evidence.append(
            {k: span[k] for k in ("block_id", "start_char", "end_char", "quote")}
            | {"field": "/quantity"}
        )
    result = dict(
        quantity_kind="tc",
        quantity=dict(status="reported", raw="9.3 K", value=9.3, unit="K"),
        origin="observed",
        source_role="primary",
        evidence=graph_evidence,
    )
    native = dict(
        assertion_key="a" * 64,
        source_class="aps",
        representation="xml",
        quality_status="accepted",
        provider_revision=None,
        version_status="unresolved",
        evidence=anchors,
        graph=dict(samples=[], states=[], protocols=[], results=[result]),
    )
    return native, blocks, list(anchors)


def test_prose_quantity_retains_caption_support_without_reclassifying_it(evidence):
    native, blocks, anchors = evidence
    before = deepcopy(evidence)
    value = sections.assess(native, blocks, [anchors[0]])
    assert evidence == before
    assert value["declared_source_kind"] == "prose"
    assert value["declared_kind_scope"] == "explicit_primary_quantity_anchors"
    assert value["complete_anchor_sections"][anchors[1]]["section"] == "figure_caption"
    assert set(value["complete_anchor_sections"]) == set(anchors)
    assert value["supporting_anchors_reclassified_as_primary"] is False
    assert (
        value["fresh_source_verification"]
        is value["scientific_acceptance"]
        is value["published"]
        is False
    )
    value["complete_anchor_sections"][anchors[1]]["original_anchor"]["quote"] = (
        "changed"
    )
    assert evidence == before


@pytest.mark.parametrize("chosen", [[], ["unknown"], "all"])
def test_primary_quantity_anchors_must_be_explicit_and_present(evidence, chosen):
    native, blocks, _ = evidence
    with pytest.raises(ValueError):
        sections.assess(native, blocks, chosen)


def test_one_primary_anchor_cannot_be_supplied_twice(evidence):
    native, blocks, anchors = evidence
    with pytest.raises(ValueError):
        sections.assess(native, blocks, [anchors[0], anchors[0]])


@pytest.mark.parametrize(
    "change",
    [
        "missing_anchor",
        "quote",
        "block",
        "locator",
        "nonquantity",
        "raw",
        "revision",
        "figure",
    ],
)
def test_rehashed_or_relabelled_evidence_does_not_gain_kind_authority(evidence, change):
    native, blocks, anchors = evidence
    if change == "missing_anchor":
        del native["evidence"][anchors[1]]
    elif change == "quote":
        native["evidence"][anchors[0]]["quote"] = "Tc=90 K"
    elif change == "block":
        blocks[0]["text"] = "Tc=90 K"
    elif change == "locator":
        native["evidence"][anchors[0]]["locator"] = "/article[1]/abstract[1]/p[1]"
    elif change == "nonquantity":
        native["graph"]["results"][0]["evidence"][0]["field"] = "/sample_id"
    elif change == "raw":
        native["graph"]["results"][0]["quantity"]["raw"] = "90 K"
    elif change == "revision":
        native["provider_revision"] = "v1"
    else:
        native["figure_scope_qualification"] = {"invented": True}
    with pytest.raises(ValueError):
        sections.assess(native, blocks, [anchors[0]])


def test_caption_text_requires_a_separate_primary_kind_mapping(evidence):
    native, blocks, anchors = evidence
    native["graph"]["results"][0]["quantity"]["raw"] = "single crystals"
    with pytest.raises(ValueError, match="quantity_kind_requires_separate_mapping"):
        sections.assess(native, blocks, [anchors[1]])


@pytest.mark.parametrize("kind", ["table", "abstract"])
def test_primary_table_or_abstract_quantity_is_never_declared_prose(evidence, kind):
    native, blocks, anchors = evidence
    blocks[0]["locator"] = (
        "/article[1]/body[1]/table-wrap[1]/table[1]/tr[1]/td[1]"
        if kind == "table"
        else "/article[1]/front[1]/abstract[1]/p[1]"
    )
    span = dict(native["evidence"].pop(anchors[0]), locator=blocks[0]["locator"])
    new_key = sections.digest(span)
    native["evidence"][new_key] = span
    assert sections.assess(native, blocks, [new_key])["declared_source_kind"] == kind


def test_boolean_offsets_do_not_count_as_original_unicode_offsets(evidence):
    native, blocks, anchors = evidence
    span = dict(native["evidence"].pop(anchors[0]), start_char=False)
    new_key = sections.digest(span)
    native["evidence"][new_key] = span
    native["graph"]["results"][0]["evidence"][0]["start_char"] = False
    with pytest.raises(ValueError, match="original_quote_changed"):
        sections.assess(native, blocks, [new_key])


def test_mixed_primary_sections_are_not_silently_collapsed(evidence):
    native, blocks, anchors = evidence
    native["graph"]["results"][0]["quantity"]["raw"] = "9.3 K"
    blocks[1]["text"] = "Caption: Tc=9.3 K"
    blocks[1]["sha256"] = hashlib.sha256(blocks[1]["text"].encode()).hexdigest()
    span = dict(
        block_id=blocks[1]["id"],
        locator=blocks[1]["locator"],
        block_sha256=blocks[1]["sha256"],
        start_char=0,
        end_char=len(blocks[1]["text"]),
        quote=blocks[1]["text"],
    )
    del native["evidence"][anchors[1]]
    new_key = sections.digest(span)
    native["evidence"][new_key] = span
    native["graph"]["results"][0]["evidence"][1] = {
        k: span[k] for k in ("block_id", "start_char", "end_char", "quote")
    } | {"field": "/quantity"}
    with pytest.raises(ValueError, match="quantity_kind_requires_separate_mapping"):
        sections.assess(native, blocks, [anchors[0], new_key])
