# Project walkthrough and evidence guide

This is preparation material, not a claim that the learner independently authored or
mastered all code. AI assisted implementation. Use first-person ownership only for decisions
and work you can explain, modify and defend yourself. No production adoption is established.

## Two-minute structure

1. Problem: turn public product-feedback issues into traceable research review inputs.
2. Scope: a local single-writer Python/DuckDB tool, using public data without credentials.
3. Flow: API extraction -> preserved raw JSON and manifest -> validation and transactional
   snapshot loading -> scoped reports/comparisons -> human evidence review CSV.
4. Important discovery: recently updated sampling cannot establish creation-volume trends.
   Added explicit creation windows, traversal evidence and comparison preconditions.
5. Reliability: preserve provenance, reject conflicts, replay safely, publish complete reports
   and distinguish committed database state from report-publication failure.
6. Result: reproducible local artifacts and tested failure behavior. Do not claim measured
   customer impact, production scale, representative user prevalence or statistical significance.

## Decisions to defend

| Decision | Reason and tradeoff | Evidence |
| --- | --- | --- |
| DuckDB | Embedded analytical queries without a server; concurrent service use is outside scope | `database.py`, packaged `schema.sql`, `test_database.py` |
| Keep raw records | Revalidation and source tracing; more files/storage and path trust boundaries | `extract.py`, `load.py`, `test_load.py` |
| Separate labels table | Multiple labels per issue with uniqueness constraints; joins required | `schema.sql`, `report.py` |
| Transactional load | Avoid partial batch updates; does not commit a report file atomically | `load.py`, rollback tests |
| Atomic report replacement | Readers see complete old/new report; cross-resource recovery still necessary | `output.py`, `test_output.py`, `test_run.py` |
| Creation windows | More relevant issue-volume cohorts; older windows can require many API pages | `window.py`, `compare.py`, their tests |
| Unchanged replay skip | Skip writes only after full fields/labels/provenance match; reads/validation remain | `load.py`, `test_load.py` |
| Human theme assignment | Separate maintainer taxonomy from research interpretation; needs human effort | `review.py`, blank reviewer fields |

All code references above are under `src/research_signal_pipeline/`; tests are under `tests/`.

## Performance story with limits

Same-machine, sequential, three-repeat synthetic 1,000-issue measurements on Python 3.11.15,
DuckDB 1.5.6, Darwin x86_64 showed median replay falling from approximately 3.531s to 0.304s.
Initial load was approximately 3.574s before and 3.495s after. These are local observations,
not a service SLA. See PR #4 and the benchmark command; generated benchmark JSON stays local.
Explain why a speedup cannot justify skipping changed labels, bodies or raw provenance.
The benchmark excludes network, concurrent load, memory measurement and report publication.

## Failure demonstration

Run the relevant tests and explain the expected state before looking at the assertion:

```bash
pytest -q tests/test_load.py tests/test_output.py tests/test_run.py
```

- A conflict late in a batch rolls back earlier mutations in that batch.
- API/validation failure does not publish a successful report.
- After database commit, report failure preserves the old report and offers a rebuild command.
- An interrupted `running` log is an unknown outcome, not proof that nothing committed.
- Identical replay emits no row mutations, while same-time changed payloads still update.

## Practice prompts

Explain without reading the code, then locate the implementation and change a small case:

1. What is the difference between replay idempotency, atomicity and durability here?
2. Why is an HTTP `since` parameter insufficient to define a creation-time window?
3. What does a complete traversal prove, and what can deleted/transferred issues invalidate?
4. What happens if the baseline count is zero or two comparison windows overlap?
5. Why can labels sum to more than the issue count?
6. Why must source conflicts be checked before deciding a snapshot is stale?
7. Which invariant would break if the replay optimization compared timestamps alone?
8. What would need redesign for a multi-user service rather than a local single writer?

## Readiness evidence still needed

Independent learner explanation/debugging, independent researcher usability feedback, memory
measurement and realistic workload validation remain outstanding. Passing CI supports code
behavior; it cannot establish personal interview readiness or external product usefulness.
