"""Read-only distinction between source spans, reviewed handoff and publication.

This diagnostic calls existing source/window verifiers and the pure metric.
It never calls evaluate_review, stage_handoff, SQL, publication or a provider.
"""

from collections import Counter
from hashlib import sha256
import inspect
from pathlib import Path
import sqlite3

from ingestion.materials_ner import (
    aps_review as review,
    aps_ner,
    aps_ner_staging as staging,
)
from ingestion.materials_ner import core_tc, aps_wn_unresolved_sample as withdrawn
from ingestion.materials_ner.aps_control import read_object
from ingestion.materials_ner.aps_ner_source import build_bundle
from ingestion.materials_ner.aps_transfer import read_local_manifest
from ingestion.materials_ner.contract import digest

POLICY = "aps-wn-source-native-public-gate-inspection/1"
PROJECTION_REPORT = "d3ded00da164d5e33b1603b04100ca88efe2ebec5db8852d45e89a80218941ef"
PROJECTION_MODULE = "96b94cae61d7beab39414f36b4886b99b7209a8ae1a328349e60a3d6c13b0f8e"
held = withdrawn.held
o = held.o


def require(ok, reason):
    if not ok:
        raise ValueError("aps_wn_gate_inspection_" + reason)


def code_pin(function):
    lines, start = inspect.getsourcelines(function)
    path = Path(inspect.getsourcefile(function)).resolve(strict=True)
    return dict(
        path=str(path),
        file_sha256=sha256(path.read_bytes()).hexdigest(),
        function=function.__name__,
        start_line=start,
        end_line=start + len(lines) - 1,
        function_sha256=sha256("".join(lines).encode()).hexdigest(),
    )


