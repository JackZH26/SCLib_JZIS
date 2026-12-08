"""Absolute source and relative coverage references share one strict reader."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "completion_ref_subject", Path(__file__).parents[1] / "aps_ner_completion_ref.py"
)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def sample(root, stage, absolute):
    root = root.resolve(strict=True)
    directory = "mainline-audits" if stage == "source" else "mainline-coverage"
    path = root / "state/campaign" / directory / ("a" * 64) / "complete.json"
    value = dict(
        schema="aps-mainline-source-audit-execution/1"
        if stage == "source"
        else "aps-mainline-coverage-execution/1",
        transaction_key="a" * 64,
        doi="10.1103/synthetic",
        state="model_source_review_complete"
        if stage == "source"
        else "model_coverage_diagnostic_complete",
        scientific_acceptance=False,
        full_paper_recall_measured=False,
        published=False,
        completed_requests=1,
        assessed_nanodollars=1234,
    )
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(value))
    return (
        value,
        path,
        dict(
            path=str(path if absolute else path.relative_to(root)),
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        ),
    )


@pytest.mark.parametrize("stage", ["source", "coverage"])
@pytest.mark.parametrize("absolute", [True, False])
def test_native_reference_resolves_the_existing_result_without_mutation(
    tmp_path, stage, absolute
):
    value, path, ref = sample(tmp_path, stage, absolute)
    before = path.read_bytes()
    assert m.read_completion(tmp_path, ref, doi=value["doi"], stage=stage) == (
        value,
        path,
    )
    assert path.read_bytes() == before


@pytest.mark.parametrize("mutation", ["hash", "doi", "stage", "alias", "traversal"])
def test_changed_identity_path_or_bytes_is_rejected(tmp_path, mutation):
    value, path, ref = sample(tmp_path, "source", True)
    stage, doi = "source", value["doi"]
    if mutation == "hash":
        path.write_bytes(path.read_bytes() + b" ")
    elif mutation == "doi":
        doi = "10.1103/foreign"
    elif mutation == "stage":
        stage = "coverage"
    elif mutation == "alias":
        alias = path.parent / "alias.json"
        alias.symlink_to(path)
        ref["path"] = str(alias)
    else:
        ref["path"] = "../outside/complete.json"
    with pytest.raises(ValueError):
        m.read_completion(tmp_path, ref, doi=doi, stage=stage)


@pytest.mark.parametrize(
    "field,value",
    [
        ("published", True),
        ("scientific_acceptance", True),
        ("completed_requests", True),
        ("assessed_nanodollars", None),
    ],
)
def test_resolver_never_promotes_a_result_or_invents_accounting(tmp_path, field, value):
    data, path, ref = sample(tmp_path, "source", False)
    data[field] = value
    path.write_text(json.dumps(data))
    ref["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError):
        m.read_completion(tmp_path, ref, doi=data["doi"], stage="source")


def test_parked_known_cost_result_remains_parked(tmp_path):
    data, path, ref = sample(tmp_path, "source", True)
    data["state"] = "paper_deferred_no_automatic_retry"
    path.write_text(json.dumps(data))
    ref["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    result, _ = m.read_completion(tmp_path, ref, doi=data["doi"], stage="source")
    assert result["state"] == "paper_deferred_no_automatic_retry"
    assert result["scientific_acceptance"] is result["published"] is False
