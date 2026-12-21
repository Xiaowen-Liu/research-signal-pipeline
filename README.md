# Research Signal Pipeline

Turn public GitHub feedback into traceable research evidence with DuckDB, time-window comparisons and theme coding.

## Agent environment demo

Run the offline [GitHub feedback triage environment](docs/triage-environment.md) to see how an agent assigns themes, links duplicates, routes uncertain issues to review, and earns a verifiable reward.

## Quick start

From a checkout, use Python 3.11 or newer:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m research_signal_pipeline.run --repository open-webui/open-webui --limit 20
```

The command prints paths to the raw records, DuckDB database and JSON report. See the [usage guide](docs/reliability.md) for Windows, optional GitHub authentication, creating and comparing windows, and model evaluation.

## Example output

A real Open WebUI comparison returned **20 and 12 issues** in adjacent UTC day windows. The [example report](docs/example-report.md) includes evidence links and specific follow-up questions.

## Longitudinal analysis

Run [the longitudinal SQL](sql/longitudinal.sql) against the local DuckDB database after loading preserved runs. It lists issues seen open at multiple consecutive observations and counts distinct observed issues by creation month.

```sh
python - <<'PY'
from pathlib import Path
import duckdb

with duckdb.connect("data/processed/signals.duckdb", read_only=True) as db:
    for statement in db.extract_statements(Path("sql/longitudinal.sql").read_text()):
        db.execute(statement).show()
PY
```

## Code issues by hand

Export a window for review, then open it in a local coding page:

```sh
python -m research_signal_pipeline.review RUN_FOLDER --output review.csv
python -m research_signal_pipeline.review_app review.csv --codebook codebook.json
```

The page shows one issue at a time. Press `1`–`9` to pick a theme, `0` for no supported theme,
and `Enter` to save and move on. Every save goes straight to the CSV, and active time per issue is
recorded in `review_seconds`. Model predictions are never shown. See the
[review tool guide](docs/review-tool.md).

## Evaluate model themes

Import reviewed rows with `python -m research_signal_pipeline.ingest_review REVIEW.csv --database signals.duckdb`.
Use a local Ollama installation with an installed local model. Prepare a JSON object mapping each
theme to its definition, including `""` for no supported theme. Fix the codebook before evaluating
and use the same theme names in human coding and model predictions.

```sh
python -m research_signal_pipeline.classify_themes --database signals.duckdb --repository owner/repo --model LOCAL_MODEL --codebook codebook.json --output predictions.json
python -m research_signal_pipeline.evaluate_themes predictions.json --database signals.duckdb --repository owner/repo
```

The report includes per-theme precision and recall, a confusion matrix, top-theme recall for a
brief and issue-level bootstrap intervals; see [evaluation metrics](docs/evaluation-metrics.md).
Also see the [API provider guide](docs/theme-provider.md) and [order stability guide](docs/order-stability.md).

## Limits

- Public issues represent visible reports from contributors. Maintainer labels are metadata, and human and model themes require separate evaluation.
- Repeated open observations give a span between sightings. Changes between those sightings are unknown.
- Monthly counts depend on collection coverage. Use equal completed creation windows for volume comparisons and retain the traversal limitations.
