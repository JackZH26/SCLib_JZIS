"""Opt-in proposal for a retained, explicit ``around`` pressure qualifier.

This is not registered as a repair or installed in the active runtime. The
caller must independently bind the witnesses to the original paid source and
confirm their measurement attribution. A proposal is not scientific acceptance.
"""

from copy import deepcopy
from hashlib import sha256
import math
import re

from .contract import Evidence, Quantity
from .quantities import quantity_source_issues

POLICY = "aps-source-pressure-around-proposal/1"
PATTERN = re.compile(
    r"(?i:around)\s+(?P<number>(?:\d+(?:\.\d*)?|\.\d+))\s*"
    r"(?P<unit>GPa|MPa|kbar|bar)"
)


def propose(original, witnesses):
    """Preserve the operand and add only the explicit approximation qualifier.

    ``exact`` remains the schema's single-value shape, with approximate=True.
    Neither a pressure interval nor a numerical error bar is inferred.
    """
    if original.get("origin") != "measured":
        raise ValueError("aps_pressure_around_primary_required")
    before = Quantity.model_validate(original["pressure"])
    literal = original.get("pressure_statement")
    match = PATTERN.fullmatch(literal.strip()) if isinstance(literal, str) else None
    if (
        match is None
        or before.status != "reported"
        or before.relation != "exact"
        or not math.isfinite(float(match["number"]))
        or before.value != float(match["number"])
        or before.lower is not None
        or before.upper is not None
        or before.approximate is not False
        or before.uncertainty is not None
        or before.unit != match["unit"]
        or before.raw.split() != [match["number"], match["unit"]]
    ):
        raise ValueError("aps_pressure_around_exact_operand_and_literal_required")
    pattern = re.compile(
        r"(?<!\w)" + r"\s+".join(re.escape(p) for p in literal.split()) + r"(?!\w)"
    )
    hits = {}
    for witness in witnesses:
        for hit in pattern.finditer(witness["quote"]):
            prefix = witness["quote"][: hit.start()]
            suffix = witness["quote"][hit.end() :]
            if re.search(r"(?i:\b(?:not|never|without))\s*$", prefix) or re.match(
                r"\s*(?:(?i:and\s+(?:above|below)|or\s+(?:above|below)|to\b)|±|\+/-)",
                suffix,
            ):
                raise ValueError("aps_pressure_around_qualified_context_requires_review")
            start = witness["start_char"] + hit.start()
            end = witness["start_char"] + hit.end()
            hits[(witness["block_id"], start, end)] = dict(
                policy=POLICY,
                source_literal=hit.group(),
                block_id=witness["block_id"],
                start_char=start,
                end_char=end,
                quote_sha256=sha256(hit.group().encode()).hexdigest(),
                source_scope="unchanged_original_witness",
            )
    if len(hits) != 1:
        raise ValueError("aps_pressure_around_unique_original_witness_required")
    binding = next(iter(hits.values()))
    revised = deepcopy(original)
    revised["pressure"].update(raw=binding["source_literal"], approximate=True)
    issues = quantity_source_issues(
        "pressure",
        Quantity.model_validate(revised["pressure"]),
        [Evidence(block_id=e["block_id"], quote=e["quote"], field="/quantity") for e in witnesses],
        "/quantity",
    )
    if issues:
        raise ValueError("aps_pressure_around_existing_parser_rejected:" + ",".join(issues))
    return revised, binding
