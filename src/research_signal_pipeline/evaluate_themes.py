"""Compare model labels with completed human reviews by issue ID."""

import argparse
import json
from collections import Counter
from pathlib import Path

import duckdb


def evaluate(reference: dict[int, str], predictions: dict[int, str]) -> dict:
    if not reference or reference.keys() != predictions.keys():
        raise ValueError("Predictions must cover exactly the reviewed issue IDs")
    count = len(reference)
    disagreements = [
        {"issue_id": key, "human": reference[key], "model": predictions[key]}
        for key in sorted(reference)
        if reference[key] != predictions[key]
    ]
    observed = (count - len(disagreements)) / count
    human_counts = Counter(reference.values())
    model_counts = Counter(predictions.values())
    chance_matches = sum(n * model_counts[label] for label, n in human_counts.items())
    expected = chance_matches / count**2
    return {
        "issue_count": count,
        "agreement": observed,
        "cohens_kappa": None if chance_matches == count**2 else (observed - expected) / (1 - expected),
        "disagreements": disagreements,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path, help="JSON object mapping issue IDs to theme strings")
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--repository", required=True)
    args = parser.parse_args()
    with duckdb.connect(str(args.database), read_only=True) as connection:
        reference = dict(connection.execute(
            "SELECT issue_id, reviewer_theme FROM issue_themes JOIN issues USING (issue_id) "
            "WHERE repository = ?", [args.repository]
        ).fetchall())
    data = json.loads(args.predictions.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or any(
        not key.isascii() or not key.isdecimal() or key != str(int(key))
        or not isinstance(value, str) for key, value in data.items()
    ):
        parser.error("Expected a JSON object with canonical issue IDs and string themes")
    predictions = {int(key): value.strip() for key, value in data.items()}
    try:
        report = evaluate(reference, predictions)
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
