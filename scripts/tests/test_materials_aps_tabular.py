"""Mixed CSV provenance, tamper rejection and owned SQL-to-download replay."""

from copy import deepcopy
import csv
import hashlib
import json
from pathlib import Path
import sys
import shutil

import pytest

SITE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(SITE / p) for p in ("api", "scripts", "ingestion")]
import materials_ner_tc_tabular as tabular  # noqa:E402
import materials_ner_tc_publish_downloads as publisher  # noqa:E402
import materials_ner_tc_export as exporter  # noqa:E402
import materials_aps_ner_canonical as writer  # noqa:E402
import materials_aps_ner_projection as canonical  # noqa:E402
from test_materials_aps_export import (  # noqa:E402,F401
    public_figure as public_figure,
    figure as figure,
    admission,
)
from test_materials_aps_ner_canonical import (  # noqa:E402,F401
    isolated as isolated,
    native as native,
    seeded,
    run_case,
)
from test_materials_ner_tc_training_view import record  # noqa:E402
from services.materials_dataset_download import (  # noqa:E402
    FILES,
    DownloadUnavailable,
    assert_current,
    canonical_download_state,
    public_snapshot,
    read_csv,
    read_snapshot,
)


def legacy():
    row = record()
    row["quantity"].update(
        raw="about 5.1 K",
        status="reported",
        relation="exact",
        value=5.1,
        lower=None,
        upper=None,
    )
    row.update(
        value_lower_kelvin=None,
        value_upper_kelvin=None,
        sample_label='Synthetic sample, "A"',
        details_raw=None,
        pressure_status="not_reported",
        normalized_conditions=[],
        extraction_metadata=dict(
            materials_outcome=dict(quantity=deepcopy(row["quantity"])),
            result_semantics=dict(definition=dict(criterion_raw="onset")),
            native_origin=dict(
                extraction_model="gpt-6-luna",
                extraction_date="2026-10-28T16:34:07.633785+00:00",
                terminal_pin=dict(path="/Users/private/not-exported"),
            ),
        ),
    )
    row["quality"].update(independent_expert_review=False)
    row["compositions"][0]["composition_basis"] = "unresolved"
    row["evidence"] = [
        dict(
            quote='Original source: 図1\nTc = 5.1 K, "onset".\u2028End.',
            quote_location="pdf_page:2",
            source_representation_sha256="9" * 64,
            block_id="b1",
            start_char=7,
            end_char=57,
            field_paths=["/results/0/quantity"],
        )
    ]
    return row


def read_table(folder, kind):
    with (folder / FILES[kind]).open(newline="") as stream:
        return list(csv.DictReader(stream))


@pytest.fixture
def mixed(public_figure, tmp_path):
    source = tmp_path / "input.jsonl"
    original = [public_figure[-1], legacy()]
    source.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in original)
    )
    output = tmp_path / "csv"
    report = tabular.build(source, output)
    return output, original, report


def rewrite_manifest(folder, manifest):
    manifest["bundle_sha256"] = tabular.bundle_identity(manifest)
    (folder / "MANIFEST.json").write_text(
        json.dumps(manifest, sort_keys=True, indent=2) + "\n"
    )


def rewrite_table(folder, kind, change):
    table = read_table(folder, kind)
    change(table)
    path = folder / FILES[kind]
    path.write_bytes(tabular.csv_bytes(kind, table))
    manifest = json.loads((folder / "MANIFEST.json").read_bytes())
    artifact = next(a for a in manifest["artifacts"] if a["path"] == path.name)
    artifact.update(sha256=tabular.sha(path), bytes=path.stat().st_size)
    rewrite_manifest(folder, manifest)


