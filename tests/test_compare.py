import json

import pytest

from research_signal_pipeline.compare import compare_windows, window_report
from research_signal_pipeline.extract import save_raw_records


def make_window(tmp_path, start, end, count=1, repository="example/product"):
    records = [{"id": n + 1, "number": n + 1, "title": "Issue", "body": None,
                "state": "open", "created_at": start, "updated_at": start, "comments": 0,
                "html_url": f"https://github.com/{repository}/issues/{n + 1}",
                "labels": [{"name": "bug"}]} for n in range(count)]
    return save_raw_records(records, repository, tmp_path, sampling={
        "mode": "created_window", "start_inclusive_utc": start, "end_exclusive_utc": end,
        "traversal_complete": True, "stop_reason": "last_page",
        "pages_fetched": 1, "max_pages": 5, "max_issues": 100,
    })


def pair(tmp_path, before=1, after=2):
    return (make_window(tmp_path, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z", before),
            make_window(tmp_path, "2026-01-02T00:00:00Z", "2026-01-03T00:00:00Z", after))


def test_comparison_uses_raw_cohorts_and_is_reproducible(tmp_path):
    early, late = pair(tmp_path)
    report = compare_windows(early, late)
    assert report == compare_windows(early, late)
    assert report["observed_issue_count_change"] == 1
    assert report["observed_issue_count_change_fraction"] == 1.0
    assert report["later"]["label_frequency"][0]["share_of_window"] == 1.0
    assert len(report["later"]["evidence"]) == 2


def test_zero_baseline_has_no_relative_change(tmp_path):
    early, late = pair(tmp_path, before=0)
    report = compare_windows(early, late)
    assert report["observed_issue_count_change_fraction"] is None
    assert report["observed_issue_count_change"] == 2


@pytest.mark.parametrize("change", [
    {"mode": "recently_updated"}, {"traversal_complete": False},
    {"stop_reason": "budget"}, {"pages_fetched": 9}, {"max_issues": 0},
    {"end_exclusive_utc": "2026-01-01T00:00:00Z"},
])
def test_invalid_coverage_is_rejected(tmp_path, change):
    early, _ = pair(tmp_path)
    path = early / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["sampling"].update(change)
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError):
        window_report(early)


def test_raw_record_cannot_be_relabelled_as_another_window(tmp_path):
    early, _ = pair(tmp_path)
    path = early / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["sampling"].update(start_inclusive_utc="2026-02-01T00:00:00Z",
                                end_exclusive_utc="2026-02-02T00:00:00Z")
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="outside"):
        window_report(early)


@pytest.mark.parametrize("kind", ["repository", "duration", "overlap"])
def test_incomparable_cohorts_are_rejected(tmp_path, kind):
    early, _ = pair(tmp_path)
    late = make_window(tmp_path, "2026-01-01T12:00:00Z" if kind == "overlap"
                       else "2026-01-02T00:00:00Z",
                       "2026-01-02T12:00:00Z" if kind == "overlap" else
                       "2026-01-04T00:00:00Z" if kind == "duration" else "2026-01-03T00:00:00Z",
                       repository="other/product" if kind == "repository" else "example/product")
    with pytest.raises(ValueError):
        compare_windows(early, late)


@pytest.mark.parametrize("existing", [True, False])
def test_cli_output_cannot_destroy_source_or_existing_files(tmp_path, monkeypatch, existing):
    from research_signal_pipeline.compare import main

    early, late = pair(tmp_path)
    output = tmp_path / "previous.json" if existing else early / "new.json"
    if existing:
        output.write_text("keep")
    monkeypatch.setattr("sys.argv", ["compare", str(early), str(late), "--output", str(output)])
    with pytest.raises(ValueError, match="new file outside"):
        main()
    if existing:
        assert output.read_text() == "keep"
    else:
        assert not output.exists()
