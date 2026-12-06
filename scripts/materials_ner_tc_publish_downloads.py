"""Publish verified CSV bytes after matching a fresh canonical database export."""

import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import os
import tempfile

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from materials_ner_tc_export import export
from ingestion.materials_ner.reviewed_reader import immutable
from services.materials_dataset_download import FILES, canonical_download_state


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def checked_csv_files(csv_dir):
    csv_dir = Path(csv_dir)
    manifest_bytes = (csv_dir / "MANIFEST.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    verified = json.loads((csv_dir / "CSV_VERIFICATION.json").read_text())
    modern = manifest["schema"] == "materials-tabular-export/4"
    if modern:
        from materials_ner_tc_tabular import verify

        replayed = verify(csv_dir, write_report=False)
        if (
            verified != replayed
            or replayed["manifest_sha256"] != hashlib.sha256(manifest_bytes).hexdigest()
        ):
            raise ValueError("csv_verification_does_not_match_replay")
    elif manifest["schema"] != "materials-tabular-export/3" or verified[
        "schema"
    ] not in {"materials-csv-verification/3", "materials-csv-verification/4"}:
        raise ValueError("verified_provenance_export_required")
    if verified["source_dataset_sha256"] != manifest["source"]["sha256"]:
        raise ValueError("verification_source_mismatch")
    language_flags = (
        ("no_cjk_or_private_paths",)
        if verified["schema"].endswith("/3")
        else ("no_cjk_in_structured_fields", "private_paths_absent")
    )
    quote_flags = (
        (
            "original_arxiv_quotes_unchanged",
            "aps_source_quotes_absent",
            "source_qualifications_preserved",
            "typed_evidence_preserved",
        )
        if modern
        else ("original_quotes_unchanged",)
    )
    for key in (
        "csv_roundtrip_verified",
        *quote_flags,
        "quantity_relations_preserved",
        "no_unknown_pressure_imputation",
        "no_known_group_split_leakage",
        *language_flags,
        "training_quality_and_lifecycle_metadata_verified",
        "training_metadata_is_not_model_input",
    ):
        if verified.get(key) is not True:
            raise ValueError(f"csv_verification_missing:{key}")
    artifacts = {Path(item["path"]).name: item for item in manifest["artifacts"]}
    files = {}
    for kind, name in FILES.items():
        item = artifacts[name]
        if sha(csv_dir / name) != item["sha256"]:
            raise ValueError(f"csv_changed:{kind}")
        if item["rows"] != verified[f"{'result' if kind == 'results' else kind}_rows"]:
            raise ValueError(f"csv_count_mismatch:{kind}")
        files[kind] = dict(
            rows=item["rows"], columns=item["columns"], sha256=item["sha256"]
        )
    return manifest, files


async def publish(database_url, csv_dir, output, check_output, evidence_root=None):
    csv_dir, output = Path(csv_dir), Path(output)
    manifest, files = checked_csv_files(csv_dir)
    engine = create_async_engine(database_url, isolation_level="REPEATABLE READ")
    try:
        async with engine.connect() as db:
            await db.execute(text("SET TRANSACTION READ ONLY"))
            before = await canonical_download_state(db)
        report, _ = await export(
            database_url, check_output, evidence_root=evidence_root
        )
        async with engine.connect() as db:
            await db.execute(text("SET TRANSACTION READ ONLY"))
            after = await canonical_download_state(db)
    finally:
        await engine.dispose()
    if before != after:
        raise ValueError("canonical_database_changed_during_snapshot_preparation")
    source_digest = manifest["source"]["sha256"]
    if (
        report["dataset"]["sha256"] != source_digest
        or report["rows"] != files["results"]["rows"]
        or before["rows"] != report["rows"]
    ):
        raise ValueError("csv_does_not_match_current_canonical_database")
    modern = manifest["schema"] == "materials-tabular-export/4"
    if report.get("aps_hash_only_source_rows", 0) and not modern:
        raise ValueError("aps_requires_quote_free_tabular_policy")
    version = source_digest
    if modern:
        from materials_ner_tc_tabular import encoded

        version = hashlib.sha256(
            encoded(
                dict(
                    policy="materials-downloads-version/2",
                    tabular_bundle_sha256=manifest["bundle_sha256"],
                    canonical_state=before,
                )
            ).encode()
        ).hexdigest()
    snapshot = dict(
        schema="materials-downloads/1",
        version=version,
        created_at=manifest["created_at"],
        canonical_state=before,
        files=files,
        paper_count=report["papers"],
        source_scope=manifest["source_scope"],
        training_policy=manifest["training_source"]["interpretation"],
        grouping_policy=manifest["training_source"]["grouping"],
    )
    # Bind the actual bytes copied after the SQL replay, not just the earlier
    # manifest check. A changed candidate leaves CURRENT untouched.
    payloads = {kind: (csv_dir / name).read_bytes() for kind, name in FILES.items()}
    if any(
        hashlib.sha256(data).hexdigest() != files[kind]["sha256"]
        for kind, data in payloads.items()
    ):
        raise ValueError("csv_changed_after_canonical_replay")
    folder = output / version
    if folder.is_symlink() or not folder.resolve().is_relative_to(output.resolve()):
        raise ValueError("invalid_output_snapshot_directory")
    folder.mkdir(parents=True, exist_ok=True)
    snapshot_path = folder / "SNAPSHOT.json"
    if snapshot_path.is_symlink():
        raise ValueError("linked_snapshot")
    if modern:
        snapshot.update(
            tabular_policy=manifest["schema"],
            source_dataset_sha256=source_digest,
            tabular_bundle_sha256=manifest["bundle_sha256"],
        )
        if snapshot_path.exists():
            previous = json.loads(snapshot_path.read_bytes())
            if {k: v for k, v in previous.items() if k != "created_at"} != {
                k: v for k, v in snapshot.items() if k != "created_at"
            }:
                raise ValueError("immutable_snapshot_identity_conflict")
            snapshot = previous
    for kind, name in FILES.items():
        if (folder / name).is_symlink():
            raise ValueError("linked_csv")
        immutable(folder / name, payloads[kind])
    immutable(
        snapshot_path, (json.dumps(snapshot, indent=2, sort_keys=True) + "\n").encode()
    )
    fd, temporary = tempfile.mkstemp(prefix="CURRENT.", suffix=".json", dir=output)
    try:
        with os.fdopen(fd, "w") as handle:
            os.fchmod(handle.fileno(), 0o644)
            json.dump(dict(version=version), handle)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        Path(temporary).replace(output / "CURRENT.json")
        directory_fd = os.open(output, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if Path(temporary).exists():
            Path(temporary).unlink()
    return dict(
        version=version,
        rows=report["rows"],
        papers=report["papers"],
        published_at=datetime.now(timezone.utc).isoformat(),
        local_only=True,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database-url", required=True)
    p.add_argument("--csv-directory", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--check-output", type=Path, required=True)
    p.add_argument("--evidence-root", type=Path)
    a = p.parse_args()
    print(
        json.dumps(
            asyncio.run(
                publish(
                    a.database_url,
                    a.csv_directory,
                    a.output,
                    a.check_output,
                    a.evidence_root,
                )
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
