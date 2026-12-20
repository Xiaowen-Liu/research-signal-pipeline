import json

import httpx
import pytest
from test_load import make_run

from research_signal_pipeline.classify_themes import classify
from research_signal_pipeline.ingest_review import ingest_review
from research_signal_pipeline.load import load_run


@pytest.mark.parametrize("theme", ["login", "unexpected"])
@pytest.mark.parametrize("provider", ["ollama", "anthropic"])
def test_classifier_keeps_reference_out_of_prompt(tmp_path, theme, provider):
    database = tmp_path / "issues.duckdb"
    load_run(make_run(tmp_path), database)
    review = tmp_path / "review.csv"
    review.write_text(
        "issue_id,repository,source_url,review_status,reviewer_theme,evidence_notes\n"
        "1,example/product,https://github.com/example/product/issues/1,reviewed,"
        "hidden-reference,hidden-note\n"
    )
    ingest_review(review, database)

    def respond(request):
        payload = json.loads(request.content)
        assert payload["messages"][-1]["role"] == "user"
        assert "Cannot sign in" in payload["messages"][-1]["content"]
        assert b"hidden-reference" not in request.content and b"hidden-note" not in request.content
        if provider == "anthropic":
            assert request.url.path == "/v1/messages"
            assert payload["output_config"]["format"]["schema"]["properties"]["theme"]["enum"] == [
                "", "login"
            ]
            return httpx.Response(200, json={
                "stop_reason": "end_turn",
                "content": [{"type": "text", "text": json.dumps({"theme": theme})}],
            })
        return httpx.Response(200, json={"message": {"content": json.dumps({"theme": theme})}})

    with httpx.Client(base_url="http://localhost", transport=httpx.MockTransport(respond)) as client:
        if theme == "login":
            assert classify(database, "example/product", {"": "No theme", "login": "Login"},
                            "fixture", client, provider=provider) == {"1": "login"}
        else:
            with pytest.raises(ValueError, match="Invalid model prediction"):
                classify(database, "example/product", {"": "No theme", "login": "Login"},
                         "fixture", client, provider=provider)
