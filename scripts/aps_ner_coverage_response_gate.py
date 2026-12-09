"""Keep admission out of local response settlement while HTTP overlaps.

This is a coordination primitive, not a dispatcher or recovery authorization.
The caller must keep the original paid call and any permitted local diagnostic
reconciliation in one request scope. Only the original provider's extract call
releases the gate. Its arguments, return value and exceptions are unchanged.
"""
from contextlib import contextmanager
import threading


def require(ok, reason):
    if not ok:
        raise ValueError("aps_coverage_response_gate_" + reason)


class ResponseGate:
    def __init__(self):
        self._lock = threading.Lock()
        self._local = threading.local()

    @contextmanager
    def request(self, runtime, *, stop_if):
        require(callable(stop_if), "stop_guard_required")
        require(getattr(self._local, "token", None) is None, "nested_scope")
        with self._lock:
            require(not stop_if(), "dispatch_stopped")
            token = object()
            self._local.token = token
            self._local.held = True
            self._local.calls = 0
            try:
                yield _Runtime(self, runtime, token)
            finally:
                require(self._local.held, "network_did_not_return_gate")
                self._local.token = None
                self._local.held = False

    def check(self, token):
        require(getattr(self._local, "token", None) is token
                and getattr(self._local, "held", False), "inactive_or_foreign_scope")

    def network(self, token, extract, args, kwargs):
        self.check(token)
        require(self._local.calls == 0, "provider_retry_denied")
        self._local.calls += 1
        self._local.held = False
        self._lock.release()
        try:
            return extract(*args, **kwargs)
        finally:
            # Even a failed HTTP call must regain ownership so the original
            # paid entry can preserve/settle its receipt before another admit.
            self._lock.acquire()
            self._local.held = True


class _Runtime:
    __slots__ = ("_gate", "_original", "_token")

    def __init__(self, gate, original, token):
        self._gate, self._original, self._token = gate, original, token

    @property
    def profile(self):
        return self._original.profile

    @property
    def credential_instance(self):
        return self._original.credential_instance

    def provider(self):
        self._gate.check(self._token)
        return _Provider(self._gate, self._token, self._original.provider())


class _Provider:
    __slots__ = ("_gate", "_token", "_original")

    def __init__(self, gate, token, original):
        self._gate, self._token, self._original = gate, token, original

    def extract(self, *args, **kwargs):
        return self._gate.network(self._token, self._original.extract, args, kwargs)
