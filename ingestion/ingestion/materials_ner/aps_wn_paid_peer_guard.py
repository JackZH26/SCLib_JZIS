"""Finite WN repayment denial; a peer verdict is never a target verdict.

Ignore context wording only for conservative payment denial. Do not use this
comparison as a scientific identity resolver, case-reuse rule or acceptance.
"""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json
import sqlite3

from . import aps_wn_field_evidence as fields, aps_ner_audit as audit
from .aps_control import read_object
from .contract import digest

POLICY = "aps-wn-paid-peer-repayment-denial/1"
FIELD_REPORT = "1b8f67a89982cc1d14eb46a705425e097868f98dc31680f6bd1d7de38426ad6a"
FIELD_MODULE = "19a05eebbdffe91741a659d39ad01356599dc9fa5f671053affdfbbfcbeb87c8"
MANIFEST = "b9cd14ac077fa20ab4d3a6884c6786ae64a30fc7351991f9fc608b92b3eea237"
FRESH = "e82b34e592a221ad817973929c41cf8e62c15aaf4c3faef02fff8bf5e92f48ab"
PEER_JOB = "7d18af34f43befdf48f123abb8f2ec4cd4d3cae67569b4a1f7297f5c52b3b1ed"
PEER_CHUNK = "cc14875f4780f10a4967ae58a80431ce5c655298e6f12fdec995048735a03d3f"
LEDGER = "a707a73af3408aa2ce7928e7fb19330836f185329c2dda4130198f950ec8e193"
ARTIFACTS = {
    "request.json": "7563c5c6f48343d680374e72183cb6cd84f4f3217c833fdae8082985067b8d2a",
    "dispatch-intent.json": "1a8a38bf220e7699d7d08c0c45d329b5c877fed53197507e82a8b90a61ec8d02",
    "provider-response.json": "45987cf7d927242189d8a3d5d6aa6aeef5326b97fc01092dbdf83322c8201a0f",
    "http-receipt.json": "de991dd8265853c7089c63be556bd72434387637ba800aa038b64cd7f8227039",
    "job.json": "a85856a220d65dcca46da04af30e1c57638f15e6c9ca22bacd96370dc9724e92",
}
RAW_CANONICAL = "8c0475cf7e172b32afd3c608ae6f798d6acc8bcedabd2f1bccd96ab5dd766402"
o = fields.parent.ownership


def require(ok, reason):
    if not ok:
        raise ValueError("aps_wn_paid_peer_" + reason)


def denial_key(doi, member, core):
    """A denial-only key: no normalization or global similarity threshold."""
    require(doi == o.DOI and isinstance(member, str) and len(member) == 64, "finite_paper")
    require(isinstance(core, dict) and "measurement_context_raw" in core, "core_shape")
    return digest(
        dict(
            doi=doi,
            member_sha256=member,
            core={k: v for k, v in core.items() if k != "measurement_context_raw"},
        )
    )


