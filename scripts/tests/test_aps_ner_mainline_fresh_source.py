"""Source scope, complete code closure and positive-only native row binding."""

from copy import deepcopy
import hashlib
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import aps_ner_mainline_fresh_source as fresh  # noqa:E402


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def code(tmp_path):
    directory = tmp_path / "release/site"
    directory.mkdir(parents=True)
    script = directory / "source.py"
    script.write_text("VALUE = 1\n")
    manifest_path = tmp_path / "release/manifest.json"
    files = {"source.py": sha(script)}
    manifest_path.write_bytes(fresh.encoded(dict(files=files)))
    declaration = dict(
        native=dict(
            directory="release/site",
            manifest_path="release/manifest.json",
            manifest_sha256=sha(manifest_path),
            files=files,
        )
    )
    return tmp_path, declaration, script, manifest_path


def test_code_roots_are_all_byte_verified_and_imports_have_explicit_origin(code):
    project, declaration, script, _ = code
    before = deepcopy(declaration)
    roots = fresh.verify_roots(project, declaration)
    imported = fresh.imported_files(
        project, roots, {"native": SimpleNamespace(__file__=str(script))}
    )
    assert imported == {"native/source.py": sha(script)}
    assert declaration == before
    imported["native/source.py"] = "changed"
    assert fresh.imported_files(
        project, roots, {"native": SimpleNamespace(__file__=str(script))}
    )["native/source.py"] == sha(script)


@pytest.mark.parametrize(
    "case",
    [
        "source",
        "manifest",
        "file_map",
        "relative_escape",
        "absolute",
        "alias",
        "duplicate_root",
    ],
)
def test_code_byte_map_manifest_and_path_tampering_are_rejected(code, case):
    project, declaration, script, manifest = code
    if case == "source":
        script.write_text("VALUE = 2\n")
    elif case == "manifest":
        manifest.write_text("{}")
    elif case == "file_map":
        declaration["native"]["files"]["invented.py"] = "0" * 64
    elif case == "relative_escape":
        declaration["native"]["directory"] = "../release"
    elif case == "absolute":
        declaration["native"]["directory"] = str(script.parent)
    elif case == "alias":
        target = script.with_name("other.py")
        script.rename(target)
        script.symlink_to(target)
    else:
        declaration["second"] = deepcopy(declaration["native"])
    with pytest.raises((ValueError, FileNotFoundError)):
        fresh.verify_roots(project, declaration)


@pytest.mark.parametrize("case", ["outside", "unlisted", "changed", "alias", "empty"])
def test_loaded_project_code_cannot_escape_the_checked_closure(code, case):
    project, declaration, script, _ = code
    roots = fresh.verify_roots(project, declaration)
    path = script
    if case == "outside":
        path = project / "unreviewed.py"
        path.write_text("VALUE = 1\n")
    elif case == "unlisted":
        path = script.with_name("unlisted.py")
        path.write_text("VALUE = 1\n")
    elif case == "changed":
        script.write_text("VALUE = 3\n")
    elif case == "alias":
        path = script.with_name("alias.py")
        path.symlink_to(script)
    modules = {} if case == "empty" else {"test": SimpleNamespace(__file__=str(path))}
    with pytest.raises(ValueError):
        fresh.imported_files(project, roots, modules)


def test_runtime_dependency_exemption_does_not_exempt_other_project_code(code):
    project, declaration, script, _ = code
    dependency = project / "venv"
    dependency.mkdir()
    path = dependency / "package.py"
    path.write_text("VALUE = 1\n")
    roots = fresh.verify_roots(project, declaration)
    modules = {
        "source": SimpleNamespace(__file__=str(script)),
        "dependency": SimpleNamespace(__file__=str(path)),
    }
    assert set(
        fresh.imported_files(project, roots, modules, dependency_roots=(dependency,))
    ) == {"native/source.py"}
    with pytest.raises(ValueError):
        fresh.imported_files(project, roots, modules)


@pytest.mark.parametrize("case", ["pinned", "unlisted", "changed"])
def test_separate_stdlib_root_uses_file_pins_instead_of_a_path_exemption(code, case):
    project, declaration, script, _ = code
    directory = project / "python/lib/python3.11"
    directory.mkdir(parents=True)
    stdlib = directory / "example.py"
    stdlib.write_text("RUNTIME = True\n")
    files = {"example.py": sha(stdlib)}
    manifest = project / "python-manifest.json"
    manifest.write_bytes(fresh.encoded(dict(files=files)))
    declaration["stdlib"] = dict(
        directory="python/lib/python3.11",
        manifest_path="python-manifest.json",
        manifest_sha256=sha(manifest),
        files=files,
    )
    roots = fresh.verify_roots(project, declaration)
    if case == "unlisted":
        stdlib = directory / "unreviewed.py"
        stdlib.write_text("RUNTIME = True\n")
    elif case == "changed":
        stdlib.write_text("RUNTIME = False\n")
    modules = {
        "native": SimpleNamespace(__file__=str(script)),
        "stdlib": SimpleNamespace(__file__=str(stdlib)),
    }
    if case == "pinned":
        assert fresh.imported_files(project, roots, modules) == {
            "native/source.py": sha(script),
            "stdlib/example.py": sha(stdlib),
        }
    else:
        with pytest.raises(ValueError):
            fresh.imported_files(project, roots, modules)


