"""Opt-in parsing evidence for explicitly approximate onset/offset labels.

The provider Quantity stays unchanged. This module is not installed in the
active compiler and establishes neither specimen ownership nor a Tc criterion.
Callers must verify each witness against the original paid source scope.
"""

from hashlib import sha256
import math
import re

from .contract import Evidence
from .quantities import quantity_source_issues

POLICY = "aps-tc-transition-label-binding/1"
PATTERN = re.compile(
    r"(?P<label>Tconset|Tcoffset)(?:\s+increases\s+to)?\s*"
    r"(?P<approx>≈|∼)\s*(?P<number>\d+(?:\.\d+)?)\s*(?P<unit>mK|K)"
)


def numeric_expression(quantity):
    """Recognize only a complete approximate scalar, preserving its operand."""
    if (
        quantity.status != "reported"
        or quantity.relation != "exact"
        or quantity.approximate is not True
        or quantity.lower is not None
        or quantity.upper is not None
        or quantity.uncertainty is not None
        or not isinstance(quantity.raw, str)
    ):
        return None
    match = PATTERN.fullmatch(quantity.raw.strip())
    if (
        match is None
        or not math.isfinite(float(match["number"]))
        or float(match["number"]) <= 0
        or quantity.value != float(match["number"])
        or quantity.unit != match["unit"]
    ):
        return None
    expression = f"≈ {match['number']} {match['unit']}"
    shaped = quantity.model_copy(update={"raw": expression})
    if quantity_source_issues(
        "tc",
        shaped,
        [Evidence(block_id="syntax-only", quote=expression, field="/quantity")],
        "/quantity",
    ):
        return None
    return expression


def bind(quantity, witnesses, issues):
    """Retain every literal occurrence; no sample or criterion is inferred."""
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
        quote = witness["quote"]
        if (
            not isinstance(quote, str)
            or type(witness["start_char"]) is not int
            or type(witness["end_char"]) is not int
            or witness["start_char"] < 0
            or witness["end_char"] - witness["start_char"] != len(quote)
        ):
            return None
        for match in pattern.finditer(quote):
            if re.search(r"(?i:\b(?:not|never|without))\s*$", quote[: match.start()]) or re.match(
                r"\s*(?:±|\+/-|(?i:to\s+\d|and\s+(?:above|below)\b))", quote[match.end() :]
            ):
                return None
            start, end = witness["start_char"] + match.start(), witness["start_char"] + match.end()
            hits[(witness["block_id"], start, end)] = dict(
                block_id=witness["block_id"],
                start_char=start,
                end_char=end,
                source_literal=match.group(),
                quote_sha256=sha256(match.group().encode()).hexdigest(),
            )
    if not hits:
        return None
    return dict(
        policy=POLICY,
        mode="explicit_approximate_transition_label",
        declared_raw=quantity.raw,
        numeric_expression=expression,
        source_scope="unchanged_original_paid_witnesses",
        witnesses=[hits[key] for key in sorted(hits)],
        criterion_inferred=False,
        sample_attribution_inferred=False,
    )
