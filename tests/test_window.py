import httpx
import pytest

from research_signal_pipeline.window import fetch_window, utc_time

START = utc_time("2026-01-01T00:00:00Z")
END = utc_time("2026-02-01T00:00:00Z")


def record(issue_id, created, **extra):
    return dict(id=issue_id, created_at=created, **extra)


def test_half_open_window_deduplicates_prs_and_normalizes_offsets():
    payload = [record(1, "2026-02-01T00:00:00Z"),
               record(2, "2026-01-15T00:00:00Z", pull_request={}),
               record(3, "2026-01-01T01:00:00+01:00"),
               record(3, "2026-01-01T00:00:00Z"),
               record(4, "2025-12-31T23:59:59Z")]
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json=payload)
    )) as client:
        rows, sampling = fetch_window("owner/repo", START, END, client)
    assert [row["id"] for row in rows] == [3]
    assert sampling["traversal_complete"]
    assert sampling["stop_reason"] == "crossed_start"


@pytest.mark.parametrize("budget", ["pages", "issues"])
def test_incomplete_window_is_not_returned_as_success(budget):
    payload = [record(1, "2026-01-20T00:00:00Z"), record(2, "2026-01-19T00:00:00Z")]
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(
        200, json=payload, headers={"Link": '<https://api.github.com/x?page=2>; rel="next"'}
    ))) as client, pytest.raises(ValueError, match="budget exceeded"):
        fetch_window("owner/repo", START, END, client,
                     max_pages=1, max_issues=1 if budget == "issues" else 10)


def test_second_page_is_required_when_start_equals_last_timestamp():
    pages = []

    def handler(request):
        page = int(request.url.params["page"])
        pages.append(page)
        assert request.url.params["sort"] == "created"
        assert "since" not in request.url.params
        return httpx.Response(200, json=[record(page, START.isoformat())] if page == 1 else [],
                              headers={"Link": '<https://api.github.com/x?page=2>; rel="next"'})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        rows, _ = fetch_window("owner/repo", START, END, client)
    assert len(rows) == 1
    assert pages == [1, 2]


def test_out_of_order_data_invalidates_traversal():
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=[
        record(1, "2026-01-01T00:00:00Z"), record(2, "2026-01-02T00:00:00Z"),
    ]))) as client, pytest.raises(ValueError, match="order changed"):
        fetch_window("owner/repo", START, END, client)


def test_empty_window_is_valid_when_traversal_reaches_last_page():
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json=[])
    )) as client:
        rows, sampling = fetch_window("owner/repo", START, END, client)
    assert rows == [] and sampling["traversal_complete"]


def test_naive_time_is_rejected():
    with pytest.raises(ValueError, match="timezone"):
        utc_time("2026-01-01")
