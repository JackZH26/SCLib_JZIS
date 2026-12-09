"""Build and replay source-scoped CSVs without distributing APS quotations.

This is a projection of an admitted canonical snapshot, not scientific review.
Private input JSONL/receipts stay in this preparation directory. The publisher
copies only the three CSVs and its bounded public snapshot.
"""

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
import tempfile

from ingestion.materials_ner.reviewed_reader import immutable
from ingestion.materials_ner.contract import Quantity
from ingestion.materials_ner.quantities import normalize
from materials_ner_tc_export_language import check_csv_rows
from materials_ner_tc_training_view import FEATURES, build as build_training
from services.materials_aps_export import PRIVATE_PATH, validate_public_row
from services.materials_dataset_download import FILES
from services.materials_source_url import source_url

POLICY = "materials-tabular-export/4"
VERIFICATION = "materials-csv-verification/5"
SOURCE_SCOPE = "Selected source assertions. complete_paper=false means no complete-paper extraction or recall claim."
TRAINING_POLICY = "Reported primary experimental scalar Tc. Approximate values remain flagged. No midpoint is imputed."
GROUPING_POLICY = "Use the supplied split. Same works and known shared samples stay together; unseen-composition performance is not established."
RESULT_COLUMNS = (
    "record_id paper_id source_versions formula_as_written sample_context composition_basis "
    "tc_value_k tc_lower_k tc_upper_k tc_relation tc_approximate tc_raw tc_source_unit tc_criterion "
    "measurement_method pressure_regime pressure_gpa magnetic_field_t measurement_context sample_form substrate "
    "quality_status extraction_authorship extraction_model paper_group sample_group source_url result_origin "
    "source_role tc_criterion_raw pressure_status normalized_conditions_json admission_route batch_qualified "
    "per_record_checked independent_expert_review source_scope complete_paper extraction_date tc_uncertainty_json "
    "paper_status publication_status validity_status source_kind source_qualifications_json scientific_limitations_json source_projection_json"
).split()
EVIDENCE_COLUMNS = (
    "record_id evidence_index quote quote_location source_representation_sha256 block_id start_char end_char "
    "evidence_kind locator quote_sha256 document_sha256 image_sha256 image_role figure_panel page "
    "qualification_sha256 field_paths_json evidence_location_json"
).split()
TRAINING_COLUMNS = (
    "record_id feature_formula_as_written feature_specimen_form feature_pressure_regime feature_pressure_gpa "
    "feature_magnetic_flux_density_t target_tc_kelvin split work_group sample_group split_component tc_criterion "
    "measurement_method tc_approximate tc_uncertainty_json paper_id source_versions source_url quality_status "
    "admission_route batch_qualified per_record_checked paper_status publication_status validity_status dataset_version "
    "source_scope complete_paper target_context_json provenance_source_projection_json"
).split()
COLUMNS = dict(
    results=RESULT_COLUMNS, evidence=EVIDENCE_COLUMNS, training=TRAINING_COLUMNS
)
TRAINING_METADATA = (
    "schema",
    "feature_allowlist",
    "split_namespace",
    "target_context_is_not_model_input",
    "provenance_is_not_model_input",
)


def require(value, message):
    if not value:
        raise ValueError("tabular_" + message)


def encoded(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def scalar(value):
    if value is None:
        return ""
    return str(value).lower() if isinstance(value, bool) else str(value)


def cell_json(value):
    return "" if value is None or value == [] else encoded(value)


def rows(path):
    # JSONL uses LF, including when a quoted passage contains Unicode separators.
    with Path(path).open(encoding="utf-8", newline="") as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line, parse_constant=reject_nonfinite)


def reject_nonfinite(token):
    raise ValueError("tabular_nonfinite_json:" + token)


def pin(directory, relative, *, count):
    path = directory / relative
    return dict(path=relative, sha256=sha(path), bytes=path.stat().st_size, rows=count)


def input_path(directory, item, expected):
    require(
        item["path"] == expected and re.fullmatch(r"[0-9a-f]{64}", item["sha256"]),
        "input_identity",
    )
    path = directory / expected
    require(path.resolve().is_relative_to(directory.resolve()), "input_outside_bundle")
    for ancestor in (path, *path.parents):
        if ancestor == directory.parent:
            break
        require(not ancestor.is_symlink(), "linked_input")
    require(
        path.is_file()
        and sha(path) == item["sha256"]
        and path.stat().st_size == item["bytes"],
        "input_changed",
    )
    return path


