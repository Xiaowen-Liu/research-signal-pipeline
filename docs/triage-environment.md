# GitHub feedback triage environment

An offline agent needs to triage a simulated GitHub issue queue. It assigns themes, links
explicit duplicates to their canonical issues, and sends underspecified reports to human
review. Each decision retains a link to the input evidence.

From an installed checkout, run:

```sh
python -m research_signal_pipeline.triage_env --scenario product-regressions --policy reference
python -m research_signal_pipeline.triage_env --scenario product-regressions --policy all-review
python -m research_signal_pipeline.triage_env --scenario chat-workflow --policy reference
```

The reference policy plays the fixture's known answers to demonstrate a passing episode
(reward 1.0). The all-review baseline sends every issue to a human and retains valid source
links (reward 0.625). Both report each check separately. These are scripted policies.

## Connect a policy

Instantiate `TriageEnvironment("chat-workflow")` and call `reset()`. Pass only its returned
observation to the policy. It includes the task, full issue text, allowed themes, current
decisions and action budget. Submit actions through `step(action)`:

```json
{"op":"triage","issue_id":201,"route":"theme","value":"chat_history","evidence":"https://example.invalid/issues/201"}
```

For `duplicate`, set `value` to the earlier canonical issue ID. For `review`, use JSON
`null`. An agent can revise a decision within the action budget. Send `{"op":"submit"}`
to finish. The method returns `(observation, reward, done, info)`. Invalid actions consume
budget without editing the board. Submitting or exhausting the budget ends the episode.

## Verifier

The terminal reward is the fraction of binary checks passed. For each issue, one check
covers the expected route and value, and one checks that the cited link belongs to that
issue. Missing decisions fail both checks. The checks expose whether an agent routed an
issue incorrectly, cited the wrong input, or left work unfinished.

Fixtures are synthetic and reset deterministically. Reference decisions live in the demo
source for reproducibility and must stay outside the policy's observations. For a held-out
evaluation, run the verifier in a separate process and withhold its reference data. The
demo provides an action loop and reward for agent evaluation or training integration.
It does not run model training or demonstrate generalization to live GitHub issues.
