"""Measure an isolated synthetic workload; this is a local baseline, not a load test."""

import argparse
import platform
import statistics
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from research_signal_pipeline.extract import save_raw_records
from research_signal_pipeline.load import load_run
from research_signal_pipeline.output import write_json_atomic
from research_signal_pipeline.report import build_report


def measure(issue_count: int, repeats: int = 3) -> dict:
    if not 1 <= issue_count <= 10000 or not 1 <= repeats <= 10:
        raise ValueError("Use 1..10000 issues and 1..10 repeats")
    timings = {"preserve_raw": [], "initial_load": [], "replay": [], "report": []}
    storage = []
    for _ in range(repeats):
        with tempfile.TemporaryDirectory(prefix="signal-benchmark-") as directory:
            root = Path(directory)
            database = root / "signals.duckdb"
            records = [{
                "id": number, "number": number, "title": f"Synthetic issue {number}",
                "body": "x" * 256, "state": "open" if number % 2 else "closed",
                "html_url": f"https://github.com/fixture/product/issues/{number}",
                "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-02T00:00:00Z",
                "comments": 0, "labels": [{"name": "bug"}, {"name": "synthetic"}],
            } for number in range(1, issue_count + 1)]
            started = time.perf_counter()
            run = save_raw_records(records, "fixture/product", root / "raw")
            timings["preserve_raw"].append(time.perf_counter() - started)
            for stage in ("initial_load", "replay"):
                started = time.perf_counter()
                load_run(run, database)
                timings[stage].append(time.perf_counter() - started)
            started = time.perf_counter()
            report = build_report(database, "fixture/product")
            timings["report"].append(time.perf_counter() - started)
            if report["coverage"]["issue_count"] != issue_count:
                raise AssertionError("Replay changed corpus size")
            with duckdb.connect(str(database), read_only=True) as connection:
                if connection.execute("SELECT count(*) FROM issue_labels").fetchone()[0] != 2 * issue_count:
                    raise AssertionError("Replay changed label cardinality")
            storage.append(database.stat().st_size)
    return {
        "benchmark_version": 1, "measured_at_utc": datetime.now(UTC).isoformat(),
        "environment": {"python": platform.python_version(), "duckdb": duckdb.__version__,
                        "system": platform.system(), "machine": platform.machine()},
        "workload": {"issues": issue_count, "labels_per_issue": 2, "body_characters": 256,
                     "repeats": repeats, "network_requests": 0},
        "seconds": {stage: {"samples": samples, "median": statistics.median(samples)}
                    for stage, samples in timings.items()},
        "database_bytes": storage,
        "invariants": {"issue_count_preserved_on_replay": True, "label_count_preserved": True},
        "limitations": [
            "Fresh temporary database per repetition, same process and potentially warm OS caches.",
            "Fixture construction and invariant checks are outside measured stages.",
            "Initial load includes schema initialization; report timing excludes file publishing.",
            "No HTTP latency, rate limits, concurrent writers, memory or production throughput measured.",
            "Synthetic bodies and labels do not represent real-world workload diversity.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--issues", type=int, default=1000)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        raise ValueError("Benchmark output must be a new file")
    result = measure(args.issues, args.repeats)
    write_json_atomic(args.output, result)
    print(f"Wrote {args.issues}-issue local benchmark to {args.output}")


if __name__ == "__main__":
    main()
