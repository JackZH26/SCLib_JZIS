"""Real Mac replay and API envelope validation, without catalogue or SQL approval."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

import materials_aps_mainline_source_capsule as capsule

CONTEXT = "f163f56325296d53fd7dfa7d62e259bbfabb8bccd79c5f20e04d460952cd2e0a"
STAGE = "4e7391a5b98fdfbd5ca3d3040198b3045e286831753de88c31626bcc182daf17"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--test-proof-sha", required=True)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    cap = Path(__file__).resolve().parents[1]
    capsule.require(
        cap.parent == root / "reports/mainline-capsule-code", "rehearsal_code_root"
    )
    manifest_raw = capsule.bounded(cap / "manifest.json")
    capsule.require(capsule.sha(manifest_raw) == cap.name, "rehearsal_manifest_changed")
    manifest = json.loads(manifest_raw)
    for name, pin in manifest["files"].items():
        capsule.require(
            capsule.sha(capsule.bounded(cap / name)) == pin, "rehearsal_code_changed"
        )
    proof_path = root / "reports/aps-mainline-capsule-tests-proof-20261208.json"
    capsule.require(
        capsule.sha(capsule.bounded(proof_path)) == args.test_proof_sha,
        "rehearsal_test_proof_changed",
    )
    proof = json.loads(capsule.bounded(proof_path))
    capsule.require(
        proof["code_pin"] == cap.name
        and proof["tests_passed"] == 37
        and proof["resources"]["exit_code"] == 0
        and proof["resources"]["emergency_hold"] is None
        and proof["production_queue_and_ledger_unchanged"] is True,
        "rehearsal_tests_not_passed",
    )
    stage = json.loads(
        capsule.bounded(root / "imports/canonical-staging" / (STAGE + ".json"))
    )
    capsule.require(
        capsule.digest(stage) == STAGE and len(stage["rows"]) == 1,
        "original_staging_changed",
    )
    row = stage["rows"][0]
    capsule.require(row["doi"] == "10.1103/gbfx-x9w1", "original_doi_changed")
    # This is deliberately a source-binding rehearsal, with no invented live
    # catalogue target, approved administrative assessment or writer identity.
    plan = dict(
        schema="aps-private-source-binding-rehearsal/1",
        catalogue_approved=False,
        database_write_authorized=False,
        published=False,
        source=dict(
            doi=row["doi"],
            staging_sha256=STAGE,
            original_capture_id=row["capture_id"],
            bag_sha256=row["bag_sha256"],
        ),
        source_sample_assignments=[
            dict(
                assertion_key=row["assertion_key"],
                graph_sha256=capsule.digest(row["graph"]),
            )
        ],
    )
    value = capsule.prepare(root, plan, CONTEXT)
    verified = capsule.validate(
        value, capsule.digest(value), plan, datetime.now(timezone.utc)
    )
    capsule.require(verified["staging"] == stage, "api_projection_changed")
    code = (
        root
        / "reports/continuation-code/fff82e8ff3ffd4e200df418d5f0913f3b4c78276655284f9f05e5aadd01d695d"
    )
    sys.path.insert(0, str(code))
    from aps_ner_continuation import bootstrap

    bootstrap(root)
    from ingestion.materials_ner.aps_capacity import capacity_write

    folder = root / "reports/mainline-source-capsule-rehearsals"
    payload = dict(
        schema="aps-private-source-capsule-rehearsal/1",
        code_pin=cap.name,
        catalogue_binding_rehearsal=plan,
        capsule=value,
        capsule_sha256=capsule.digest(value),
        source_rows=len(verified["rows"]),
        provider_calls=0,
        source_http_requests=0,
        database_writes=0,
        catalogue_approved=False,
        native_transport_installed=False,
        scientific_acceptance=False,
        independent_expert_gold=False,
        full_paper_recall_measured=False,
        published=False,
        api_source_envelope_validated=True,
        real_catalogue_registration_ready=False,
    )
    path = folder / (capsule.digest(payload) + ".json")
    capacity_write(root, path, capsule.encoded(payload))
    print(
        json.dumps(
            dict(
                path=str(path.relative_to(root)),
                sha256=capsule.sha(capsule.bounded(path)),
                source_rows=1,
                api_source_envelope_validated=True,
                catalogue_approved=False,
                database_writes=0,
                published=False,
            )
        )
    )


if __name__ == "__main__":
    main()
