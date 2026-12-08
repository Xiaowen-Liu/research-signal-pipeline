# Engineering and interview roadmap

## Working agreement

Proceed autonomously in small, reviewable changes and push to the working branch after
relevant verification. Do not ask for routine implementation choices. Keep main protected
from unrequested merges. Escalate only missing credentials, external blockers, destructive
changes, or material scope changes. Report completed behavior, evidence and remaining limits.

Interview preparation is part of delivery: explain the problem, alternatives, decision,
failure modes and evidence for each substantial change. Never attribute AI-authored work
or unmeasured production outcomes to the learner. Learning exercises are optional and do
not block engineering progress.

## Current baseline

- Public GitHub issue extraction with pagination, PR filtering, deduplication and request bounds.
- Preserved raw records and manifests; validated transactional DuckDB snapshot loading.
- Replay, stale-snapshot protection, source identity checks and rollback tests.
- Repository-scoped JSON reports with explicit sampling limitations.
- One-command extraction, load and report flow; atomic report replacement and recovery guidance.
- Wheel packaging and Python 3.11/3.12 CI. The latest verified revision has 37 passing tests.

This is a local single-writer tool. Current evidence does not establish production scale,
representative user pain points, persistent impact or unbiased growth trends.

## 1. Finish the reliability audit

Completed checks: atomic report publication with failure injection; database/WAL output
aliases; raw-run output protection in both report paths; manifest issue-number validation;
resolved-path confinement for raw manifests and records; explicit post-commit report recovery.
Regression tests cover these boundaries. The audit remains scoped to a trusted local
single-writer environment; concurrent filesystem mutation is not a supported threat model.

Check path handling across every CLI, raw-manifest trust boundaries, output collisions,
partial failures, timestamp/identity validation and repeatability. Fix reproducible problems
before expanding analytical capabilities. Avoid adding abstractions without a concrete need.

Acceptance: each material finding has a reproducer, regression coverage and documented
recovery or an explicit limitation. Existing data survives injected failures. Independent
report generation cannot destroy preserved source evidence.

Interview focus: invariants, trust boundaries, transactions versus file publication and
the distinction between atomicity and durability.

## 2. Make runs observable and recoverable

Implemented: CLI per-run JSON records with final stage, timestamps, duration, unique extraction
and corpus counts, explicit commit/publication flags and redacted exception types. Tests inject
upstream, validation and post-commit failures. Running records after abrupt termination remain
unknown outcomes; automatic crash reconciliation and stage checkpoints are deferred.

Add structured per-run metadata: run identifier, repository, requested limit, sampling mode,
start/end times, stage status and counts. Distinguish extracted, accepted, skipped and stored
records. Link successful artifacts to the run and make failed stages diagnosable without
logging issue bodies or credentials. Define the record-count meanings before implementation.

Acceptance: injected extraction, validation and publication failures can be distinguished;
a user can identify the last successful report and recover without unnecessary API calls.
Operational metadata must not change deterministic analytical results.

Interview focus: observability, state transitions, idempotency and recovery design.

## 3. Align sampling with an answerable research question

Implemented first increment: a separate creation-window extraction CLI with explicit UTC
half-open boundaries, API traversal metadata, deduplication and hard page/issue budgets.
It refuses truncated traversals. Corpus reports remain unscoped to individual windows;
window-specific raw-run reports and equal-duration comparisons are now implemented.
Comparisons reject incomplete, mismatched, overlapping or out-of-window cohorts and
report observed issue-volume changes with explicit survivorship/observation-time limits.

Compare bounded recently-updated sampling with creation-time windows. Implement explicit
UTC half-open creation windows and coverage metadata if they support a complete, bounded
collection. Verify upstream API behavior before choosing the traversal strategy. Detect
truncation and budget exhaustion; do not label a partial window complete.

Acceptance: boundary-time and pagination tests pass; reports distinguish complete windows
from convenience samples. Compare equal-duration completed windows only when collection
coverage supports it. Describe issue-volume changes, not user-population prevalence.

Interview focus: API semantics, selection bias, temporal modeling and requirements that
change after examining the data.

## 4. Deliver a useful research review workflow

Implemented first increment: a full-window CSV evidence export with source links, temporal
context, provenance, maintainer labels and separate blank reviewer judgment fields. Existing
review files are never replaced, formula-like text is escaped and failure publication is
tested. Independent researcher usability validation and a feedback-driven iteration remain
outstanding; no user adoption or validated pain-point themes are claimed.

Provide a small evidence-linked review artifact with denominators, missingness, review
candidates and uncertainty. Keep maintainer labels separate from human-validated themes.
Prefer a simple export before considering a UI. Do not introduce LLM classification merely
to add AI to the project.

Acceptance: a reviewer can trace each candidate to a source and explain the cohort, counts
and limitations. Empty data is not interpreted as absence of user problems. Record actual
user feedback if obtained; do not claim validation before it happens.

Interview focus: connecting data contracts and engineering decisions to a user's task.

## 5. Measure limits and prepare a reproducible release

Implemented first increment: an offline, bounded synthetic benchmark in isolated temporary
directories with per-stage timing samples/medians, dependency/environment metadata, database
sizes and replay cardinality assertions. No timing thresholds are asserted in tests. It does
not measure production throughput, network, memory, concurrency or cold-cache performance.

Measured follow-up: eliminate unchanged replay mutations by comparing all incoming fields
and labels against transaction-scoped stored rows. Regression tests verify no DML on identical
replay and preserve same-timestamp corrections, provenance relocation, stale-snapshot handling
and identity-conflict rollback. Matching timestamps alone are never treated as a cache hit.

Measure a bounded fixture workload and record environment, dataset size, elapsed time and
memory where practical. Optimize only measured bottlenecks. Verify clean installation,
CLI examples, offline tests and failure recovery from outside the checkout. Pin or constrain
dependencies according to demonstrated compatibility needs rather than claiming all future
versions are supported.

Acceptance: documented measurements are reproducible, all relevant CI checks pass and a
new user can run the documented flow. Release notes state the single-writer assumption,
sampling limitations and unsupported workloads.

Interview focus: performance measurement, packaging, compatibility and scoped guarantees.

## 6. Assemble an honest interview case study

Implemented first increment: `docs/INTERVIEW.md` links actual decisions, failure tests and
measured local results to a project walkthrough and practice prompts. Installed-wheel CI now
exercises offline end-to-end workflows outside the source checkout. Learner mastery and
independent usability evidence remain unverified and are explicitly distinguished from CI.

Prepare a two-minute project explanation, an architecture walkthrough and several decision
records grounded in actual changes. Include a failure/recovery demonstration and tradeoffs
for DuckDB, raw retention, snapshot loading and sampling. Identify which decisions the
learner can independently explain, debug and change; do not infer this from passing CI.

Acceptance: claims link to code, tests or measurements; limitations are explicit. Provide
optional exercises and follow-up questions without holding normal delivery for answers.

## Change completion gate

1. State the user problem, invariant and scope before implementation.
2. Implement the smallest cohesive change and review its diff for regressions.
3. Run relevant tests and required checks; add meaningful fault/boundary coverage.
4. Push the reviewed change and inspect remote CI when available.
5. Update documentation and roadmap status with evidence, without inflating readiness.

No dashboard, distributed infrastructure, automated classification or production-scale
claim is planned unless the preceding stages establish a concrete need.
