"""Explicit read-only recovery of the original C15 twelve-plus-eight papers.

No controller status, paid identity, queue row or scientific result is rewritten.
The recovery is evidence for progress and batch membership, never acceptance.
"""

from copy import deepcopy
import hashlib
import inspect
import json
from pathlib import Path

SCHEMA = "aps-continuation-recovery/1"
FAILED = "f9b7c86ca5dd5e377ed95d51174f66a1d46a99c108ceefbdbea9fb9c3cae8087"
SUCCESSOR = "57f4effa90cb0cadfff2815c60ea8b744c09901521d60af9d6e9fa7676fb69bf"
CONTINUATION = "fff82e8ff3ffd4e200df418d5f0913f3b4c78276655284f9f05e5aadd01d695d"
NATIVE_FILE = "ba9fe26c229f6ded4af609e9eb24ef7f910ca53dfb2560b7e2cc9448804eaa22"
REPLAY = "1737e4593dafb6ba0676a3a031d933488621b00700f036279d82094adfd72be8"
PINS = {
    "prefix_reconciliation_ref": (
        "reports/aps-c15-paid-prefix-reconciliation-20261208.json",
        "1b001245af0f3c3aaa9a552f5da98ce6dcec603f830a2e35c21494bb61116997",
    ),
    "signal_tests_ref": (
        "reports/aps-signal-exit-tests-proof-20261208.json",
        "7e1da6826d1a93ccead879298021cacc60d8fded603312d6991afcc907c4dd55",
    ),
    "controller_tests_ref": (
        "reports/aps-signal-controller-tests-proof-20261208.json",
        "795c88cc1f43316bf6085989e59ec8a26ccc4ece49b76ceff78a1b2dedd29fc7",
    ),
    "successor_launch_ref": (
        "reports/aps-mainline-792-800-signal-launch-20261208.json",
        "621ab15d5d8442e9e699b87ad072a04c4b665faba8efd3cfba02f3922216e3be",
    ),
    "original_failed_status_ref": (
        f"state/campaign/continuations/{FAILED}/status.json",
        "56b1280c7392ede5ad8085289e4b1f1754286e90ade1230bec84bf73049b9160",
    ),
    "original_traceback_ref": (
        "reports/aps-mainline-780-800-run-20261208.log.stderr",
        "cc797458ff35e76d77e6db8a7d470a13d3afce98037e1c15ce9077b6c802c10d",
    ),
}


def require(ok, reason):
    if not ok:
        raise ValueError("aps_continuation_recovery_" + reason)


def encoded(value):
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode()


