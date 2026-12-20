import importlib
import json

import httpx
import pytest

from research_signal_pipeline.github_http import (
    TokenConfigurationError,
    cli_network_errors,
    github_client,
    http_error_message,
)


@pytest.mark.parametrize("token", [None, "", "fake-token-for-test"])
def test_optional_token_is_sent_only_to_https_github_api(monkeypatch, token):
    if token is None:
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    else:
        monkeypatch.setenv("GITHUB_TOKEN", token)
    with github_client() as configured, httpx.Client(
        auth=configured.auth,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=[]))
    ) as mock:
        for url in ["https://api.github.com/repos/a/b/issues", "https://example.test/", "http://api.github.com/"]:
            response = mock.get(url)
            expected = f"Bearer {token}" if token and url.startswith("https://api.github.com/") else None
            assert response.request.headers.get("Authorization") == expected


def test_redirect_does_not_leak_token(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "fake-token-for-test")

    def handler(request):
        if request.url.host == "api.github.com":
            return httpx.Response(302, headers={"location": "https://example.test/redirect"})
        assert "Authorization" not in request.headers
        return httpx.Response(200)

    with github_client() as configured, httpx.Client(auth=configured.auth, follow_redirects=True,
                                                   transport=httpx.MockTransport(handler)) as client:
        assert client.get("https://api.github.com/repos/a/b/issues").status_code == 200


@pytest.mark.parametrize("token", ["bad\ntoken", "bad token", "非ASCII"])
def test_invalid_token_message_never_contains_secret(monkeypatch, token):
    monkeypatch.setenv("GITHUB_TOKEN", token)
    with pytest.raises(TokenConfigurationError) as error:
        github_client()
    assert token not in str(error.value)


@pytest.mark.parametrize("status, headers, phrase", [
    (403, {}, "access refused"), (403, {"x-ratelimit-remaining": "0"}, "rate limit"),
    (403, {"retry-after": "60"}, "Wait at least 60 seconds"),
    (429, {}, "rate limit"), (401, {}, "authentication failed"),
    (404, {}, "inaccessible"), (503, {}, "service error"),
])
def test_errors_are_actionable_and_redact_response_contents(status, headers, phrase):
    response = httpx.Response(status, headers=headers, text="SECRET_RESPONSE_MARKER")
    message = http_error_message(response)
    assert phrase in message
    assert "SECRET_RESPONSE_MARKER" not in message


def test_network_error_is_concise_and_redacted(capsys):
    with pytest.raises(SystemExit) as error, cli_network_errors():
        raise httpx.ConnectError("SECRET_PROXY_MARKER")
    assert error.value.code == 2
    text = capsys.readouterr().err
    assert "Check DNS" in text
    assert "SECRET_PROXY_MARKER" not in text


@pytest.mark.parametrize("module", ["extract", "window", "run"])
def test_all_network_clis_handle_403_without_traceback(tmp_path, monkeypatch, capsys, module):
    target = importlib.import_module(f"research_signal_pipeline.{module}")
    monkeypatch.chdir(tmp_path)
    args = [module, "--repository", "owner/repo"]
    if module == "window":
        args += ["--start", "2026-01-01T00:00:00Z", "--end", "2026-01-02T00:00:00Z"]
    monkeypatch.setattr("sys.argv", args)
    monkeypatch.setattr(target, "github_client", lambda: httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(403, text="SECRET_MARKER")
    )))
    with pytest.raises(SystemExit) as error:
        target.main()
    assert error.value.code == 2
    stderr = capsys.readouterr().err
    assert "access refused" in stderr and "Traceback" not in stderr and "SECRET_MARKER" not in stderr
    assert not list(tmp_path.rglob("*.duckdb"))
    assert not list(tmp_path.rglob("manifest.json"))
    if module == "run":
        log, = list((tmp_path / "data/processed/runs").glob("*.json"))
        metadata = json.loads(log.read_text())
        assert metadata["stage"] == "extract" and metadata["status"] == "failed"
        assert metadata["database_committed"] is False
