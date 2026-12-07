"""Guarded checks of WN source preservation and the actual dispatch boundary."""

from copy import deepcopy
import json
import os
from pathlib import Path

import pytest

ROOT = os.environ.get("APS_WN_OVERLAY_TEST_ROOT")
if not ROOT:
    pytest.skip("requires guarded retained APS sources", allow_module_level=True)

from ingestion.materials_ner import aps_wn_source_overlay as m  # noqa: E402
from ingestion.materials_ner import aps_ner_audit as audit  # noqa: E402
from ingestion.materials_ner.contract import digest  # noqa: E402


@pytest.fixture(scope="module")
def inputs():
    return m.retained_projection(Path(ROOT))


@pytest.fixture(scope="module")
def case():
    path = Path(ROOT) / "reviews" / m.o.BATCH / m.o.SHEET / "source-audit-input.json"
    source = json.loads(path.read_bytes())
    return next(c for c in source["cases"] if c["row_id"] == m.o.TARGET)


def test_only_one_graph_changes_and_all_original_facts_remain(inputs):
    before = deepcopy(inputs)
    compilations, proof = m.project(*inputs)
    assert inputs == before
    assert len(compilations) == 2 and sum(len(c["records"]) for c in compilations) == 11
    originals = [w["original_compilation"] for w in inputs[0]["windows"]]
    for i, compilation in enumerate(compilations):
        assert {k: v for k, v in compilation.items() if k != "records"} == {
            k: v for k, v in originals[i].items() if k != "records"
        }
        for old, new in zip(
            originals[i]["records"], compilation["records"], strict=True
        ):
            if i != 1 or new["result_id"] != "r2":
                assert new == old
            else:
                assert {
                    k: v for k, v in old.items() if k not in {"graph", "validation"}
                } == {
                    k: v
                    for k, v in new.items()
                    if k not in {"graph", "validation", m.FIELD}
                }
                assert new["graph"] == inputs[1]["graph"]
                assert new["validation"]["issues"] == [
                    {"code": "incomplete_extraction", "path": "/"}
                ]
                assert new["graph"]["samples"][0]["target_kind"] == "unresolved"
    assert proof["original_source_result_sha256"] == m.o.FACTS["1:r2"]
    assert proof["original_paid_scope_sha256"] == list(m.o.SCOPES)
    assert (
        proof["old_verdict_reused"] is False and proof["paid_scope_expanded"] is False
    )


@pytest.mark.parametrize(
    "change", ["tc", "scope", "verdict", "candidate", "fact", "peer"]
)
def test_changed_proposal_or_source_cannot_be_packaged(inputs, change):
    inspection, projection = deepcopy(inputs)
    if change == "tc":
        projection["graph"]["results"][0]["quantity"]["value"] = 4.0
    elif change == "scope":
        projection["original_paid_scopes_changed"] = True
    elif change == "verdict":
        projection["new_source_verdict"] = "correct"
    elif change == "candidate":
        inspection["all_paper_candidates"].pop("0:r6")
    elif change == "fact":
        inspection["all_paper_candidates"]["1:r2"]["original_fact"]["origin"] = (
            "computed"
        )
    else:
        projection["payment_denial"]["paid_peer_job_id"] = "0" * 64
    with pytest.raises(ValueError, match="fixed_sources_required"):
        m.project(inspection, projection)


@pytest.mark.parametrize("entry", ["public", "internal"])
@pytest.mark.parametrize("change", ["none", "row_policy", "core", "missing_identity"])
def test_real_dispatch_rejects_before_request_or_reservation(
    case, monkeypatch, entry, change
):
    source_case, chunk_case = deepcopy(case), deepcopy(case)
    policy = audit.ROW_POLICY
    if change == "row_policy":
        source_case["row_id"] = chunk_case["row_id"] = "f" * 64
        policy = "new_fake_policy/99"
    elif change == "core":
        chunk_case["core_to_verify"]["tc"]["value"] = 99
    elif change == "missing_identity":
        chunk_case.pop("doi")
        chunk_case.pop("member_sha256")
    source, chunk = (
        {"batch_id": m.o.BATCH, "cases": [source_case]},
        {"cases": [chunk_case]},
    )

    def forbidden(*args, **kwargs):
        pytest.fail("request/reservation boundary reached")

    monkeypatch.setattr(audit, "request_body", forbidden)
    monkeypatch.setattr(audit.budget, "open_ledger", forbidden)
    with pytest.raises(ValueError, match="protected_source_new_payment_denied"):
        if entry == "public":
            audit.paid_chunk(Path(ROOT), source, chunk, None, None, policy=policy)
        else:
            audit._paid_chunk_from_source_pin(
                Path(ROOT), source, chunk, None, None, digest(source), policy=policy
            )


def test_unrelated_paper_keeps_existing_admission_path(case, monkeypatch):
    other = {
        **deepcopy(case),
        "doi": "10.1103/unrelated",
        "member_sha256": "0" * 64,
        "row_id": "e" * 64,
    }
    source, chunk = {"cases": [other]}, {"cases": [other]}

    def existing_boundary(*args, **kwargs):
        raise RuntimeError("existing_request_boundary")

    monkeypatch.setattr(audit, "request_body", existing_boundary)
    with pytest.raises(RuntimeError, match="existing_request_boundary"):
        audit.paid_chunk(Path(ROOT), source, chunk, None, None)


def test_packet_preserves_paid_attempt_identity_and_scopes(inputs):
    compilations, _ = m.project(*inputs)
    parent = inputs[0]["original_packet"]
    packet = m.packet_for(parent, "f" * 64, compilations)
    assert packet["window_source_chars"] == parent["window_source_chars"]
    for old, new in zip(parent["attempts"], packet["attempts"], strict=True):
        assert {k: v for k, v in old.items() if k != "candidates_sha256"} == {
            k: v for k, v in new.items() if k != "candidates_sha256"
        }
    assert packet["attempts"][0] == parent["attempts"][0]
    assert packet["scientific_acceptance"] is False and packet["published"] is False