def pin(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def reference(root, path):
    path = Path(path)
    require(
        path.is_relative_to(root)
        and path.resolve(strict=True) == path
        and path.is_file(),
        "reference_alias",
    )
    return dict(
        path=str(path.relative_to(root)),
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )


def read_ref(root, ref, *, binary=False):
    relative = Path(ref["path"])
    require(not relative.is_absolute() and ".." not in relative.parts, "reference_path")
    path = root / relative
    require(reference(root, path) == ref, "reference_changed")
    raw = path.read_bytes()
    return raw if binary else json.loads(raw)


def build(root):
    """Describe only the exact, already completed and reconciled C15 case."""
    root = Path(root)
    members = []
    for ordinal in range(780, 800):
        origin = FAILED if ordinal < 792 else SUCCESSOR
        folder = root / "state/campaign/continuations" / origin / "papers"
        members.append(
            dict(
                ordinal=ordinal,
                origin_plan_sha256=origin,
                complete_ref=reference(root, folder / f"{ordinal}-complete.json"),
                packet_ref=reference(root, folder / f"{ordinal}-result.json"),
                resource_ref=None
                if ordinal == 791
                else reference(root, folder / f"{ordinal}-resources.json"),
            )
        )
    return dict(
        schema=SCHEMA,
        original_plan_ref=reference(
            root, root / "control/continuations" / (FAILED + ".json")
        ),
        successor_plan_ref=reference(
            root, root / "control/continuations" / (SUCCESSOR + ".json")
        ),
        successor_status_ref=reference(
            root, root / "state/campaign/continuations" / SUCCESSOR / "status.json"
        ),
        **{key: dict(path=value[0], sha256=value[1]) for key, value in PINS.items()},
        prefix_end=792,
        members=members,
        missing_resource_ordinal=791,
        original_failed_status_preserved=True,
        automatic_paid_retry=False,
        scientific_acceptance=False,
        published=False,
    )


def _project(root, record, current, continuation, load):
    """Pure structural projection; the public validator also replays paid IO."""
    require(
        record["schema"] == SCHEMA
        and record["automatic_paid_retry"] is False
        and record["scientific_acceptance"] is False
        and record["published"] is False
        and record["original_failed_status_preserved"] is True,
        "authority",
    )
    original, successor = [
        load(record[n]) for n in ("original_plan_ref", "successor_plan_ref")
    ]
    original_pin, successor_pin = [
        record[n]["sha256"] for n in ("original_plan_ref", "successor_plan_ref")
    ]
    require(
        pin(original) == original_pin and pin(successor) == successor_pin, "plan_digest"
    )
    continuation.verify_scope(original, current)
    continuation.verify_scope(successor, current)
    start, end, split = original["start"], original["end"], record["prefix_end"]
    require(
        type(split) is int
        and start < split < end
        and successor["start"] == split
        and successor["end"] == end
        and successor["capsule_sha256"] == original["capsule_sha256"],
        "partition",
    )
    require(
        successor["selected"] == original["selected"][split - start :],
        "successor_members",
    )
    failed, completed = [
        load(record[n]) for n in ("original_failed_status_ref", "successor_status_ref")
    ]
    require(
        failed["state"] == "global_hold"
        and failed["reason"] == "[Errno 1] Operation not permitted"
        and failed["automatic_reentry"] is False,
        "original_failure",
    )
    require(
        completed["state"] == "completed_extraction_slice"
        and completed["plan_sha256"] == successor_pin
        and completed["papers"] == end - split
        and completed["scientific_acceptance"] is False
        and completed["published"] is False,
        "successor_status",
    )
    require(
        record["missing_resource_ordinal"] == split - 1
        and len(record["members"]) == end - start
        and [m["ordinal"] for m in record["members"]] == list(range(start, end)),
        "member_partition",
    )
    origins = {}
    for member in record["members"]:
        ordinal = member["ordinal"]
        origin = original_pin if ordinal < split else successor_pin
        require(member["origin_plan_sha256"] == origin, "origin_plan")
        folder = f"state/campaign/continuations/{origin}/papers/"
        require(
            member["complete_ref"]["path"] == folder + f"{ordinal}-complete.json"
            and member["packet_ref"]["path"] == folder + f"{ordinal}-result.json",
            "foreign_member",
        )
        done, packet = load(member["complete_ref"]), load(member["packet_ref"])
        row = current[ordinal]
        require(
            done["ordinal"] == ordinal
            and done["doi"] == row["doi"] == packet["doi"]
            and done["state"] == packet["state"] == "awaiting_source_review"
            and done["exception_task"] is None
            and done["scientific_acceptance"] is False
            and done["published"] is False,
            "member_completion",
        )
        require(
            done["packet"]
            == dict(
                path=str(root / member["packet_ref"]["path"]),
                sha256=member["packet_ref"]["sha256"],
            )
            and len(packet["attempts"]) == packet["total_windows"] > 0,
            "member_packet",
        )
        expected = dict(
            ordinal=ordinal,
            doi=packet["doi"],
            state=done["state"],
            batch_id=packet["batch_id"],
            packet_path=packet.get("receipt_path"),
            details=continuation.encoded(
                dict(
                    windows=packet["total_windows"],
                    candidates=sum(
                        a.get("eligible_rows", 0) for a in packet["attempts"]
                    ),
                    continuation_sha256=origin,
                    exception_task=None,
                )
            ).decode(),
        )
        require(row == expected, "queue_row_changed")
        resource_ref = member["resource_ref"]
        if ordinal == record["missing_resource_ordinal"]:
            require(resource_ref is None, "missing_resource_fabricated")
        else:
            require(
                resource_ref is not None
                and resource_ref["path"] == folder + f"{ordinal}-resources.json",
                "resource_path",
            )
            resource = load(resource_ref)
            require(
                resource["exit_code"] == 0 and resource["emergency_hold"] is None,
                "resource_not_success",
            )
        origins[ordinal] = dict(
            plan_sha256=origin,
            complete_ref=deepcopy(member["complete_ref"]),
            packet_ref=deepcopy(member["packet_ref"]),
            expected_row=expected,
        )
    return dict(
        start=start,
        end=end,
        prefix_end=split,
        original_plan_sha256=original_pin,
        successor_plan_sha256=successor_pin,
        member_origins=origins,
    )


def snapshot_replayer(continuation):
    """The exact native paid parser, with one explicit verified ledger snapshot."""
    source = inspect.getsource(continuation.replay_paid)
    require(
        hashlib.sha256(source.encode()).hexdigest() == REPLAY, "native_replayer_changed"
    )
    signature = "def replay_paid(root, packet):"
    lookup = "    summary, entries = ledger(root, jobs)"
    require(
        source.count(signature) == source.count(lookup) == 1, "native_replayer_shape"
    )
    fixed = source.replace(
        signature, "def replay_paid_snapshot(root, packet, summary, entries):"
    ).replace(
        lookup,
        '    summary = {**summary, "relevant_job_states": {r["job_id"]: r["state"] for r in entries if r["job_id"] in jobs}}',
    )
    namespace = dict(continuation.__dict__)
    exec(compile(fixed, "<exact-native-paid-replay-at-snapshot>", "exec"), namespace)
    return namespace["replay_paid_snapshot"]


def validate(root, recovery_ref, continuation, *, current=None):
    """Fresh native accounting and every original request/raw byte remain bound."""
    root = Path(root)
    record = read_ref(root, recovery_ref)
    require(pin(record) == recovery_ref["sha256"], "record_digest")
    require(
        record["original_plan_ref"]
        == dict(path=f"control/continuations/{FAILED}.json", sha256=FAILED)
        and record["successor_plan_ref"]
        == dict(path=f"control/continuations/{SUCCESSOR}.json", sha256=SUCCESSOR),
        "unsupported_recovery_case",
    )
    for key, (path, digest) in PINS.items():
        require(record[key] == dict(path=path, sha256=digest), "case_evidence_changed")
        read_ref(root, record[key], binary=key == "original_traceback_ref")
    native_path = Path(continuation.__file__)
    require(
        native_path.resolve(strict=True) == native_path
        and hashlib.sha256(native_path.read_bytes()).hexdigest() == NATIVE_FILE
        and native_path.parent.name == CONTINUATION,
        "native_continuation_changed",
    )
    capsule = json.loads((native_path.parent / "capsule.json").read_bytes())
    require(
        hashlib.sha256((native_path.parent / "capsule.json").read_bytes()).hexdigest()
        == CONTINUATION,
        "native_capsule_changed",
    )
    for name, digest in capsule["files"].items():
        path = native_path.parent / name
        require(
            path.resolve(strict=True) == path
            and hashlib.sha256(path.read_bytes()).hexdigest() == digest,
            "native_file_changed",
        )
    for name, tests, code in (
        (
            "signal_tests_ref",
            21,
            "989265cdb54ef567b7cb414647d6a6e195c6409e9091ff289ce79c5fca53a2b2",
        ),
        (
            "controller_tests_ref",
            2,
            "09723b9a83ceb1388b779b2d34630e8f20650afdb909eb4fd93aa7f6324a3b41",
        ),
    ):
        proof = read_ref(root, record[name])
        require(
            proof["code_pin"] == code
            and proof["tests_passed"] == tests
            and proof["resources"]["exit_code"] == 0
            and proof["resources"]["emergency_hold"] is None
            and proof["provider_calls"] == proof["source_http_requests"] == 0
            and proof["production_queue_and_ledger_unchanged"] is True,
            "control_tests",
        )
        resource_path = Path(proof["resources"]["output"] + ".resources.json")
        require(
            resource_path.is_relative_to(root)
            and resource_path.resolve(strict=True) == resource_path
            and json.loads(resource_path.read_bytes()) == proof["resources"],
            "control_test_resources",
        )
    current = continuation.rows(root) if current is None else current
    projection = _project(
        root, record, current, continuation, lambda ref: read_ref(root, ref)
    )
    require(
        (projection["start"], projection["prefix_end"], projection["end"])
        == (780, 792, 800),
        "case_partition",
    )
    require(
        not (
            root / f"state/campaign/continuations/{FAILED}/papers/791-resources.json"
        ).exists(),
        "missing_resource_fabricated",
    )
    prefix = read_ref(root, record["prefix_reconciliation_ref"])
    require(
        prefix["original_plan_ref"] == record["original_plan_ref"]
        and prefix["original_failed_status_ref"] == record["original_failed_status_ref"]
        and prefix["completed_prefix"] == [780, 792]
        and prefix["unattempted_suffix"] == [792, 800]
        and prefix["missing_791_resource_receipt_not_recreated"] is True
        and prefix["provider_calls"] == prefix["source_http_requests"] == 0
        and prefix["production_queue_and_ledger_unchanged"] is True,
        "prefix_reconciliation",
    )
    summary, entries = continuation.ledger(root)
    successor = read_ref(root, record["successor_plan_ref"])
    baseline_path = Path(successor["ledger_baseline"]["path"])
    require(baseline_path.is_relative_to(root), "ledger_baseline_path")
    baseline = read_ref(
        root,
        dict(
            path=str(baseline_path.relative_to(root)),
            sha256=successor["ledger_baseline"]["sha256"],
        ),
    )
    require(
        continuation.pin(baseline) == prefix["ledger_observation"]["ledger_sha256"],
        "prefix_ledger_snapshot",
    )
    by_job = {r["job_id"]: r for r in entries}
    require(
        all(by_job.get(r["job_id"]) == r for r in baseline), "old_ledger_row_changed"
    )
    replay = snapshot_replayer(continuation)
    paid_proofs = []
    for member in record["members"]:
        packet = read_ref(root, member["packet_ref"])
        jobs, _, refs = replay(root, packet, summary, entries)
        if member["ordinal"] < 792:
            saved = prefix["complete_paper_proofs"][member["ordinal"] - 780]
            require(
                saved["ordinal"] == member["ordinal"]
                and saved["complete_ref"] == member["complete_ref"]
                and saved["packet_ref"] == member["packet_ref"]
                and saved["paid_jobs"] == jobs
                and saved["paid_evidence_refs"] == refs,
                "original_paid_prefix_changed",
            )
        paid_proofs.append(
            dict(ordinal=member["ordinal"], paid_jobs=jobs, paid_evidence_refs=refs)
        )
    require(
        summary == continuation.ledger(root)[0] and current == continuation.rows(root),
        "live_state_changed",
    )
    return {
        **projection,
        "record_ref": deepcopy(recovery_ref),
        "ledger_sha256": summary["ledger_sha256"],
        "paid_proofs": paid_proofs,
        "scientific_acceptance": False,
        "published": False,
    }
