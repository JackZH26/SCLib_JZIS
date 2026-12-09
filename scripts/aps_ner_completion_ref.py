"""Resolve native completion references without dispatching or retrying work."""

import hashlib
import json
from pathlib import Path
import re


def read_completion(root, reference, *, doi, stage):
    def require(ok, reason):
        if not ok:
            raise ValueError("aps_completion_ref_" + reason)

    directories = dict(source="mainline-audits", coverage="mainline-coverage")
    schemas = dict(
        source="aps-mainline-source-audit-execution/1",
        coverage="aps-mainline-coverage-execution/1",
    )
    require(stage in directories, "unknown_stage")
    root = Path(root).resolve(strict=True)
    require(
        isinstance(reference, dict)
        and isinstance(reference.get("path"), str)
        and isinstance(reference.get("sha256"), str)
        and re.fullmatch(r"[0-9a-f]{64}", reference["sha256"]),
        "reference_shape",
    )
    relative = Path(reference["path"])
    require(
        ".." not in relative.parts and "." not in reference["path"].split("/"),
        "path_traversal",
    )
    path = relative if relative.is_absolute() else root / relative
    require(
        path.name == "complete.json"
        and path.parent.parent == root / "state/campaign" / directories[stage]
        and re.fullmatch(r"[0-9a-f]{64}", path.parent.name)
        and path.resolve(strict=True) == path,
        "completion_path",
    )
    raw = path.read_bytes()
    require(
        hashlib.sha256(raw).hexdigest() == reference["sha256"], "completion_changed"
    )
    result = json.loads(raw)
    require(
        isinstance(result, dict)
        and result.get("schema") == schemas[stage]
        and result.get("transaction_key") == path.parent.name
        and result.get("doi") == doi,
        "completion_identity",
    )
    success = (
        "model_source_review_complete"
        if stage == "source"
        else "model_coverage_diagnostic_complete"
    )
    require(
        result.get("state") in (success, "paper_deferred_no_automatic_retry")
        and result.get("scientific_acceptance") is False
        and result.get("full_paper_recall_measured") is False
        and result.get("published") is False,
        "completion_state",
    )
    require(
        type(result.get("completed_requests")) is int
        and result["completed_requests"] >= 1
        and type(result.get("assessed_nanodollars")) is int
        and result["assessed_nanodollars"] >= 0,
        "completion_accounting_shape",
    )
    return result, path
