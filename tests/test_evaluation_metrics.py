import pytest

from research_signal_pipeline.evaluate_themes import (
    bootstrap,
    brief_recall,
    evaluate,
    evaluate_trials,
    ranked_themes,
)

# The eight-issue pilot: human codes and Qwen2.5 1.5B predictions in the original order.
HUMAN = {1: "chat_history", 2: "documents_export", 3: "performance", 4: "access",
         5: "documents_export", 6: "access", 7: "model_integration", 8: "other_problem"}
ORIGINAL = {1: "performance", 2: "documents_export", 3: "performance", 4: "performance",
            5: "performance", 6: "performance", 7: "performance", 8: "performance"}
REVERSED = {1: "documents_export", 2: "documents_export", 3: "performance", 4: "performance",
            5: "documents_export", 6: "performance", 7: "model_integration", 8: "performance"}


def test_pilot_scores_match_reported_values():
    result = evaluate(HUMAN, ORIGINAL)
    assert result["agreement"] == 0.25
    assert round(result["cohens_kappa"], 3) == 0.127
    assert round(evaluate(HUMAN, REVERSED)["cohens_kappa"], 3) == 0.396


def test_per_theme_precision_recall_and_support():
    rows = {row["theme"]: row for row in evaluate(HUMAN, ORIGINAL)["per_theme"]}
    assert rows["performance"] == {
        "theme": "performance", "support": 1, "predicted": 7, "correct": 1,
        "precision": 1 / 7, "recall": 1.0, "f1": 0.25,
    }
    assert rows["access"]["precision"] is None and rows["access"]["recall"] == 0
    assert rows["access"]["f1"] is None
    assert rows["documents_export"]["precision"] == 1 and rows["documents_export"]["recall"] == 0.5


def test_confusion_matrix_rows_are_human_codes():
    matrix = evaluate(HUMAN, ORIGINAL)["confusion_matrix"]
    labels = matrix["labels"]
    cells = matrix["rows_human_columns_model"]
    assert sum(map(sum, cells)) == 8
    assert cells[labels.index("access")][labels.index("performance")] == 2
    assert [sum(row) for row in cells][labels.index("documents_export")] == 2


def test_brief_recall_counts_ties_and_ignores_empty_code():
    assert ranked_themes(["a", "a", "b", "c", "", "", ""], 2) == ["a", "b", "c"]
    brief = brief_recall(HUMAN, ORIGINAL, 2)
    assert brief["human_top_themes"] == ["access", "documents_export"]
    assert brief["model_top_themes"] == ["performance", "documents_export"]
    assert brief["missed"] == ["access"] and brief["top_theme_recall"] == 0.5


def test_bootstrap_is_reproducible_and_bounded():
    first = bootstrap(HUMAN, [ORIGINAL], samples=300, seed=7)
    assert first == bootstrap(HUMAN, [ORIGINAL], samples=300, seed=7)
    low, high = first["agreement_95"]
    assert 0 <= low <= 0.25 <= high <= 1
    assert first["samples"] == 300 and first["issue_count"] == 8


def test_bootstrap_resamples_trials_of_an_issue_together():
    reference = {1: "a", 2: "b"}
    always_right = {1: "a", 2: "b"}
    # Two identical trials must give exactly the single-trial interval.
    single = bootstrap(reference, [always_right], samples=100, seed=1)
    paired = bootstrap(reference, [always_right, dict(always_right)], samples=100, seed=1)
    assert single["agreement_95"] == paired["agreement_95"] == [1.0, 1.0]
    with pytest.raises(ValueError):
        bootstrap(reference, [always_right], samples=0)


def test_trials_report_unstable_issue_count():
    data = {"provider": "ollama", "model": "m", "seed": 1, "trials": [
        {"order": order, "predictions": {str(k): v for k, v in result.items()}}
        for order, result in [(["a", "b", ""], ORIGINAL), (["b", "a", ""], REVERSED),
                              (["", "a", "b"], ORIGINAL)]
    ]}
    result = evaluate_trials(HUMAN, data)
    assert result["unstable_issue_count"] == 3
    assert "per_theme" in result["trials"][0]
