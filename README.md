# Research Signal Pipeline

A small, reproducible data pipeline that turns public product feedback into structured research signals.

This is a 10-day learning experiment in data quality, provenance, and product-facing analysis. It is **not** a production analytics platform and does not use company data, private data, or credentials.

## Run locally

Requires Python 3.11 or newer. From a source checkout:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
python -m research_signal_pipeline.run --repository open-webui/open-webui --limit 200
pytest -q
```

The run command now produces raw JSON, the DuckDB snapshot and
`data/processed/report.json` in one invocation. Its JSON console summary distinguishes
issues extracted this run from all stored issues. Use `--report PATH` to choose the report
destination. Reports include the raw run path, requested limit and extracted count.
Empty or invalid extractions fail without replacing an existing report; raw evidence is
preserved for diagnosis. A previous report is a previous successful result, not a new run.

Report publishing uses a temporary file in the destination directory followed by atomic
replacement. A failed write leaves the previous report intact. Both report commands reject
database/WAL destinations and existing symlink or hard-link aliases to the database.
The pipeline also keeps database/report outputs outside its raw evidence directory.

Database commit and report publication are separate steps. If publication fails after
loading, the command reports that data was committed and identifies the raw run. Recover
without another API call using:

```bash
python -m research_signal_pipeline.report --database data/processed/signals.duckdb --repository open-webui/open-webui --output data/processed/report.json
```

This regenerates the corpus report; extraction metadata in a pipeline-generated report is
not reconstructed by the standalone report command. The tool assumes one local writer;
concurrent writers and power-loss durability across the database and report are not promised.

## Run diagnostics

The pipeline CLI writes a new operational JSON record under `data/processed/runs/`.
Override it with `--run-log PATH` (the path must not already exist). Records include run ID,
UTC start/end timestamps, elapsed time, sampling mode, requested limit, final stage,
extracted/stored counts on success and explicit database-commit/report-publication flags.
Stages are preflight, extract, preserve_raw, validate_and_load, build_report and publish_report.
Validation and loading share a stage because the loader exposes a single transactional operation.

Counts describe unique extracted issues and the accumulated stored corpus, not rows changed
by an upsert. Logs contain exception types, not exception messages, issue bodies or API responses.
A caught failure records the failed stage and re-raises the original error. Failure to publish
the final log emits a warning without masking the pipeline outcome. Initial log failure stops
the run before extraction. A log left `running` means completion is unknown (for example after
process termination); it is not proof that the database is unchanged. There is no automatic
retry based solely on that status. Analytical report contents remain independent of timings.

Report destinations are also checked against raw record paths already stored in the
database, across all repositories. Destinations inside those run folders and existing
hard-link aliases to raw records are rejected. This protects prior runs even if a later
pipeline invocation uses a different `--raw-dir`.

The loader accepts only positive integer issue numbers and derives record filenames from
them, rather than following manifest-supplied paths. Resolved manifest/record paths must
remain inside the selected run directory, and the database must be outside that directory.
Relocated intact run folders remain supported. These checks assume a trusted local
single-writer filesystem; they do not defend against another process changing links
between validation and file access.

To replay an existing extraction without fetching again:

```bash
python -m research_signal_pipeline.load data/raw/open-webui__open-webui/<run-id>
```

The loader validates titles, source identity, timezone-aware dates, counts and provenance
before writing. It deduplicates issue IDs, normalizes labels, and updates issue snapshots
and labels in one transaction. Older snapshots cannot overwrite newer data. Raw runs
remain on disk; stored raw paths point to the local preserved JSON. Keep each run's
`manifest.json` and `issues/` folder together when moving or replaying it.

The database is a latest-known snapshot, not an event history. A sampled run does not
delete issues absent from that run. API errors stop extraction; retry the command after
resolving network or GitHub rate-limit errors. No credentials are required.

Extraction follows GitHub pagination until the unique-issue limit or last page, filtering
PRs and deduplicating IDs across pages. Each call has a 100-page safety budget and rejects
malformed responses. HTTP errors and budget exhaustion fail the extraction rather than
returning a partial dataset as a completed run. This does not guarantee a consistent
point-in-time snapshot when issues change during pagination.

## Creation-window collection

```bash
python -m research_signal_pipeline.window --repository open-webui/open-webui --start 2026-11-28T00:00:00Z --end 2026-11-29T00:00:00Z --max-pages 100 --max-issues 10000
```

This separate extraction command selects `start <= created_at < end`, traversing all-state
issues in descending creation order and filtering PRs. UTC offsets are normalized. It does
not use `since`, which filters update time rather than creation time in GitHub's API.
See [GitHub's issue API](https://docs.github.com/en/rest/issues/issues).

The raw manifest records window bounds, pages fetched, budgets and traversal stop reason.
`traversal_complete` means the API traversal reached below the lower bound or the last page;
it does not guarantee a consistent historical snapshot or recovery of deleted/transferred
issues. Changed creation ordering or exhausted budgets raises an error before a run is saved.
An empty completed window is a valid extraction and its manifest is preserved.

Replay the resulting run with the load command if needed. The existing accumulated-database
report still describes the whole stored corpus, not this window: do not use it to compare
windows. This collector can be
expensive for older windows because it starts from the newest issues.

## Compare creation windows

```bash
python -m research_signal_pipeline.compare <earlier-run-folder> <later-run-folder> --output data/processed/window-comparison.json
```

The output path must be a new file outside both source runs; omit it to print JSON.
Comparison validates each preserved raw run without reading the accumulated database.
It requires completed creation-window traversal metadata, matching repositories, equal
durations and ordered non-overlapping windows. Every normalized record must fall within
the declared bounds. Duplicate manifest entries, PR records and inconsistent coverage
metadata are rejected. A completed empty window is valid; relative change from zero is null.

Reports contain per-window counts, missing-label counts, label shares and source links,
plus absolute and relative changes in observed issue counts. Those are descriptive
observations, not proof of pain-point growth or statistical significance. Deletions,
transfers and different observation times can affect visibility and label maturity.
These local manifests are validation inputs, not cryptographic proof of API completeness.

## Export evidence for human review

```bash
python -m research_signal_pipeline.review <window-run-folder> --output data/processed/evidence-review.csv
```

This exports every issue in a validated completed creation window with source URL, title,
creation time, observation-time state, maintainer labels, window bounds and raw-run provenance.
Human fields start as `review_status=unreviewed`, blank `reviewer_theme` and blank
`evidence_notes`. Labels are supplied as JSON within one CSV cell; they are not prefilled
as researcher themes. No issue body or automatically inferred pain point is exported.

Suggested review: open the source, distinguish the reported behavior from your interpretation,
record a short supporting observation in `evidence_notes`, then assign a tentative theme if
the evidence supports it. Use `review_status` such as reviewed or needs_context. Blank themes
mean unassigned, not absence of a user problem. Keep contradictory examples and avoid treating
the number of rows as representative user prevalence. This workflow has not yet been
validated with an independent researcher.

Output must be new and outside the source run. Publishing does not replace an existing file,
even if one appears during export; generate a new filename for another review rather than
overwriting annotations. Complete files are published through a same-directory hard link,
so the destination filesystem must support hard links. Temporary files are cleaned on caught
failure. CSV text beginning with formula/control prefixes is apostrophe-prefixed to reduce
spreadsheet formula interpretation; raw JSON remains unchanged. Spreadsheet applications can
handle CSV differently, so inspect imports before sharing. Edited review files are separate
artifacts and are not automatically ingested back into the pipeline.

## Generate a corpus report

```bash
python -m research_signal_pipeline.report --repository open-webui/open-webui
```

This exports `data/processed/report.json` with repository-scoped coverage, missing-label
counts, label frequencies and denominators, the ten oldest open evidence links, and
creation-month counts. Use `--database` and `--output` to choose other paths. Empty or
unknown repositories fail rather than implying there are no user problems.

The report describes all stored issues for that repository, which may accumulate across
runs. Its age calculations use the latest ingestion timestamp, making identical database
contents produce identical reports. The original question is only partially answerable:
labels describe taxonomy; oldest-open issues offer leads for manual review; growth and
persistent user impact require better coverage and longitudinal evidence.

## Three analysis queries

Run the three statements in [`sql/analysis.sql`](sql/analysis.sql) against
`data/processed/signals.duckdb`, for example using DuckDB's Python client:

```python
from pathlib import Path
import duckdb

