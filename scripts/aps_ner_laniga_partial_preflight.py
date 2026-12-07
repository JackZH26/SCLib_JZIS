"""Price the nine genuinely new partial-history cases without dispatch or activation.

This is deliberately separate from finalized-case reuse. A retired response is
never a source of accepted verdicts, and changing a policy or row ID cannot buy
the same case again. The resulting plan is not a production audit admission.
"""

from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

from aps_ner_partial_case_partition import partition

ACTIVE = "387017535042ce7d49afbccdb1688350caabb90ae22cdb51e9e4e788049fc939"
CANDIDATE = "ef0cd5376173c3d9dac4c4df091822f20cb5c92bd61d4b07695497b6123f512c"
STAGE = "334f4a2c6c4bdd44fbb1a254f42b6e1fcc6f86a32bc5694f490f6a160668dcd6"
SOURCE = "acdb0e3fbdcd66c5a905de77c6c8a4e7ba3fc7000cd92cc3f2a9ce774c4e0d7a"
COMPAT = "73a0c946e252e89d5388823dc8c7b52a0ec679866e5613538f9638ec814cf7d6"
POLICY = "aps-laniga-partial-request-preflight/1"
PILOT_RESPONSE = "resp_00615637e0d57023016b10d3e4a20887d0a38c847d4a883d2c"
CONNECTIVITY = {
    "key-02": (
        "ffa3fc00-bf5b-43b9-b8fd-84e55c5bd7ca",
        "resp_006231aad3143a29016b123c5aa98487d0b2647f94a6093d9f",
    ),
    "key-03": (
        "e595be8d-4917-4632-bcaa-4a6343d2e023",
        "resp_0a3bab503eeb4313016b123c6620b887d096ffc43ddce3d236",
    ),
}


def require(ok, reason):
    if not ok:
        raise ValueError("aps_laniga_partial_preflight_" + reason)


