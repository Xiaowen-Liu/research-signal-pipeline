"""Compare model labels with completed human reviews by issue ID."""

import argparse
import json
import random
from collections import Counter
from itertools import combinations
from pathlib import Path

import duckdb

DEFAULT_TOP_K = 3
DEFAULT_BOOTSTRAP = 2000


def agreement_and_kappa(pairs: list[tuple[str, str]]) -> tuple[float, float | None]:
    """Observed agreement and Cohen's kappa for (human, model) label pairs."""
    count = len(pairs)
    observed = sum(human == model for human, model in pairs) / count
    human_counts = Counter(human for human, _ in pairs)
    model_counts = Counter(model for _, model in pairs)
    chance_matches = sum(n * model_counts[label] for label, n in human_counts.items())
    if chance_matches == count**2:
        return observed, None
    expected = chance_matches / count**2
    return observed, (observed - expected) / (1 - expected)


def per_theme(reference: dict[int, str], predictions: dict[int, str]) -> list[dict]:
    """Precision, recall and support for every code used by either rater."""
    rows = []
    for label in sorted(set(reference.values()) | set(predictions.values())):
        support = sum(value == label for value in reference.values())
        predicted = sum(value == label for value in predictions.values())
        hits = sum(reference[key] == label == predictions[key] for key in reference)
        precision = hits / predicted if predicted else None
        recall = hits / support if support else None
        if precision is None or recall is None:
            f1 = None
        else:
            f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        rows.append({"theme": label, "support": support, "predicted": predicted,
                     "correct": hits, "precision": precision, "recall": recall, "f1": f1})
    return rows


def confusion_matrix(reference: dict[int, str], predictions: dict[int, str]) -> dict:
    """Counts with human codes as rows and model codes as columns."""
    labels = sorted(set(reference.values()) | set(predictions.values()))
    counts = Counter((reference[key], predictions[key]) for key in reference)
    return {"labels": labels,
            "rows_human_columns_model": [[counts[(human, model)] for model in labels]
                                         for human in labels]}


def ranked_themes(labels, k: int) -> list[str]:
    """Top-k non-empty codes by count; themes tied with the k-th count are included."""
    counts = Counter(label for label in labels if label)
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    if len(ranked) <= k:
        return [label for label, _ in ranked]
    cutoff = ranked[k - 1][1]
    return [label for label, count in ranked if count >= cutoff]


def brief_recall(reference: dict[int, str], predictions: dict[int, str], k: int) -> dict:
    """Whether a brief built from model labels would surface the human top themes."""
    human_top = ranked_themes(reference.values(), k)
    model_top = ranked_themes(predictions.values(), k)
    count = len(reference)
    human_counts, model_counts = Counter(reference.values()), Counter(predictions.values())
    return {
        "k": k,
        "human_top_themes": human_top,
        "model_top_themes": model_top,
        "recovered": sorted(set(human_top) & set(model_top)),
        "missed": [label for label in human_top if label not in model_top],
        "top_theme_recall": (len(set(human_top) & set(model_top)) / len(human_top)
                             if human_top else None),
        "theme_shares": [
            {"theme": label, "human_share": human_counts[label] / count,
             "model_share": model_counts[label] / count}
            for label in sorted(set(human_counts) | set(model_counts))
        ],
    }


