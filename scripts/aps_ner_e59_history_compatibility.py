"""Replay the current final and partial history in an inactive new runtime."""

from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys

from ingestion.materials_ner import aps_e59_history_route as history
from ingestion.materials_ner import aps_candidate_repair as repair
from ingestion.materials_ner import aps_case_reuse as reuse
from ingestion.materials_ner import aps_partial_case_audit as partial
from ingestion.materials_ner.aps_control import read_object
from ingestion.materials_ner.contract import digest
from aps_ner_vp_repair_stage import require_guard, runtime_pin

BATCH = "53b04197a34bd897df8fbd382e418c8fbd554d00ab57970126e9105c6f657594"
SHEET = "e705a3a6af191c698a60abf83ca99e9488774939ed2d6365adf0184dd642a1d2"
SOURCE = "d634a0176a3a5d81fd9fec59bc89914d3c4b0c91fbf738f4c1efb631aa287949"
DECISION = "c23291a1675a5a078ed466b104ac5485fb659b0fff8f4b2dec77a86cad7d269c"
EVALUATION = "ca08b58c0a25db16a2aa7632bacbd9edb424d76741ff28d9f809cbf4b0605806"
RESOLUTION = "87e3d0b4f10015a9498ca347ccad2049d05951340cad2f180b81a5496e1a9b3c"


def require(ok, reason):
    if not ok:
        raise ValueError("aps_e59_compatibility_" + reason)


def replay(root, candidate):
    root = Path(root).resolve(strict=True)
    require_guard(root)
    runtime_pin(candidate)
    software = root.parent / "materials-aps-ner-software"
    require(candidate != history.RELEASE and (software / "current").resolve().name == history.RELEASE, "inactive_candidate_required")
    parent, candidate_dir = software / "releases" / history.RELEASE, software / "releases" / candidate
    old = json.loads((parent / "manifest.json").read_bytes())["files"]
    new = json.loads((candidate_dir / "manifest.json").read_bytes())["files"]
    module = "ingestion/ingestion/materials_ner/aps_e59_history_route.py"
    router = "ingestion/ingestion/materials_ner/aps_candidate_repair.py"
    require(set(new) - set(old) == {module} and set(old) - set(new) == set(), "file_inventory_changed")
    require([n for n in old if old[n] != new[n]] == [router], "unexpected_compiler_delta")
    original = (parent / "site" / router).read_bytes()
    expected = original.replace(
        b"    capsule = read_object(folder/'repair.json')\n",
        b"    from .aps_e59_history_route import KNOWN, verify_packet as verify_history\n"
        b"    if pin in KNOWN:\n"
        b"        return verify_history(root, workdir, path, packet)\n"
        b"    capsule = read_object(folder/'repair.json')\n",
    )
    require(original.count(b"    capsule = read_object(folder/'repair.json')\n") == 1 and (candidate_dir / "site" / router).read_bytes() == expected, "unexpected_router_change")
    current_identity = repair.compiler_identity()
    require(current_identity["aps_candidate_repair.py"] == new[router] != old[router], "new_compiler_must_have_new_identity")
    workdir = root / "ner/campaign"
    histories = []
    with sqlite3.connect((root / "state/campaign/queue.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
        paths = [root / row[0] for row in db.execute("SELECT packet_path FROM papers WHERE ordinal IN (468,469) ORDER BY ordinal")]
    require(len(paths) == 2, "historical_queue_scope")
    for path in paths:
        packet = read_object(path)
        routed = repair.verify_packet(root, workdir, path, packet)
        # The public router must return the exact retained compilations.
        require(len(routed) == len(packet["attempts"]) and all(read_object(p) == c for p, c in routed.values()), "historical_route_output_changed")
        capsule = read_object(workdir / "repairs" / packet["offline_repair"] / "repair.json")
        require(capsule["compiler"]["aps_candidate_repair.py"] == old[router], "old_capsule_was_relabelled")
        histories.append(dict(packet_sha256=digest(packet), capsule_sha256=digest(capsule), windows=len(routed), original_compiler= capsule["compiler"], compilation_sha256={str(i): digest(c) for i, (_, c) in routed.items()}))
    pointer = read_object(root / "state/campaign/audit-current" / (BATCH + ".json"))
    evaluation, sheet, source, decision = reuse.prior_source(root, BATCH, pointer)
    require((digest(evaluation), digest(sheet), digest(source), digest(decision)) == (EVALUATION, SHEET, SOURCE, DECISION), "current_final_replay_changed")
    require(len(sheet["rows"]) == 98 and len(source["cases"]) == len(decision["records"]) == 15, "denominator_changed")
    original_resolution = read_object(root / "state/campaign/incomplete-audit-resolutions" / BATCH / (RESOLUTION + ".json"))
    actual_resolution = partial.resolution_record(root, root / original_resolution["sheet_path"], root / original_resolution["response_path"])
    require(actual_resolution == original_resolution and digest(actual_resolution) == RESOLUTION, "partial_resolution_changed")
    require(repair.compiler_identity() == current_identity, "new_runtime_identity_replaced")
    require(not any(n.startswith(history.PREFIX) for n in sys.modules), "historical_namespace_leaked")
    loaded = {}
    for name, value in tuple(sys.modules.items()):
        if name == "ingestion" or name.startswith("ingestion."):
            path = Path(value.__file__).resolve(strict=True)
            require(path.is_relative_to(candidate_dir / "site"), "mixed_current_runtime")
            relative = str(path.relative_to(candidate_dir / "site"))
            loaded[relative] = sha256(path.read_bytes()).hexdigest()
            require(loaded[relative] == new[relative], "current_module_hash_changed")
    return dict(
        schema="aps-e59-history-router-source-compatibility/1",
        historical_release=history.RELEASE,
        candidate_release=candidate,
        candidate_file_count=len(new),
        loaded_current_modules=loaded,
        current_compiler=current_identity,
        historical_packets=histories,
        final_evaluation_sha256=digest(evaluation),
        source_sha256=digest(source),
        decision_sha256=digest(decision),
        partial_resolution_sha256=digest(actual_resolution),
        source_case_count=len(source["cases"]),
        source_verdict_counts={v: sum(r["verdict"] == v for r in decision["records"]) for v in ("correct", "incorrect", "indeterminate")},
        real_old_sources_replayed=True,
        source_history_compatible=True,
        compiler_pins_rewritten=False,
        historical_capsules_rewritten=False,
        installed=False,
        wn_overlay_integrated=False,
        native_compatibility_verified=False,
        provider_calls=0,
        scientific_acceptance=False,
        published=False,
    )
