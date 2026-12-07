"""Reconstruct the finite WN review-subset proof from retained paid sources."""

from hashlib import sha256
import importlib.util
import json
from pathlib import Path

import aps_ner_wn_review_scope as scope
from ingestion.materials_ner.contract import digest

MODULE = (
    Path(__file__).resolve().parents[1]
    / "ingestion/ingestion/materials_ner/aps_wn_scoped_review_reuse.py"
)
SPEC = importlib.util.spec_from_file_location(
    "ingestion.materials_ner.aps_wn_scoped_review_reuse", MODULE
)
proofs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(proofs)
REPORT = "2f638f577337aa9c830b9c582c86396f6203ecf8f6e577c2066b086aae02d402"
SCOPE_MODULE = "90cd6fd699200dd826f2d1b4f8b02e5c96d7286888ee3efa023e1cd109e3edc1"


def inputs(root):
    scope.require(
        sha256(Path(scope.__file__).read_bytes()).hexdigest() == SCOPE_MODULE,
        "scoped_reuse_builder_changed",
    )
    prior = json.loads(
        (root / "reports" / ("aps-wn-review-scope-" + REPORT + ".json")).read_bytes()
    )
    scope.require(digest(prior) == REPORT, "scoped_reuse_report_changed")
    inspection, projection, source, paid = scope.inputs(root)
    proposal = scope.proposal(inspection, projection, source, paid)
    scope.require(proposal == prior["proposal"], "scoped_reuse_proposal_reconstruction")
    return inspection, source, paid, proposal


def run(root):
    from aps_ner_vp_repair_stage import require_guard, runtime_pin, save

    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(scope.RELEASE)
    stage = json.loads(
        (
            root / "reports" / ("aps-wn-source-stage-" + scope.STAGE + ".json")
        ).read_bytes()
    )
    scope.require(digest(stage) == scope.STAGE, "scoped_reuse_stage_changed")
    path = root / stage["packet_path"]
    packet = json.loads(path.read_bytes())
    scope.overlay.verify_packet(root, root / "ner/campaign", path, packet)
    values = inputs(root)
    proof = proofs.prove(*values)
    proofs.verify(values, proof)
    report = dict(
        schema="aps-wn-scoped-review-reuse-reconstruction/1",
        entrypoint_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        proof_module_sha256=sha256(MODULE.read_bytes()).hexdigest(),
        scope_module_sha256=SCOPE_MODULE,
        source_runtime_release=scope.RELEASE,
        original_paid_sources_and_final_replayed=True,
        original_scope_proposal_reconstructed=True,
        proof=proof,
        proof_sha256=digest(proof),
        provider_calls=0,
        production_changed=False,
        new_packet_prepared=False,
        scientific_acceptance=False,
        published=False,
    )
    path = root / "reports" / ("aps-wn-scoped-review-reuse-" + digest(report) + ".json")
    save(root, path, report)
    path.chmod(0o600)
    return dict(
        report_path=str(path), report_sha256=digest(report), proof_sha256=digest(proof)
    )
