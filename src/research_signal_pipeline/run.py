"""Run public issue extraction, validation, loading and reporting with one command."""

import argparse
import json
from pathlib import Path

import httpx

from research_signal_pipeline.extract import DEFAULT_REPOSITORY, fetch_issues, save_raw_records
from research_signal_pipeline.load import load_run
from research_signal_pipeline.output import (
    validate_evidence_output,
    validate_output,
    write_json_atomic,
)
from research_signal_pipeline.report import build_report


def run_pipeline(
    repository: str, limit: int, raw_dir: Path, database: Path, report_path: Path,
    client: httpx.Client,
) -> dict:
    """Preserve an extraction and publish a report only after validated loading succeeds."""
    validate_output(report_path, database, raw_dir)
    if database.exists():
        validate_evidence_output(report_path, database)
    records = fetch_issues(repository, limit, client)
    run_dir = save_raw_records(records, repository, raw_dir)
    if not records:
        raise ValueError(f"No issues extracted; raw run preserved at {run_dir}; no report published")
    count = load_run(run_dir, database)
    report = build_report(database, repository)
    report["extraction"] = {
        "raw_run_path": str(run_dir.resolve()),
        "requested_limit": limit,
        "extracted_issue_count": count,
    }
    try:
        write_json_atomic(report_path, report)
    except OSError as error:
        raise RuntimeError(
            f"Database load succeeded at {database}, but report publication failed. "
            f"Raw run: {run_dir}. Retry research_signal_pipeline.report with "
            f"--database {database} --repository {repository} --output {report_path}."
        ) from error
    return {"extracted_issue_count": count,
            "stored_issue_count": report["coverage"]["issue_count"],
            "database": str(database), "report": str(report_path), "raw_run": str(run_dir)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", default=DEFAULT_REPOSITORY)
    parser.add_argument("--limit", type=int, default=200)
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--database", type=Path, default=Path("data/processed/signals.duckdb"))
    parser.add_argument("--report", type=Path, default=Path("data/processed/report.json"))
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be at least 1")
    with httpx.Client(headers={"Accept": "application/vnd.github+json",
                               "User-Agent": "research-signal-pipeline"}, timeout=30) as client:
        summary = run_pipeline(
            args.repository, args.limit, args.raw_dir, args.database, args.report, client
        )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
