from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from .base import Evidence, Resolution, Verdict

_DEFAULT_BASE_URL = "https://api.github.com"
_USER_AGENT = "agentproof-resolver/0.1"
_API_VERSION = "2026-03-10"


def _unresolvable(checked: str, detail: str, observed: dict | None = None) -> Resolution:
    return Resolution(
        verdict=Verdict.UNRESOLVABLE,
        evidence=[Evidence("github", checked, observed or {}, detail)],
        reason=detail,
    )


def _headers() -> dict:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": _API_VERSION,
        "User-Agent": _USER_AGENT,
    }
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


class _ApiResult:
    def __init__(self, status: int, headers, body: bytes) -> None:
        self.status = status
        self.headers = headers
        self.body = body


def _request(url: str, timeout: float) -> tuple[_ApiResult | None, Resolution | None]:
    request = urllib.request.Request(url, headers=_headers())
    try:
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return _ApiResult(response.status, response.headers, response.read()), None
        except urllib.error.HTTPError as exc:
            return _ApiResult(exc.code, exc.headers, exc.read()), None
    except urllib.error.URLError as exc:
        return None, _unresolvable(url, f"network error: {exc.reason}")
    except TimeoutError:
        return None, _unresolvable(url, "request timed out")
    except OSError as exc:
        return None, _unresolvable(url, f"socket error: {exc}")


def _handle_status(url: str, result: _ApiResult) -> Resolution | None:
    if result.status == 404:
        return Resolution(
            verdict=Verdict.CONTRADICTED,
            evidence=[Evidence("github", url, {"status": 404}, "resource not found")],
            reason="resource not found (404)",
        )

    remaining = result.headers.get("x-ratelimit-remaining") if result.headers else None
    if result.status in (401, 403, 429) and remaining == "0":
        return _unresolvable(
            url, "rate limited", {"status": result.status, "x-ratelimit-remaining": remaining}
        )
    if result.status in (401, 403, 429) or result.status >= 500:
        return _unresolvable(url, f"request failed with status {result.status}", {"status": result.status})
    if not (200 <= result.status < 300):
        return _unresolvable(url, f"unexpected status {result.status}", {"status": result.status})
    return None


def resolve_pr_state(
    owner: str,
    repo: str,
    number: int,
    claimed: str,
    *,
    base_url: str = _DEFAULT_BASE_URL,
    timeout: float = 10.0,
) -> Resolution:
    url = f"{base_url}/repos/{owner}/{repo}/pulls/{number}"
    result, err = _request(url, timeout)
    if err is not None:
        return err

    status_resolution = _handle_status(url, result)
    if status_resolution is not None:
        return status_resolution

    try:
        payload = json.loads(result.body.decode("utf-8", errors="replace"))
    except ValueError:
        return _unresolvable(url, "could not parse JSON response")

    state = payload.get("state")
    merged = payload.get("merged")
    observed = {
        "state": state,
        "merged": merged,
        "merged_at": payload.get("merged_at"),
        "merge_commit_sha": payload.get("merge_commit_sha"),
        "html_url": payload.get("html_url"),
    }

    if claimed == "merged":
        matched = merged is True
    elif claimed == "closed":
        matched = state == "closed"
    elif claimed == "open":
        matched = state == "open"
    else:
        return _unresolvable(url, f"unknown claimed state: {claimed!r}", observed)

    verdict = Verdict.CONFIRMED if matched else Verdict.CONTRADICTED
    reason = f"PR #{number} claimed {claimed!r}: {'matched' if matched else 'did not match'}"
    return Resolution(verdict=verdict, evidence=[Evidence("github", url, observed, reason)], reason=reason)


def resolve_issue_state(
    owner: str,
    repo: str,
    number: int,
    claimed: str,
    *,
    base_url: str = _DEFAULT_BASE_URL,
    timeout: float = 10.0,
) -> Resolution:
    url = f"{base_url}/repos/{owner}/{repo}/issues/{number}"
    result, err = _request(url, timeout)
    if err is not None:
        return err

    status_resolution = _handle_status(url, result)
    if status_resolution is not None:
        return status_resolution

    try:
        payload = json.loads(result.body.decode("utf-8", errors="replace"))
    except ValueError:
        return _unresolvable(url, "could not parse JSON response")

    state = payload.get("state")
    observed = {
        "state": state,
        "state_reason": payload.get("state_reason"),
        "closed_at": payload.get("closed_at"),
        "has_pull_request": "pull_request" in payload,
    }

    if claimed not in ("open", "closed"):
        return _unresolvable(url, f"unknown claimed state: {claimed!r}", observed)

    matched = state == claimed
    verdict = Verdict.CONFIRMED if matched else Verdict.CONTRADICTED
    reason = f"issue #{number} claimed {claimed!r}: {'matched' if matched else 'did not match'}"
    return Resolution(verdict=verdict, evidence=[Evidence("github", url, observed, reason)], reason=reason)
