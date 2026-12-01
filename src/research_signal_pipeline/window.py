"""Collect a bounded UTC creation window, failing rather than silently truncating."""

import argparse
import re
from datetime import UTC, datetime
from pathlib import Path

import httpx

from research_signal_pipeline.extract import GITHUB_API_URL, save_raw_records


def utc_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("Window timestamps must include a timezone")
    return parsed.astimezone(UTC)


def fetch_window(repository: str, start: datetime, end: datetime, client: httpx.Client,
                 *, max_pages: int = 100, max_issues: int = 10000) -> tuple[list[dict], dict]:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*", repository):
        raise ValueError("Repository must have owner/name form")
    if start.tzinfo is None or end.tzinfo is None or not start < end:
        raise ValueError("Window requires aware start < end")
    if end > datetime.now(UTC):
        raise ValueError("Window end must not be in the future")
    if max_pages < 1 or max_issues < 1:
        raise ValueError("Budgets must be positive")
    records = {}
    previous_created = None
    for page in range(1, max_pages + 1):
        response = client.get(f"{GITHUB_API_URL}/repos/{repository}/issues", params={
            "state": "all", "sort": "created", "direction": "desc", "per_page": 100, "page": page,
        })
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list):
            raise TypeError("Invalid issue list")
        crossed_start = False
        for record in payload:
            if not isinstance(record, dict) or type(record.get("id")) is not int:
                raise ValueError("Invalid issue record")
            created = utc_time(record["created_at"])
            if previous_created is not None and created > previous_created:
                raise ValueError("Creation order changed; retry collection")
            previous_created = created
            if created < start:
                crossed_start = True
            if start <= created < end and "pull_request" not in record:
                records.setdefault(record["id"], record)
                if len(records) > max_issues:
                    raise ValueError("Issue budget exceeded; window not published")
        if crossed_start or not payload or "next" not in response.links:
            return list(records.values()), {
                "mode": "created_window", "start_inclusive_utc": start.astimezone(UTC).isoformat(),
                "end_exclusive_utc": end.astimezone(UTC).isoformat(), "traversal_complete": True,
                "stop_reason": "crossed_start" if crossed_start else "last_page",
                "pages_fetched": page, "max_pages": max_pages, "max_issues": max_issues,
                "limitation": "Completed API traversal, not a transactionally consistent snapshot.",
            }
    raise ValueError("Page budget exceeded; window not published")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--start", required=True, type=utc_time)
    parser.add_argument("--end", required=True, type=utc_time)
    parser.add_argument("--max-pages", type=int, default=100)
    parser.add_argument("--max-issues", type=int, default=10000)
    parser.add_argument("--output-dir", type=Path, default=Path("data/raw"))
    args = parser.parse_args()
    with httpx.Client(headers={"Accept": "application/vnd.github+json",
                               "User-Agent": "research-signal-pipeline"}, timeout=30) as client:
        records, sampling = fetch_window(args.repository, args.start, args.end, client,
                                         max_pages=args.max_pages, max_issues=args.max_issues)
    run = save_raw_records(records, args.repository, args.output_dir, sampling=sampling)
    print(f"Saved {len(records)} issues from a completed window traversal to {run}")


if __name__ == "__main__":
    main()