def test_mixed_csv_keeps_science_scope_and_legacy_quotes_without_aps_text(mixed):
    folder, original, report = mixed
    assert report["schema"] == "materials-csv-verification/5"
    assert (
        report["result_rows"],
        report["training_rows"],
        report["evidence_rows"],
        report["aps_rows"],
    ) == (2, 2, 3, 1)
    assert (
        report["original_quotes_with_cjk"] == 1
        and report["scientific_accuracy_reassessed"] is False
    )
    results = read_table(folder, "results")
    aps, arxiv = results
    assert (
        len(aps) == 47
        and len(read_table(folder, "evidence")[0]) == 19
        and len(read_table(folder, "training")[0]) == 30
    )
    assert aps["tc_approximate"] == "true" and float(aps["tc_value_k"]) == 3.8
    assert (
        aps["source_versions"] == ""
        and aps["pressure_gpa"] == aps["magnetic_field_t"] == ""
    )
    assert aps["extraction_model"] == aps["extraction_authorship"] == ""
    projection = json.loads(aps["source_projection_json"])
    assert projection == original[0]["source_projection"]
    assert (
        json.loads(aps["source_qualifications_json"])[0]["prior_source_judgments"][1][
            "verdict"
        ]
        == "incorrect"
    )
    evidence = read_table(folder, "evidence")
    assert {e["image_role"] for e in evidence[:2]} == {"full_page", "detail"}
    assert all(
        e["quote"]
        == e["quote_sha256"]
        == e["source_representation_sha256"]
        == e["block_id"]
        == e["start_char"]
        == e["end_char"]
        == ""
        for e in evidence[:2]
    )
    assert all(
        json.loads(e["evidence_location_json"])["page"] == 2 for e in evidence[:2]
    )
    assert evidence[-1]["quote"] == original[1]["evidence"][0]["quote"]
    assert (
        arxiv["source_url"] == "https://arxiv.org/pdf/testv1"
        and arxiv["extraction_model"] == "gpt-6-luna"
    )
    assert arxiv["sample_context"] == original[1]["sample_label"]
    training = read_table(folder, "training")[0]
    assert json.loads(training["provenance_source_projection_json"]) == projection
    assert (
        json.loads(training["target_context_json"])["source_qualifications"]
        == projection["source_qualifications"]
    )
    assert {k for k in training if k.startswith("feature_")} == {
        "feature_" + f for f in tabular.FEATURES
    }
    for name in FILES.values():
        raw = (folder / name).read_text()
        assert (
            "PRIVATE" not in raw
            and "/Users/" not in raw
            and "aps_native_origin" not in raw
        )
    manifest, checked = publisher.checked_csv_files(folder)
    assert (
        manifest["schema"] == "materials-tabular-export/4"
        and checked["results"]["rows"] == 2
    )


@pytest.mark.parametrize(
    "case",
    [
        "aps_quote",
        "figure_page",
        "qualification",
        "unknown_field",
        "source_version",
        "approximate",
        "feature_leak",
    ],
)
def test_corrected_hashes_and_old_success_flags_cannot_hide_changed_csv(mixed, case):
    folder, _, _ = mixed
    kind = (
        "evidence"
        if case in {"aps_quote", "figure_page"}
        else "training"
        if case == "feature_leak"
        else "results"
    )

    def change(table):
        if case == "aps_quote":
            table[0]["quote"] = "invented original APS quotation"
        elif case == "figure_page":
            table[0]["page"] = "3"
        elif case == "qualification":
            table[0]["source_qualifications_json"] = "[]"
        elif case == "unknown_field":
            table[0]["magnetic_field_t"] = "0"
        elif case == "source_version":
            table[0]["source_versions"] = "v1"
        elif case == "approximate":
            table[0]["tc_approximate"] = "false"
        else:
            table[0]["feature_magnetic_flux_density_t"] = "0"

    rewrite_table(folder, kind, change)
    with pytest.raises(ValueError, match="csv_does_not_match_canonical"):
        publisher.checked_csv_files(folder)


def test_training_file_cannot_assign_a_new_target_even_with_consistent_csv_hashes(
    mixed,
):
    folder, _, _ = mixed
    path = folder / "training/TRAINING_ROWS.jsonl"
    training = list(tabular.rows(path))
    training[0]["target"]["tc_kelvin"] = 9
    path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in training))
    manifest = json.loads((folder / "MANIFEST.json").read_bytes())
    manifest["training_source"].update(
        sha256=tabular.sha(path), bytes=path.stat().st_size
    )
    rewrite_manifest(folder, manifest)
    rewrite_table(
        folder, "training", lambda table: table[0].update(target_tc_kelvin="9")
    )
    with pytest.raises(ValueError, match="training_does_not_match_canonical"):
        publisher.checked_csv_files(folder)


def test_training_metadata_and_verification_cannot_silently_drop_scope(mixed):
    folder, _, _ = mixed
    manifest = json.loads((folder / "MANIFEST.json").read_bytes())
    manifest["training_manifest"] = {}
    rewrite_manifest(folder, manifest)
    with pytest.raises(ValueError, match="training_policy_changed"):
        publisher.checked_csv_files(folder)


def test_linked_source_is_rejected_before_training_replay(mixed, tmp_path):
    folder, _, _ = mixed
    source = folder / "CANONICAL_SOURCE.jsonl"
    outside = tmp_path / "outside.jsonl"
    source.rename(outside)
    source.symlink_to(outside)
    with pytest.raises(ValueError, match="input_outside_bundle|linked_input"):
        publisher.checked_csv_files(folder)


def test_verification_receipt_is_replayed_instead_of_trusted(mixed):
    folder, _, _ = mixed
    path = folder / "CSV_VERIFICATION.json"
    report = json.loads(path.read_bytes())
    report["source_qualifications_preserved"] = False
    path.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="verification_does_not_match_replay"):
        publisher.checked_csv_files(folder)