@pytest.fixture
def native():
    doi = "10.1103/example"
    admission = dict(scope=dict(selected_doi=doi, batch_id="b" * 64))
    done = dict(
        state="model_source_review_complete",
        exception_task=None,
        assessed_nanodollars=100,
        admission_sha256=fresh.digest(admission),
        doi=doi,
    )
    row = dict(assertion_key="a" * 64, doi=doi, quality_status="accepted")
    stage = dict(
        schema="aps-private-canonical-staging/1",
        access="restricted",
        batch_id="b" * 64,
        handoff_sha256="h" * 64,
        rows=[row],
        canonical_database_committed=False,
        published=False,
    )
    evaluation = dict(
        failure=None,
        native_evaluation=dict(
            batch_disposition="accepted",
            database_committed=False,
            published=False,
            batch_id="b" * 64,
            private_handoff="/private/" + "h" * 64 + ".json",
        ),
    )
    verified = dict(
        staging=deepcopy(stage),
        staging_sha256=fresh.digest(stage),
        rows=[dict(native=deepcopy(row))],
    )
    return done, admission, evaluation, stage, verified


def test_native_binding_preserves_source_values_and_grants_no_new_approval(native):
    before = deepcopy(native)
    assert fresh.bind_source_result(*native) is None
    assert native == before


@pytest.mark.parametrize(
    "case",
    [
        "deferred",
        "unknown_fee",
        "negative_fee",
        "admission",
        "failed_evaluation",
        "doi",
        "handoff",
        "committed",
        "published",
        "extra_row",
        "changed_native",
        "held_row",
    ],
)
def test_native_scope_cannot_promote_held_rows_or_rebind_a_paid_verdict(native, case):
    done, admission, evaluation, stage, verified = native
    if case == "deferred":
        done["exception_task"] = {"task_id": "retained"}
    elif case == "unknown_fee":
        done["assessed_nanodollars"] = None
    elif case == "negative_fee":
        done["assessed_nanodollars"] = -1
    elif case == "admission":
        admission["scope"]["selected_doi"] = "10.1103/other"
    elif case == "failed_evaluation":
        evaluation["failure"] = "retained_failure"
    elif case == "doi":
        stage["rows"][0]["doi"] = "10.1103/other"
    elif case == "handoff":
        stage["handoff_sha256"] = "different"
    elif case == "committed":
        stage["canonical_database_committed"] = True
    elif case == "published":
        stage["published"] = True
    elif case == "extra_row":
        verified["rows"].append(deepcopy(verified["rows"][0]))
    elif case == "changed_native":
        verified["rows"][0]["native"]["extra"] = "unverified"
    else:
        stage["rows"][0]["quality_status"] = "quarantined"
    # Rehash the altered stage so the semantic bindings, not merely its old
    # checksum, must reject cross-source or already-public candidate rows.
    if case not in {"extra_row", "changed_native"}:
        verified["staging"] = deepcopy(stage)
        verified["staging_sha256"] = fresh.digest(stage)
    with pytest.raises(ValueError):
        fresh.bind_source_result(*native)


@pytest.fixture
def classified():
    block = dict(
        id="b1", text="Tc=9 K", locator="/article[1]/body[1]/p[1]", sha256="s" * 64
    )
    bundle = dict(work_id="aps:10.1103/example", blocks=[block])
    row = dict(
        row_id="review1",
        doi="10.1103/example",
        capture_id="c" * 64,
        bag_sha256="z" * 64,
        member_path="fulltext.xml",
        member_sha256="m" * 64,
        candidate_sha256="f" * 64,
        bundle_sha256=fresh.digest(bundle),
        evidence={"anchor1": {"block_id": "b1"}},
    )
    native = {key: value for key, value in row.items() if key != "row_id"}
    native.update(assertion_key="a" * 64, review_row_id="review1")
    return (
        dict(rows=[dict(native=native)]),
        dict(rows=[row]),
        {fresh.digest(bundle): bundle},
        {"review1": ["anchor1"]},
    )


def test_all_classified_native_rows_keep_their_original_anchor_blocks(classified):
    before = deepcopy(classified)

    def assess(native, blocks, selected):
        assert blocks[0]["text"] == "Tc=9 K" and selected == ["anchor1"]
        return dict(
            declared_source_kind="prose", native_row_sha256=fresh.digest(native)
        )

    assessments, blocks = fresh.classify_source(*classified, assess)
    assert set(assessments) == set(blocks) == {"a" * 64}
    blocks["a" * 64][0]["text"] = "changed"
    assert classified == before


@pytest.mark.parametrize(
    "case",
    [
        "omit_selection",
        "extra_selection",
        "different_member",
        "different_bundle",
        "duplicate_block",
    ],
)
def test_classifier_cannot_omit_rows_mix_sources_or_substitute_supporting_blocks(
    classified, case
):
    verified, handoff, bundles, selection = classified
    if case == "omit_selection":
        selection.clear()
    elif case == "extra_selection":
        selection["other"] = ["anchor1"]
    elif case == "different_member":
        verified["rows"][0]["native"]["member_sha256"] = "changed"
    elif case == "different_bundle":
        next(iter(bundles.values()))["work_id"] = "aps:10.1103/other"
    else:
        bundle = next(iter(bundles.values()))
        bundle["blocks"].append(deepcopy(bundle["blocks"][0]))
        new_key = fresh.digest(bundle)
        bundles.clear()
        bundles[new_key] = bundle
        verified["rows"][0]["native"]["bundle_sha256"] = new_key
        handoff["rows"][0]["bundle_sha256"] = new_key
    with pytest.raises(ValueError):
        fresh.classify_source(*classified, lambda *args: None)
