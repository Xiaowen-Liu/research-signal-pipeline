"""Describe and compare preserved creation-window runs without mixing database cohorts."""

import argparse
import json
from collections import Counter
from datetime import UTC
from pathlib import Path

from research_signal_pipeline.load import normalize_run, timestamp
from research_signal_pipeline.output import write_json_atomic
from research_signal_pipeline.window import utc_time


def window_report(run: Path) -> dict:
    rows, labels = normalize_run(run)
    manifest = json.loads((run / "manifest.json").read_text())
    sampling = manifest.get("sampling", {})
    if sampling.get("mode") != "created_window" or sampling.get("traversal_complete") is not True:
        raise ValueError("Only completed creation-window traversals can be reported")
    start = utc_time(sampling["start_inclusive_utc"])
    end = utc_time(sampling["end_exclusive_utc"])
    if not start < end or end.replace(tzinfo=None) > timestamp(manifest["ingested_at"]):
        raise ValueError("Invalid or unfinished window bounds")
    if sampling.get("stop_reason") not in {"crossed_start", "last_page"}:
        raise ValueError("Missing traversal completion evidence")
    if not 1 <= sampling["pages_fetched"] <= sampling["max_pages"]:
        raise ValueError("Invalid page budget evidence")
    if len(rows) != manifest["record_count"] or len(rows) > sampling["max_issues"]:
        raise ValueError("Window records contain duplicates, PRs or exceed budget")
    for row in rows:
        if not start.replace(tzinfo=None) <= row[5] < end.replace(tzinfo=None):
            raise ValueError("Raw record is outside declared creation window")
    counts = Counter(label for _, label in labels)
    labeled = {issue_id for issue_id, _ in labels}
    return {
        "repository": manifest["repository"], "raw_run": str(run.resolve()),
        "start_inclusive_utc": start.isoformat(), "end_exclusive_utc": end.isoformat(),
        "duration_seconds": (end - start).total_seconds(),
        "observed_at_utc": timestamp(manifest["ingested_at"]).replace(tzinfo=UTC).isoformat(),
        "issue_count": len(rows), "unlabeled_issue_count": len(rows) - len(labeled),
        "label_frequency": [{"label": label, "issue_count": count,
                             "share_of_window": count / len(rows) if rows else None}
                            for label, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))],
        "evidence": [{"issue_id": row[0], "title": row[2], "source_url": row[7]}
                     for row in sorted(rows, key=lambda row: (row[5], row[0]))],
        "coverage": sampling,
    }


def compare_windows(earlier_run: Path, later_run: Path) -> dict:
    earlier, later = window_report(earlier_run), window_report(later_run)
    if earlier["repository"] != later["repository"]:
        raise ValueError("Windows must use the same repository")
    if earlier["duration_seconds"] != later["duration_seconds"]:
        raise ValueError("Windows must have equal durations")
    if utc_time(earlier["end_exclusive_utc"]) > utc_time(later["start_inclusive_utc"]):
        raise ValueError("Windows must be ordered and non-overlapping")
    before, after = earlier["issue_count"], later["issue_count"]
    return {
        "report_version": 1, "earlier": earlier, "later": later,
        "observed_issue_count_change": after - before,
        "observed_issue_count_change_fraction": (after - before) / before if before else None,
        "limitations": [
            "Counts describe publicly visible issues retrieved at each run's observation time.",
            "Completed traversal is not a consistent snapshot; deleted/transferred issues may be absent.",
            "Labels reflect observation-time taxonomy, not validated pain-point categories.",
            "Different observation times may introduce survivorship and label-maturity differences.",
            "Issue-volume change does not establish changes in users, severity or user pain prevalence.",
            "A zero baseline has no defined relative change; no statistical significance is claimed.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("earlier_run", type=Path)
    parser.add_argument("later_run", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output is not None and (args.output.exists() or args.output.is_symlink() or any(
        args.output.resolve().is_relative_to(run.resolve())
        for run in (args.earlier_run, args.later_run)
    )):
        raise ValueError("Comparison output must be a new file outside source runs")
    report = compare_windows(args.earlier_run, args.later_run)
    if args.output is None:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        write_json_atomic(args.output, report)


if __name__ == "__main__":
    main()
