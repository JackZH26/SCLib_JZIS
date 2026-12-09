"""Frozen Mac NER source verification for the separate canonical API runtime.

Run only as a supervised private administrative worker. No model calls or SQL.
"""

from pathlib import Path
from copy import deepcopy
from datetime import datetime
import hashlib
import json
import re
import sys

from ingestion.materials_ner import aps_ner_staging as staging
from ingestion.materials_ner.aps_transfer import read_local_manifest
from ingestion.materials_ner.contract import digest as source_digest


def require(ok, message):
    if not ok:
        raise ValueError("aps_canonical_" + message)


def verify_staging(root, pin):
    """Load only real accepted handoffs and reconstruct identical private staging."""
    root = Path(root).resolve(strict=True)
    require(
        isinstance(pin, str) and re.fullmatch("[a-f0-9]{64}", pin),
        "staging_pin_required",
    )
    path = f"imports/canonical-staging/{pin}.json"
    saved = staging.checked_json(root, path)
    require(
        saved.get("schema") == "aps-private-canonical-staging/1"
        and source_digest(saved) == pin
        and saved.get("access") == "restricted"
        and saved.get("canonical_database_committed") is False
        and saved.get("published") is False,
        "private_staging_changed",
    )
    replay = staging.stage_handoff(root, saved["handoff_sha256"])
    require(replay["staging_sha256"] == pin, "active_source_handoff_changed")
    manifest = read_local_manifest(root, saved["batch_id"])
    verified = []
    images = None
    for native in saved["rows"]:
        entries = [
            e
            for e in manifest["entries"]
            if e["capture_id"] == native["capture_id"]
            and e["doi"].lower() == native["doi"].lower()
            and e["sha256"] == native["bag_sha256"]
        ]
        require(len(entries) == 1, "capture_identity_changed")
        entry = entries[0]
        members = [
            m
            for m in entry["members"]
            if m["path"] == native["member_path"]
            and m["sha256"] == native["member_sha256"]
        ]
        require(len(members) == 1, "original_member_changed")
        captured_at = entry["bagit_http"]["captured_at"]
        require(
            datetime.fromisoformat(captured_at).tzinfo is not None,
            "capture_timezone_required",
        )
        item = dict(
            native=deepcopy(native),
            captured_at=captured_at,
            original_member=members[0],
            batch_id=saved["batch_id"],
            original_object_path=entry["object_path"],
            images=[],
        )
        if native.get("figure_scope_qualification"):
            from ingestion.materials_ner import (
                aps_ta_figure_evidence,
                aps_ta_figure_review,
            )

            # Fresh within this call; sharing it between the two rows does not
            # persist an unverified proof across calls or mutable source state.
            if images is None:
                aps_ta_figure_evidence.load(root)
                _, images = aps_ta_figure_review.load_source(root)
            pdf = native["figure_scope_qualification"]["original_pdf_member"]
            require(pdf in entry["members"], "figure_pdf_not_in_original_capture")
            item["images"] = deepcopy(images)
        verified.append(item)
    require(0 < len(verified) <= 64, "bounded_nonempty_source_slice_required")
    return dict(
        staging=saved,
        staging_sha256=pin,
        staging_path=str(root / path),
        staging_bytes_sha256=hashlib.sha256((root / path).read_bytes()).hexdigest(),
        rows=verified,
    )


if __name__ == "__main__":
    root, pin = sys.argv[1:]
    value = verify_staging(root, pin)
    frozen = Path(staging.__file__).resolve().parents[3]
    imported = {}
    for name, module in tuple(sys.modules.items()):
        if name.startswith("ingestion.") and getattr(module, "__file__", None):
            path = Path(module.__file__).resolve()
            require(path.is_relative_to(frozen), "source_module_outside_release")
            imported[str(path.relative_to(frozen))] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
    value["imported_source_files"] = imported
    print(
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        )
    )
