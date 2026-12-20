import csv
import json
import threading

import httpx
import pytest
from test_review import window

from research_signal_pipeline.review import export_review
from research_signal_pipeline.review_app import ReviewSession, load_codebook, serve

CODEBOOK = {"access": "Cannot sign in or lacks permission.", "performance": "Slow or hangs.",
            "": "Evidence supports no theme."}


@pytest.fixture
def review(tmp_path):
    run = window(tmp_path, 2)
    output = tmp_path / "review.csv"
    export_review(run, output)
    codebook = tmp_path / "codebook.json"
    codebook.write_text(json.dumps(CODEBOOK))
    return output, load_codebook(codebook)


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def test_state_shows_preserved_body_and_puts_empty_code_last(review):
    path, codebook = review
    state = ReviewSession(path, codebook).state()
    assert [item["status"] for item in state["items"]] == ["unreviewed", "unreviewed"]
    assert all(item["title"] and "body" in item for item in state["items"])
    assert [entry["code"] for entry in state["codebook"]] == ["access", "performance", ""]


def test_save_writes_csv_and_accumulates_active_time(review):
    path, codebook = review
    session = ReviewSession(path, codebook)
    issue = session.rows[0]["issue_id"]
    session.save({"issue_id": issue, "status": "unreviewed", "theme": "", "notes": "",
                  "add_seconds": 12.25})
    session.save({"issue_id": issue, "status": "reviewed", "theme": "access",
                  "notes": "=says login fails", "add_seconds": 30})
    row = rows(path)[0]
    assert row["review_status"] == "reviewed" and row["reviewer_theme"] == "access"
    assert row["review_seconds"] == "42.2"
    assert row["evidence_notes"] == "'=says login fails"
    reopened = ReviewSession(path, codebook).state()["items"][0]
    assert reopened["notes"] == "=says login fails" and reopened["seconds"] == 42.2


def test_needs_context_clears_theme(review):
    path, codebook = review
    session = ReviewSession(path, codebook)
    issue = session.rows[1]["issue_id"]
    session.save({"issue_id": issue, "status": "needs_context", "theme": "access",
                  "notes": "", "add_seconds": 1})
    assert rows(path)[1]["reviewer_theme"] == ""


@pytest.mark.parametrize("update", [
    {"status": "reviewed", "theme": "invented"},
    {"status": "done", "theme": "access"},
    {"status": "reviewed", "theme": "access", "add_seconds": -1},
    {"status": "reviewed", "theme": "access", "add_seconds": 99999},
    {"status": "reviewed", "theme": "access", "add_seconds": True},
])
def test_invalid_saves_leave_file_unchanged(review, update):
    path, codebook = review
    before = path.read_bytes()
    session = ReviewSession(path, codebook)
    with pytest.raises(ValueError):
        session.save({"issue_id": session.rows[0]["issue_id"], "notes": "", **update})
    assert path.read_bytes() == before


def test_old_csv_without_time_column_gains_it(review):
    path, codebook = review
    data = rows(path)
    fields = [field for field in data[0] if field != "review_seconds"]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(data)
    session = ReviewSession(path, codebook)
    session.save({"issue_id": data[0]["issue_id"], "status": "reviewed", "theme": "",
                  "notes": "", "add_seconds": 5})
    assert rows(path)[0]["review_seconds"] == "5.0"


def test_codebook_must_define_empty_code(tmp_path):
    path = tmp_path / "codebook.json"
    path.write_text(json.dumps({"access": "x"}))
    with pytest.raises(ValueError):
        load_codebook(path)


def test_server_requires_token_and_local_host(review):
    path, codebook = review
    server, url = serve(ReviewSession(path, codebook))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = url.split("/?")[0]
    token = url.split("t=")[1]
    try:
        with httpx.Client(trust_env=False) as client:
            assert client.get(url).status_code == 200
            assert client.get(f"{base}/api/state").status_code == 403
            assert client.get(f"{base}/api/state?t=wrong").status_code == 403
            state = client.get(f"{base}/api/state?t={token}").json()
            assert len(state["items"]) == 2
            forged = client.get(f"{base}/api/state?t={token}", headers={"Host": "evil.example"})
            assert forged.status_code == 403
            issue = state["items"][0]["issue_id"]
            saved = client.post(f"{base}/api/save?t={token}", json={
                "issue_id": issue, "status": "reviewed", "theme": "performance", "notes": "",
                "add_seconds": 3})
            assert saved.json() == {"seconds": 3.0}
            bad = client.post(f"{base}/api/save?t={token}", json={"issue_id": issue})
            assert bad.status_code == 400
    finally:
        server.shutdown()
        server.server_close()
    assert rows(path)[0]["reviewer_theme"] == "performance"
