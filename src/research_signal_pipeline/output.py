"""Protect pipeline data and publish complete JSON files with atomic replacement."""

import json
import os
import tempfile
from pathlib import Path


def validate_output(output: Path, database: Path, raw_dir: Path | None = None) -> None:
    target = output.resolve()
    database_target = database.resolve()
    protected = [database_target, Path(str(database_target) + ".wal")]
    if target in protected or any(
        output.exists() and path.exists() and output.samefile(path) for path in protected
    ):
        raise ValueError("Report output must differ from database and WAL paths")
    if raw_dir is not None:
        raw = raw_dir.resolve()
        if target.is_relative_to(raw) or database_target.is_relative_to(raw):
            raise ValueError("Database and report must be outside the raw evidence directory")
    for path in (output, database):
        if path.is_dir():
            raise ValueError(f"Expected a file path, got directory: {path}")
        if any(parent.exists() and not parent.is_dir() for parent in path.parents):
            raise ValueError(f"Output parent is not a directory: {path}")


def write_json_atomic(output: Path, payload: dict) -> None:
    """Readers see either the previous report or the complete replacement, never a partial write."""
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=output.parent, prefix=".report-", delete=False
        ) as handle:
            temporary = Path(handle.name)
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
