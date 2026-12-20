# Research Signal Pipeline

Turn public GitHub feedback into traceable research evidence with DuckDB, time-window comparisons and theme coding.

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

## Limits

- Public issues represent visible reports from contributors. Maintainer labels are metadata, and human and model themes require separate evaluation.
- Repeated open observations give a span between sightings. Changes between those sightings are unknown.
- Monthly counts depend on collection coverage. Use equal completed creation windows for volume comparisons and retain the traversal limitations.
