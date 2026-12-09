"""Check new WN packet preservation, disclosed review binding and refusal gates."""

from copy import deepcopy
import importlib.util
import json
import os
from pathlib import Path

import pytest

ROOT = os.environ.get("APS_WN_REVIEWED_TEST_ROOT")
if not ROOT:
    pytest.skip("requires supervised retained APS sources", allow_module_level=True)

from ingestion.materials_ner import aps_wn_reviewed_overlay as m  # noqa: E402
from ingestion.materials_ner import aps_wn_scoped_case_audit as audit  # noqa: E402
from ingestion.materials_ner import aps_ner_audit as paid, aps_review as review  # noqa: E402
from ingestion.materials_ner.contract import canonical, digest  # noqa: E402
from ingestion.materials_ner.sources import Bundle  # noqa: E402


@pytest.fixture(scope="module")
def values():
    inspection, proposal, proof = m.retained_context(Path(ROOT))
    _, projection = m.base.retained_projection(Path(ROOT))
    return inspection, projection, proposal, proof


@pytest.fixture(scope="module")
def target(values):
    compilations, metadata = m.project(*values)
    candidate = next(c for c in compilations[1]["records"] if c["result_id"] == "r2")
    bundle = Bundle.model_validate(values[0]["source_bundle"])
    case = dict(
        row_id="a" * 64,
        doi=m.o.DOI,
        member_sha256=m.base.MEMBER,
        core_to_verify=deepcopy(values[2]["core"]),
        anchors=review._anchors(candidate["graph"], {b.id: b for b in bundle.blocks}),
    )
    return candidate, metadata, case


def test_new_packet_is_from_original_source_and_keeps_all_other_candidates(values):
    original = deepcopy(values)
    compilations, metadata = m.project(*values)
    assert values == original
    originals = [w["original_compilation"] for w in values[0]["windows"]]
    assert sum(len(c["records"]) for c in compilations) == 11
    for i, (old, new) in enumerate(zip(originals, compilations, strict=True)):
        assert {k: v for k, v in old.items() if k != "records"} == {
            k: v for k, v in new.items() if k != "records"
        }
        for a, b in zip(old["records"], new["records"], strict=True):
            if i == 1 and b["result_id"] == "r2":
                assert {
                    k: v for k, v in a.items() if k not in {"graph", "validation"}
                } == {
                    k: v
                    for k, v in b.items()
                    if k not in {"graph", "validation", m.FIELD}
                }
                assert m.base.FIELD not in b
                assert b["graph"] == values[2]["graph"]
                assert b["validation"] == values[2]["validation"]
            else:
                assert a == b
    assert metadata["original_source_result_sha256"] == m.o.FACTS["1:r2"]
    parent = values[0]["original_packet"]
    packet = m.base.packet_for(parent, "f" * 64, compilations)
    assert packet["window_source_chars"] == parent["window_source_chars"]
    for a, b in zip(parent["attempts"], packet["attempts"], strict=True):
        assert {k: v for k, v in a.items() if k != "candidates_sha256"} == {
            k: v for k, v in b.items() if k != "candidates_sha256"
        }


def test_derived_record_is_disclosed_and_never_relabels_provider_output(values, target):
    _, _, case = target
    proof = values[3]
    old = deepcopy(proof["originating_review"])
    mapping = audit.anchor_mapping(case, proof)
    record = audit.derived_record(case, proof, mapping)
    assert record["row_id"] == case["row_id"]
    assert record["verdict"] == "correct"
    assert "not a new provider verdict" in record["rationale"]
    assert record["rationale"] != old["peer_verdict"]["rationale"]
    assert proof["originating_review"] == old
    assert old["peer_verdict"]["row_id"] == m.o.PEER
    assert len(mapping) == 10
    assert set(record["checked_evidence_ids"]) <= set(case["anchors"])


@pytest.mark.parametrize("identity", [m.o.TARGET, m.o.PEER, m.subset.STAGED_TARGET])
def test_old_target_peer_and_old_context_row_cannot_be_new_target(
    values, target, identity
):
    case = deepcopy(target[2])
    case["row_id"] = identity
    with pytest.raises(ValueError, match="new_target_binding_required"):
        audit.derived_record(case, values[3], audit.anchor_mapping(case, values[3]))


