"""Target-route parsing cannot attribute another server or an include guess."""

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aps_ner_deployment_observe import nginx_routes  # noqa: E402


def test_only_explicit_target_route_is_observed():
    config = """http {
      server { server_name unrelated.example; location /sclib/ { proxy_pass http://127.0.0.1:9999/; } }
      server { listen 443 ssl; server_name api.jzis.org;
        location /sclib/ { proxy_pass http://127.0.0.1:8000/; }
        location /private/ { proxy_pass http://user:SECRET@elsewhere/; }
      }
    }"""
    assert nginx_routes(config) == [
        dict(
            server_names=["api.jzis.org"],
            listens=[["443", "ssl"]],
            location="/sclib/",
            proxy_pass="http://127.0.0.1:8000/",
        )
    ]


def test_quoted_braces_and_comments_do_not_create_a_fake_server():
    config = """# server { server_name api.jzis.org; }
    server { server_name api.jzis.org; set $text "}; server { secret;";
      location /sclib/ { proxy_pass http://127.0.0.1:8000/; } # }
    }"""
    assert len(nginx_routes(config)) == 1
    assert "secret" not in str(nginx_routes(config))
    assert (
        nginx_routes("server { server_name api.jzis.org; include /private/config; }")
        == []
    )


@pytest.mark.parametrize("config", ["server {", "server { } }", "server { unknown }"])
def test_ambiguous_configuration_is_held(config):
    with pytest.raises(ValueError, match="unbalanced"):
        nginx_routes(config)


@pytest.fixture
def provider_metadata(tmp_path, monkeypatch):
    import hashlib
    import aps_ner_catalogue_observe as catalogue

    encode = catalogue.canonical
    doi = "10.1103/synthetic-catalogue"
    metadata = encode(
        {"data": {"identifiers": {"doi": doi, "arxiv": "arXiv:2505.22274"}}}
    )
    entry = dict(
        doi=doi,
        capture_id="1" * 64,
        sha256="2" * 64,
        metadata_path="metadata.json",
        metadata_sha256=hashlib.sha256(metadata).hexdigest(),
    )
    manifest = encode({"entries": [entry]})
    batch = hashlib.sha256(manifest).hexdigest()
    stage = encode(
        {
            "schema": "aps-private-canonical-staging/1",
            "access": "restricted",
            "canonical_database_committed": False,
            "published": False,
            "batch_id": batch,
            "rows": [
                {
                    "doi": doi,
                    "capture_id": entry["capture_id"],
                    "bag_sha256": entry["sha256"],
                }
            ],
        }
    )
    pin = hashlib.sha256(stage).hexdigest()
    (tmp_path / "imports/canonical-staging").mkdir(parents=True)
    (tmp_path / "manifests").mkdir()
    (tmp_path / "imports/canonical-staging" / f"{pin}.json").write_bytes(stage)
    (tmp_path / "manifests" / f"{batch}.json").write_bytes(manifest)
    (tmp_path / "metadata.json").write_bytes(metadata)
    monkeypatch.setattr(catalogue, "ROOT", tmp_path)
    return catalogue, tmp_path, batch, pin


def test_explicit_provider_relation_stays_unapproved_without_a_fabricated_version(
    provider_metadata,
):
    catalogue, _, batch, pin = provider_metadata
    relation = catalogue.source_relation(pin)
    assert (
        relation["arxiv_id"] == "2505.22274" and relation["provider_revision"] is None
    )
    assert (
        relation["identity_accepted"] is False and relation["manifest_sha256"] == batch
    )


@pytest.mark.parametrize("object", ["metadata", "manifest"])
def test_provider_relation_rejects_altered_custody_bytes(provider_metadata, object):
    catalogue, root, batch, pin = provider_metadata
    path = (
        root / "metadata.json"
        if object == "metadata"
        else root / "manifests" / f"{batch}.json"
    )
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="bytes_changed"):
        catalogue.source_relation(pin)
