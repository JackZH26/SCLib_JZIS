"""Bounded continuation dispatch with observed pacing and no paid retries.

Install only in the separately frozen continuation worker.  The original
throughput module and all request, pricing and scientific identities stay intact.
"""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing
from copy import deepcopy
from pathlib import Path
import threading
import time

from ingestion.materials_ner import aps_ner_budget as budget
from ingestion.materials_ner.contract import digest
from aps_ner_coverage_dispatch import ObservedSession, verify_inventory


RAMP_POLICY = "actual_settled_http200_half_hour/1"
ACCOUNT_FIELD = "continuation_account_ref"
_NOT_CALLED = object()


class ContinuationSession(ObservedSession):
    """Bind a persisted ramp to this account; never inherit an unproved ramp."""

    def __init__(self, root, policy, account):
        if not isinstance(account, str) or not account:
            raise ValueError("aps_continuation_account_required")
        super().__init__(root, policy, account)
        prior = deepcopy(self.state)
        if (prior.get(ACCOUNT_FIELD) != account
                or prior.get("ramp_evidence_policy") != RAMP_POLICY):
            stamp = time.time()
            self.state.update(
                stage=0, stage_started=stamp, successes=0, rate_headers={},
                last_http_status=None, quota_verified=False,
                target_requests_per_hour=policy["rates_per_hour"][0],
                effective_requests_per_hour=min(policy["rates_per_hour"][0], 120),
                successes_last_half_hour=0,
                continuation_ramp_reset={
                    "reason": "unbound_or_unobserved_prior_ramp",
                    "at_unix": stamp, "prior_state_sha256": digest(prior),
                    "prior_account_ref": prior.get(ACCOUNT_FIELD),
                    "prior_stage": prior.get("stage"),
                    "prior_stage_started": prior.get("stage_started"),
                    "prior_successes": prior.get("successes"),
                    "prior_ramp_evidence_policy": prior.get("ramp_evidence_policy"),
                    "financial_ledger_changed": False,
                },
            )
        self.state.update({ACCOUNT_FIELD: account, "ramp_evidence_policy": RAMP_POLICY})
        self.save()


class DispatchResults(list):
    """A normal receipt list for _paper, plus exact invocation diagnostics.

    Not-called means this wrapper never invoked the supplied function.  It does
    not infer provider dispatch from an exception string.  These indices are
    diagnostic only and never authorize re-entry or a retry.
    """

    def __init__(self, values, *, total, returned, called, stopped):
        super().__init__(values)
        self.returned_indices = tuple(sorted(returned))
        self.called_indices = tuple(sorted(called))
        self.not_called_indices = tuple(sorted(set(range(total)) - set(called)))
        self.stop_receipt_indices = tuple(sorted(stopped))

    def diagnostic(self):
        return {
            "schema": "aps-continuation-dispatch-result/1",
            "returned_indices": list(self.returned_indices),
            "called_indices": list(self.called_indices),
            "not_called_indices": list(self.not_called_indices),
            "stop_receipt_indices": list(self.stop_receipt_indices),
            "retry_authorized": False,
        }


def ordered_map(root, funds, function, items, *, stop_if=None):
    """Stop this paper on a bad receipt, drain in-flight work, retain ordering.

    Every exception after invoking function propagates, including a provider's
    own ``aps_dispatch_session_stopped`` error.  Only the local pre-call gate can
    prove a function was not called.  Financial holds are never cleared here.
    """
    if not funds.get("throughput"):
        raise ValueError("aps_continuation_bounded_throughput_required")
    with closing(budget.open_ledger(Path(root) / "ner/campaign")) as db:
        budget.campaign_admission(db, funds)
        verify_inventory(root, db)
    session = ContinuationSession(root, funds["throughput"], funds["account_ref"])
    items = list(items)
    results, pending, called, stopped = {}, {}, set(), set()
    cursor, error = 0, None
    invocation_lock = threading.Lock()

    def call(index, item):
        token = budget.dispatch_session.set(session)
        try:
            with invocation_lock:
                if session.failed.is_set():
                    return _NOT_CALLED
                called.add(index)
            value = function(item)
            if stop_if is not None and stop_if(value):
                with invocation_lock:
                    stopped.add(index)
                    session.stop()
            return value
        except BaseException:
            session.stop()
            raise
        finally:
            try:
                session.release_all_settled()
            finally:
                budget.dispatch_session.reset(token)

    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="aps-continuation-http") as executor:
        while cursor < len(items) or pending:
            while not session.failed.is_set() and cursor < len(items) and len(pending) < 3:
                pending[executor.submit(call, cursor, items[cursor])] = cursor
                cursor += 1
            if not pending:
                break
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                index = pending.pop(future)
                try:
                    value = future.result()
                    if value is not _NOT_CALLED:
                        results[index] = value
                except BaseException as exc:
                    error = error or exc
                    session.stop()
    with session.lock:
        session.save()
    output = DispatchResults(
        [results[i] for i in sorted(results)], total=len(items),
        returned=results, called=called, stopped=stopped,
    )
    if error is None and session.failed.is_set() and not stopped:
        error = ValueError("aps_continuation_dispatch_stopped_without_classified_result")
    if error is not None:
        # Keep the original exception type and evidence.  Callers may archive
        # diagnostics, but must not treat this as a local scientific exception.
        error.aps_continuation_results = output
        raise error
    return output


def bind():
    """Explicit, process-local binding for the frozen continuation worker."""
    from ingestion.materials_ner import aps_throughput
    aps_throughput.ordered_map = ordered_map
    if aps_throughput.ordered_map is not ordered_map:
        raise ValueError("aps_continuation_dispatch_binding_failed")
    return ordered_map
