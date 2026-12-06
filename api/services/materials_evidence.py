"""Typed public source coordinates, including explicitly reviewed original figures."""

import re

from models.materials_vnext import TcEvidenceLocation
from services.materials_scope_qualifications import metadata_digest, source_qualifications

FIGURE_DOI = "10.1103/5qvz-d3vl"
FIGURE_FIELDS = frozenset(
    {
        "/results/0/quantity/value",
        "/results/0/quantity/approximate",
        "/results/0/quantity/unit",
        "/results/0/quantity/relation",
    }
)


def _text_label(value):
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > 512
        or value.startswith(("/", "file:", "~"))
        or "://" in value
        or "\\" in value
        or any(ord(x) < 32 for x in value)
    ):
        return "Original source"
    return value


def evidence_locations(row, locators):
    """Render verified canonical metadata; this never grants source admission."""
    figure_claim = row["source_kind"] == "figure"
    scope = None
    if figure_claim:
        source_qualifications(row["extraction_metadata"], source_kind="figure")
        if row["paper_source"] != "aps" or row["paper_id"].lower() != "aps:" + FIGURE_DOI:
            raise ValueError("Finite figure qualification belongs to another paper")
        scope = row["extraction_metadata"]["figure_scope_qualification"]
    output = []
    for locator in locators:
        if not isinstance(locator, dict):
            raise ValueError("Evidence locator object required")
        kind = locator.get("evidence_kind", "text")
        paths = locator.get("field_paths", [])
        if (
            not isinstance(paths, list)
            or len(paths) > 128
            or any(not isinstance(p, str) or not p or len(p) > 512 for p in paths)
        ):
            raise ValueError("Bounded evidence field paths required")
        if kind == "figure":
            if not figure_claim:
                raise ValueError("Figure evidence requires a qualified figure claim")
            panel, page = scope["figure_panel"], scope["full_page"]["page"]
            roles = {scope["full_page"]["sha256"]: "full_page", scope["detail"]["sha256"]: "detail"}
            if (
                locator.get("document_sha256") != scope["original_pdf_member"]["sha256"]
                or locator.get("image_sha256") not in roles
                or locator.get("qualification_sha256") != metadata_digest(scope)
                or type(locator.get("page")) is not int
                or locator["page"] != page
                or locator.get("figure") != panel
            ):
                raise ValueError("Figure evidence does not match its reviewed original source")
            if any(
                locator.get(k) is not None for k in ("quote", "quote_sha256", "raw_quote")
            ) or any(
                k in locator
                for k in ("char_start", "char_end", "span_start", "span_end", "block_sha256")
            ):
                raise ValueError("Figure evidence cannot fabricate text quotation coordinates")
            if (
                not isinstance(paths, list)
                or not paths
                or any(p not in FIGURE_FIELDS for p in paths)
                or "/results/0/quantity/value" not in paths
            ):
                raise ValueError(
                    "Figure evidence must name its numerical fields without a raw-text label"
                )
            role = roles[locator["image_sha256"]]
            if locator.get("image_role") not in {None, role}:
                raise ValueError("Figure image role mismatch")
            output.append(
                TcEvidenceLocation(
                    evidence_kind="figure",
                    locator=f"pdf_page:{page}:{panel}",
                    page=page,
                    document_sha256=locator["document_sha256"],
                    image_sha256=locator["image_sha256"],
                    image_role=role,
                    figure_panel=panel,
                    qualification_sha256=locator["qualification_sha256"],
                    field_paths=paths,
                )
            )
        elif kind == "text":
            if any(
                locator.get(k) is not None
                for k in ("image_sha256", "image_role", "figure", "qualification_sha256")
            ):
                raise ValueError("Text evidence cannot hide graphical coordinates")
            if figure_claim and any(
                p in {"tc", "value", "quantity", "/results/0"}
                or p.startswith("/results/0/quantity")
                and p != "/results/0/quantity/raw"
                for p in paths
            ):
                raise ValueError("Text wording cannot stand in for the formal figure value")
            label = _text_label(locator.get("original_locator", "Original source"))
            page_match = re.search(r"(?:^|:)pdf_page:([1-9]\d*)(?=:|$)", label)
            output.append(
                TcEvidenceLocation(
                    locator=label,
                    page=int(page_match[1]) if page_match else None,
                    quote_sha256=locator.get("quote_sha256"),
                    document_sha256=locator.get("document_sha256"),
                    field_paths=paths,
                )
            )
        else:
            raise ValueError("Unsupported evidence representation")
    if figure_claim and not any(x.evidence_kind == "figure" for x in output):
        raise ValueError("Qualified figure claim requires original image evidence")
    return output
