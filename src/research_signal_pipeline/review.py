"""Export a validated window as a human evidence-review CSV, without inferred themes."""

import argparse
import csv
import json
import os
import tempfile
from pathlib import Path

from research_signal_pipeline.compare import window_report
from research_signal_pipeline.load import normalize_run

FIELDS = ["repository", "issue_id", "source_url", "title", "created_at_utc", "state_at_observation",
          "maintainer_labels_json", "window_start_inclusive_utc", "window_end_exclusive_utc",
          "observed_at_utc", "raw_run", "review_status", "reviewer_theme", "evidence_notes",
          "review_seconds"]


def csv_text(value: str) -> str:
    """Prefix potentially executable spreadsheet text while preserving original text after it."""
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def export_review(run: Path, output: Path) -> int:
    if output.exists() or output.is_symlink() or output.resolve().is_relative_to(run.resolve()):
        raise ValueError("Review output must be a new file outside the raw run")
    report = window_report(run)
    rows, labels = normalize_run(run)
    by_id: dict[int, list[str]] = {}
    for issue_id, label in labels:
        by_id.setdefault(issue_id, []).append(label)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8-sig", newline="",
                                         dir=output.parent, prefix=".review-", delete=False) as handle:
            temporary = Path(handle.name)
            writer = csv.DictWriter(handle, fieldnames=FIELDS)
            writer.writeheader()
            for row in sorted(rows, key=lambda item: (item[5], item[0])):
                values = {
                    "repository": row[1], "issue_id": str(row[0]), "source_url": row[7],
                    "title": row[2], "created_at_utc": row[5].isoformat() + "Z",
                    "state_at_observation": row[4],
                    "maintainer_labels_json": json.dumps(sorted(by_id.get(row[0], [])),
                                                        ensure_ascii=False),
                    "window_start_inclusive_utc": report["start_inclusive_utc"],
                    "window_end_exclusive_utc": report["end_exclusive_utc"],
                    "observed_at_utc": report["observed_at_utc"], "raw_run": report["raw_run"],
                    "review_status": "unreviewed", "reviewer_theme": "", "evidence_notes": "", "review_seconds": "",
                }
                writer.writerow({key: csv_text(value) for key, value in values.items()})
            handle.flush()
            os.fsync(handle.fileno())
        # Publish a complete file without replacing existing reviewer work, including races.
        os.link(temporary, output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        count = export_review(args.run, args.output)
    except OSError:
        raise SystemExit(
            "Review CSV could not be published. Choose a new writable output path on a local "
            "filesystem that supports hard links. Existing reviewer files are not replaced."
        ) from None
    print(f"Exported {count} unreviewed evidence rows to {args.output}")


if __name__ == "__main__":
    main()