def project(dataset, training):
    tables = {kind: [] for kind in FILES}
    urls = {}
    aps_count = 0
    for row in rows(dataset):
        require(row["id"] not in urls, "duplicate_record_id")
        aps = row["paper_id"].startswith("aps:")
        projection = validate_public_row(row) if aps else None
        require(aps or row["paper_id"].startswith("arxiv:"), "unsupported_source")
        aps_count += aps
        url = (
            projection["source_url"]
            if aps
            else source_url(
                dict(paper_source="arxiv", paper_id=row["paper_id"]),
                row["publication_versions"],
            )
        )
        urls[row["id"]] = url
        require(len(row["compositions"]) == 1, "single_as_written_composition_required")
        composition, quality = row["compositions"][0], row["quality"]
        metadata, context, quantity = (
            row["extraction_metadata"],
            row["composition_context"],
            row["quantity"],
        )
        normalized = normalize("tc", Quantity.model_validate(quantity))["normalized"]
        require(
            all(
                row.get(field) == normalized.get(key)
                for field, key in (
                    ("value_kelvin", "value"),
                    ("value_lower_kelvin", "lower"),
                    ("value_upper_kelvin", "upper"),
                    ("value_relation", "relation"),
                )
            ),
            "scalar_quantity_mismatch",
        )
        origin = metadata.get("native_origin", {}) if not aps else {}
        result = dict(
            record_id=row["id"],
            paper_id=row["paper_id"],
            source_versions=";".join(row["publication_versions"]),
            formula_as_written=composition["formula_raw"],
            sample_context=row.get("sample_label"),
            composition_basis=composition.get("composition_basis"),
            tc_value_k=row["value_kelvin"],
            tc_lower_k=row.get("value_lower_kelvin"),
            tc_upper_k=row.get("value_upper_kelvin"),
            tc_relation=row["value_relation"],
            tc_approximate=quantity["approximate"],
            tc_raw=quantity["raw"],
            tc_source_unit=quantity["unit"],
            tc_criterion=row["tc_definition"],
            measurement_method=row["measurement_method"],
            pressure_regime=row["conditions"]["pressure"]["regime"],
            pressure_gpa=row["pressure_gpa"],
            magnetic_field_t=row["magnetic_field_t"],
            measurement_context=row.get("details_raw"),
            sample_form=context["target_kind"],
            substrate=context.get("substrate_raw"),
            quality_status=quality["quality_status"],
            extraction_authorship="model_extracted"
            if origin.get("extraction_model")
            else None,
            extraction_model=origin.get("extraction_model"),
            paper_group=row["split_group"],
            sample_group=row["sample_group"],
            source_url=url,
            result_origin=row["raw_record"]["origin"],
            source_role=row["raw_record"]["source_role"],
            tc_criterion_raw=metadata.get("result_semantics", {})
            .get("definition", {})
            .get("criterion_raw"),
            pressure_status=row["pressure_status"],
            normalized_conditions_json=cell_json(row.get("normalized_conditions", [])),
            admission_route=quality.get("admission_route", "qualified_batch"),
            batch_qualified=quality["batch_qualified"],
            per_record_checked=quality["per_record_checked"],
            independent_expert_review=quality["independent_expert_review"],
            source_scope=quality["source_scope"],
            complete_paper=quality["complete_paper"],
            extraction_date=origin.get("extraction_date"),
            tc_uncertainty_json=cell_json(quantity["uncertainty"]),
            paper_status=row["paper_status"],
            publication_status=row["publication_status"],
            validity_status=row["validity_status"],
            source_kind=row.get("source_kind"),
            source_qualifications_json=cell_json(projection["source_qualifications"])
            if aps
            else "",
            scientific_limitations_json=cell_json(projection["scientific_limitations"])
            if aps
            else "",
            source_projection_json=encoded(projection) if aps else "",
        )
        tables["results"].append({key: scalar(value) for key, value in result.items()})
        require(bool(row["evidence"]), "source_evidence_required")
        for index, evidence in enumerate(row["evidence"], 1):
            target = {key: "" for key in EVIDENCE_COLUMNS}
            target.update(
                record_id=row["id"],
                evidence_index=str(index),
                evidence_kind=evidence.get("evidence_kind", "text"),
            )
            if aps:
                require("quote" not in evidence, "aps_quote_forbidden")
                for key in (
                    "locator",
                    "quote_sha256",
                    "document_sha256",
                    "image_sha256",
                    "image_role",
                    "figure_panel",
                    "page",
                    "qualification_sha256",
                ):
                    target[key] = scalar(evidence.get(key))
                target.update(
                    quote_location=evidence["locator"],
                    field_paths_json=cell_json(evidence["field_paths"]),
                    evidence_location_json=encoded(evidence),
                )
            else:
                for key in EVIDENCE_COLUMNS[:8]:
                    if key in evidence:
                        target[key] = scalar(evidence[key])
                target.update(
                    locator=evidence["quote_location"],
                    quote_sha256=hashlib.sha256(evidence["quote"].encode()).hexdigest(),
                    field_paths_json=cell_json(evidence["field_paths"]),
                )
            tables["evidence"].append(target)
    seen_training = set()
    for row in rows(training):
        identifier = row["record_id"]
        require(
            identifier in urls and identifier not in seen_training, "training_identity"
        )
        seen_training.add(identifier)
        require(set(row["features"]) <= set(FEATURES), "training_feature_allowlist")
        provenance, context, groups = (
            row["provenance"],
            row["target_context"],
            row["groups"],
        )
        target = {key: "" for key in TRAINING_COLUMNS}
        target.update(
            {"feature_" + key: scalar(value) for key, value in row["features"].items()}
        )
        target.update(
            {
                key: scalar(value)
                for key, value in provenance.items()
                if key in TRAINING_COLUMNS
            }
        )
        target.update(
            record_id=identifier,
            target_tc_kelvin=scalar(row["target"]["tc_kelvin"]),
            split=groups["split"],
            work_group=groups["work_id"],
            sample_group=groups["sample_group"],
            split_component=groups["split_component"],
            tc_criterion=scalar(context["criterion"]),
            measurement_method=scalar(context["method"]),
            tc_approximate=scalar(context["approximate"]),
            tc_uncertainty_json=cell_json(context["uncertainty_as_reported"]),
            source_versions=";".join(provenance["source_versions"]),
            source_url=urls[identifier],
            target_context_json=encoded(context),
            provenance_source_projection_json=cell_json(
                provenance.get("source_projection")
            ),
        )
        tables["training"].append(target)
    for kind, table in tables.items():
        require(
            all(set(row) == set(COLUMNS[kind]) for row in table), "unexpected_columns"
        )
        check_csv_rows(FILES[kind], COLUMNS[kind], table)
        require(not PRIVATE_PATH.search(encoded(table)), "private_path_in_csv")
    return tables, aps_count


