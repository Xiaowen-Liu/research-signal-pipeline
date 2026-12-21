import pytest

from research_signal_pipeline.triage_env import SCENARIOS, TriageEnvironment


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_reference_episode_passes_and_can_be_reset(scenario):
    env = TriageEnvironment(scenario)
    initial = env.observe()
    for issue, route, value in SCENARIOS[scenario]:
        _, reward, done, _ = env.step({
            "op": "triage", "issue_id": issue.id, "route": route, "value": value,
            "evidence": issue.source_url,
        })
        assert reward == 0 and not done
    _, reward, done, info = env.step({"op": "submit"})
    assert done and reward == 1 and all(info["checks"].values())
    with pytest.raises(RuntimeError):
        env.step({"op": "submit"})
    assert env.reset() == initial


def test_verifier_flags_bad_provenance_and_incomplete_work():
    env = TriageEnvironment("product-regressions")
    env.step({"op": "triage", "issue_id": 101, "route": "theme",
              "value": "documents_export", "evidence": "https://example.invalid/issues/102"})
    _, reward, done, info = env.step({"op": "submit"})
    assert done and reward == 1 / 8
    assert info["checks"]["101:routing"] and not info["checks"]["101:evidence"]
    assert not info["checks"]["102:routing"]


def test_invalid_duplicate_cannot_change_state_and_budget_ends_episode():
    env = TriageEnvironment("product-regressions")
    initial = env.observe()
    for _ in range(initial["remaining_actions"]):
        state, reward, done, info = env.step({
            "op": "triage", "issue_id": 101, "route": "duplicate",
            "value": 102, "evidence": "https://example.invalid/issues/101",
        })
        assert state["decisions"] == {} and info["error"]
    assert done and reward == 0
