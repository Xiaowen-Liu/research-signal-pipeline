"""Exercise the installed wheel offline from a temporary working directory."""

import argparse
import csv
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import duckdb
import httpx

import research_signal_pipeline
from research_signal_pipeline.extract import save_raw_records
from research_signal_pipeline.run import run_pipeline


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package-root", type=Path, default=Path(sys.prefix))
    args = parser.parse_args()
    package = Path(research_signal_pipeline.__file__).resolve()
    if not package.is_relative_to(args.package_root.resolve()):
        raise AssertionError(f"Expected installed package under {args.package_root}, got {package}")
    with tempfile.TemporaryDirectory(prefix="signal-wheel-smoke-") as directory:
        root = Path(directory)

        def cli(module, *arguments):
            return subprocess.run([sys.executable, "-m", f"research_signal_pipeline.{module}",
                                   *map(str, arguments)], cwd=root, check=True,
                                  capture_output=True, text=True)

        runs = []
        for number in (1, 2):
            created = f"2026-01-0{number}T00:00:00Z"
            record = {"id": number, "number": number, "title": "Synthetic smoke issue",
                      "body": None, "state": "open", "created_at": created,
                      "updated_at": created, "comments": 0, "labels": [{"name": "bug"}],
                      "html_url": f"https://github.com/fixture/product/issues/{number}"}
            runs.append(save_raw_records([record], "fixture/product", root / "raw", sampling={
                "mode": "created_window", "start_inclusive_utc": created,
                "end_exclusive_utc": f"2026-01-0{number + 1}T00:00:00Z",
                "traversal_complete": True, "stop_reason": "last_page", "pages_fetched": 1,
                "max_pages": 1, "max_issues": 10,
            }))
        database = root / "signals.duckdb"
        for run in (runs[0], runs[1], runs[0]):
            cli("load", run, "--database", database)
        with duckdb.connect(str(database), read_only=True) as connection:
            assert connection.execute("SELECT count(*) FROM issues").fetchone() == (2,)
        report = root / "report.json"
        cli("report", "--repository", "fixture/product", "--database", database, "--output", report)
        first = report.read_bytes()
        cli("report", "--repository", "fixture/product", "--database", database, "--output", report)
        assert report.read_bytes() == first
        assert json.loads(first)["coverage"]["issue_count"] == 2
        comparison = root / "comparison.json"
        cli("compare", *runs, "--output", comparison)
        assert json.loads(comparison.read_text())["observed_issue_count_change"] == 0
        review = root / "review.csv"
        cli("review", runs[0], "--output", review)
        with review.open(encoding="utf-8-sig", newline="") as handle:
            row, = list(csv.DictReader(handle))
            assert row["review_status"] == "unreviewed"
        cli("benchmark", "--issues", 3, "--repeats", 1, "--output", root / "benchmark.json")
        with httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=[record])
        )) as client:
            summary = run_pipeline("fixture/product", 1, root / "pipeline-raw",
                                   root / "pipeline.duckdb", root / "pipeline-report.json", client,
                                   run_log=root / "run.json")
        assert summary["stored_issue_count"] == 1
        assert json.loads((root / "run.json").read_text())["status"] == "succeeded"
        for module in ("extract", "window", "run"):
            cli(module, "--help")
    print("Installed-wheel offline acceptance passed: replay, reports, windows, review, benchmark, run log")


if __name__ == "__main__":
    main()
