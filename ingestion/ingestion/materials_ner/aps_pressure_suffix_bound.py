"""Opt-in proposal for an explicit inclusive pressure suffix in source text.

This module is not installed in an active compiler. Its derived numeric expression
is parsing evidence, not a verbatim quote, a repair authorization or acceptance.
"""

from copy import deepcopy
from hashlib import sha256
import math
import re

from .contract import Evidence, Quantity
from .quantities import quantity_source_issues

POLICY = "aps-source-pressure-suffix-bound/1"
PATTERN = re.compile(
    r"(?i:at)\s+(?P<number>(?:\d+(?:\.\d*)?|\.\d+))\s*"
    r"(?P<unit>GPa|MPa|kbar|bar)\s+(?i:and above)"
)


def numeric_expression(quantity):
    """Recognize only the complete, explicit inclusive phrase and its shape."""
    if (
        quantity.status != "reported"
        or quantity.relation != "ge"
        or quantity.value is not None
        or quantity.upper is not None
        or quantity.approximate is not False
        or quantity.uncertainty is not None
        or not isinstance(quantity.raw, str)
    ):
        return None
    match = PATTERN.fullmatch(quantity.raw.strip())
    if (
        match is None
        or not math.isfinite(float(match["number"]))
        or quantity.lower != float(match["number"])
        or quantity.unit != match["unit"]
    ):
        return None
    expression = f"≥ {match['number']} {match['unit']}"
    shaped = quantity.model_copy(update={"raw": expression})
    if quantity_source_issues(
        "pressure",
        shaped,
        [Evidence(block_id="syntax-only", quote=expression, field="/quantity")],
        "/quantity",
    ):
        return None
    return expression


def bind(quantity, witnesses, issues):
    """Bind the full original phrase; an endpoint-only quote cannot support it."""
    if issues != ["numeric_raw_requires_review"]:
        return None
    expression = numeric_expression(quantity)
    if expression is None:
        return None
    pattern = re.compile(
        r"(?<!\w)" + r"\s+".join(re.escape(p) for p in quantity.raw.split()) + r"(?!\w)"
    )
    hits = {}
    for witness in witnesses:
        for match in pattern.finditer(witness["quote"]):
            start = witness["start_char"] + match.start()
            end = witness["start_char"] + match.end()
            key = (witness["block_id"], start, end)
            hits[key] = dict(
                policy=POLICY,
                mode="explicit_inclusive_pressure_suffix",
                declared_raw=quantity.raw,
                numeric_expression=expression,
                source_scope="unchanged_original_witness",
                source_literal=match.group(),
                block_id=witness["block_id"],
                start_char=start,
                end_char=end,
                quote_sha256=sha256(match.group().encode()).hexdigest(),
            )
    return next(iter(hits.values())) if len(hits) == 1 else None


def propose(original, witnesses):
    """Propose a source-backed semantic correction, not the old shape-only repair.

    An existing negative source audit must authorize any future application. Sample,
    Tc, method, ownership, all original evidence and the pressure statement stay put.
    No upper pressure or universal constant-Tc claim is inferred from this suffix.
    """
    if original.get("origin") != "measured":
        raise ValueError("aps_pressure_suffix_primary_required")
    before = Quantity.model_validate(original["pressure"])
    literal = original.get("pressure_statement")
    match = PATTERN.fullmatch(literal.strip()) if isinstance(literal, str) else None
    if (
        match is None
        or before.status != "reported"
        or before.relation != "exact"
        or before.value != float(match["number"])
        or before.approximate is not False
        or before.uncertainty is not None
        or before.unit != match["unit"]
        or before.raw.split() != [match["number"], match["unit"]]
    ):
        raise ValueError("aps_pressure_suffix_exact_operand_and_literal_required")
    revised = deepcopy(original)
    revised["pressure"].update(raw=literal, relation="ge", value=None, lower=before.value)
    after = Quantity.model_validate(revised["pressure"])
    issues = quantity_source_issues(
        "pressure",
        after,
        [Evidence(block_id=e["block_id"], quote=e["quote"], field="/quantity") for e in witnesses],
        "/quantity",
    )
    binding = bind(after, witnesses, issues)
    if binding is None:
        raise ValueError("aps_pressure_suffix_unique_original_witness_required")
    return revised, binding