def payment(source, decision, manifest, artifacts, ledger):
    from . import aps_partial_case_audit as partial

    require(digest(source) == o.SOURCE and digest(decision) == o.DECISION, "final_source_changed")
    require(
        digest(manifest) == MANIFEST and manifest["provider_generated"] is False,
        "complete_manifest",
    )
    fresh = partial.fresh_input(source, manifest["partial_reuse_plan"]["partition"])
    require(digest(fresh) == FRESH, "original_fresh_input")
    pieces = audit.chunks(fresh, policy=audit.ROW_POLICY)
    selected = [p for p in pieces if any(c["row_id"] == o.PEER for c in p["cases"])]
    require(len(selected) == 1, "unique_peer_chunk")
    piece = selected[0]
    require(
        digest(piece) == PEER_CHUNK
        and audit.job_id(fresh, piece, policy=audit.ROW_POLICY) == PEER_JOB,
        "peer_paid_job_identity",
    )
    require(set(artifacts) == set(ARTIFACTS), "complete_paid_artifacts")
    for name, value in artifacts.items():
        require(
            digest(value)
            == (RAW_CANONICAL if name == "provider-response.json" else ARTIFACTS[name]),
            "paid_artifact_changed",
        )
    body, job, raw, http = (
        artifacts[k]
        for k in ("request.json", "job.json", "provider-response.json", "http-receipt.json")
    )
    require(
        body == audit.request_body(piece, policy=audit.ROW_POLICY)
        and job["input_sha256"] == FRESH
        and job["job_id"] == PEER_JOB
        and job["chunk_sha256"] == PEER_CHUNK
        and job["kind"] == audit.ROW_POLICY,
        "original_request_binding",
    )
    require(
        artifacts["dispatch-intent.json"]
        == dict(job_id=PEER_JOB, request_body_sha256=digest(body)),
        "original_dispatch_binding",
    )
    require(
        digest(ledger) == LEDGER and ledger["state"] == "settled" and ledger["job_id"] == PEER_JOB,
        "original_settled_charge",
    )
    receipt = json.loads(ledger["receipt_json"])
    require(
        http["http_status"] == 200
        and http["response_sha256"] == ARTIFACTS["provider-response.json"]
        and receipt["state"] == "audit_completed"
        and receipt["http"] == http
        and receipt["response_id"] == raw["id"]
        and receipt["job_id"] == PEER_JOB,
        "original_response_receipt",
    )
    require(
        ledger["assessed"]
        == 2248050
        == audit.budget.usage_cost(json.loads(ledger["config_json"]), raw["usage"])
        and ledger["assessed"] <= ledger["reserved"],
        "actual_chunk_charge",
    )
    parsed = audit.parsed_output(raw, piece, policy=audit.ROW_POLICY)
    peer = [v for v in parsed if v["row_id"] == o.PEER]
    final = [v for v in decision["records"] if v["row_id"] == o.PEER]
    require(
        len(peer) == len(final) == 1
        and peer == final
        and peer[0]["verdict"] == "correct"
        and peer[0]["source_checked"] is True,
        "actual_peer_verdict",
    )
    paid_case = next(c for c in piece["cases"] if c["row_id"] == o.PEER)
    original_case = next(c for c in source["cases"] if c["row_id"] == o.PEER)
    require(
        paid_case["core_to_verify"] == original_case["core_to_verify"]
        and paid_case["anchors"] == original_case["anchors"],
        "peer_paid_case_changed",
    )
    return dict(
        job_id=PEER_JOB,
        chunk_sha256=PEER_CHUNK,
        fresh_input_sha256=FRESH,
        artifact_byte_sha256=deepcopy(ARTIFACTS),
        ledger_row_sha256=LEDGER,
        chunk_assessed_nano=ledger["assessed"],
        charge_is_for_entire_chunk=True,
        raw_response_canonical_sha256=digest(raw),
        paid_case=deepcopy(paid_case),
        peer_verdict=deepcopy(peer[0]),
        current_final_decision_sha256=o.DECISION,
    )


def assess(
    field_report, inspection, source, decision, manifest, artifacts, ledger, *, policy=POLICY
):
    require(policy == POLICY, "unknown_policy")
    require(
        digest(field_report) == FIELD_REPORT
        and sha256(Path(fields.__file__).read_bytes()).hexdigest() == FIELD_MODULE
        and digest(inspection) == o.INSPECTION,
        "fixed_projection_and_sources",
    )
    paid = payment(source, decision, manifest, artifacts, ledger)
    new = field_report["projection"]["core"]
    peer = paid["paid_case"]["core_to_verify"]
    require(
        set(new) == set(peer)
        and {k for k in new if new[k] != peer[k]} == {"measurement_context_raw"},
        "finite_context_only_difference",
    )
    member = inspection["original_packet"]["member"]["sha256"]
    require(
        denial_key(o.DOI, member, new) == denial_key(o.DOI, member, peer),
        "scientific_input_changed",
    )
    original_target = next(x for x in decision["records"] if x["row_id"] == o.TARGET)
    require(
        original_target["verdict"] == "indeterminate" and len(decision["records"]) == 15,
        "negative_and_denominator_retained",
    )
    return dict(
        schema=POLICY,
        target_row_id=o.TARGET,
        peer_row_id=o.PEER,
        projection_sha256=field_report["projection_sha256"],
        paid_peer=paid,
        target_core_sha256=digest(new),
        peer_core_sha256=digest(peer),
        denial_fingerprint=denial_key(o.DOI, member, new),
        differing_core_fields=["measurement_context_raw"],
        context_wording=dict(
            target=new["measurement_context_raw"], peer=peer["measurement_context_raw"]
        ),
        decision="deny_new_payment_for_same_scientific_input",
        original_target_verdict=deepcopy(original_target),
        target_new_verdict=None,
        current_final_decision_sha256=digest(decision),
        denominator=15,
        rows_deleted=0,
        original_negative_changed=False,
        old_correct_transferred=False,
        all_other_candidates_preserved=True,
        source_identity_merged=False,
        graph_obligations=deepcopy(field_report["projection"]["remaining_obligations"]),
        installable=False,
        dispatch_guard_integrated=False,
        global_dedup_scan_completed=False,
        provider_calls=0,
        dispatch_authorized=False,
        scientific_acceptance=False,
        published=False,
    )


