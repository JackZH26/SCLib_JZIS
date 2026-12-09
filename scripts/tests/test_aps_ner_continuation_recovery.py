"""Keep a failed prefix and real successor distinct, including every paper."""

from copy import deepcopy
import hashlib
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import aps_ner_continuation as native
import aps_ner_continuation_recovery as subject
import aps_ner_completed_source_worker as history


@pytest.fixture
def case(tmp_path, monkeypatch):
    fixture_code = tmp_path / "synthetic-native" / "aps_ner_continuation.py"
    fixture_code.parent.mkdir()
    fixture_code.write_text("# Explicit synthetic code-location fixture.\n")
    (fixture_code.parent / "capsule.json").write_bytes(b"{}")
    monkeypatch.setattr(native, "__file__", str(fixture_code))
    rows = [
        dict(
            ordinal=i,
            doi=f"10.1103/synthetic-{i}",
            state="awaiting_source_review" if i < 780 else "pending",
            batch_id=None,
            packet_path=None,
            details=None,
        )
        for i in range(28307)
    ]
    for row in rows[780:800]:
        row.update(state="captured", batch_id="batch")
    shared = dict(
        schema=native.SCHEMA,
        parent_release=native.PARENT,
        automatic_paid_retry=False,
        published=False,
        key_slot="key-03",
        original500_sha256=native.pin(rows[:500]),
        inventory_sha256=native.pin([[r["ordinal"], r["doi"]] for r in rows]),
        capsule_sha256=hashlib.sha256(b"{}").hexdigest(),
    )

    def plan(start):
        return dict(
            **shared,
            start=start,
            end=800,
            selected=[[r["ordinal"], r["doi"], r["batch_id"]] for r in rows[start:800]],
        )

    original, successor = plan(780), plan(792)

    def put(relative, value):
        p = tmp_path / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(subject.encoded(value))
        return subject.reference(tmp_path, p)

    op, sp = native.pin(original), native.pin(successor)
    record = dict(
        schema=subject.SCHEMA,
        original_plan_ref=put(f"control/continuations/{op}.json", original),
        successor_plan_ref=put(f"control/continuations/{sp}.json", successor),
        original_failed_status_ref=put(
            f"state/campaign/continuations/{op}/status.json",
            dict(
                state="global_hold",
                reason="[Errno 1] Operation not permitted",
                automatic_reentry=False,
            ),
        ),
        successor_status_ref=put(
            f"state/campaign/continuations/{sp}/status.json",
            dict(
                state="completed_extraction_slice",
                plan_sha256=sp,
                papers=8,
                scientific_acceptance=False,
                published=False,
            ),
        ),
        prefix_end=792,
        missing_resource_ordinal=791,
        members=[],
        original_failed_status_preserved=True,
        automatic_paid_retry=False,
        scientific_acceptance=False,
        published=False,
    )
    for ordinal in range(780, 800):
        origin = op if ordinal < 792 else sp
        folder = f"state/campaign/continuations/{origin}/papers/"
        packet = dict(
            doi=rows[ordinal]["doi"],
            batch_id="batch",
            state="awaiting_source_review",
            receipt_path=str(tmp_path / f"packet-{ordinal}.json"),
            total_windows=1,
            attempts=[dict(eligible_rows=1)],
        )
        packet_ref = put(folder + f"{ordinal}-result.json", packet)
        put(
            f"packet-{ordinal}.json",
            {k: v for k, v in packet.items() if k != "receipt_path"},
        )
        done = dict(
            ordinal=ordinal,
            doi=packet["doi"],
            state=packet["state"],
            exception_task=None,
            scientific_acceptance=False,
            published=False,
            packet=dict(
                path=str(tmp_path / packet_ref["path"]), sha256=packet_ref["sha256"]
            ),
        )
        resource = (
            None
            if ordinal == 791
            else put(
                folder + f"{ordinal}-resources.json",
                dict(exit_code=0, emergency_hold=None),
            )
        )
        record["members"].append(
            dict(
                ordinal=ordinal,
                origin_plan_sha256=origin,
                complete_ref=put(folder + f"{ordinal}-complete.json", done),
                packet_ref=packet_ref,
                resource_ref=resource,
            )
        )
        rows[ordinal].update(
            state=packet["state"],
            packet_path=packet["receipt_path"],
            details=native.encoded(
                dict(
                    windows=1,
                    candidates=1,
                    continuation_sha256=origin,
                    exception_task=None,
                )
            ).decode(),
        )
    ref = put("recovery.json", record)

    def project(value=None):
        return subject._project(
            tmp_path,
            value or record,
            rows,
            native,
            lambda r: subject.read_ref(tmp_path, r),
        )

    return tmp_path, record, ref, rows, project, put