def evaluate(reference: dict[int, str], predictions: dict[int, str],
             top_k: int = DEFAULT_TOP_K) -> dict:
    if not reference or reference.keys() != predictions.keys():
        raise ValueError("Predictions must cover exactly the reviewed issue IDs")
    count = len(reference)
    disagreements = [
        {"issue_id": key, "human": reference[key], "model": predictions[key]}
        for key in sorted(reference)
        if reference[key] != predictions[key]
    ]
    observed, kappa = agreement_and_kappa([(reference[key], predictions[key]) for key in reference])
    return {
        "issue_count": count,
        "agreement": observed,
        "cohens_kappa": kappa,
        "per_theme": per_theme(reference, predictions),
        "confusion_matrix": confusion_matrix(reference, predictions),
        "brief": brief_recall(reference, predictions, top_k),
        "disagreements": disagreements,
    }


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def bootstrap(reference: dict[int, str], prediction_sets: list[dict[int, str]],
              samples: int = DEFAULT_BOOTSTRAP, seed: int = 42) -> dict:
    """95% percentile intervals from resampling issues with replacement.

    All trial predictions for a sampled issue move together, so order trials of one issue are
    never counted as independent evidence. Each resample averages scores across trials.
    """
    if samples < 1:
        raise ValueError("Bootstrap needs at least one sample")
    keys = sorted(reference)
    rng = random.Random(seed)
    agreements, kappas, undefined = [], [], 0
    for _ in range(samples):
        drawn = [rng.choice(keys) for _ in keys]
        trial_scores = [agreement_and_kappa([(reference[key], predictions[key]) for key in drawn])
                        for predictions in prediction_sets]
        agreements.append(sum(score[0] for score in trial_scores) / len(trial_scores))
        defined = [score[1] for score in trial_scores if score[1] is not None]
        if len(defined) == len(trial_scores):
            kappas.append(sum(defined) / len(defined))
        else:
            undefined += 1
    return {
        "method": "issue-level percentile bootstrap; trials resampled together",
        "samples": samples, "seed": seed, "issue_count": len(keys),
        "agreement_95": [percentile(agreements, 0.025), percentile(agreements, 0.975)],
        "cohens_kappa_95": ([percentile(kappas, 0.025), percentile(kappas, 0.975)]
                            if kappas else None),
        "kappa_undefined_samples": undefined,
    }


def read_predictions(data):
    if not isinstance(data, dict) or any(
        not key.isascii() or not key.isdecimal() or key != str(int(key))
        or not isinstance(value, str) for key, value in data.items()
    ):
        raise ValueError("Expected a JSON object with canonical issue IDs and string themes")
    return {int(key): value.strip() for key, value in data.items()}


def evaluate_trials(reference, data, top_k: int = DEFAULT_TOP_K):
    trials = data["trials"]
    orders = [tuple(trial["order"]) for trial in trials]
    if not 3 <= len(orders) <= 5 or len(set(orders)) != len(orders) or any(
        sorted(order) != sorted(orders[0]) or len(set(order)) != len(order) for order in orders
    ):
        raise ValueError("Expected 3–5 distinct permutations of the same codebook")
    predictions = [read_predictions(trial["predictions"]) for trial in trials]
    scores = [evaluate(reference, result, top_k) for result in predictions]
    rows = []
    for key in sorted(reference):
        labels = [result[key] for result in predictions]
        pairs = list(combinations(labels, 2))
        rows.append({
            "issue_id": key, "human": reference[key], "predictions": labels,
            "pairwise_flip_rate": sum(left != right for left, right in pairs) / len(pairs),
        })
    return {
        "provider": data["provider"], "model": data["model"], "seed": data["seed"],
        "trials": [dict(score, order=order) for score, order in zip(scores, orders, strict=True)],
        "issues": rows,
        "mean_pairwise_flip_rate": sum(row["pairwise_flip_rate"] for row in rows) / len(rows),
        "unstable_issue_count": sum(row["pairwise_flip_rate"] > 0 for row in rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path, help="JSON object mapping issue IDs to theme strings")
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K,
                        help="Themes a brief would highlight (default 3)")
    parser.add_argument("--bootstrap", type=int, default=DEFAULT_BOOTSTRAP,
                        help="Issue-level bootstrap samples; 0 disables intervals")
    parser.add_argument("--seed", type=int, default=42, help="Bootstrap seed")
    args = parser.parse_args()
    if args.top_k < 1 or args.bootstrap < 0:
        parser.error("--top-k must be positive and --bootstrap non-negative")
    with duckdb.connect(str(args.database), read_only=True) as connection:
        reference = dict(connection.execute(
            "SELECT issue_id, reviewer_theme FROM issue_themes JOIN issues USING (issue_id) "
            "WHERE repository = ?", [args.repository]
        ).fetchall())
    data = json.loads(args.predictions.read_text(encoding="utf-8"))
    try:
        if isinstance(data, dict) and "trials" in data:
            report = evaluate_trials(reference, data, args.top_k)
            prediction_sets = [read_predictions(trial["predictions"]) for trial in data["trials"]]
        else:
            prediction_sets = [read_predictions(data)]
            report = evaluate(reference, prediction_sets[0], args.top_k)
        if args.bootstrap:
            report["bootstrap"] = bootstrap(reference, prediction_sets, args.bootstrap, args.seed)
    except (ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
