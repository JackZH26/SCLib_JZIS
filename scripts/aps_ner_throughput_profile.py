"""Read-only APS throughput accounting; never import the provider or restore papers."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import statistics


def read(path):
    return json.loads(Path(path).read_text())


def stats(values):
    values = sorted(values)
    if not values:
        return {"n": 0}
    return dict(
        n=len(values),
        total=sum(values),
        mean=statistics.mean(values),
        median=statistics.median(values),
        p95=values[int((len(values) - 1) * 0.95)],
        max=max(values),
    )


def connect(path):
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def profile(root):
    root = Path(root)
    with connect(root / "state/campaign/queue.sqlite3") as db:
        papers = [dict(r) for r in db.execute("SELECT * FROM papers ORDER BY ordinal")]
    extraction_jobs, windows, chars = set(), 0, 0
    completed = []
    for row in papers:
        if not row["packet_path"]:
            continue
        packet = read(row["packet_path"])
        if packet["state"] != "awaiting_source_review":
            continue
        completed.append(row)
        windows += packet["total_windows"]
        chars += packet["parsed_block_chars"]
        extraction_jobs.update(
            a["job_id"] for a in packet["attempts"] if a.get("job_id")
        )
    groups = defaultdict(
        lambda: dict(requests=0, cost_nanodollars=0, latency=[], accelerated=0)
    )
    outstanding, holds = 0, Counter()
    with connect(root / "ner/campaign/budget.sqlite3") as db:
        for row in db.execute("SELECT * FROM attempts"):
            receipt, cfg = (
                json.loads(row["receipt_json"] or "{}"),
                json.loads(row["config_json"]),
            )
            purpose = (
                "baseline"
                if row["job_id"].startswith("baseline:")
                else "extraction"
                if row["job_id"] in extraction_jobs
                else receipt.get("state", "unclassified")
            )
            item = groups[purpose]
            item["requests"] += 1
            item["cost_nanodollars"] += row["assessed"] or 0
            item["accelerated"] += bool(cfg.get("throughput"))
            if receipt.get("http", {}).get("elapsed_seconds") is not None:
                item["latency"].append(receipt["http"]["elapsed_seconds"])
            if row["state"] != "settled":
                outstanding += row["reserved"]
                holds[row["state"]] += 1
    for item in groups.values():
        item["http_seconds"] = stats(item.pop("latency"))
    # Worker intervals include resource throttling, but exclude parent admission
    # and time between workers. Report these separately, never as end-to-end rate.
    by_ordinal = {}
    failed = []
    for path in (root / "reports").glob("campaign-*-ner-*.log.resources.json"):
        match = re.fullmatch(
            r"campaign-(\d+)-ner-(\d+)\.log\.resources\.json", path.name
        )
        if not match:
            continue
        value = read(path)
        start, ordinal = int(match[1]) / 1e9, int(match[2])
        if value["exit_code"]:
            failed.append(
                dict(
                    ordinal=ordinal,
                    report=str(path),
                    elapsed_seconds=value["elapsed_seconds"],
                )
            )
            continue
        if ordinal not in by_ordinal or start > by_ordinal[ordinal]["start"]:
            by_ordinal[ordinal] = dict(start=start, ordinal=ordinal, **value)
    phases = {}
    for low, high in [(0, 20), (20, 100), (100, 200), (200, 400)]:
        rows = [v for k, v in by_ordinal.items() if low <= k < high]
        if not rows:
            continue
        duration = sum(v["elapsed_seconds"] for v in rows)
        span = max(v["start"] + v["elapsed_seconds"] for v in rows) - min(
            v["start"] for v in rows
        )
        phases[f"{low + 1}-{high}"] = dict(
            workers=len(rows),
            successful_worker_seconds=stats([v["elapsed_seconds"] for v in rows]),
            successful_worker_cpu_seconds=stats([v["cpu_seconds"] for v in rows]),
            throttle_seconds=sum(v["throttled_seconds"] for v in rows),
            peak_rss_bytes=max(v["peak_rss_bytes"] for v in rows),
            worker_only_papers_per_hour=len(rows) * 3600 / duration,
            first_to_last_worker_span_seconds=span,
            span_papers_per_hour=len(rows) * 3600 / span,
            time_outside_successful_workers_seconds=max(0, span - duration),
        )
    requests = sum(v["requests"] for k, v in groups.items() if k != "baseline")
    return dict(
        schema="aps-throughput-profile/1",
        at=datetime.now(timezone.utc).isoformat(),
        queue=dict(Counter(p["state"] for p in papers)),
        extracted_papers=len(completed),
        total_papers=len(papers),
        windows=windows,
        parsed_chars=chars,
        request_purposes=dict(groups),
        extraction_requests_per_paper=groups["extraction"]["requests"] / len(completed),
        all_nonbaseline_requests_per_extracted_paper=requests / len(completed),
        theoretical_request_ceiling_papers_per_hour={
            str(rate): rate / (requests / len(completed))
            for rate in (120, 240, 400, 600)
        },
        phases=phases,
        failed_workers=failed,
        reserved_in_flight_nanodollars=outstanding,
        nonsettled_states=dict(holds),
        phase_state={
            k: v
            for k, v in read(root / "state/campaign/status.json").items()
            if k in {"state", "phase_papers", "at"}
        },
        limitations=[
            "Historical extraction and repeated calibration are separate workloads.",
            "Request-ceiling figures exclude latency, CPU, review and admission waits.",
            "First-to-last worker spans exclude collection before the first worker and later source audit.",
            "No new provider requests, source retrieval, eviction or scientific acceptance.",
        ],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    value = profile(args.root)
    raw = json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()
    pin = hashlib.sha256(raw).hexdigest()
    path = args.output_dir / f"aps-throughput-profile-{pin}.json"
    with path.open("xb") as stream:
        path.chmod(0o600)
        stream.write(raw)
    print(json.dumps(dict(report_path=str(path), report_sha256=pin)))


if __name__ == "__main__":
    main()