def test_twelve_and_eight_preserve_the_actual_twenty_origins(case):
    root, record, _, rows, project, _ = case
    before = {p: p.read_bytes() for p in root.rglob("*.json")}
    result = project()
    assert (result["start"], result["prefix_end"], result["end"]) == (780, 792, 800)
    assert list(result["member_origins"]) == list(range(780, 800))
    assert [v["expected_row"] for v in result["member_origins"].values()] == rows[
        780:800
    ]
    assert [v["plan_sha256"] for v in result["member_origins"].values()] == [
        record["original_plan_ref"]["sha256"]
    ] * 12 + [record["successor_plan_ref"]["sha256"]] * 8
    result["member_origins"][780]["complete_ref"]["sha256"] = "mutated"
    assert project()["member_origins"][780]["complete_ref"]["sha256"] != "mutated"
    assert {p: p.read_bytes() for p in root.rglob("*.json")} == before


@pytest.mark.parametrize(
    "field", ["scientific_acceptance", "published", "automatic_paid_retry"]
)
def test_recovery_cannot_grant_acceptance_or_retry(case, field):
    _, record, _, _, project, _ = case
    changed = deepcopy(record)
    changed[field] = True
    with pytest.raises(ValueError, match="authority"):
        project(changed)


@pytest.mark.parametrize(
    "mutation",
    [
        "missing",
        "duplicate",
        "reorder",
        "origin",
        "foreign_complete",
        "foreign_packet",
        "missing_resource",
        "fabricate_791",
        "split",
        "split_type",
    ],
)
def test_scope_gaps_aliases_and_missing_resources_fail_closed(case, mutation):
    _, record, _, _, project, _ = case
    value = deepcopy(record)
    if mutation == "missing":
        value["members"].pop()
    elif mutation == "duplicate":
        value["members"][-1] = deepcopy(value["members"][0])
    elif mutation == "reorder":
        value["members"].reverse()
    elif mutation == "origin":
        value["members"][0]["origin_plan_sha256"] = value["successor_plan_ref"][
            "sha256"
        ]
    elif mutation == "foreign_complete":
        value["members"][0]["complete_ref"]["path"] = "foreign.json"
    elif mutation == "foreign_packet":
        value["members"][0]["packet_ref"]["path"] = "foreign.json"
    elif mutation == "missing_resource":
        value["members"][0]["resource_ref"] = None
    elif mutation == "fabricate_791":
        value["members"][11]["resource_ref"] = value["members"][10]["resource_ref"]
    elif mutation == "split":
        value["prefix_end"] = 791
    else:
        value["prefix_end"] = "792"
    with pytest.raises(ValueError):
        project(value)


@pytest.mark.parametrize(
    "field", ["ordinal", "doi", "state", "batch_id", "packet_path", "details"]
)
def test_every_live_queue_field_remains_bound(case, field):
    _, _, _, rows, project, _ = case
    rows[796][field] = "changed"
    with pytest.raises((ValueError, IndexError)):
        project()


