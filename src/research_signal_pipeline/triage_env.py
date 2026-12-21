"""Offline GitHub-feedback environment with deterministic reset and terminal rewards."""

import argparse
import json
from dataclasses import asdict, dataclass

THEMES = ("access", "chat_history", "documents_export", "performance")


@dataclass(frozen=True)
class Issue:
    id: int
    title: str
    body: str

    @property
    def source_url(self):
        return f"https://example.invalid/issues/{self.id}"


@dataclass(frozen=True)
class Decision:
    route: str
    value: str | int | None
    evidence: str


# Each fixture specifies an observable issue and a reference decision.
SCENARIOS = {
    "product-regressions": (
        (Issue(101, "PDF loses headings", "Exporting a styled note to PDF drops all headings."),
         "theme", "documents_export"),
        (Issue(102, "Headings missing in PDF", "Duplicate of #101. PDF output drops note headings."),
         "duplicate", 101),
        (Issue(103, "Guest can edit private board", "A guest without edit rights saved a change."),
         "theme", "access"),
        (Issue(104, "Something is wrong", "It stopped working. No steps or details yet."),
         "review", None),
    ),
    "chat-workflow": (
        (Issue(201, "Chat disappears on reload", "A saved chat is missing after browser reload."),
         "theme", "chat_history"),
        (Issue(202, "History gone after refresh", "Same saved-chat loss after reload as #201."),
         "duplicate", 201),
        (Issue(203, "Long chats lag on scroll", "Scrolling a 500-message chat pauses for seconds."),
         "theme", "performance"),
        (Issue(204, "Chat is unusable", "No details about whether it is slow or losing messages."),
         "review", None),
    ),
}


class TriageEnvironment:
    """Assign themes, link duplicates, or route uncertain reports to human review."""

    def __init__(self, scenario):
        self.scenario = scenario
        self._issues = {issue.id: issue for issue, _, _ in SCENARIOS[scenario]}
        self.reset()

    def reset(self):
        self._decisions = {}
        self._remaining = len(self._issues) * 2
        self._done = False
        return self.observe()

    def observe(self):
        return {
            "scenario": self.scenario,
            "task": (
                "Triage every issue. Assign a theme, link an explicit duplicate to its "
                "earlier canonical issue, or request review when the symptom is unclear. "
                "Cite the issue's own source URL in every decision."
            ),
            "themes": list(THEMES),
            "issues": [dict(asdict(issue), source_url=issue.source_url)
                       for issue in self._issues.values()],
            "decisions": {key: asdict(value) for key, value in self._decisions.items()},
            "remaining_actions": self._remaining,
        }

    def step(self, action):
        if self._done:
            raise RuntimeError("Episode is finished. Reset before acting again.")
        self._remaining -= 1
        error = None
        if action == {"op": "submit"}:
            self._done = True
        else:
            try:
                self._record(action)
            except (KeyError, TypeError, ValueError) as exc:
                error = str(exc)
        self._done = self._done or self._remaining == 0
        checks = self.verify() if self._done else {}
        reward = sum(checks.values()) / len(checks) if checks else 0.0
        return self.observe(), reward, self._done, {"checks": checks, "error": error}

    def _record(self, action):
        if not isinstance(action, dict) or action.get("op") != "triage":
            raise ValueError("Expected a triage or submit action")
        issue_id, route, value, evidence = (
            action["issue_id"], action["route"], action["value"], action["evidence"]
        )
        if type(issue_id) is not int or issue_id not in self._issues:
            raise ValueError("Unknown issue ID")
        if not isinstance(evidence, str):
            raise TypeError("Evidence must be a source URL string")
        valid = (
            (route == "theme" and value in THEMES)
            or (route == "duplicate" and type(value) is int
                and value in self._issues and value < issue_id)
            or (route == "review" and value is None)
        )
        if not valid:
            raise ValueError("Invalid route or route value")
        self._decisions[issue_id] = Decision(route, value, evidence)

    def verify(self):
        """Return auditable checks for each reference decision and evidence link."""
        checks = {}
        for issue, route, value in SCENARIOS[self.scenario]:
            decision = self._decisions.get(issue.id)
            checks[f"{issue.id}:routing"] = (
                decision is not None and (decision.route, decision.value) == (route, value)
            )
            checks[f"{issue.id}:evidence"] = (
                decision is not None and decision.evidence == issue.source_url
            )
        return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=SCENARIOS, default="product-regressions")
    parser.add_argument("--policy", choices=("reference", "all-review"), default="reference")
    args = parser.parse_args()
    env = TriageEnvironment(args.scenario)
    for issue, route, value in SCENARIOS[args.scenario]:
        if args.policy == "all-review":
            route, value = "review", None
        env.step({"op": "triage", "issue_id": issue.id, "route": route, "value": value,
                  "evidence": issue.source_url})
    _, reward, _, info = env.step({"op": "submit"})
    print(json.dumps({"scenario": args.scenario, "policy": args.policy, "reward": reward,
                      "checks": info["checks"]}, indent=2))


if __name__ == "__main__":
    main()
