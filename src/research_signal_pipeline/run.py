"""Run public issue extraction, validation, loading and reporting with one command."""

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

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
    client: httpx.Client, *, run_log: Path | None = None,
) -> dict:
    """Optionally journal stage outcomes without putting issue contents in operational logs."""
    metadata = {
        "run_id": uuid4().hex, "repository": repository, "requested_limit": limit,
        "sampling_mode": "recently_updated", "started_at": datetime.now(UTC).isoformat(),
        "status": "running", "stage": "preflight", "database_committed": False,
        "report_published": False,
        "database": str(database.resolve()), "report": str(report_path.resolve()),
    }
    if run_log is not None:
        validate_output(run_log, database, raw_dir)
        if run_log.resolve() == report_path.resolve() or (
            run_log.exists() and report_path.exists() and run_log.samefile(report_path)
        ):
            raise ValueError("Run log must differ from report path")
        if run_log.exists():
            raise ValueError("Run log must be a new file for each invocation")
        if database.exists():
            validate_evidence_output(run_log, database)
        write_json_atomic(run_log, metadata)
    started = time.monotonic()
    try:
        summary = _run_pipeline(repository, limit, raw_dir, database, report_path, client, metadata)
        metadata.update(status="succeeded", stage="complete", counts={
            "extracted_unique_issues": summary["extracted_issue_count"],
            "stored_corpus_issues": summary["stored_issue_count"],
        })
        return dict(summary, run_id=metadata["run_id"], run_log=str(run_log) if run_log else None)
    except Exception as error:
        metadata.update(status="failed", error_type=type(error).__name__)
        raise
    finally:
        metadata.update(finished_at=datetime.now(UTC).isoformat(),
                        elapsed_seconds=round(time.monotonic() - started, 6))
        if run_log is not None:
            try:
                write_json_atomic(run_log, metadata)
            except OSError:
                print("Warning: final run log could not be published; inspect outputs before retrying.",
                      file=sys.stderr)


def _run_pipeline(
    repository: str, limit: int, raw_dir: Path, database: Path, report_path: Path,
    client: httpx.Client, metadata: dict,
) -> dict:
    """Preserve an extraction and publish a report only after validated loading succeeds."""
    validate_output(report_path, database, raw_dir)
    if database.exists():
        validate_evidence_output(report_path, database)
    metadata["stage"] = "extract"
    records = fetch_issues(repository, limit, client)
    metadata["extracted_unique_issues"] = len(records)
    metadata["stage"] = "preserve_raw"
    run_dir = save_raw_records(records, repository, raw_dir)
    metadata["raw_run"] = str(run_dir.resolve())
    if not records:
        raise ValueError(f"No issues extracted; raw run preserved at {run_dir}; no report published")
    metadata["stage"] = "validate_and_load"
    count = load_run(run_dir, database)
    metadata["database_committed"] = True
    metadata["stage"] = "build_report"
    report = build_report(database, repository)
    report["extraction"] = {
        "raw_run_path": str(run_dir.resolve()),
        "requested_limit": limit,
        "extracted_issue_count": count,
    }
    metadata["stage"] = "publish_report"
    try:
        write_json_atomic(report_path, report)
    except OSError as error:
        raise RuntimeError(
            f"Database load succeeded at {database}, but report publication failed. "
            f"Raw run: {run_dir}. Retry research_signal_pipeline.report with "
            f"--database {database} --repository {repository} --output {report_path}."
        ) from error
    metadata["report_published"] = True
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
    parser.add_argument("--run-log", type=Path,
                        help="New JSON log path; defaults to data/processed/runs/<uuid>.json")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be at least 1")
    with httpx.Client(headers={"Accept": "application/vnd.github+json",
                               "User-Agent": "research-signal-pipeline"}, timeout=30) as client:
        summary = run_pipeline(
            args.repository, args.limit, args.raw_dir, args.database, args.report, client,
            run_log=args.run_log or Path("data/processed/runs") / f"{uuid4().hex}.json",
        )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
