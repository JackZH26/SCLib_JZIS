"""The new cohort reaches the existing charged adapter with packed source."""

from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

import aps_ner_cohort500 as cohort
from ingestion.materials_ner import aps_coverage_calibration as coverage
from ingestion.materials_ner import aps_ner_audit as audit, aps_ner_budget as budget
from ingestion.materials_ner.contract import digest
from ingestion.materials_ner.providers import ResponsesProvider
from test_aps_campaign_budget import config
from test_aps_ner_audit import raw_response


@pytest.mark.parametrize("verdict", ["correct", "incorrect", "indeterminate"])
def test_new_coverage_packs_calls_keeps_negatives_and_never_rebills_completed_phase(
    tmp_path, monkeypatch, verdict
):
    (tmp_path / "control").mkdir()
    (tmp_path / "control/SYNTHETIC_ONLY").touch()
    anchor = dict(block_id="b1", block_sha256="a" * 64, start_char=0, end_char=24500)
    block = dict(anchor, locator="synthetic paragraph", text="x" * 24500)
    source = dict(
        batch_id="synthetic-new-cohort",
        cases=[
            dict(
                row_id=str(i),
                doi="10.0000/fixture",
                original_context=[block],
                anchors={digest(anchor): anchor},
                core_to_verify=dict(
                    review_kind="held_candidate",
                    raw_candidate=dict(origin="cited", tc=37 + i),
                ),
            )
            for i in range(3)
        ],
        extraction_response_ids=["prior-extraction"],
        source_reviews=[],
        excluded_nonprimary=[],
    )
    legacy = audit.chunks(source, audit.COVERAGE_ENUM_POLICY)
    assert len(legacy) > 1
    monkeypatch.setattr(
        cohort,
        "coverage_scope",
        lambda root: dict(batch_ids=["synthetic"], new_papers={}),
    )
    monkeypatch.setattr(coverage, "prepare", lambda *a, **kw: deepcopy(source))
    monkeypatch.setattr(coverage, "authorize", lambda *a: None)
    runtime = SimpleNamespace(
        profile={"key_slot": "key-03"},
        credential_instance="synthetic",
        provider=lambda: ResponsesProvider(api_key="synthetic-fixture-token"),
    )
    monkeypatch.setattr(coverage, "load_runtime", lambda *a: runtime)
    monkeypatch.setattr(budget, "validate_budget", lambda *a: config())
    calls = []

    def post(*args, **kwargs):
        calls.append(kwargs["json"])
        packed_source = {
            **source,
            "phase_scope": dict(batch_ids=["synthetic"], new_papers={}),
            "packing_policy": cohort.PACKING,
        }
        (piece,) = audit.chunks(packed_source, audit.COVERAGE_ENUM_POLICY)
        assert len(piece["cases"]) == 3
        assert kwargs["json"] == audit.request_body(
            piece, policy=audit.COVERAGE_ENUM_POLICY
        )
        return httpx.Response(
            200,
            json=raw_response(
                piece, response_id="new-synthetic-response", verdict=verdict
            ),
        )

    monkeypatch.setattr(httpx, "post", post)
    result = coverage.run(
        tmp_path,
        profile_path=tmp_path / "synthetic",
        budget_path=tmp_path / "synthetic",
        phase500=True,
        packing_policy=cohort.PACKING,
    )
    report = json.loads(Path(result["report_path"]).read_text())
    assert len(calls) == 1 and result["cases"] == 3
    assert report["scientific_acceptance"] is False
    assert report["requires_followup"] == (
        [] if verdict == "correct" else ["0", "1", "2"]
    )
    assert all(
        r["disposition"] == ("accepted" if verdict == "correct" else "quarantined")
        for r in report["records"]
    )
    with closing(budget.open_ledger(tmp_path / "ner/campaign")) as db:
        assert budget.totals(db)["reserved_nanodollars"] == 0
        assert db.execute("SELECT count(*) FROM attempts").fetchone()[0] == 1
    with pytest.raises(
        ValueError, match="completed_phase_must_replay_original_requests"
    ):
        coverage.run(
            tmp_path,
            profile_path=tmp_path / "synthetic",
            budget_path=tmp_path / "synthetic",
            phase500=True,
            packing_policy=cohort.PACKING,
        )
    assert len(calls) == 1
