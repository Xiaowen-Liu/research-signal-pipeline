import csv
import json
import os

import pytest
from test_compare import make_window

from research_signal_pipeline.review import csv_text, export_review


def window(tmp_path, count=1):
    return make_window(tmp_path, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z", count)


def test_export_preserves_evidence_and_leaves_human_judgments_blank(tmp_path):
    run = window(tmp_path)
    path = run / "issues/1.json"
    record = json.loads(path.read_text())
    record["title"] = '=HYPERLINK("https://example.invalid", "click")'
    path.write_text(json.dumps(record))
    output = tmp_path / "review.csv"
    assert export_review(run, output) == 1
    with output.open(encoding="utf-8-sig", newline="") as handle:
        row, = list(csv.DictReader(handle))
    assert row["title"] == "'" + record["title"]
    assert row["source_url"] == record["html_url"]
    assert row["review_status"] == "unreviewed"
    assert row["reviewer_theme"] == row["evidence_notes"] == ""
    assert json.loads(row["maintainer_labels_json"]) == ["bug"]
    assert json.loads(path.read_text()) == record


@pytest.mark.parametrize("value", ["=1+1", " +SUM(1,2)", "-1", "@SUM(1)", "\ttext", "\rtext"])
def test_spreadsheet_control_prefixes_are_escaped(value):
    assert csv_text(value) == "'" + value


def test_empty_window_exports_header_without_invented_findings(tmp_path):
    run = window(tmp_path, 0)
    output = tmp_path / "empty.csv"
    assert export_review(run, output) == 0
    with output.open(encoding="utf-8-sig", newline="") as handle:
        assert list(csv.DictReader(handle)) == []


def test_existing_reviewer_work_is_not_overwritten(tmp_path):
    run = window(tmp_path)
    output = tmp_path / "review.csv"
    output.write_text("human notes")
    with pytest.raises(ValueError, match="new file"):
        export_review(run, output)
    assert output.read_text() == "human notes"


def test_concurrent_output_creation_is_not_overwritten(tmp_path, monkeypatch):
    run = window(tmp_path)
    output = tmp_path / "review.csv"
    real_link = os.link

    def race(source, destination):
        output.write_text("concurrent notes")
        return real_link(source, destination)

    monkeypatch.setattr(os, "link", race)
    with pytest.raises(FileExistsError):
        export_review(run, output)
    assert output.read_text() == "concurrent notes"
    assert list(tmp_path.glob(".review-*")) == []


def test_export_rejects_source_run_destination(tmp_path):
    run = window(tmp_path)
    with pytest.raises(ValueError, match="outside"):
        export_review(run, run / "review.csv")


def test_cli_explains_unsupported_filesystem(tmp_path, monkeypatch):
    from research_signal_pipeline.review import main

    run = window(tmp_path)
    output = tmp_path / "review.csv"
    monkeypatch.setattr("sys.argv", ["review", str(run), "--output", str(output)])

    def unsupported(*args):
        raise OSError("link unsupported")

    monkeypatch.setattr(os, "link", unsupported)
    with pytest.raises(SystemExit, match="supports hard links"):
        main()
    assert not output.exists()
    assert not list(tmp_path.glob(".review-*"))
