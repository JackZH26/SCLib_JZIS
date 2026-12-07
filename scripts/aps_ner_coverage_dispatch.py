"""Use frozen atomic paid admission with an observed half-hour ramp check."""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import sqlite3
import time

from ingestion.materials_ner import aps_ner_budget as budget
from ingestion.materials_ner.aps_throughput import Session, verify_inventory


def recent_successes(root, account, now):
    start = datetime.fromtimestamp(now, timezone.utc) - timedelta(minutes=30)
    with sqlite3.connect((Path(root) / "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
        entries = db.execute("SELECT config_json,receipt_json FROM attempts WHERE state='settled' AND at>=?",
                             (start.isoformat(),)).fetchall()
    return sum(json.loads(cfg).get("account_ref") == account
               and json.loads(receipt or "{}").get("http", {}).get("http_status") == 200
               and bool(json.loads(receipt or "{}").get("response_id")) for cfg, receipt in entries)


def can_advance(state, rates, now, successes_last_half_hour):
    stage = state["stage"]
    return (stage < 2 and now - state["stage_started"] >= 1800
            and state["successes"] >= rates[stage] * .5 * .8
            and successes_last_half_hour >= rates[stage] * .5 * .8
            and bounded_rate(state["rate_headers"], rates[stage], 1)[1])


def bounded_rate(headers, rate, maximum_tokens):
    def positive(value):
        value = float(value)
        if not math.isfinite(value) or value <= 0:
            raise ValueError
        return value
    try:
        rpm = positive(headers.get("x-ratelimit-limit-requests"))
        tpm = positive(headers.get("x-ratelimit-limit-tokens"))
    except (TypeError, ValueError):
        return min(rate, 120), False
    rate = min(rate, rpm * 60 * .8, tpm * 60 * .8 / max(1, maximum_tokens))
    if headers.get("x-ratelimit-limit-project-tokens") is not None:
        try:
            project = positive(headers["x-ratelimit-limit-project-tokens"])
        except (TypeError, ValueError):
            return min(rate, 120), False
        rate = min(rate, project * 60 * .8 / max(1, maximum_tokens))
    return rate, True


class ObservedSession(Session):
    def __init__(self, root, policy, account):
        super().__init__(root, policy)
        self.account = account

    def spacing(self, max_tokens):
        with self.lock:
            if self.failed.is_set():
                raise ValueError("aps_dispatch_session_stopped")
            now, rates = time.time(), self.policy["rates_per_hour"]
            stage = self.state["stage"]
            count = recent_successes(self.root, self.account, now)
            if can_advance(self.state, rates, now, count):
                stage += 1
                self.state.update(stage=stage, stage_started=now, successes=0)
            rate, verified = bounded_rate(self.state["rate_headers"], rates[stage], max_tokens)
            self.state.update(target_requests_per_hour=rates[stage], effective_requests_per_hour=rate,
                              quota_verified=verified, successes_last_half_hour=count,
                              ramp_evidence_policy="actual_settled_http200_half_hour/1")
            self.save()
            return 3600 / rate


def ordered_map(root, funds, function, items):
    """Stop new dispatch on failure; drain every request already in flight."""
    if not funds.get("throughput"):
        raise ValueError("aps_coverage_partition_requires_bounded_throughput")
    session = ObservedSession(root, funds["throughput"], funds["account_ref"])
    with closing(budget.open_ledger(Path(root) / "ner/campaign")) as db:
        budget.campaign_admission(db, funds)
        verify_inventory(root, db)
    items = list(items)
    result, pending, cursor, error = {}, {}, 0, None
    def call(item):
        token = budget.dispatch_session.set(session)
        try:
            if session.failed.is_set():
                raise ValueError("aps_dispatch_session_stopped")
            return function(item)
        except BaseException:
            session.stop()
            raise
        finally:
            session.release_all_settled()
            budget.dispatch_session.reset(token)
    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="aps-coverage-http") as executor:
        while cursor < len(items) or pending:
            while not session.failed.is_set() and cursor < len(items) and len(pending) < 3:
                pending[executor.submit(call, items[cursor])] = cursor
                cursor += 1
            if not pending:
                break
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                index = pending.pop(future)
                try:
                    result[index] = future.result()
                except BaseException as exc:
                    error = error or exc
                    session.stop()
    with session.lock:
        session.save()
    if error is not None:
        raise error
    return [result[i] for i in sorted(result)]
