"""Integrity helpers for a scoped, offline mainline source replay.

This is a private verification protocol, not a legacy source-capsule allowlist
extension or permission to write SQL. Code manifests do not authenticate callers.
"""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re

VERSION = "aps-mainline-fresh-source-verification/1"
LIMIT = 32 * 1024**2


def recovery_reference(context):
    """A recovery is explicit context, never an automatic legacy fallback."""
    if "continuation_recovery_ref" not in context:
        return None
    ref = context["continuation_recovery_ref"]
    require(
        isinstance(ref, dict) and set(ref) == {"path", "sha256"}, "recovery_reference"
    )
    require(
        isinstance(ref["sha256"], str)
        and re.fullmatch("[a-f0-9]{64}", ref["sha256"]) is not None,
        "recovery_reference",
    )
    require(
        ref["path"]
        == "state/campaign/continuation-recoveries/" + ref["sha256"] + ".json",
        "recovery_reference",
    )
    return deepcopy(ref)


def require(ok, reason):
    if not ok:
        raise ValueError("aps_mainline_fresh_source_" + reason)


def encoded(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def read_bytes(path):
    require(path.resolve(strict=True) == path and path.is_file(), "reference_alias")
    require(path.stat().st_size <= LIMIT, "reference_size")
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    require(len(raw) <= LIMIT, "reference_size")
    return raw


def checked_path(root, relative):
    value = Path(relative)
    require(
        not value.is_absolute() and ".." not in value.parts, "relative_path_required"
    )
    path = root / value
    require(path.resolve(strict=True) == path, "reference_alias")
    return path


def read_ref(root, ref):
    path = checked_path(root, ref["path"])
    raw = read_bytes(path)
    require(hashlib.sha256(raw).hexdigest() == ref["sha256"], "reference_changed")
    return json.loads(raw), path


def verify_roots(project, declarations):
    """Check every declared source file, including all external scoped readers."""
    require(
        isinstance(declarations, dict) and bool(declarations), "code_roots_required"
    )
    roots = {}
    for label, declaration in declarations.items():
        require(label and "/" not in label, "root_label")
        directory = checked_path(project, declaration["directory"])
        manifest_path = checked_path(project, declaration["manifest_path"])
        raw = read_bytes(manifest_path)
        require(
            hashlib.sha256(raw).hexdigest() == declaration["manifest_sha256"],
            "root_manifest_changed",
        )
        files = json.loads(raw)["files"]
        require(files == declaration["files"] and bool(files), "root_inventory_changed")
        for name, expected in files.items():
            path = checked_path(directory, name)
            require(
                hashlib.sha256(read_bytes(path)).hexdigest() == expected,
                "root_file_changed",
            )
        roots[label] = dict(directory=directory, files=deepcopy(files))
    require(
        len({value["directory"] for value in roots.values()}) == len(roots),
        "duplicate_code_root",
    )
    return roots


def imported_files(project, roots, modules, *, dependency_roots=()):
    """Record actual project imports; reject code outside the pinned closure."""
    result = {}
    for module in tuple(modules.values()):
        filename = getattr(module, "__file__", None)
        if filename is None:
            continue
        path = Path(filename).absolute()
        if not path.is_relative_to(project):
            continue
        if any(path.is_relative_to(root) for root in dependency_roots):
            continue
        require(path.resolve(strict=True) == path, "import_alias")
        matches = [
            (label, value)
            for label, value in roots.items()
            if path.is_relative_to(value["directory"])
        ]
        require(len(matches) == 1, "import_outside_pinned_closure")
        label, root = matches[0]
        relative = str(path.relative_to(root["directory"]))
        actual = hashlib.sha256(read_bytes(path)).hexdigest()
        require(root["files"].get(relative) == actual, "import_changed")
        result[label + "/" + relative] = actual
    require(bool(result), "import_inventory_required")
    return dict(sorted(result.items()))


def bind_source_result(done, admission, evaluation, staging, verified):
    """Retain the original completed paid transaction and native verdict."""
    require(
        done["state"] == "model_source_review_complete"
        and done["exception_task"] is None
        and type(done["assessed_nanodollars"]) is int
        and done["assessed_nanodollars"] >= 0
        and done["admission_sha256"] == digest(admission)
        and evaluation["failure"] is None,
        "completed_source_required",
    )
    native = evaluation["native_evaluation"]
    require(
        native["batch_disposition"] == "accepted"
        and native["database_committed"] is False
        and native["published"] is False
        and admission["scope"]["selected_doi"] == done["doi"]
        and native["batch_id"] == admission["scope"]["batch_id"] == staging["batch_id"],
        "source_identity_changed",
    )
    require(
        Path(native["private_handoff"]).stem == staging["handoff_sha256"]
        and staging["schema"] == "aps-private-canonical-staging/1"
        and staging["access"] == "restricted"
        and staging["canonical_database_committed"] is False
        and staging["published"] is False
        and verified["staging"] == staging
        and verified["staging_sha256"] == digest(staging),
        "native_staging_changed",
    )
    rows = staging["rows"]
    require(
        0 < len(rows) <= 64
        and len({row["assertion_key"] for row in rows}) == len(rows)
        and all(
            row["doi"] == done["doi"] and row["quality_status"] == "accepted"
            for row in rows
        )
        and {item["native"]["assertion_key"] for item in verified["rows"]}
        == {row["assertion_key"] for row in rows}
        and len(verified["rows"]) == len(rows),
        "complete_native_row_scope_required",
    )
    by_key = {row["assertion_key"]: row for row in rows}
    require(
        all(
            item["native"] == by_key[item["native"]["assertion_key"]]
            for item in verified["rows"]
        ),
        "native_row_changed",
    )


def classify_source(verified, handoff, bundles, primary_by_review_row, assess):
    """Keep all native rows and supporting anchors when declaring quantity kinds."""
    by_row = {row["row_id"]: row for row in handoff["rows"]}
    selected = verified["rows"]
    require(
        len(by_row) == len(handoff["rows"]) == len(selected)
        and set(by_row)
        == set(primary_by_review_row)
        == {item["native"]["review_row_id"] for item in selected},
        "complete_quantity_selection_required",
    )
    assessments, anchor_blocks = {}, {}
    for item in selected:
        native = item["native"]
        reviewed = by_row[native["review_row_id"]]
        require(
            all(
                native[key] == reviewed[key]
                for key in (
                    "doi",
                    "capture_id",
                    "bag_sha256",
                    "member_path",
                    "member_sha256",
                    "candidate_sha256",
                    "bundle_sha256",
                    "evidence",
                )
            ),
            "handoff_native_identity_changed",
        )
        bundle = bundles[native["bundle_sha256"]]
        require(
            digest(bundle) == native["bundle_sha256"]
            and bundle["work_id"] == "aps:" + native["doi"],
            "bundle_changed",
        )
        by_block = {block["id"]: block for block in bundle["blocks"]}
        require(len(by_block) == len(bundle["blocks"]), "duplicate_source_block")
        blocks = [
            by_block[key]
            for key in sorted(
                {span["block_id"] for span in native["evidence"].values()}
            )
        ]
        key = native["assertion_key"]
        assessments[key] = assess(
            native, blocks, primary_by_review_row[native["review_row_id"]]
        )
        anchor_blocks[key] = deepcopy(blocks)
    return assessments, anchor_blocks
