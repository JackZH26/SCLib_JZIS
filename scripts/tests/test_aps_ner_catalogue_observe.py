"""Source-bound read-only observations, including absent provider arXiv IDs."""

import hashlib
import json
from pathlib import Path
import sys

import pytest
import sqlalchemy as sa

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import aps_ner_catalogue_observe as observe  # noqa:E402


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = observe.canonical(value)
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


@pytest.fixture
def captured(tmp_path, monkeypatch):
    monkeypatch.setattr(observe, "ROOT", tmp_path)

    def build(*, arxiv=None, metadata_doi="10.1103/example", other_capture=False):
        metadata = tmp_path / "metadata/capture.json"
        ids = {"doi": metadata_doi}
        if arxiv is not None:
            ids["arxiv"] = arxiv
        metadata_sha = write(metadata, {"data": {"identifiers": ids}})
        entry = dict(
            doi="10.1103/example",
            capture_id="c" * 64,
            sha256="b" * 64,
            metadata_path="metadata/capture.json",
            metadata_sha256=metadata_sha,
        )
        manifest = {"entries": [entry]}
        batch = observe.digest(manifest)
        write(tmp_path / "manifests" / (batch + ".json"), manifest)
        rows = [
            dict(
                doi=entry["doi"],
                capture_id=entry["capture_id"],
                bag_sha256=entry["sha256"],
            )
        ]
        if other_capture:
            rows.append(dict(rows[0], capture_id="d" * 64))
        stage = dict(
            schema="aps-private-canonical-staging/1",
            access="restricted",
            canonical_database_committed=False,
            published=False,
            batch_id=batch,
            rows=rows,
        )
        pin = observe.digest(stage)
        write(tmp_path / "imports/canonical-staging" / (pin + ".json"), stage)
        return pin, stage, metadata

    return build


def test_doi_only_capture_does_not_invent_arxiv_revision_or_identity(captured):
    pin, stage, _ = captured()
    source = observe.source_relation(pin)
    assert source["doi"] == "10.1103/example"
    assert source["staging_sha256"] == pin
    assert source["original_capture_id"] == stage["rows"][0]["capture_id"]
    assert source["bag_sha256"] == stage["rows"][0]["bag_sha256"]
    assert (
        source["arxiv_id"]
        is source["provider_arxiv_literal"]
        is source["provider_revision"]
        is None
    )
    assert source["identity_accepted"] is False
    assert observe.paper_identity_parameters(source) == dict(
        doi="10.1103/example", ids=["aps:10.1103/example"], arxiv=None
    )


@pytest.mark.parametrize(
    ("literal", "identifier", "revision"),
    [
        ("arXiv:2601.01234v2", "2601.01234", "v2"),
        ("cond-mat/0101234", "cond-mat/0101234", None),
    ],
)
def test_explicit_provider_relation_retains_its_literal_and_revision(
    captured, literal, identifier, revision
):
    pin, _, _ = captured(arxiv=literal)
    source = observe.source_relation(pin)
    assert source["provider_arxiv_literal"] == literal
    assert source["arxiv_id"] == identifier
    assert source["provider_revision"] == revision
    assert observe.paper_identity_parameters(source)["ids"] == [
        "aps:10.1103/example",
        "arxiv:" + identifier,
    ]
    assert source["identity_accepted"] is False


@pytest.mark.parametrize(
    "literal", ["", "unknown", "2601.01234v0", 123, {"id": "2601.01234"}]
)
def test_malformed_provider_relation_is_not_silently_treated_as_absent(
    captured, literal
):
    pin, _, _ = captured(arxiv=literal)
    with pytest.raises(ValueError, match="provider_arxiv_literal"):
        observe.source_relation(pin)


@pytest.mark.parametrize("pin", ["../bad", "0" * 63, "G" * 64, None])
def test_staging_pin_is_validated_before_any_file_read(pin):
    with pytest.raises(ValueError, match="staging_pin_required"):
        observe.source_relation(pin)


def test_metadata_doi_conflict_remains_a_source_integrity_error(captured):
    pin, _, _ = captured(metadata_doi="10.1103/different")
    with pytest.raises(ValueError, match="metadata_doi_conflict"):
        observe.source_relation(pin)


def test_multiple_captures_are_not_merged_into_one_observation(captured):
    pin, _, _ = captured(other_capture=True)
    with pytest.raises(ValueError, match="one_exact_aps_capture_required"):
        observe.source_relation(pin)


@pytest.mark.parametrize("change", ["metadata", "manifest", "stage", "symlink"])
def test_original_byte_pins_and_path_boundaries_remain_required(captured, change):
    pin, stage, metadata = captured()
    if change == "metadata":
        metadata.write_text("{}")
    elif change == "manifest":
        (observe.ROOT / "manifests" / (stage["batch_id"] + ".json")).write_text("{}")
    elif change == "stage":
        path = observe.ROOT / "imports/canonical-staging" / (pin + ".json")
        data = json.loads(path.read_text())
        data["published"] = True
        path.write_text(json.dumps(data))
    else:
        target = metadata.with_name("alias.json")
        metadata.rename(target)
        metadata.symlink_to(target)
    with pytest.raises(ValueError, match="changed"):
        observe.source_relation(pin)


@pytest.mark.parametrize("arxiv", [None, "2601.01234"])
def test_actual_identity_query_does_not_match_unrelated_null_arxiv_works(arxiv):
    # Execute the same predicate the remote read-only probe embeds. A NULL
    # provider identifier must not match every unrelated work with NULL arXiv.
    engine = sa.create_engine("sqlite://")
    meta = sa.MetaData()
    works = sa.Table(
        "works",
        meta,
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("canonical_doi", sa.String),
        sa.Column("canonical_arxiv_id", sa.String),
    )
    meta.create_all(engine)
    try:
        with engine.begin() as db:
            db.execute(
                works.insert(),
                [
                    dict(
                        id="doi",
                        canonical_doi="10.1103/example",
                        canonical_arxiv_id=None,
                    ),
                    dict(id="mapped", canonical_doi=None, canonical_arxiv_id=None),
                    dict(
                        id="other-null",
                        canonical_doi="10.1103/other",
                        canonical_arxiv_id=None,
                    ),
                    dict(
                        id="declared",
                        canonical_doi=None,
                        canonical_arxiv_id="2601.01234",
                    ),
                ],
            )
            source = dict(doi="10.1103/example", arxiv_id=arxiv)
            query = sa.select(works.c.id).where(
                observe.work_identity_predicate(sa, works, source, {"mapped"})
            )
            matched = set(db.execute(query).scalars())
            assert matched == (
                {"doi", "mapped", "declared"} if arxiv else {"doi", "mapped"}
            )
    finally:
        engine.dispose()
