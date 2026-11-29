import json

import duckdb
import httpx
import pytest

from research_signal_pipeline.run import run_pipeline


def issue():
    return {
        "id": 42, "number": 7, "title": "  Cannot load chat  ", "body": "Steps",
        "html_url": "https://github.com/example/product/issues/7", "state": "open",
        "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-02T00:00:00Z",
        "comments": 0, "labels": [{"name": " Bug "}],
    }


def test_complete_pipeline_keeps_evidence_and_replays_without_duplicates(tmp_path):
    database = tmp_path / "signals.duckdb"
    output = tmp_path / "report.json"
    payload = [issue(), {"id": 99, "pull_request": {}}]
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json=payload)
    )) as client:
        for _ in range(2):
            summary = run_pipeline("example/product", 10, tmp_path / "raw", database,
                                   output, client)
    report = json.loads(output.read_text())
    assert summary["extracted_issue_count"] == summary["stored_issue_count"] == 1
    assert report["extraction"]["requested_limit"] == 10
    assert report["coverage"]["issue_count"] == 1
    assert report["label_frequency"][0]["label"] == "bug"
    assert report["oldest_open_evidence"][0]["source_url"] == issue()["html_url"]
    with duckdb.connect(str(database)) as connection:
        title, raw_path = connection.execute("SELECT title, raw_json_path FROM issues").fetchone()
    assert title == "Cannot load chat"
    from pathlib import Path
    assert json.loads(Path(raw_path).read_text()) == issue()


@pytest.mark.parametrize("payload", [[], [dict(issue(), title=" ")]])
def test_empty_or_invalid_extraction_does_not_publish_report(tmp_path, payload):
    output = tmp_path / "report.json"
    output.write_text("previous successful report")
    database = tmp_path / "signals.duckdb"
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json=payload)
    )) as client, pytest.raises(ValueError):
        run_pipeline("example/product", 10, tmp_path / "raw", database, output, client)
    assert output.read_text() == "previous successful report"
    assert not database.exists()
    assert list((tmp_path / "raw").rglob("manifest.json"))


def test_report_cannot_overwrite_database(tmp_path):
    database = tmp_path / "signals.duckdb"
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: pytest.fail("Must fail before requesting data")
    )) as client, pytest.raises(ValueError, match="differ"):
        run_pipeline("example/product", 10, tmp_path / "raw", database, database, client)


def test_report_failure_keeps_committed_data_and_explains_recovery(tmp_path, monkeypatch):
    database = tmp_path / "signals.duckdb"
    output = tmp_path / "report.json"
    output.write_text("previous report")

    def fail_publish(*args):
        raise OSError("Disk full")

    monkeypatch.setattr("research_signal_pipeline.run.write_json_atomic", fail_publish)
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json=[issue()])
    )) as client, pytest.raises(RuntimeError, match="Database load succeeded"):
        run_pipeline("example/product", 10, tmp_path / "raw", database, output, client)
    with duckdb.connect(str(database)) as connection:
        assert connection.execute("SELECT count(*) FROM issues").fetchone() == (1,)
    assert output.read_text() == "previous report"