def test_csv_cannot_train_on_a_scalar_that_disagrees_with_the_source_quantity(
    public_figure, tmp_path
):
    row = deepcopy(public_figure[-1])
    row["value_kelvin"] = 9
    source = tmp_path / "wrong-scalar.jsonl"
    source.write_text(json.dumps(row) + "\n")
    with pytest.raises(ValueError, match="scalar_quantity_mismatch"):
        tabular.build(source, tmp_path / "rejected-csv")


def test_postgres_pending_admission_csv_publish_replay_and_invalidation_are_local_only(
    isolated, native, monkeypatch, tmp_path
):
    import sqlalchemy as sa

    async def scenario(factory):
        async with factory() as db, db.begin():
            verified, request = await seeded(db, native)

            def admitted_fixture(root, req):
                plan = canonical.prepare_rows(
                    verified, req["bindings"], req["source_kinds"]
                )
                for claim in plan["rows"]["material_claims"]:
                    claim["extraction_metadata"]["production_admission"] = admission()
                return plan

            monkeypatch.setattr(writer, "prepare", admitted_fixture)
            await writer.apply(db, None, request, dry_run=False)

        def forbidden(*args, **kwargs):
            raise AssertionError("APS download preparation opened an original paper")

        monkeypatch.setattr(exporter, "read_source_representation", forbidden)
        url = isolated.render_as_string(hide_password=False)
        report, _ = await exporter.export(url, tmp_path / "canonical")
        tabular.build(
            tmp_path / "canonical/MATERIALS_TC_DATASET.jsonl", tmp_path / "csv"
        )
        output = tmp_path / "private-download-rehearsal"
        first = await publisher.publish(
            url, tmp_path / "csv", output, tmp_path / "fresh1"
        )
        folder, snapshot = read_snapshot(output)
        assert first["version"] != report["dataset"]["sha256"]
        assert (
            snapshot["canonical_state"]["rows"] == 1
            and snapshot["tabular_policy"] == "materials-tabular-export/4"
        )
        assert set(p.name for p in folder.iterdir()) == set(FILES.values()) | {
            "SNAPSHOT.json"
        }
        assert set(public_snapshot(snapshot)["files"]) == set(FILES)
        assert b"aps_native_origin" not in read_csv(folder, snapshot, "results")
        before = {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()
        }
        second = await publisher.publish(
            url, tmp_path / "csv", output, tmp_path / "fresh2"
        )
        assert second["version"] == first["version"]
        assert before == {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()
        }
        current = (output / "CURRENT.json").read_bytes()
        downgraded = tmp_path / "downgraded"
        shutil.copytree(tmp_path / "csv", downgraded)
        old_manifest = json.loads((downgraded / "MANIFEST.json").read_bytes())
        old_manifest["schema"] = "materials-tabular-export/3"
        (downgraded / "MANIFEST.json").write_text(json.dumps(old_manifest))
        old_receipt = json.loads((downgraded / "CSV_VERIFICATION.json").read_bytes())
        old_receipt.update(
            schema="materials-csv-verification/4", original_quotes_unchanged=True
        )
        (downgraded / "CSV_VERIFICATION.json").write_text(json.dumps(old_receipt))
        with pytest.raises(ValueError, match="aps_requires_quote_free_tabular_policy"):
            await publisher.publish(
                url, downgraded, output, tmp_path / "fresh-downgrade"
            )
        assert (output / "CURRENT.json").read_bytes() == current
        changed = tmp_path / "changed-after-sql"
        shutil.copytree(tmp_path / "csv", changed)
        actual_export = publisher.export

        async def export_then_change(*args, **kwargs):
            response = await actual_export(*args, **kwargs)
            with (changed / FILES["results"]).open("ab") as stream:
                stream.write(b"changed after replay\n")
            return response

        with monkeypatch.context() as mutation:
            mutation.setattr(publisher, "export", export_then_change)
            with pytest.raises(ValueError, match="csv_changed_after_canonical_replay"):
                await publisher.publish(url, changed, output, tmp_path / "fresh-toctou")
        assert (output / "CURRENT.json").read_bytes() == current
        async with factory() as db, db.begin():
            await db.execute(
                sa.text("UPDATE papers SET status='retracted' WHERE id=:paper"),
                dict(paper=request["bindings"]["paper"]["id"]),
            )
        with pytest.raises(
            ValueError, match="does_not_match_current_canonical_database"
        ):
            await publisher.publish(url, tmp_path / "csv", output, tmp_path / "fresh3")
        assert (output / "CURRENT.json").read_bytes() == current
        async with factory() as db:
            state = await canonical_download_state(db)
        with pytest.raises(DownloadUnavailable) as error:
            assert_current(snapshot, state)
        assert error.value.status == 409

    run_case(isolated, scenario)