def replay(root):
    root = Path(root).resolve(strict=True)
    runtime = held.history_runtime(root)
    report, inspection = withdrawn.retained_inputs(root)
    projection_report = read_object(
        o.checked(
            root, "reports/aps-wn-unresolved-sample-" + PROJECTION_REPORT + ".json"
        )
    )
    require(
        digest(projection_report) == PROJECTION_REPORT
        and sha256(Path(withdrawn.__file__).read_bytes()).hexdigest()
        == PROJECTION_MODULE,
        "projection_identity",
    )
    withdrawn.verify(report, inspection, projection_report["projection"])
    # Original paid requests, archived member and current final are verified by
    # the original source implementation, not by a saved boolean or timestamp.
    original = o.replay(root)
    require(
        original["proposal_sha256"] == held.parent.PROPOSAL, "actual_source_changed"
    )
    with sqlite3.connect(
        (root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        row = db.execute(
            "SELECT ordinal,doi,state,packet_path FROM papers WHERE ordinal=477"
        ).fetchone()
    require(
        row is not None and row[1] == o.DOI and row[2] == "awaiting_source_review",
        "current_queue_identity",
    )
    path = o.checked(root, row[3])
    packet = read_object(path)
    require(
        packet == inspection["original_packet"] and digest(packet) == o.PACKET,
        "original_packet_not_current",
    )
    entries = [
        e for e in read_local_manifest(root, o.BATCH)["entries"] if e["doi"] == o.DOI
    ]
    require(len(entries) == 1, "one_archived_member")
    bundle = build_bundle(root, entries[0], packet["member"])
    require(
        bundle.model_dump() == inspection["source_bundle"],
        "actual_archived_bundle_changed",
    )
    scopes = [w["paid_scope"] for w in inspection["windows"]]
    review._verify_window_coverage(bundle, packet, scopes)
    records = review._read_candidates(
        root, root / "ner/campaign", entries[0], path, packet, context_version=4
    )
    require(len(records) == 11, "original_candidates_not_preserved")
    spans = [p for scope in scopes for p in scope["passages"]]
    unique_chars = sum(p["end_char"] - p["start_char"] for p in spans)
    require(
        unique_chars
        == packet["parsed_block_chars"]
        == sum(len(b.text) for b in bundle.blocks),
        "unique_source_character_coverage",
    )
    folder = "reviews/" + o.BATCH + "/" + o.SHEET + "/"
    decision = read_object(o.checked(root, folder + "decision-" + o.DECISION + ".json"))
    evaluation = read_object(
        o.checked(root, folder + "evaluation-" + o.DECISION + ".json")
    )
    counts = Counter(x["verdict"] for x in decision["records"])
    metric = review._metric(
        {k: counts[k] for k in ("correct", "incorrect", "indeterminate")}
    )
    require(
        metric == evaluation["metric"]
        and metric["n"] == 15
        and metric["threshold_met"] is False
        and evaluation["scientific_acceptance"] is False
        and set(evaluation["row_dispositions"].values()) == {"quarantined"},
        "actual_final_gate_changed",
    )
    original_scopes = []
    for i, window in enumerate(inspection["windows"]):
        compiled = window["original_compilation"]
        original_scopes.append(
            dict(
                window=i,
                paid_job_id=packet["attempts"][i]["job_id"],
                scope_sha256=digest(scopes[i]),
                paid_source_chars=packet["window_source_chars"][i],
                unique_passage_chars=sum(
                    p["end_char"] - p["start_char"] for p in scopes[i]["passages"]
                ),
                status_counts=dict(Counter(c["status"] for c in compiled["records"])),
                candidate_graph_scopes=[
                    dict(
                        result_id=c["result_id"],
                        outcome=c["graph"]["outcome"],
                        processed=len(c["graph"]["processed_block_ids"]),
                        unread=len(c["graph"]["unread_block_ids"]),
                    )
                    for c in compiled["records"]
                    if c.get("graph")
                ],
            )
        )
    site = Path(__file__).resolve().parents[1]
    production_policy = site / "scripts/materials_ner_production90.py"
    source_worker = site / "scripts/aps_ner_verified_source_worker.py"
    return dict(
        schema=POLICY,
        source_runtime=runtime,
        current_queue_packet_sha256=digest(packet),
        current_queue_state=row[2],
        archived_member_sha256=packet["member"]["sha256"],
        source_coverage=dict(
            continuous_original_member_spans_verified=True,
            parsed_block_count=len(bundle.blocks),
            unique_source_chars=unique_chars,
            max_source_chars=packet["input_window_policy"]["max_source_chars"],
            windows=original_scopes,
            all_original_candidate_count=len(records),
            full_paper_semantic_recall_measured=False,
            image_or_supplement_coverage_verified=False,
        ),
        generic_graph_diagnostic=dict(
            projection_sha256=projection_report["projection_sha256"],
            valid=False,
            issues=projection_report["projection"]["validation"]["issues"],
            graph_outcome=projection_report["projection"]["graph"]["outcome"],
            original_core_graphs_are_deliberately_incomplete=True,
            not_the_sole_aps_pending_intake_gate=True,
        ),
        source_review_gate=dict(
            current_sheet_sha256=o.SHEET,
            current_decision_sha256=o.DECISION,
            metric=metric,
            quarantined_rows=len(evaluation["row_dispositions"]),
            new_projection_has_current_accepted_handoff=False,
            new_projection_is_current_queue_packet=False,
        ),
        code_evidence={
            "window_coverage": code_pin(review._verify_window_coverage),
            "source_metric": code_pin(review._metric),
            "source_review": code_pin(review.evaluate_review),
            "accepted_handoff": code_pin(review.verify_reviewed_handoff),
            "pending_staging": code_pin(staging.stage_handoff),
            "core_compiler_file": dict(
                path=core_tc.__file__,
                sha256=sha256(Path(core_tc.__file__).read_bytes()).hexdigest(),
            ),
            "extraction_module": dict(
                path=aps_ner.__file__,
                sha256=sha256(Path(aps_ner.__file__).read_bytes()).hexdigest(),
            ),
            "source_worker": dict(
                path=str(source_worker),
                sha256=sha256(source_worker.read_bytes()).hexdigest(),
            ),
            "production90": dict(
                path=str(production_policy),
                sha256=sha256(production_policy.read_bytes()).hexdigest(),
            ),
        },
        boundary_notes=[
            "Source-window continuity verifies supplied original-member spans, not scientific recall.",
            "Core Tc graphs deliberately retain incomplete scope; do not clear it to pass a generic validator.",
            "APS pending staging requires a verified accepted source handoff, exact source/candidate identities and eligible rows without holds.",
            "Current source batch is 13 correct and 2 indeterminate out of 15; no accepted handoff for this new projection.",
            "Production-90 result admission, scientific/coverage/version/identity checks and public readback are separate; no public admission is inferred.",
        ],
        evaluate_or_stage_functions_called=False,
        production90_execution_verified=False,
        future_runtime_compatibility_verified=False,
        source_verdict_changed=False,
        provider_calls=0,
        pending_sql_authorized=False,
        production_changed=False,
        scientific_acceptance=False,
        published=False,
    )