@pytest.mark.parametrize(
    "where,field,value",
    [
        ("complete_ref", "scientific_acceptance", True),
        ("complete_ref", "published", True),
        ("complete_ref", "doi", "foreign"),
        ("complete_ref", "state", "accepted"),
        ("packet_ref", "total_windows", 2),
        ("packet_ref", "batch_id", "foreign"),
        ("resource_ref", "exit_code", 1),
        ("resource_ref", "emergency_hold", "unknown"),
    ],
)
def test_rehashed_member_evidence_still_has_to_match_native_disposition(
    case, where, field, value
):
    root, record, _, _, project, put = case
    changed = deepcopy(record)
    member = changed["members"][0]
    original = subject.read_ref(root, member[where])
    original[field] = value
    member[where] = put(member[where]["path"], original)
    with pytest.raises(ValueError):
        project(changed)


@pytest.mark.parametrize(
    "which,changes",
    [
        ("original_failed_status_ref", dict(state="completed_extraction_slice")),
        ("original_failed_status_ref", dict(reason="unknown source failure")),
        ("original_failed_status_ref", dict(automatic_reentry=True)),
        ("successor_status_ref", dict(papers=20)),
        ("successor_status_ref", dict(state="global_hold")),
        ("successor_status_ref", dict(published=True)),
    ],
)
def test_failure_and_successor_status_are_never_conflated(case, which, changes):
    root, record, _, _, project, put = case
    changed = deepcopy(record)
    obj = subject.read_ref(root, changed[which])
    obj.update(changes)
    changed[which] = put(changed[which]["path"], obj)
    with pytest.raises(ValueError):
        project(changed)


def test_read_refs_reject_changed_bytes_aliases_and_escape(tmp_path):
    p = tmp_path / "data.json"
    p.write_text("{}")
    ref = subject.reference(tmp_path, p)
    p.write_text('{"changed":true}')
    with pytest.raises(ValueError, match="reference_changed"):
        subject.read_ref(tmp_path, ref)
    alias = tmp_path / "alias.json"
    alias.symlink_to(p)
    with pytest.raises(ValueError, match="reference_alias"):
        subject.read_ref(tmp_path, dict(path="alias.json", sha256=subject.pin({})))
    with pytest.raises(ValueError, match="reference_path"):
        subject.read_ref(tmp_path, dict(path="../escape", sha256="f" * 64))


def test_paid_snapshot_parser_preserves_original_native_function():
    original = native.replay_paid
    replay = subject.snapshot_replayer(native)
    assert native.replay_paid is original and replay is not original
    assert replay.__code__.co_varnames[:4] == ("root", "packet", "summary", "entries")
    assert (
        "ledger" not in replay.__code__.co_names
        and "ledger" in original.__code__.co_names
    )
    assert replay.__globals__["__file__"] == native.__file__


def foreign_replayer(root, packet):
    raise AssertionError("must not execute")


def test_modified_native_parser_is_rejected(monkeypatch):
    monkeypatch.setattr(native, "replay_paid", foreign_replayer)
    with pytest.raises(ValueError, match="native_replayer_changed"):
        subject.snapshot_replayer(native)


def test_legacy_history_reader_still_rejects_the_partial_prefix(case):
    root, _, _, rows, _, _ = case
    with pytest.raises(ValueError, match="completed_progress_gap"):
        history.queue_progress(root, rows, 780, native)


def test_explicit_history_recovery_keeps_both_statuses_and_each_plan(case, monkeypatch):
    root, record, ref, rows, project, _ = case
    projected = project()
    projected["record_ref"] = ref
    monkeypatch.setattr(subject, "validate", lambda *a, **kw: deepcopy(projected))
    expected, proofs = history.queue_progress(root, rows, 780, native, recovery_ref=ref)
    assert [expected[i] for i in range(780, 800)] == rows[780:800]
    assert len(proofs) == 20
    assert all(p["partial_prefix_recovery_ref"] == ref for p in proofs[:12])
    assert all("partial_prefix_recovery_ref" not in p for p in proofs[12:])
    assert (
        subject.read_ref(root, record["original_failed_status_ref"])["state"]
        == "global_hold"
    )
    assert not (
        root
        / f"state/campaign/continuations/{record['original_plan_ref']['sha256']}/papers/791-resources.json"
    ).exists()


