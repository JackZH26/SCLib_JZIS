"""Keep source compatibility separate from acceptance and fresh native authority."""

from copy import deepcopy
import importlib.util
import json
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / "aps_ner_wn_native_compatibility.py"
SPEC = importlib.util.spec_from_file_location("wn_native_test", PATH)
c = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(c)


def proof():
    before = {"production": "unchanged"}
    source = dict(
        release=c.CANDIDATE,
        wn_row=c.TARGET,
        denominator=15,
        wn_rows=11,
        new_verdict=None,
        accepted_handoff_present=False,
        reused_verdicts=dict(correct=13, incorrect=0, indeterminate=1),
        accepted={
            k: dict(handoff_sha256=p, row_count=n)
            for k, (p, n, _) in c.HANDOFFS.items()
        },
    )
    value = dict(
        schema="aps-wn-native-source-compatibility/1",
        phase="source-replay",
        entrypoint_sha256=c.hashlib.sha256(PATH.read_bytes()).hexdigest(),
        active_release=c.ACTIVE,
        candidate_release=c.CANDIDATE,
        wn_stage_sha256=c.STAGE,
        before_state_sha256=c.digest(before),
        source_replay=source,
        native_replays=[
            dict(release=r, source_sha256=c.TA_SEMANTIC, rows=2, imported_files=5)
            for r in (c.ACTIVE, c.CANDIDATE)
        ],
        protected_state_unchanged=True,
        history_unchanged=True,
        transferable_capsule_saved=False,
        provider_calls=0,
        sql_connections=0,
    )
    return value, before


def test_prior_proof_retains_pending_and_accepted_scopes():
    value, before = proof()
    original = deepcopy(value)
    c.validate_source(value, before)
    assert value == original


@pytest.mark.parametrize(
    "field",
    [
        "phase",
        "candidate",
        "stage",
        "production",
        "verdict",
        "denominator",
        "accepted_wn",
        "retained_indeterminate",
        "vp_count",
        "clbr_pin",
        "native_source",
        "native_pair",
        "native_rows",
        "transferable",
        "calls",
        "sql",
        "history",
    ],
)
def test_wrong_or_promoted_scope_is_rejected_even_if_rehashed(field):
    value, before = proof()
    if field == "phase":
        value["phase"] = "capsule"
    elif field == "candidate":
        value["candidate_release"] = "unknown"
    elif field == "stage":
        value["wn_stage_sha256"] = "different"
    elif field == "production":
        before["production"] = "changed"
    elif field == "verdict":
        value["source_replay"]["new_verdict"] = "correct"
    elif field == "denominator":
        value["source_replay"]["denominator"] = 14
    elif field == "accepted_wn":
        value["source_replay"]["accepted_handoff_present"] = True
    elif field == "retained_indeterminate":
        value["source_replay"]["reused_verdicts"]["indeterminate"] = 0
    elif field == "vp_count":
        value["source_replay"]["accepted"]["vp"]["row_count"] = 8
    elif field == "clbr_pin":
        value["source_replay"]["accepted"]["clbr"]["handoff_sha256"] = "old"
    elif field == "native_source":
        value["native_replays"][1]["source_sha256"] = "changed"
    elif field == "native_pair":
        value["native_replays"].pop()
    elif field == "native_rows":
        value["native_replays"][1]["rows"] = 3
    elif field == "transferable":
        value["transferable_capsule_saved"] = True
    elif field == "calls":
        value["provider_calls"] = 1
    elif field == "sql":
        value["sql_connections"] = 1
    else:
        value["history_unchanged"] = False
    c.digest(value)
    with pytest.raises(ValueError, match="aps_wn_native_"):
        c.validate_source(value, before)


def test_missing_reference_must_be_the_intended_gate(tmp_path):
    missing = tmp_path / "handoff.json"
    result = c.missing_reference(lambda: missing.read_bytes(), missing)
    assert result["error"] == "FileNotFoundError"
    with pytest.raises(ValueError, match="wrong_missing_reference"):
        c.missing_reference(lambda: (tmp_path / "elsewhere").read_bytes(), missing)
    with pytest.raises(ValueError, match="pending_reference_accepted"):
        c.missing_reference(lambda: {}, missing)


def put(root, rel, value):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


@pytest.mark.parametrize(
    "acceptance,synthetic", [(False, False), (False, True), (True, True)]
)
def test_actual_staging_rejects_unaccepted_or_synthetic_evaluation(
    tmp_path, acceptance, synthetic
):
    from ingestion.materials_ner import aps_ner_staging as staging

    batch, sheet, decision = "a" * 64, "b" * 64, "c" * 64
    evaluation = dict(scientific_acceptance=acceptance, synthetic_only=synthetic)
    handoff = dict(
        schema="aps-private-reviewed-handoff/1",
        source_class="aps_harvest",
        destination="local_only",
        database_committed=False,
        published=False,
        batch_id=batch,
        review_sheet_sha256=sheet,
        decision_sha256=decision,
        evaluation_sha256=c.digest(evaluation),
        rows=[],
    )
    pin = c.digest(handoff)
    put(tmp_path, "imports/reviewed-handoffs/" + pin + ".json", handoff)
    folder = "reviews/" + batch + "/" + sheet + "/"
    put(
        tmp_path,
        folder + "final-decision.json",
        dict(sheet_sha256=sheet, decision_sha256=decision),
    )
    put(tmp_path, folder + "evaluation-" + decision + ".json", evaluation)
    with pytest.raises(ValueError, match="handoff evaluation was not accepted"):
        staging.stage_handoff(tmp_path, pin)
    assert not (tmp_path / "imports/canonical-staging").exists()


def test_actual_native_worker_refuses_source_packet_without_staging(tmp_path):
    worker_path = PATH.with_name("aps_ner_verified_source_worker.py")
    spec = importlib.util.spec_from_file_location(
        "wn_actual_native_worker_test", worker_path
    )
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    with pytest.raises(FileNotFoundError):
        worker.verify_staging(tmp_path, "d" * 64)


def test_actual_staging_missing_handoff_keeps_wrapped_hold(tmp_path):
    from ingestion.materials_ner import aps_ner_staging as staging

    pin = "e" * 64
    expected = tmp_path / "imports/reviewed-handoffs" / (pin + ".json")
    result = c.missing_reference(lambda: staging.stage_handoff(tmp_path, pin), expected)
    assert result["error"] == "WorkflowHold"
    assert result["cause"] == "missing regular file: " + expected.name


def test_arbitrary_hold_cannot_count_as_the_pending_reference_gate(tmp_path):
    from ingestion.materials_ner.aps_control import WorkflowHold

    def unrelated():
        raise WorkflowHold("unrelated source error")

    with pytest.raises(ValueError, match="wrong_missing_reference"):
        c.missing_reference(unrelated, tmp_path / "absent.json")
