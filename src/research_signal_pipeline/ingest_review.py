"""Import completed human coding into an existing local issue database."""

import argparse
import csv
from pathlib import Path

import duckdb

from research_signal_pipeline.database import initialize_database

REQUIRED = {"issue_id", "source_url", "repository", "review_status",
            "reviewer_theme", "evidence_notes"}


def ingest_review(source: Path, database: Path) -> int:
    if not database.is_file():
        raise ValueError("Load the source window into DuckDB before importing reviews")
    reviews = {}
    seen = set()
    with source.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        headers = reader.fieldnames or []
        if not REQUIRED.issubset(headers) or len(set(headers)) != len(headers):
            raise ValueError("Expected unique evidence-review CSV headers")
        for line, row in enumerate(reader, start=2):
            if None in row or any(row[key] is None for key in REQUIRED):
                raise ValueError(f"Malformed CSV row {line}")
            status = row["review_status"].strip().lower()
            if status in {"unreviewed", "needs_context"}:
                continue
            if status != "reviewed":
                raise ValueError(f"Unknown review status at row {line}")
            issue_id = int(row["issue_id"])
            if issue_id < 1 or issue_id in seen:
                raise ValueError(f"Invalid or repeated issue ID at row {line}")
            seen.add(issue_id)
            reviews[issue_id] = (
                row["repository"], row["source_url"], row["reviewer_theme"].strip(),
                row["evidence_notes"].strip(),
            )
    if not reviews:
        return 0
    initialize_database(database)
    with duckdb.connect(str(database)) as connection:
        connection.begin()
        for issue_id, (repository, url, theme, notes) in reviews.items():
            stored = connection.execute(
                "SELECT repository, source_url FROM issues WHERE issue_id = ?", [issue_id]
            ).fetchone()
            if stored != (repository, url):
                raise ValueError(f"Review source does not match loaded issue {issue_id}")
            connection.execute(
                "INSERT INTO issue_themes VALUES (?, ?, ?) ON CONFLICT (issue_id) DO UPDATE "
                "SET reviewer_theme = excluded.reviewer_theme, evidence_notes = excluded.evidence_notes",
                [issue_id, theme, notes],
            )
        connection.commit()
    return len(reviews)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--database", type=Path, default=Path("data/processed/signals.duckdb"))
    args = parser.parse_args()
    try:
        count = ingest_review(args.csv, args.database)
    except (ValueError, OSError, csv.Error) as error:
        parser.exit(2, f"{error}\n")
    print(f"Imported {count} completed reviews")


if __name__ == "__main__":
    main()