def csv_bytes(kind, table):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=COLUMNS[kind], lineterminator="\n")
    writer.writeheader()
    writer.writerows(table)
    return stream.getvalue().encode()


def bundle_identity(manifest):
    return hashlib.sha256(
        encoded(
            dict(
                policy=POLICY,
                source_sha256=manifest["source"]["sha256"],
                training_sha256=manifest["training_source"]["sha256"],
                files={
                    Path(a["path"]).name: a["sha256"] for a in manifest["artifacts"]
                },
                source_scope=manifest["source_scope"],
                training_policy=manifest["training_source"]["interpretation"],
                grouping_policy=manifest["training_source"]["grouping"],
            )
        ).encode()
    ).hexdigest()


def build(dataset, output):
    dataset, output = Path(dataset), Path(output)
    output.mkdir(parents=True, exist_ok=True)
    immutable(output / "CANONICAL_SOURCE.jsonl", dataset.read_bytes())
    canonical = output / "CANONICAL_SOURCE.jsonl"
    training_manifest = build_training(canonical, output / "training")
    training = output / "training/TRAINING_ROWS.jsonl"
    tables, aps_count = project(canonical, training)
    artifacts = []
    for kind, name in FILES.items():
        immutable(output / name, csv_bytes(kind, tables[kind]))
        artifacts.append(
            {
                **pin(output, name, count=len(tables[kind])),
                "columns": len(COLUMNS[kind]),
            }
        )
    manifest = dict(
        schema=POLICY,
        created_at=datetime.now(timezone.utc).isoformat(),
        source=pin(output, "CANONICAL_SOURCE.jsonl", count=len(tables["results"])),
        training_source={
            **pin(
                output, "training/TRAINING_ROWS.jsonl", count=len(tables["training"])
            ),
            "interpretation": TRAINING_POLICY,
            "grouping": GROUPING_POLICY,
            "feature_columns": ["feature_" + f for f in FEATURES],
        },
        training_manifest={k: training_manifest[k] for k in TRAINING_METADATA},
        artifacts=artifacts,
        source_scope=SOURCE_SCOPE,
        aps_rows=aps_count,
        aps_source_quotes_included=False,
        original_documents_included=False,
        scientific_accuracy_reassessed=False,
        production_deployed=False,
    )
    manifest["bundle_sha256"] = bundle_identity(manifest)
    immutable(
        output / "MANIFEST.json",
        (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode(),
    )
    return verify(output)


def verify(directory, *, write_report=True):
    directory = Path(directory).resolve()
    manifest_path = directory / "MANIFEST.json"
    require(not manifest_path.is_symlink(), "linked_manifest")
    manifest_hash = sha(manifest_path)
    manifest = json.loads(manifest_path.read_bytes())
    require(
        manifest["schema"] == POLICY
        and manifest["source_scope"] == SOURCE_SCOPE
        and manifest["training_source"]["interpretation"] == TRAINING_POLICY
        and manifest["training_source"]["grouping"] == GROUPING_POLICY,
        "export_policy",
    )
    require(
        manifest["bundle_sha256"] == bundle_identity(manifest),
        "bundle_identity_changed",
    )
    require(
        manifest["aps_source_quotes_included"] is False
        and manifest["original_documents_included"] is False
        and manifest["scientific_accuracy_reassessed"] is False
        and manifest["production_deployed"] is False,
        "unearned_scope",
    )
    dataset = input_path(directory, manifest["source"], "CANONICAL_SOURCE.jsonl")
    training = input_path(
        directory, manifest["training_source"], "training/TRAINING_ROWS.jsonl"
    )
    # Replay the same versioned training policy from canonical input. A supplied
    # training file or a self-reported CSV verification flag is not authority.
    with tempfile.TemporaryDirectory(prefix="sclib-tabular-training-replay-") as temp:
        replay = build_training(dataset, Path(temp))
        require(
            sha(Path(temp) / "TRAINING_ROWS.jsonl") == sha(training),
            "training_does_not_match_canonical",
        )
        expected_training_metadata = {k: replay[k] for k in TRAINING_METADATA}
        require(
            expected_training_metadata == manifest["training_manifest"],
            "training_policy_changed",
        )
        require(
            manifest["training_source"]["feature_columns"]
            == ["feature_" + f for f in FEATURES],
            "feature_columns_changed",
        )
    expected, aps_count = project(dataset, training)
    require(
        manifest["aps_rows"] == aps_count
        and manifest["source"]["rows"] == len(expected["results"])
        and manifest["training_source"]["rows"] == len(expected["training"]),
        "source_row_count",
    )
    require(
        len(manifest["artifacts"]) == len(FILES)
        and {a["path"] for a in manifest["artifacts"]} == set(FILES.values()),
        "artifact_allowlist",
    )
    cjk_quotes = 0
    for kind, name in FILES.items():
        item = next(a for a in manifest["artifacts"] if a["path"] == name)
        path = input_path(directory, item, name)
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            table = list(reader)
        require(
            reader.fieldnames == COLUMNS[kind]
            and item["columns"] == len(COLUMNS[kind])
            and item["rows"] == len(table),
            "csv_shape_changed",
        )
        require(table == expected[kind], "csv_does_not_match_canonical:" + kind)
        cjk_quotes += check_csv_rows(name, COLUMNS[kind], table)
        require(sha(path) == item["sha256"], "csv_changed_during_verification")
    require(
        sha(manifest_path) == manifest_hash
        and sha(dataset) == manifest["source"]["sha256"]
        and sha(training) == manifest["training_source"]["sha256"],
        "inputs_changed_during_verification",
    )
    report = dict(
        schema=VERIFICATION,
        manifest_sha256=manifest_hash,
        bundle_sha256=manifest["bundle_sha256"],
        source_dataset_sha256=manifest["source"]["sha256"],
        result_rows=len(expected["results"]),
        evidence_rows=len(expected["evidence"]),
        training_rows=len(expected["training"]),
        aps_rows=aps_count,
        csv_roundtrip_verified=True,
        original_arxiv_quotes_unchanged=True,
        aps_source_quotes_absent=True,
        original_documents_absent=True,
        quantity_relations_preserved=True,
        no_unknown_pressure_imputation=True,
        no_known_group_split_leakage=True,
        no_cjk_in_structured_fields=True,
        private_paths_absent=True,
        original_quotes_with_cjk=cjk_quotes,
        training_quality_and_lifecycle_metadata_verified=True,
        training_metadata_is_not_model_input=True,
        source_qualifications_preserved=True,
        source_revision_unknown_preserved=True,
        typed_evidence_preserved=True,
        scientific_accuracy_reassessed=False,
        production_deployed=False,
    )
    if write_report:
        immutable(
            directory / "CSV_VERIFICATION.json",
            (json.dumps(report, indent=2, sort_keys=True) + "\n").encode(),
        )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    if args.verify_only:
        result = verify(args.output)
    else:
        if args.dataset is None:
            parser.error("--dataset is required for a new export")
        result = build(args.dataset, args.output)
    print(json.dumps(result, indent=2))
