"""Finite MgTi2O4 context proposals, separate from immutable provider Facts.

This restores a complete source sentence and adds a scoped ambient witness.
It does not settle sample ownership or supply numerical field/pressure values.
The caller must independently verify every witness against the paid source.
"""

from copy import deepcopy
from hashlib import sha256

POLICY = "aps-mgti2o4-context-literal/1"
# Complete publisher sentences stay in the private source artifacts.
OLD_CONTEXT_SHA256 = "47fb530dc6b506c5ba2f0ad0234eec7013266ede00316d684873450fe85f9448"
AMBIENT_SHA256 = "a1e96ee95e20b6fd892417806c2afa3afc8f740cd52259f5de9d2567b33ba85d"
SOURCE_SUFFIX = " ([00l] direction)."


def require(ok, reason):
    if not ok:
        raise ValueError("aps_transition_context_" + reason)


def checked_witness(witness, expected_sha256, block, passage):
    """Check the complete literal, preserving publisher whitespace and range."""
    require(
        witness["block_id"] == block
        and witness["passage_id"] == passage
        and sha256(witness["reading_quote"].encode()).hexdigest() == expected_sha256
        and " ".join(witness["quote"].split()) == witness["reading_quote"]
        and type(witness["start_char"]) is int
        and type(witness["end_char"]) is int
        and 0 <= witness["start_char"] < witness["end_char"]
        and witness["end_char"] - witness["start_char"] == len(witness["quote"])
        and sha256(witness["quote"].encode()).hexdigest() == witness["quote_sha256"],
        "complete_source_witness_required",
    )
    return dict(passage_id=passage, quote=witness["reading_quote"])


def propose(fact, context, ambient=None):
    require(
        fact["material_as_written"] == "MgTi2O4"
        and fact["origin"] == "measured"
        and isinstance(fact["measurement_context_raw"], str)
        and sha256(fact["measurement_context_raw"].encode()).hexdigest() == OLD_CONTEXT_SHA256,
        "finite_original_context_required",
    )
    require(
        sum(
            e == dict(passage_id="p12", quote=fact["measurement_context_raw"])
            for e in fact["evidence"]
        )
        == 1,
        "retained_provider_quote_required",
    )
    source_context = fact["measurement_context_raw"][:-1] + SOURCE_SUFFIX
    addition = checked_witness(
        context, sha256(source_context.encode()).hexdigest(), "main:b00011", "p12"
    )
    revised = deepcopy(fact)
    revised["measurement_context_raw"] = source_context
    require(addition not in revised["evidence"], "already_proposed")
    revised["evidence"].append(addition)
    witnesses = [deepcopy(context)]
    if ambient is not None:
        require(
            fact["pressure"] is None
            and fact["pressure_regime"] == "explicit_ambient"
            and fact["pressure_statement"] == "at ambient pressure",
            "ambient_must_already_be_declared",
        )
        addition = checked_witness(ambient, AMBIENT_SHA256, "main:b00014", "p15")
        require(addition not in revised["evidence"], "already_proposed")
        revised["evidence"].append(addition)
        witnesses.append(deepcopy(ambient))
    proof = dict(
        policy=POLICY,
        changes=[
            dict(
                path="/measurement_context_raw",
                before=fact["measurement_context_raw"],
                after=revised["measurement_context_raw"],
            ),
            dict(
                path="/evidence",
                action="append_complete_source_literals",
                retained_prefix_length=len(fact["evidence"]),
                added=revised["evidence"][len(fact["evidence"]) :],
            ),
        ],
        source_witnesses=witnesses,
        original_provider_quote_retained=True,
        sample_attribution_inferred=False,
        numeric_pressure_inferred=False,
        numeric_field_inferred=False,
        criterion_changed=False,
        new_source_review_required=True,
        scientific_acceptance=False,
    )
    return revised, proof


def validate_revision(original, revised, proof):
    witnesses = proof["source_witnesses"]
    require(len(witnesses) in (1, 2), "finite_witness_set_required")
    expected, expected_proof = propose(original, *witnesses)
    require(
        revised == expected and proof == expected_proof,
        "revision_changed_unapproved_fields",
    )