with duckdb.connect('data/processed/signals.duckdb', read_only=True) as connection:
    for query in Path('sql/analysis.sql').read_text().split(';'):
        if query.strip():
            print(connection.execute(query).fetchall())
```

They report label frequency, oldest currently open sampled issues, and label counts by
creation month. Labels are maintainer taxonomy rather than validated pain-point themes;
open age is not severity. Since extraction selects recently updated issues, monthly counts
are biased by sampling and cannot establish population trends. Missing labels stay missing.

## Research question

For a public AI product's GitHub issues, what user pain points appear most often, which are persistent, and which have become more common recently?

## Scope

The first dataset will use public GitHub issues from a single product repository. The pipeline will:

1. Extract public issue metadata and text from the GitHub API.
2. Preserve the raw API response for traceability.
3. Normalize fields, labels, and timestamps; filter pull requests; and deduplicate records.
4. Load cleaned records into DuckDB.
5. Run data-quality checks and a small set of analytical SQL queries.

## Non-goals for v1

- No company or private data.
- No RAG, LLM-based classification, dashboard, or deployment.
- No claim that issue volume represents all users.
- No automated decisions about users or contributors.

## Definition of done

- A repeatable command pulls a bounded public dataset.
- Raw data and cleaned data are traceable by source URL and run timestamp.
- DuckDB contains `issues` and `issue_labels` tables.
- Tests catch missing titles, duplicate source URLs, invalid dates, and missing provenance.
- The README shows three queries and explains their limitations.

## Planned schema

### `issues`

| Field | Purpose |
| --- | --- |
| `issue_id` | GitHub issue identifier |
| `repository` | Source repository in `owner/name` form |
| `title` | User-provided issue title |
| `body` | Public issue body |
| `state` | `open` or `closed` |
| `created_at` / `updated_at` | Source timestamps |
| `source_url` | Canonical public source URL |
| `author_association` | Relationship to the repository, if supplied |
| `comments_count` | Public discussion count |
| `ingested_at` | Pipeline run timestamp |
| `raw_json_path` | Path to the preserved API record |

### `issue_labels`

| Field | Purpose |
| --- | --- |
| `issue_id` | Links to `issues` |
| `label` | Normalized label text |

## Repository layout

```text
src/research_signal_pipeline/  Pipeline code
data/raw/                      GitHub API records (not committed)
data/processed/                Cleaned local data (not committed)
sql/                           Analysis queries
tests/                         Data-quality checks
```

The database schema is bundled at `src/research_signal_pipeline/schema.sql` so a regular
wheel installation works outside the source checkout. GitHub Actions runs tests and lint
on Python 3.11 and 3.12, then builds and smoke-tests the installed wheel from another directory.

## Measure a local baseline

The loader prefetches stored rows and labels only for incoming IDs within its transaction.
It skips row/label writes only when every stored field (including ingestion timestamp and
raw provenance) and the normalized label set match. Same timestamps alone are insufficient:
body/label corrections and relocated evidence still update. Older snapshots and identity
conflicts retain their previous handling. Input normalization and source-file reads still
run on every replay; this is not a manifest-only cache. Prefetch adds memory proportional
to incoming records and their labels; no unbounded corpus scan is performed.

```bash
python -m research_signal_pipeline.benchmark --issues 1000 --repeats 3 --output data/processed/benchmark.json
```

This offline command generates synthetic issues in a fresh temporary directory per repetition,
times raw preservation, initial load, replay and report computation separately, then removes
the fixtures. It verifies issue and label counts after replay. JSON records individual timing
samples, medians, database sizes, workload parameters, Python/DuckDB versions and OS/architecture.
It rejects an existing output and bounds the workload to 10,000 issues and ten repetitions.

Run one benchmark at a time on an otherwise idle machine. These are warm-process local
measurements, not cold-cache or production throughput guarantees. Fixture construction and
invariant assertions are excluded from stage timings; initial loading includes schema creation;
report timing excludes file publication. No HTTP latency, concurrency or memory usage is measured.
Different machines, filesystems, dependency versions and background workloads affect results.

## Installed-package acceptance and interview walkthrough

CI installs the built wheel into a separate environment and runs
`scripts/smoke_installed.py` outside the checkout. The offline acceptance flow verifies
replay, deterministic corpus reports, window comparison, review CSV export, a small benchmark
and pipeline diagnostics using synthetic fixtures and a simulated API. It checks that the
imported package comes from the installation environment. It does not validate real GitHub
availability or independent user usability.

See [`docs/INTERVIEW.md`](docs/INTERVIEW.md) for the project walkthrough, decision tradeoffs,
failure demonstrations, measured performance and unanswered readiness questions. It explicitly
distinguishes AI-assisted implementation from demonstrated learner ownership.

## Data limitations

GitHub issues are a contributor-facing feedback channel, not a representative user survey. Results will describe the public issue corpus only. Labels, author association, and issue state reflect GitHub metadata rather than verified user demographics or product impact.

