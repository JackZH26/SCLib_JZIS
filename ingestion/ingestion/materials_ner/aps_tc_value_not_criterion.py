"""Opt-in removal of a temperature-report sentence misfiled as a criterion.

This narrow proposal does not infer an onset, midpoint or zero-resistance rule.
The unchanged quotation still supports Tc, sample and measurement context. The
caller must bind the original archive and paid scope and independently review
other possible definitions. This module asserts no whole-paper/SI absence.
"""

from copy import deepcopy
from hashlib import sha256
import math
import re

from .contract import Quantity

POLICY = "aps-source-tc-value-not-criterion-proposal/1"
NAMED = re.compile(
    r"The Tc of this sample, named (?P<sample>[A-Za-z0-9._-]+), was "
    r"(?P<number>\d+(?:\.\d+)?) (?P<unit>mK|K) \[Fig\. \d+\([a-z]\)\]\."
)
ZERO_FIELD = re.compile(
    r"The critical temperature \(Tc\) of the superconducting transition "
    r"at zero magnetic field is (?P<number>\d+(?:\.\d+)?) (?P<unit>mK|K)\."
)


def propose(original, witnesses):
    """Change only criterion_raw to None, retaining its source quotation."""
    if original.get("origin") != "measured" or original.get("tc_criterion") != "unspecified":
        raise ValueError("aps_tc_value_primary_unspecified_required")
    literal = original.get("criterion_raw")
    if not isinstance(literal, str):
        raise ValueError("aps_tc_value_complete_sentence_required")
    normalized = " ".join(literal.split())
    named, zero = NAMED.fullmatch(normalized), ZERO_FIELD.fullmatch(normalized)
    match = named or zero
    if match is None:
        raise ValueError("aps_tc_value_complete_sentence_required")
    tc = Quantity.model_validate(original["tc"])
    if (
        tc.status != "reported"
        or tc.relation != "exact"
        or not math.isfinite(float(match["number"]))
        or tc.value != float(match["number"])
        or tc.unit != match["unit"]
        or tc.approximate is not False
        or tc.uncertainty is not None
        or tc.lower is not None
        or tc.upper is not None
        or tc.raw.split() != [match["number"], match["unit"]]
    ):
        raise ValueError("aps_tc_value_original_operand_required")
    context = original.get("sample_context")
    sample = context.split(";", 1)[0].strip() if isinstance(context, str) else ""
    if not re.fullmatch(r"[A-Za-z0-9._-]+", sample) or (named and named["sample"] != sample):
        raise ValueError("aps_tc_value_named_sample_required")
    pattern = re.compile(r"(?<!\w)" + r"\s+".join(re.escape(p) for p in literal.split()))
    hits = {}
    for witness in witnesses:
        quote = witness["quote"]
        for hit in pattern.finditer(quote):
            if re.search(r"(?i:\b(?:not|never|incorrectly))\s*$", quote[: hit.start()]):
                raise ValueError("aps_tc_value_negated_source")
            start = witness["start_char"] + hit.start()
            end = witness["start_char"] + hit.end()
            if zero and not any(
                w["block_id"] == witness["block_id"]
                and re.search(
                    r"In\s+this\s+device\s+\(named\s+" + re.escape(sample) + r"\)", w["quote"]
                )
                for w in witnesses
            ):
                raise ValueError("aps_tc_value_same_block_sample_required")
            hits[(witness["block_id"], start, end)] = dict(
                policy=POLICY,
                source_literal=hit.group(),
                block_id=witness["block_id"],
                start_char=start,
                end_char=end,
                quote_sha256=sha256(hit.group().encode()).hexdigest(),
                statement_kind="sample_tc_value" if named else "zero_field_tc_value",
                sample_label=sample,
                source_scope="unchanged_original_witness",
                removed_field="criterion_raw",
                preserved_classification="unspecified",
                global_criterion_absence_asserted=False,
            )
    if len(hits) != 1:
        raise ValueError("aps_tc_value_unique_original_witness_required")
    revised = deepcopy(original)
    revised["criterion_raw"] = None
    return revised, next(iter(hits.values()))
