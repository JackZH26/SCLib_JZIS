"""Carry useful failure codes through both SSH boundaries without private text."""

import ast
import asyncio
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest
import sqlalchemy as sa

SITE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SITE / path) for path in ("scripts", "api", "ingestion")]
import aps_ner_vps_admin_host as host  # noqa: E402
import aps_ner_vps_admin_worker as worker  # noqa: E402


@pytest.mark.parametrize(
    "message,expected",
    [
        ("aps_vps_admin_target_or_schema_changed", "aps_vps_admin_target_or_schema_changed"),
        ("aps_catalogue_review_candidate_paper_rows_changed",
         "aps_vps_admin_checked_guard:aps_catalogue_review_candidate_paper_rows_changed"),
        ("aps_canonical_target_tables_missing",
         "aps_vps_admin_checked_guard:aps_canonical_target_tables_missing"),
    ],
)
def test_known_guard_failures_keep_their_specific_reason(message, expected):
    assert worker.safe_preflight_error(ValueError(message)) == expected


@pytest.mark.parametrize(
    "message",
    [
        "postgresql://user:synthetic-secret@private/db",
        "SQL SELECT value WHERE password=synthetic-secret",
        "aps_catalogue_review_bad https://private/secret",
        "aps_catalogue_review_bad\npassword=synthetic-secret",
        "aps_catalogue_review_密码",
        "aps_catalogue_review_" + "a" * 121,
        "aps_vps_admin_bad:password=synthetic-secret",
    ],
)
def test_untrusted_error_text_becomes_a_fixed_category(message):
    assert worker.safe_preflight_error(ValueError(message)) == "aps_vps_admin_private_exception:valueerror"


@pytest.mark.parametrize("error", [TypeError("private"), KeyError("private"), RuntimeError("private")])
def test_runtime_categories_do_not_include_exception_arguments(error):
    assert worker.safe_preflight_error(error) == "aps_vps_admin_private_exception:" + type(error).__name__.lower()


def test_arbitrary_class_names_and_broken_stringification_are_withheld():
    class PrivateCredentialInClassName(Exception):
        def __str__(self):
            raise RuntimeError("private")

    assert worker.safe_preflight_error(PrivateCredentialInClassName()) == "aps_vps_admin_private_exception:unclassified"


def database_error(state):
    original = Exception("private database details")
    original.sqlstate = state
    return sa.exc.ProgrammingError("SELECT private_text", {"password": "synthetic-secret"}, original)


@pytest.mark.parametrize("state,suffix", [("42P01", ":42p01"), ("42703", ":42703"), ("private-secret", ""), (["private-secret"], "")])
def test_database_failures_expose_only_allowlisted_sqlstate(state, suffix):
    assert worker.safe_preflight_error(database_error(state)) == "aps_vps_admin_private_exception:programmingerror" + suffix


@pytest.mark.parametrize(
    "error,expected",
    [
        (ValueError("aps_catalogue_review_candidate_paper_rows_changed"),
         "aps_vps_admin_checked_guard:aps_catalogue_review_candidate_paper_rows_changed"),
        (database_error("42P01"), "aps_vps_admin_private_exception:programmingerror:42p01"),
        (ValueError("private password=synthetic-secret"), "aps_vps_admin_private_exception:valueerror"),
    ],
)
def test_actual_api_handler_and_host_transport_preserve_safe_failure_only(error, expected, capsys, monkeypatch):
    async def fail(_):
        raise error

    # Execute the real remote try/except, without its installation or database setup.
    handler = next(node for node in ast.parse(host.BOOTSTRAP).body if isinstance(node, ast.Try))
    program = compile(ast.Module(body=[handler], type_ignores=[]), "<actual-api-error-handler>", "exec")
    with pytest.raises(SystemExit) as stopped:
        exec(program, dict(asyncio=asyncio, json=json, envelope={"request": {}},
             worker=SimpleNamespace(run=fail, safe_preflight_error=worker.safe_preflight_error)))
    assert stopped.value.code == 2
    raw = capsys.readouterr().out.encode()
    assert json.loads(raw) == {"public": {"state": "preflight_held", "reason": expected}, "private_backup": None}
    assert b"synthetic-secret" not in raw and b"SELECT private_text" not in raw
    checks = []
    monkeypatch.setattr(host, "inspect", lambda name, pin: checks.append((name, pin)))
    monkeypatch.setattr(host.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(
        a[0], 2, stdout=raw, stderr=b"private stderr password=synthetic-secret"))
    value = dict(expected_api_container_id="a" * 64, plan={}, plan_sha256="b" * 64,
                 bundle={}, bundle_sha256="c" * 64)
    value["plan"]["observed_target"] = {}
    with pytest.raises(ValueError) as failed:
        host.api_probe(value, "preflight")
    assert str(failed.value) == expected
    assert checks == [("sclib-api", "a" * 64)]
    assert "synthetic-secret" not in str(failed.value)
