import json
import os

import pytest

from research_signal_pipeline.output import validate_output, write_json_atomic


def test_publish_failure_preserves_old_report_and_cleans_temporary(tmp_path, monkeypatch):
    output = tmp_path / "report.json"
    output.write_text('{"previous": true}\n')

    def fail_replace(*args):
        raise OSError("Simulated publication failure")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="publication failure"):
        write_json_atomic(output, {"new": True})
    assert json.loads(output.read_text()) == {"previous": True}
    assert list(tmp_path.glob(".report-*")) == []


def test_success_replaces_complete_report(tmp_path):
    output = tmp_path / "nested/report.json"
    write_json_atomic(output, {"title": "用户反馈"})
    assert json.loads(output.read_text()) == {"title": "用户反馈"}
    assert list(output.parent.glob(".report-*")) == []


@pytest.mark.parametrize("kind", ["same", "symlink", "hardlink", "wal"])
def test_database_and_aliases_cannot_be_report_outputs(tmp_path, kind):
    database = tmp_path / "signals.duckdb"
    database.write_bytes(b"database contents")
    output = tmp_path / "report.json"
    if kind == "same":
        output = database
    elif kind == "symlink":
        output.symlink_to(database)
    elif kind == "hardlink":
        os.link(database, output)
    else:
        output = tmp_path / "signals.duckdb.wal"
    with pytest.raises(ValueError, match="differ"):
        validate_output(output, database)
    assert database.read_bytes() == b"database contents"


@pytest.mark.parametrize("inside", ["report", "database"])
def test_raw_evidence_directory_is_protected(tmp_path, inside):
    raw = tmp_path / "raw"
    database = tmp_path / "signals.duckdb"
    report = tmp_path / "report.json"
    if inside == "report":
        report = raw / "old-run/manifest.json"
    else:
        database = raw / "signals.duckdb"
    with pytest.raises(ValueError, match="raw evidence"):
        validate_output(report, database, raw)