def verify(inputs, report):
    require(report == assess(*inputs), "denial_report_changed")
    return True


def require_new_payment(inputs):
    """A future caller may invoke this denial, never treat it as an allow API."""
    assess(*inputs)
    raise ValueError("aps_wn_paid_peer_same_scientific_input_already_paid")


def retained_inputs(root):
    root = Path(root).resolve(strict=True)

    def read(path):
        return read_object(o.checked(root, path))

    folder = "reviews/" + o.BATCH + "/" + o.SHEET + "/"
    artifacts = {n: read("ner/campaign/attempts/" + PEER_JOB + "/" + n) for n in ARTIFACTS}
    with sqlite3.connect(
        o.checked(root, "ner/campaign/budget.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM attempts WHERE job_id=?", (PEER_JOB,)).fetchone()
        require(row is not None, "actual_ledger_missing")
        ledger = dict(row)
    return (
        read("reports/aps-wn-field-evidence-" + FIELD_REPORT + ".json"),
        read("reports/aps-wn-method-source-inspection-" + o.INSPECTION + ".json"),
        read(folder + "source-audit-input.json"),
        read(folder + "decision-" + o.DECISION + ".json"),
        read(folder + "audit-runs/" + MANIFEST + ".json"),
        artifacts,
        ledger,
    )


def replay(root):
    from . import aps_case_audit_v2 as v2, aps_partial_case_audit as partial

    root = Path(root).resolve(strict=True)
    inputs = retained_inputs(root)
    # Rebind the original paid extraction sources and the current finalized
    # audit, then independently replay this peer's actual paid chunk.
    actual = o.replay(root)
    require(actual["proposal_sha256"] == fields.parent.PROPOSAL, "actual_sources_changed")
    source, manifest = inputs[2], inputs[4]
    fresh = partial.fresh_input(source, manifest["partial_reuse_plan"]["partition"])
    piece = next(p for p in audit.chunks(fresh, policy=audit.ROW_POLICY) if digest(p) == PEER_CHUNK)
    raw, http = v2.replay_part(root, fresh, piece)
    require(
        raw == inputs[5]["provider-response.json"] and http == inputs[5]["http-receipt.json"],
        "real_paid_return_changed",
    )
    for name, pin in ARTIFACTS.items():
        require(
            sha256(
                o.checked(root, "ner/campaign/attempts/" + PEER_JOB + "/" + name).read_bytes()
            ).hexdigest()
            == pin,
            "actual_paid_bytes_changed",
        )
    report = assess(*inputs)
    verify(inputs, report)
    return dict(
        schema="aps-wn-paid-peer-denial-replay/1",
        denial=report,
        denial_sha256=digest(report),
        module_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        actual_paid_peer_request_response_ledger_verified=True,
        original_extraction_and_final_replayed=True,
        provider_calls=0,
        production_changed=False,
        scientific_acceptance=False,
        published=False,
    )
