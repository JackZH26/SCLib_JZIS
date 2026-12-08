"""Classify retained XML anchors without granting source or scientific approval.

The declared claim kind applies to explicitly selected quantity anchors. Every
supporting anchor retains its own section type, including figure captions.
Fresh native replay, catalogue review and publication admission remain separate.
"""

from copy import deepcopy
import hashlib
import json
import re

VERSION = "aps-xml-quantity-source-assessment/1"
PATH = re.compile(r"(?:/[A-Za-z_][A-Za-z0-9_.:-]*\[[1-9][0-9]*\])+")
SEGMENT = re.compile(r"/([A-Za-z_][A-Za-z0-9_.:-]*)\[[1-9][0-9]*\]")
FRAGMENT = re.compile(r"(.+)#itertext\[([0-9]+):([0-9]+)\]")


def require(ok, reason):
    if not ok:
        raise ValueError("aps_source_sections_" + reason)


def digest(value):
    raw = json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()
    return hashlib.sha256(raw).hexdigest()


def section(locator):
    """Use the complete original path; a caption under /body is not prose."""
    require(isinstance(locator, str), "xml_locator_required")
    path = locator
    if "#" in path:
        match = FRAGMENT.fullmatch(path)
        require(match is not None, "xml_fragment_required")
        require(int(match[2]) < int(match[3]), "xml_fragment_range")
        path = match[1]
    require(PATH.fullmatch(path) is not None, "xml_path_required")
    tags = [name.rsplit(":", 1)[-1] for name in SEGMENT.findall(path)]
    require(tags[0] == "article", "article_root_required")
    if any(
        tag in tags for tag in ("ref-list", "ref", "related-article", "sub-article")
    ):
        return "reference_or_subarticle"
    table = any(
        tag in tags for tag in ("table-wrap", "table", "tbody", "tr", "td", "th")
    )
    if table and "fig" in tags:
        return "mixed_figure_table"
    if table:
        return "table_caption" if "caption" in tags else "table"
    if "fig" in tags:
        return "figure_caption" if "caption" in tags else "figure"
    if "caption" in tags:
        return "unclassified_caption"
    if any(tag in tags for tag in ("disp-formula", "inline-formula", "tex-math")):
        return "equation"
    if "abstract" in tags:
        return "abstract"
    if "body" in tags:
        return "section_heading" if tags[-1] in {"title", "label"} else "prose"
    if "article-title" in tags:
        return "document_title"
    return "other_xml_text"


def assess(native, blocks, primary_quantity_anchors):
    """Pure assessment of one previously verified XML assertion, not approval.

    Callers must supply explicit quantity anchors rather than assigning all
    evidence to the same section. No model requests, files or SQL are accessed.
    """
    require(
        native["source_class"] == "aps"
        and native["representation"] == "xml"
        and native["quality_status"] == "accepted"
        and native["provider_revision"] is None
        and native["version_status"] == "unresolved"
        and not native.get("figure_scope_qualification"),
        "native_xml_assertion_required",
    )
    require(
        isinstance(blocks, list)
        and blocks
        and len({block["id"] for block in blocks}) == len(blocks),
        "unique_source_blocks_required",
    )
    by_block = {block["id"]: block for block in blocks}
    anchors = native["evidence"]
    require(
        isinstance(anchors, dict) and bool(anchors),
        "complete_anchor_inventory_required",
    )
    reconstructed = {}
    for group in ("samples", "states", "protocols", "results"):
        for item in native["graph"][group]:
            for evidence in item["evidence"]:
                block = by_block[evidence["block_id"]]
                span = dict(
                    block_id=block["id"],
                    locator=block["locator"],
                    block_sha256=block["sha256"],
                    start_char=evidence["start_char"],
                    end_char=evidence["end_char"],
                    quote=evidence["quote"],
                )
                reconstructed[digest(span)] = span
    require(reconstructed == anchors, "complete_graph_anchor_inventory_changed")
    sections = {}
    for key, span in anchors.items():
        require(
            set(span)
            == {
                "block_id",
                "locator",
                "block_sha256",
                "start_char",
                "end_char",
                "quote",
            }
            and digest(span) == key,
            "original_anchor_changed",
        )
        block = by_block[span["block_id"]]
        require(
            hashlib.sha256(block["text"].encode()).hexdigest() == block["sha256"]
            and span["block_sha256"] == block["sha256"]
            and span["locator"] == block["locator"],
            "original_block_changed",
        )
        start, end = span["start_char"], span["end_char"]
        require(
            type(start) is int
            and type(end) is int
            and 0 <= start < end <= len(block["text"])
            and block["text"][start:end] == span["quote"],
            "original_quote_changed",
        )
        sections[key] = dict(
            section=section(span["locator"]), original_anchor=deepcopy(span)
        )
    require(
        isinstance(primary_quantity_anchors, list)
        and 0 < len(primary_quantity_anchors) == len(set(primary_quantity_anchors))
        and set(primary_quantity_anchors) <= set(anchors),
        "explicit_unique_quantity_anchors_required",
    )
    results = native["graph"]["results"]
    require(len(results) == 1, "one_native_result_required")
    result = results[0]
    require(
        result["quantity_kind"] == "tc"
        and result["quantity"]["status"] == "reported"
        and result["origin"] == "observed"
        and result["source_role"] == "primary",
        "primary_reported_tc_required",
    )
    quantity_spans = {
        (item["block_id"], item["start_char"], item["end_char"], item["quote"])
        for item in result["evidence"]
        if item["field"] == "/quantity" or item["field"].startswith("/quantity/")
    }
    raw = result["quantity"]["raw"]
    require(isinstance(raw, str) and bool(raw.strip()), "quantity_literal_required")

    def compact(value):
        return "".join(c for c in value if not c.isspace())

    for key in primary_quantity_anchors:
        span = anchors[key]
        require(
            (span["block_id"], span["start_char"], span["end_char"], span["quote"])
            in quantity_spans,
            "selected_anchor_not_quantity_evidence",
        )
        require(
            compact(raw) in compact(span["quote"]),
            "quantity_literal_not_in_selected_anchor",
        )
    kinds = {sections[key]["section"] for key in primary_quantity_anchors}
    require(
        len(kinds) == 1 and kinds <= {"prose", "abstract", "table"},
        "quantity_kind_requires_separate_mapping",
    )
    return dict(
        schema=VERSION,
        assertion_key=native["assertion_key"],
        native_row_sha256=digest(native),
        quantity_sha256=digest(result["quantity"]),
        declared_source_kind=next(iter(kinds)),
        declared_kind_scope="explicit_primary_quantity_anchors",
        primary_quantity_anchors=list(primary_quantity_anchors),
        complete_anchor_sections=sections,
        supporting_anchors_reclassified_as_primary=False,
        text_normalization="unicode_whitespace_removed_for_literal_membership_only",
        original_anchors_and_source_values_retained=True,
        fresh_source_verification=False,
        scientific_acceptance=False,
        published=False,
    )
