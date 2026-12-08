import pytest

from research_signal_pipeline.benchmark import measure


def test_isolated_benchmark_checks_replay_invariants():
    result = measure(3, repeats=1)
    assert result["workload"]["network_requests"] == 0
    assert result["invariants"]["issue_count_preserved_on_replay"]
    assert result["invariants"]["label_count_preserved"]
    assert result["database_bytes"][0] > 0
    for timing in result["seconds"].values():
        assert len(timing["samples"]) == 1
        assert timing["median"] >= 0


@pytest.mark.parametrize("issues, repeats", [(0, 1), (10001, 1), (1, 0), (1, 11)])
def test_benchmark_work_is_bounded(issues, repeats):
    with pytest.raises(ValueError, match="issues"):
        measure(issues, repeats)
