"""Shared optional authentication and concise, redacted CLI network diagnostics."""

import os
import sys
from contextlib import contextmanager
from datetime import UTC, datetime

import httpx


class TokenConfigurationError(ValueError):
    pass


class GitHubAuth(httpx.Auth):
    def __init__(self, token: str):
        self.token = token

    def auth_flow(self, request):
        if request.url.scheme == "https" and request.url.host == "api.github.com":
            request.headers["Authorization"] = f"Bearer {self.token}"
        yield request


def github_client() -> httpx.Client:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token and (not token.isascii() or any(character.isspace() for character in token)):
        raise TokenConfigurationError("GITHUB_TOKEN must be a single ASCII token; check or unset it.")
    return httpx.Client(headers={"Accept": "application/vnd.github+json",
                                 "User-Agent": "research-signal-pipeline"},
                        auth=GitHubAuth(token) if token else None,
                        timeout=30, follow_redirects=True)


def http_error_message(response: httpx.Response) -> str:
    status = response.status_code
    if status == 429 or (status == 403 and (
        response.headers.get("x-ratelimit-remaining") == "0" or "retry-after" in response.headers
    )):
        message = f"GitHub rate limit reached (HTTP {status}). Stop requests and retry later."
        retry = response.headers.get("retry-after", "")
        reset = response.headers.get("x-ratelimit-reset", "")
        if retry.isascii() and retry.isdigit() and len(retry) <= 10:
            message += f" Wait at least {int(retry)} seconds."
        elif reset.isascii() and reset.isdigit() and len(reset) <= 12:
            try:
                time = datetime.fromtimestamp(int(reset), UTC).isoformat()
                message += f" Primary limit reset: {time}."
            except (ValueError, OverflowError, OSError):
                pass
        return message + " Optional GITHUB_TOKEN authentication may provide a larger primary quota."
    if status == 401:
        return "GitHub authentication failed (HTTP 401). Check or unset GITHUB_TOKEN and retry."
    if status == 403:
        return ("GitHub access refused (HTTP 403). Check network/proxy policy and repository/token "
                "access. Rate limiting is also possible, but this response does not confirm it.")
    if status == 404:
        return "GitHub repository not found or inaccessible (HTTP 404). Check owner/name and access."
    if status >= 500:
        return f"GitHub service error (HTTP {status}). Retry later; do not treat this run as complete."
    return f"GitHub request failed (HTTP {status}). Check repository access and try again."


@contextmanager
def cli_network_errors():
    try:
        yield
    except httpx.HTTPStatusError as error:
        print(http_error_message(error.response), file=sys.stderr)
        raise SystemExit(2) from None
    except httpx.RequestError:
        print("GitHub network request failed. Check DNS, connection, proxy/firewall and timeout; "
              "then retry. This run did not complete.", file=sys.stderr)
        raise SystemExit(2) from None
    except TokenConfigurationError as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(2) from None
