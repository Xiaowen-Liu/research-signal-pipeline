import pytest

from research_signal_pipeline.evaluate_themes import evaluate_trials


def test_pairwise_rate_counts_all_order_pairs():
    data = {
        "provider": "ollama", "model": "test", "seed": 42,
        "trials": [
            {"order": order, "predictions": {"1": label, "2": "b"}}
            for order, label in [(["a", "b", ""], "a"), (["b", "a", ""], "b"),
                                 (["", "b", "a"], "a")]
        ],
    }
    result = evaluate_trials({1: "a", 2: "b"}, data)
    assert [row["pairwise_flip_rate"] for row in result["issues"]] == [2 / 3, 0]
    assert result["mean_pairwise_flip_rate"] == 1 / 3
    assert [trial["agreement"] for trial in result["trials"]] == [1, 0.5, 1]
    data["trials"][1]["predictions"].pop("2")
    with pytest.raises(ValueError, match="exactly"):
        evaluate_trials({1: "a", 2: "b"}, data)