def digest(value):
    return hashlib.sha256(
        json.dumps(
            value,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    ).hexdigest()


def bounded(path, limit=4 * 1024**2):
    require(path.resolve(strict=True) == path and path.is_file(), "plain_file_required")
    require(path.stat().st_size <= limit, "file_size")
    return path.read_bytes()


def checked(root, relative, pin=None):
    path = root / relative
    require(path.is_relative_to(root), "artifact_path")
    value = json.loads(bounded(path, 32 * 1024**2))
    require(pin is None or digest(value) == pin, "artifact_changed")
    return value


def fresh_input(source, plan):
    """Preserve the complete denominator in the proof, send exactly nine cases."""
    require(
        plan["target_input_sha256"] == digest(source)
        and plan["denominator"] == len(source["cases"]) == 15
        and plan["batch_id"] == source["batch_id"]
        and not plan["blocked_paid_cases"],
        "target_partition",
    )
    reused = plan["reused_verified_cases"]
    changed = plan["changed_cases"]
    untouched = plan["never_attempted_cases"]
    require(
        len(reused) == 6
        and len(changed) == 5
        and len(untouched) == 4
        and Counter(r["aggregate_verdict"] for r in reused)
        == dict(correct=5, indeterminate=1),
        "finite_partition",
    )
    all_rows = [r["row_id"] for r in reused + changed + untouched]
    cases = {c["row_id"]: c for c in source["cases"]}
    require(
        len(cases) == len(set(all_rows)) == 15 and set(all_rows) == set(cases),
        "duplicate_or_missing_case",
    )
    for entry in reused + changed + untouched:
        require(entry["case_sha256"] == digest(cases[entry["row_id"]]), "case_changed")
    fresh = {r["row_id"] for r in changed + untouched}
    require(
        not any(
            cases[r]["core_to_verify"].get("figure_scope_qualification") for r in fresh
        ),
        "fresh_figure_requires_original_figure_audit",
    )
    return {
        **deepcopy(source),
        "cases": [deepcopy(c) for c in source["cases"] if c["row_id"] in fresh],
    }


def semantic_core(case):
    """Conservative finite-scope guard, independent of policy, packing and row ID.

    This excludes context only to fail closed even on old split context parts.
    The five admitted changes have a real pressure qualifier or a source-bound
    applicability question; all other fields and actual context are separately
    verified against the joint stage. This is not a general context-only retry API.
    """
    return digest(
        {
            k: v
            for k, v in case.items()
            if k not in {"row_id", "original_context", "context_ids", "context_part"}
        }
    )


def unpack_request(body, policy):
    """Recognize only byte-equivalent supported source-audit serializers."""
    from ingestion.materials_ner import aps_ner_audit as audit

    require(
        policy
        in {audit.LEGACY_POLICY, audit.POLICY, audit.ENUM_POLICY, audit.ROW_POLICY},
        "historical_source_policy",
    )
    text = body.get("input")
    require(isinstance(text, str), "historical_input_type")
    offset = text.find('{"cases":')
    require(offset >= 0, "historical_chunk_missing")
    chunk = json.loads(text[offset:])
    require(
        audit.request_body(chunk, policy=policy) == body,
        "historical_serializer_changed",
    )
    require(
        isinstance(chunk["contexts"], dict) and isinstance(chunk["cases"], list),
        "historical_chunk_shape",
    )
    for case in chunk["cases"]:
        require(
            all(k in chunk["contexts"] for k in case["context_ids"]),
            "historical_context_missing",
        )
    return chunk


def baseline_history(root, rows, new_bodies):
    """Bind the three imported charges to their real pilot/probe receipts.

    The two old synthetic connection probes did not retain request bodies.
    Record that limitation explicitly; never invent their bytes or treat an
    arbitrary baseline-prefixed ledger entry as an exempt source-audit job.
    """
    from ingestion.materials_ner import aps_ner_budget as budget

    by_id = {r["job_id"]: r for r in rows}
    expected_ids = {"baseline:" + PILOT_RESPONSE} | {
        "baseline:" + response for _, response in CONNECTIVITY.values()
    }
    require(
        len(rows) == len(by_id) == 3 and set(by_id) == expected_ids,
        "unknown_imported_baseline",
    )
    with sqlite3.connect(
        (root / "ner/pilot/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        pilot = [dict(r) for r in db.execute("SELECT * FROM attempts ORDER BY job_id")]
    require(len(pilot) == 1, "pilot_scope_changed")
    old = pilot[0]
    receipt = json.loads(old["receipt_json"])
    require(
        receipt["response_id"] == PILOT_RESPONSE
        and by_id["baseline:" + PILOT_RESPONSE]
        == {**old, "job_id": "baseline:" + PILOT_RESPONSE},
        "pilot_ledger_changed",
    )
    directory = root / "ner/pilot/attempts" / old["job_id"]
    request_raw = bounded(directory / "request.json")
    request = json.loads(request_raw)
    response_raw = bounded(directory / "provider-response.json")
    response = json.loads(response_raw)
    require(
        response["id"] == PILOT_RESPONSE
        and receipt["usage"] == response["usage"]
        and receipt["http"]["http_status"] == 200
        and receipt["response_sha256"] == hashlib.sha256(response_raw).hexdigest()
        and receipt["http"]["response_sha256"] == receipt["response_sha256"]
        and receipt["http"]["request_body_sha256"] == digest(request)
        and old["assessed"]
        == budget.usage_cost(json.loads(old["config_json"]), response["usage"]),
        "pilot_receipt_changed",
    )
    require(
        digest(request) not in new_bodies
        and hashlib.sha256(request_raw).hexdigest() not in new_bodies,
        "pilot_request_rebill",
    )
    pins = [
        dict(
            job_id="baseline:" + PILOT_RESPONSE,
            kind="retained_pilot_extraction",
            ledger_row_sha256=digest(by_id["baseline:" + PILOT_RESPONSE]),
            request_bytes_sha256=hashlib.sha256(request_raw).hexdigest(),
            request_sha256=digest(request),
            request_bytes=len(request_raw),
            source_response_sha256=hashlib.sha256(response_raw).hexdigest(),
            raw_request_available=True,
        )
    ]
    for slot, (instance, identity) in CONNECTIVITY.items():
        row = by_id["baseline:" + identity]
        saved = json.loads(row["receipt_json"])
        folder = (
            root.parent.parent
            / "private/credentials/aps-ner/connection-tests"
            / slot
            / instance
        )
        path = folder / "ner-adapter-test.json"
        raw = bounded(path)
        record = json.loads(raw)
        output_raw = bounded(
            folder / "adapter-probe" / instance / "provider-response.json"
        )
        output = json.loads(output_raw)
        require(
            record["state"] == "adapter_verified"
            and record["synthetic_input_only"] is True
            and record["full_corpus_dispatch_enabled"] is False
            and record["credential_instance"] == instance
            and record["response_id"] == output["id"] == identity
            and record["usage"] == output["usage"]
            and row["doi"] == "synthetic-connectivity:" + slot
            and row["at"] == record["attempted_at"]
            and row["state"] == "settled"
            and row["reserved"]
            == row["assessed"]
            == budget.usage_cost(json.loads(row["config_json"]), output["usage"])
            and saved
            == dict(
                response_id=identity,
                usage=output["usage"],
                key_slot=slot,
                source_receipt=str(path),
            ),
            "synthetic_probe_receipt_changed",
        )
        pins.append(
            dict(
                job_id=row["job_id"],
                kind="synthetic_connectivity_only",
                ledger_row_sha256=digest(row),
                source_receipt_sha256=hashlib.sha256(raw).hexdigest(),
                source_response_sha256=hashlib.sha256(output_raw).hexdigest(),
                raw_request_available=False,
                source_audit_scope=False,
            )
        )
    return pins


def historical_attempts(root, rows, fresh, requests):
    """Read every retained request; do not open a ledger or create attempt paths."""
    require(
        all(
            r["state"] == "settled"
            and type(r["assessed"]) is int
            and r["assessed"] >= 0
            for r in rows
        ),
        "unsettled_ledger",
    )
    by_job = {r["job_id"]: r for r in rows}
    require(len(by_job) == len(rows), "duplicate_ledger_job")
    folder = root / "ner/campaign/attempts"
    entries = sorted(folder.iterdir())
    baseline_rows = [r for r in rows if r["job_id"].startswith("baseline:")]
    campaign_ids = set(by_job) - {r["job_id"] for r in baseline_rows}
    require(
        all(d.is_dir() and not d.is_symlink() for d in entries)
        and {d.name for d in entries} == campaign_ids,
        "orphan_or_missing_attempt",
    )
    new_jobs = {r["job_id"] for r in requests}
    new_bodies = {r["request_sha256"] for r in requests}
    require(
        len(new_jobs) == len(new_bodies) == len(requests)
        and not new_jobs.intersection(by_job),
        "planned_job_already_attempted",
    )
    new_cases = {semantic_core(c): c["row_id"] for c in fresh["cases"]}
    require(len(new_cases) == len(fresh["cases"]), "duplicate_fresh_semantic_case")
    fresh_pin = digest(fresh)
    baseline = (
        baseline_history(root, baseline_rows, new_bodies) if baseline_rows else []
    )
    pins, source_jobs, byte_count = [], 0, 0
    for directory in entries:
        raw_job = bounded(directory / "job.json")
        raw_request = bounded(directory / "request.json")
        job, body = json.loads(raw_job), json.loads(raw_request)
        body_pin = hashlib.sha256(raw_request).hexdigest()
        require(
            body_pin not in new_bodies and digest(body) not in new_bodies,
            "byte_identical_request_already_attempted",
        )
        require(job.get("input_sha256") != fresh_pin, "same_input_already_attempted")
        if job.get("kind", "").startswith("responses_chunked_source_audit/"):
            source_jobs += 1
            require(job["job_id"] == directory.name, "historical_job_identity")
            chunk = unpack_request(body, job["kind"])
            require(digest(chunk) == job["chunk_sha256"], "historical_chunk_identity")
            require(
                checked(
                    root, str((directory / "dispatch-intent.json").relative_to(root))
                )
                == dict(job_id=directory.name, request_body_sha256=digest(body)),
                "historical_dispatch_identity",
            )
            require(
                not new_cases.keys() & {semantic_core(c) for c in chunk["cases"]},
                "same_case_different_policy_or_identity",
            )
        pins.append(
            dict(
                job_id=directory.name,
                job_sha256=hashlib.sha256(raw_job).hexdigest(),
                request_bytes_sha256=body_pin,
                request_sha256=digest(body),
                ledger_row_sha256=digest(by_job[directory.name]),
            )
        )
        byte_count += len(raw_request)
    return dict(
        attempts_checked=len(pins) + len(baseline),
        campaign_request_count=len(pins),
        imported_baseline_count=len(baseline),
        raw_requests_compared=len(pins)
        + sum(p["raw_request_available"] for p in baseline),
        synthetic_probe_requests_not_retained=sum(
            not p["raw_request_available"] for p in baseline
        ),
        imported_baseline_proofs=baseline,
        source_audit_attempts_checked=source_jobs,
        request_bytes_read=byte_count
        + sum(p.get("request_bytes", 0) for p in baseline),
        all_attempt_pins=pins,
        same_input_matches=0,
        same_request_matches=0,
        same_semantic_case_matches=0,
    )


def request_plan(fresh, funds):
    from ingestion.materials_ner import aps_ner_audit as audit
    from ingestion.materials_ner.contract import canonical

    pieces = audit.chunks(fresh, policy=audit.ROW_POLICY)
    expected = {c["row_id"]: c for c in fresh["cases"]}
    seen, results = [], []
    for piece in pieces:
        body = audit.request_body(piece, policy=audit.ROW_POLICY)
        size = len(canonical(body).encode())
        require(
            size + 1024 <= 60000
            and len(piece["cases"]) <= 8
            and body["max_output_tokens"] == 12000
            and body["model"] == "gpt-6-luna"
            and body["store"] is False,
            "request_budget",
        )
        for compact in piece["cases"]:
            require(not compact.get("context_part"), "new_case_split")
            rid = compact["row_id"]
            expanded = {
                k: deepcopy(v) for k, v in compact.items() if k != "context_ids"
            }
            expanded["original_context"] = [
                piece["contexts"][k] for k in compact["context_ids"]
            ]
            require(
                rid in expected and expanded == expected[rid], "request_case_changed"
            )
            seen.append(rid)
        results.append(
            dict(
                job_id=audit.job_id(fresh, piece, policy=audit.ROW_POLICY),
                policy=audit.ROW_POLICY,
                chunk_sha256=digest(piece),
                chunk=piece,
                request_sha256=digest(body),
                request=body,
                utf8_bytes=size,
                max_input_tokens_bound=size + 1024,
                max_output_tokens=12000,
                worst_nanodollars=audit.budget.maximum_cost(funds, size + 1024, 12000),
            )
        )
    require(
        len(seen) == len(set(seen)) == len(expected) and set(seen) == set(expected),
        "request_case_partition",
    )
    return results


def funds_preflight(rows, funds, worst, now):
    require(
        now.tzinfo is not None
        and datetime.fromisoformat(funds["period_start"])
        <= now
        < datetime.fromisoformat(funds["period_end"]),
        "budget_period",
    )
    require(
        all(
            r["state"] == "settled"
            and type(r["assessed"]) is int
            and r["assessed"] >= 0
            for r in rows
        ),
        "budget_unsettled",
    )
    expected = dict(
        schema="aps-ner-campaign-budget/1",
        model="gpt-6-luna",
        full_cap_usd="400",
        phase_cap_usd="25",
        daily_cap_usd="40",
        daily_timezone="Asia/Singapore",
        input_usd_per_million="0.10",
        output_usd_per_million="0.50",
        cached_input_usd_per_million="0.01",
        cache_write_30m_usd_per_million="0.125",
        cache_write_12h_usd_per_million="0.25",
        price_version="openai-standard-gpt-6-luna-20261204",
        automatic_key_switch=False,
        account_balance_verified=False,
    )
    require(
        all(funds.get(k) == v for k, v in expected.items())
        and funds["period_end"] == "2027-01-01T00:00:00+00:00"
        and type(worst) is int
        and worst > 0,
        "budget_contract",
    )
    total = sum(r["assessed"] for r in rows)
    start = now.astimezone(ZoneInfo("Asia/Singapore")).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    require(
        all(datetime.fromisoformat(r["at"]).tzinfo is not None for r in rows),
        "ledger_clock",
    )
    daily = sum(r["assessed"] for r in rows if datetime.fromisoformat(r["at"]) >= start)
    require(
        total + worst <= 25 * 10**9
        and total + worst <= 400 * 10**9
        and daily + worst <= 40 * 10**9,
        "budget_cap",
    )
    return dict(
        settled_nanodollars=total,
        today_settled_nanodollars=daily,
        proposed_total_worst_nanodollars=worst,
        outstanding_reserves=0,
        budget_config_sha256=digest(funds),
        checked_at=now.isoformat(),
        balance_claimed=False,
        execution_requires_fresh_atomic_reserve=True,
    )


def prepare(root):
    from aps_ner_vp_repair_stage import require_guard, runtime_pin, fingerprint, save
    from aps_ner_around_source_compatibility import cache_state
    from aps_ner_laniga_native_compatibility import validate_prior, TA_SEMANTIC
    from ingestion.materials_ner import aps_relative_pressure_overlay as pressure
    from ingestion.materials_ner import aps_review as review

    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(CANDIDATE)
    before, cache = fingerprint(root), cache_state(root)
    require(
        Path(before["active_release"]).name == ACTIVE
        and before["status"]["state"] == "awaiting_incomplete_source_resolution"
        and before["status"]["phase_papers"] == 500,
        "production_baseline",
    )
    with sqlite3.connect(
        (root / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        rows = [dict(r) for r in db.execute("SELECT * FROM attempts ORDER BY job_id")]
        require(
            db.execute("SELECT count(*) FROM campaign_hold").fetchone()[0] == 0,
            "campaign_hold",
        )
    require(
        len(rows) == 3518
        and all(r["state"] == "settled" and type(r["assessed"]) is int for r in rows)
        and sum(r["assessed"] for r in rows) == 5136959800,
        "ledger_baseline",
    )
    stage = checked(
        root, "reports/aps-laniga-context-overlay-staging-" + STAGE + ".json", STAGE
    )
    source_proof = checked(
        root,
        "reports/aps-laniga-native-source-compatibility-" + SOURCE + ".json",
        SOURCE,
    )
    capsule_proof = checked(
        root,
        "reports/aps-laniga-native-source-compatibility-" + COMPAT + ".json",
        COMPAT,
    )
    validate_prior(source_proof, SOURCE, before, stage)
    require(
        capsule_proof["phase"] == "capsule"
        and capsule_proof["source_replay_sha256"] == SOURCE
        and capsule_proof["active_release"] == ACTIVE
        and capsule_proof["candidate_release"] == CANDIDATE
        and capsule_proof["joint_stage_sha256"] == STAGE
        and capsule_proof["before_state_sha256"] == digest(before)
        and capsule_proof["protected_state_unchanged"] is True
        and [x["release"] for x in capsule_proof["native_replays"]]
        == [ACTIVE, CANDIDATE]
        and all(
            x["fresh_capsule_roundtrip"] is True and x["source_sha256"] == TA_SEMANTIC
            for x in capsule_proof["native_replays"]
        ),
        "native_compatibility",
    )
    worker = Path(__file__).with_name("aps_ner_verified_source_worker.py")
    require(
        hashlib.sha256(bounded(worker)).hexdigest()
        == capsule_proof["source_worker_sha256"],
        "native_worker_changed",
    )
    history, old_sheet, old_source, inventory = pressure.historical_source(
        root, stage["historical_partial"]
    )
    require(
        digest(history) == stage["historical_partial_sha256"]
        and digest(inventory) == stage["original_inventory_sha256"],
        "historical_partial_changed",
    )
    batch = old_source["batch_id"]
    with sqlite3.connect(
        (root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        batch_rows = [
            dict(r)
            for r in db.execute(
                "SELECT * FROM papers WHERE batch_id=? ORDER BY ordinal", (batch,)
            )
        ]
    require(
        batch_rows and all(r["state"] == "awaiting_source_review" for r in batch_rows),
        "queue_scope",
    )
    selected = {r["doi"]: digest(checked(root, r["packet_path"])) for r in batch_rows}
    targets = []
    for kind in ("la", "ta"):
        packet = checked(
            root, stage[kind + "_packet_path"], stage[kind + "_packet_sha256"]
        )
        cap = checked(
            root,
            "ner/campaign/repairs/" + packet["offline_repair"] + "/repair.json",
            packet["offline_repair"],
        )
        require(
            selected[packet["doi"]] == cap["parent_packet_sha256"],
            "queued_parent_changed",
        )
        selected[packet["doi"]] = digest(packet)
        targets.append(
            dict(
                doi=packet["doi"],
                parent_packet_sha256=cap["parent_packet_sha256"],
                packet_path=stage[kind + "_packet_path"],
                packet_sha256=digest(packet),
            )
        )
    sheet = review._sheet(root, batch, selected, None, None, 4)
    source = review._audit_input(root, sheet, digest(sheet))
    folder = "reports/laniga-context-staging/" + STAGE + "/"
    require(
        sheet == checked(root, folder + "sheet.json", stage["sheet_sha256"])
        and source
        == checked(
            root, folder + "source-audit-input.json", stage["source_input_sha256"]
        )
        and len(sheet["rows"]) == 98
        and sheet["sampling"]["limit"] is None,
        "source_rebuild_changed",
    )
    plan = partition(old_source, source, inventory, stage["changed_rows"])
    require(
        plan
        == checked(
            root,
            folder + "partial-case-partition.json",
            stage["partial_partition_sha256"],
        ),
        "historical_partition_changed",
    )
    fresh = fresh_input(source, plan)
    funds = checked(root, "control/campaign-budget.json")
    requests = request_plan(fresh, funds)
    prior = historical_attempts(root, rows, fresh, requests)
    money = funds_preflight(
        rows,
        funds,
        sum(r["worst_nanodollars"] for r in requests),
        datetime.now(timezone.utc),
    )
    require(
        fingerprint(root) == before and cache_state(root) == cache,
        "protected_state_changed",
    )
    report = dict(
        schema=POLICY,
        runtime_release=CANDIDATE,
        active_release=ACTIVE,
        joint_stage_sha256=STAGE,
        source_compatibility_sha256=SOURCE,
        capsule_compatibility_sha256=COMPAT,
        batch_id=batch,
        target_packets=targets,
        sheet_sha256=digest(sheet),
        full_source_sha256=digest(source),
        partition_sha256=digest(plan),
        fresh_input_sha256=digest(fresh),
        request_plan_sha256=digest(requests),
        historical_attempts_sha256=digest(prior),
        history_attempt_count=prior["attempts_checked"],
        request_count=len(requests),
        reused_cases=6,
        changed_cases=5,
        unattempted_cases=4,
        denominator=15,
        reused_verdict_counts=dict(correct=5, indeterminate=1),
        budget=money,
        old_ledger_sha256=digest(rows),
        protected_state_sha256=digest(before),
        production_changed=False,
        provider_calls=0,
        dispatch_authorized=False,
        partial_history_final_verifier_installed=False,
        execution_requires_fresh_resources_capacity_credentials_and_budget=True,
        scientific_acceptance=False,
        published=False,
    )
    pin = digest(report)
    destination = root / "reports/laniga-partial-preflight" / pin
    for name, value in {
        "sheet.json": sheet,
        "source-audit-input.json": source,
        "partition.json": plan,
        "fresh-input.json": fresh,
        "request-plan.json": requests,
        "historical-attempts.json": prior,
    }.items():
        save(root, destination / name, value)
    output = (
        root / "reports" / ("aps-laniga-partial-request-preflight-" + pin + ".json")
    )
    save(root, output, report)
    require(
        fingerprint(root) == before and cache_state(root) == cache,
        "protected_state_changed_after_save",
    )
    return dict(
        report_path=str(output),
        report_sha256=pin,
        request_count=len(requests),
        worst_nanodollars=money["proposed_total_worst_nanodollars"],
        attempts_checked=prior["attempts_checked"],
        dispatch_authorized=False,
    )
