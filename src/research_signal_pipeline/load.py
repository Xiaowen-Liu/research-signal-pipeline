"""Validate a preserved extraction run and atomically load its normalized snapshot."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import duckdb

from research_signal_pipeline.database import initialize_database


def timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("Timestamp must include a timezone")
    return parsed.astimezone(UTC).replace(tzinfo=None)


def normalize_run(run_dir: Path) -> tuple[list[tuple], list[tuple]]:
    run_dir = run_dir.resolve()
    manifest_path = run_dir / "manifest.json"
    if not manifest_path.resolve().is_relative_to(run_dir):
        raise ValueError("Manifest must stay inside the raw run directory")
    manifest = json.loads(manifest_path.read_text())
    repository = manifest["repository"]
    ingested_at = timestamp(manifest["ingested_at"])
    entries = manifest["records"]
    if manifest["record_count"] != len(entries):
        raise ValueError("Manifest record count mismatch")
    by_id: dict[int, tuple] = {}
    labels_by_id: dict[int, set[str]] = {}
    urls: dict[str, int] = {}
    for entry in entries:
        number = entry["issue_number"]
        if type(number) is not int or number < 1:
            raise ValueError("Issue number must be a positive integer")
        path = run_dir / "issues" / f"{number}.json"
        if not path.resolve().is_relative_to(run_dir):
            raise ValueError("Raw record must stay inside the raw run directory")
        record = json.loads(path.read_text())
        if "pull_request" in record:
            continue
        issue_id = record["id"]
        title = record["title"].strip()
        url = record["html_url"]
        expected = f'https://github.com/{repository}/issues/{entry["issue_number"]}'
        if (not title or url != expected or urlparse(url).scheme != "https"
                or entry["source_url"] != url or entry["issue_id"] != issue_id
                or record["number"] != entry["issue_number"] or not entry["raw_json_path"]):
            raise ValueError("Invalid title, identity or source provenance")
        created = timestamp(record["created_at"])
        updated = timestamp(record["updated_at"])
        comments = record["comments"]
        if updated < created or comments < 0 or record["state"] not in {"open", "closed"}:
            raise ValueError("Invalid dates, state or comment count")
        if url in urls and urls[url] != issue_id:
            raise ValueError("Source URL belongs to multiple issue IDs")
        urls[url] = issue_id
        row = (issue_id, repository, title, record.get("body"), record["state"], created,
               updated, url, record.get("author_association"), comments, ingested_at,
               str(path.resolve()))
        if issue_id in by_id:
            previous = by_id[issue_id]
            if previous[7] != url:
                raise ValueError("Issue ID belongs to multiple source URLs")
            if previous[6] > updated:
                continue
        by_id[issue_id] = row
        labels_by_id[issue_id] = {
            label["name"].strip().lower() for label in record.get("labels", [])
            if label["name"].strip()
        }
    return list(by_id.values()), [
        (issue_id, label) for issue_id, labels in labels_by_id.items() for label in sorted(labels)
    ]


def load_run(run_dir: Path, database_path: Path) -> int:
    if database_path.resolve().is_relative_to(run_dir.resolve()):
        raise ValueError("Database must be outside the raw run directory")
    rows, labels = normalize_run(run_dir)
    labels_by_id: dict[int, list[tuple]] = {}
    for label in labels:
        labels_by_id.setdefault(label[0], []).append(label)
    initialize_database(database_path)
    with duckdb.connect(str(database_path)) as connection:
        connection.execute("BEGIN TRANSACTION")
        try:
            existing_rows = {}
            existing_labels: dict[int, set[str]] = {}
            if rows:
                ids = [row[0] for row in rows]
                placeholders = ",".join("?" for _ in ids)
                existing_rows = {row[0]: row for row in connection.execute(
                    f"SELECT * FROM issues WHERE issue_id IN ({placeholders})", ids
                ).fetchall()}
                for issue_id, label in connection.execute(
                    f"SELECT issue_id, label FROM issue_labels WHERE issue_id IN ({placeholders})", ids
                ).fetchall():
                    existing_labels.setdefault(issue_id, set()).add(label)
            for row in rows:
                existing = existing_rows.get(row[0])
                if existing and (existing[1], existing[7], existing[5]) != (row[1], row[7], row[5]):
                    raise ValueError("Issue identity conflicts with stored provenance")
                if existing and (existing[6], existing[10]) > (row[6], row[10]):
                    continue
                issue_labels = labels_by_id.get(row[0], [])
                if existing == row and existing_labels.get(row[0], set()) == {
                    label for _, label in issue_labels
                }:
                    continue
                connection.execute("DELETE FROM issue_labels WHERE issue_id = ?", [row[0]])
                connection.execute(
                    "INSERT INTO issues VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT (issue_id) DO UPDATE SET "
                    "title=excluded.title, body=excluded.body, state=excluded.state, "
                    "updated_at=excluded.updated_at, author_association=excluded.author_association, "
                    "comments_count=excluded.comments_count, ingested_at=excluded.ingested_at, "
                    "raw_json_path=excluded.raw_json_path", row
                )
                if issue_labels:
                    connection.executemany("INSERT INTO issue_labels VALUES (?, ?)", issue_labels)
            if rows:
                saved = {
                    row[:3]: row[3:] for row in connection.execute(
                        "SELECT issue_id, ingested_at, raw_json_path, updated_at, state, labels "
                        "FROM issue_snapshots WHERE ingested_at = ?", [rows[0][10]]
                    ).fetchall()
                }
                snapshots = []
                for row in rows:
                    labels_json = json.dumps([label for _, label in labels_by_id.get(row[0], [])])
                    if saved.get((row[0], row[10], row[11])) != (row[6], row[4], labels_json):
                        snapshots.append((row[0], row[10], row[11], row[1], row[7], row[5],
                                          row[6], row[4], labels_json))
            else:
                snapshots = []
            if snapshots:
                connection.executemany(
                    "INSERT INTO issue_snapshots VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT (issue_id, ingested_at, raw_json_path) DO UPDATE SET "
                    "updated_at = excluded.updated_at, state = excluded.state, labels = excluded.labels "
                    "WHERE issue_snapshots.updated_at IS DISTINCT FROM excluded.updated_at "
                    "OR issue_snapshots.state IS DISTINCT FROM excluded.state "
                    "OR issue_snapshots.labels IS DISTINCT FROM excluded.labels",
                    snapshots,
                )
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--database", type=Path, default=Path("data/processed/signals.duckdb"))
    args = parser.parse_args()
    count = load_run(args.run_dir, args.database)
    print(f"Validated {count} unique issues; loaded snapshot into {args.database}")


if __name__ == "__main__":
    main()