@pytest.mark.parametrize(
    "field", ["core", "doi", "member", "anchor", "proof", "mapping"]
)
def test_scoped_record_requires_actual_finite_core_and_checked_target_anchors(
    values, target, field
):
    case = deepcopy(target[2])
    proof = deepcopy(values[3])
    mapping = audit.anchor_mapping(case, proof)
    if field == "core":
        case["core_to_verify"]["tc"]["value"] = 4.0
    elif field == "doi":
        case["doi"] = "10.1103/other"
    elif field == "member":
        case["member_sha256"] = "0" * 64
    elif field == "anchor":
        case["anchors"] = {}
    elif field == "proof":
        proof["claim_subset_verified"] = False
    else:
        next(iter(mapping.values()))["original_checked_peer_anchor_id"] = "0" * 64
    with pytest.raises(ValueError):
        audit.derived_record(case, proof, mapping)


@pytest.mark.parametrize("change", ["core", "graph", "fact", "context", "proof"])
def test_row_attachment_does_not_allow_old_context_or_unbound_science(target, change):
    candidate, metadata, _ = deepcopy(target)
    row = dict(
        core=m.base.held.parent.core(candidate["graph"]),
        source_result_sha256=m.o.FACTS["1:r2"],
    )
    version = 4
    if change == "core":
        row["core"]["tc"]["value"] = 99
    elif change == "graph":
        candidate["graph"]["limitations"].append("changed")
    elif change == "fact":
        row["source_result_sha256"] = "0" * 64
    elif change == "context":
        version = 3
    else:
        candidate[m.FIELD]["reviewed_subset_proof_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        m.attach_row(candidate, row, {"offline_repair": "f" * 64}, version)


@pytest.mark.parametrize(
    "method,schema",
    [
        ("responses_wn_scoped_claim_reuse/2", audit.POLICY),
        ("other/1", audit.POLICY),
        (audit.POLICY, "other/1"),
    ],
)
def test_real_reviewer_rejects_mislabeled_scoped_manifests_before_generic_fallback(
    tmp_path, monkeypatch, method, schema
):
    source = {"cases": []}
    response = {"schema": schema, "scoped_claim_reuse": {}}
    folder = tmp_path
    (folder / "audit-runs").mkdir()
    name = digest(response) + ".json"
    (folder / "audit-runs" / name).write_text(canonical(response))
    (folder / "source-audit-input.json").write_text(canonical(source))
    monkeypatch.setattr(review, "_audit_input", lambda *a: source)
    decision = dict(
        schema="aps-source-review/2",
        reviewer="test",
        reviewer_kind="model_assisted",
        sheet_sha256="x",
        reviewer_provenance=dict(
            model="gpt-6-luna",
            version="gpt-6-luna",
            method=method,
            run_id="x",
            input_sha256=digest(source),
            response_filename=name,
            response_sha256=digest(response),
        ),
    )
    with pytest.raises(ValueError, match="WN scoped review policy mismatch"):
        review._reviewer(tmp_path, folder, {"rows": []}, decision)


@pytest.mark.parametrize("entry", ["public", "internal"])
def test_real_new_case_dispatch_is_denied_before_budget_or_request(
    target, monkeypatch, entry
):
    case = deepcopy(target[2])
    case[m.FIELD] = m.case_contract(target[1])
    source = {"cases": [case]}
    chunk = {"cases": [case]}

    def forbidden(*args, **kwargs):
        pytest.fail("new paid request boundary reached")

    monkeypatch.setattr(paid, "request_body", forbidden)
    monkeypatch.setattr(paid.budget, "open_ledger", forbidden)
    with pytest.raises(ValueError, match="protected_source_new_payment_denied"):
        if entry == "public":
            paid.paid_chunk(Path(ROOT), source, chunk, None, None)
        else:
            paid._paid_chunk_from_source_pin(
                Path(ROOT), source, chunk, None, None, digest(source)
            )


def test_new_release_changes_only_explicit_routes_and_preserves_payment_guard():
    path = (
        Path(__file__).resolve().parents[1] / "aps_ner_prepare_wn_reviewed_release.py"
    )
    spec = importlib.util.spec_from_file_location("wn_reviewed_builder_test", path)
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    site = path.parent.parent
    parent = (
        Path(ROOT).parent
        / "materials-aps-ner-software/releases"
        / builder.PARENT
        / "site"
    )
    original = json.loads((parent.parent / "manifest.json").read_text())["files"]
    content = {k: (parent / k).read_bytes() for k in original}
    transformed = builder.transform(
        content, {n: (site / n).read_bytes() for n in builder.MODULES}
    )
    assert len(transformed) == 281
    assert [k for k in content if content[k] != transformed[k]] == [
        builder.PACKAGE + "aps_candidate_repair.py",
        builder.PACKAGE + "aps_review.py",
    ]
    assert (
        transformed[builder.PACKAGE + "aps_ner_audit.py"]
        == content[builder.PACKAGE + "aps_ner_audit.py"]
    )
    assert b"scoped_claim_reuse" in transformed[builder.PACKAGE + "aps_review.py"]
