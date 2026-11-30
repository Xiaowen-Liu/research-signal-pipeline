"""Protect pipeline data and publish complete JSON files with atomic replacement."""

import json
import os
import tempfile
from pathlib import Path

import duckdb


def validate_evidence_output(output: Path, database: Path) -> None:
    """Reject report destinations inside any stored raw run, across repositories."""
    validate_output(output, database)
    target = output.resolve()
    with duckdb.connect(str(database), read_only=True) as connection:
        paths = connection.execute("SELECT DISTINCT raw_json_path FROM issues").fetchall()
    for (raw_path,) in paths:
        raw = Path(raw_path).resolve()
        same_file = output.exists() and raw.exists() and output.samefile(raw)
        inside_run = raw.parent.name == "issues" and target.is_relative_to(raw.parent.parent)
        if target == raw or same_file or inside_run:
            raise ValueError("Report must not overwrite stored raw evidence")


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
