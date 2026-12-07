from copy import deepcopy
from hashlib import sha256
from types import SimpleNamespace

import pytest

from aps_ner_transition_context_proposal import verify_witness


def source():
    text = "prefix exact source sentence suffix"
    quote = "exact source sentence"
    witness = dict(
        block_id="main:b00011",
        start_char=7,
        end_char=28,
        quote=quote,
        quote_sha256=sha256(quote.encode()).hexdigest(),
    )
    bundle = SimpleNamespace(blocks=[SimpleNamespace(id="main:b00011", text=text)])
    scope = dict(
        passages=[dict(block_id="main:b00011", start_char=0, end_char=len(text))]
    )
    return witness, bundle, scope


def test_real_range_and_paid_scope_both_required():
    witness, bundle, scope = source()
    before = deepcopy(witness)
    verify_witness(witness, bundle, scope)
    assert witness == before


@pytest.mark.parametrize(
    "change",
    [
        dict(start_char=6),
        dict(end_char=29),
        dict(quote="invented source"),
        dict(quote_sha256="0" * 64),
    ],
)
def test_source_text_range_or_digest_mismatch_rejected(change):
    witness, bundle, scope = source()
    with pytest.raises(ValueError, match="outside_original_paid_source"):
        verify_witness(dict(witness, **change), bundle, scope)


def test_quote_exists_but_outside_paid_scope_is_rejected():
    witness, bundle, scope = source()
    scope["passages"][0]["end_char"] = 27
    with pytest.raises(ValueError, match="outside_original_paid_source"):
        verify_witness(witness, bundle, scope)


def test_foreign_block_cannot_borrow_identical_source_text():
    witness, bundle, scope = source()
    with pytest.raises(ValueError, match="unknown_source_block"):
        verify_witness(dict(witness, block_id="other"), bundle, scope)