def test_explicit_recovery_does_not_hide_overlapping_complete_plans(case, monkeypatch):
    root, record, ref, rows, project, put = case
    projected = project()
    projected["record_ref"] = ref
    monkeypatch.setattr(subject, "validate", lambda *a, **kw: deepcopy(projected))
    plan = subject.read_ref(root, record["original_plan_ref"])
    plan["end"] = 792
    plan["selected"] = plan["selected"][:12]
    digest = native.pin(plan)
    put(f"control/continuations/{digest}.json", plan)
    put(
        f"state/campaign/continuations/{digest}/status.json",
        dict(state="completed_extraction_slice", plan_sha256=digest, papers=12),
    )
    with pytest.raises(ValueError, match="ambiguous_completed_progress"):
        history.queue_progress(root, rows, 780, native, recovery_ref=ref)


def test_full_batch_review_build_uses_each_real_origin_and_keeps_twenty_members(
    case, monkeypatch
):
    transfer = pytest.importorskip("ingestion.materials_ner.aps_transfer")
    import aps_ner_mainline_review as review

    root, record, ref, rows, project, _ = case
    projected = project()
    projected["record_ref"] = ref
    monkeypatch.setattr(subject, "validate", lambda *a, **kw: deepcopy(projected))
    monkeypatch.setattr(native, "rows", lambda *a: deepcopy(rows))
    manifest = dict(
        entries=[
            dict(doi=r["doi"], capture_id=str(r["ordinal"]), sha256="b" * 64)
            for r in rows[780:800]
        ]
    )
    monkeypatch.setattr(transfer, "read_local_manifest", lambda *a: deepcopy(manifest))
    seen = []
    monkeypatch.setattr(
        review, "validate", lambda root, scope: seen.append(deepcopy(scope))
    )
    plan_path = root / record["original_plan_ref"]["path"]
    with pytest.raises(ValueError, match="slice_not_complete"):
        review.build(root, plan_path)
    scopes = review.build(root, plan_path, recovery_ref=ref)
    assert len(scopes) == len(seen) == 20
    for scope in seen:
        assert scope["batch_denominator"] == len(scope["members"]) == 20
        assert scope["continuation_recovery_ref"] == ref
        assert [m["complete_ref"] for m in scope["members"]] == [
            m["complete_ref"] for m in record["members"]
        ]
        assert scope["scientific_acceptance"] is False and scope["published"] is False


def test_coverage_cohort_preserves_the_same_full_recovery_membership(case, monkeypatch):
    transfer = pytest.importorskip("ingestion.materials_ner.aps_transfer")
    capacity = pytest.importorskip("ingestion.materials_ner.aps_capacity")
    import aps_ner_mainline_coverage as coverage

    root, record, ref, rows, project, _ = case
    projected = project()
    projected["record_ref"] = ref
    monkeypatch.setattr(subject, "validate", lambda *a, **kw: deepcopy(projected))
    monkeypatch.setattr(native, "rows", lambda *a: deepcopy(rows))
    manifest = dict(entries=[dict(doi=r["doi"]) for r in rows[780:800]])
    monkeypatch.setattr(transfer, "read_local_manifest", lambda *a: deepcopy(manifest))

    def write(root, path, raw):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)

    monkeypatch.setattr(capacity, "capacity_write", write)
    plan_path = root / record["original_plan_ref"]["path"]
    with pytest.raises(ValueError, match="cohort_not_complete"):
        coverage.prepare_cohort(root, plan_path)
    value = subject.read_ref(
        root, coverage.prepare_cohort(root, plan_path, recovery_ref=ref)
    )
    assert value["paper_denominator"] == len(value["members"]) == 20
    assert value["continuation_recovery_ref"] == ref
    assert [m["complete_ref"] for m in value["members"]] == [
        m["complete_ref"] for m in record["members"]
    ]
    assert value["scientific_acceptance"] is False and value["published"] is False
