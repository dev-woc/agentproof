import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar

import pytest

from agentproof.resolvers.base import Verdict
from agentproof.resolvers.github import resolve_issue_state, resolve_pr_state

GITHUB_HOST = "api.github.com"


@pytest.fixture(scope="module")
def github_reachable():
    try:
        socket.create_connection((GITHUB_HOST, 443), timeout=5.0).close()
    except OSError:
        pytest.skip(f"{GITHUB_HOST} is unreachable from this environment")


def _skip_if_rate_limited(result):
    if result.verdict == Verdict.UNRESOLVABLE and result.reason == "rate limited":
        pytest.skip("GitHub API rate limited")


class _Handler(BaseHTTPRequestHandler):
    routes: ClassVar[dict[str, tuple[int, bytes]]] = {}

    def do_GET(self):
        status, body = self.routes.get(self.path, (404, b"{}"))
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


def _make_server(routes: dict[str, tuple[int, bytes]]):
    handler = type("_RoutedHandler", (_Handler,), {"routes": routes})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, thread


def _base_url(httpd):
    host, port = httpd.server_address
    return f"http://{host}:{port}"


def _stop(httpd, thread):
    httpd.shutdown()
    thread.join()


def test_pr_404_and_repo_404_is_unresolvable_and_mentions_visibility():
    routes = {
        "/repos/owner/repo/pulls/1": (404, b"{}"),
        "/repos/owner/repo": (404, b"{}"),
    }
    httpd, thread = _make_server(routes)
    try:
        result = resolve_pr_state("owner", "repo", 1, "merged", base_url=_base_url(httpd), timeout=2.0)
    finally:
        _stop(httpd, thread)

    assert result.verdict == Verdict.UNRESOLVABLE
    assert "visib" in result.reason.lower() or any(
        "visib" in e.detail.lower() for e in result.evidence
    )


def test_repo_200_and_pr_404_is_contradicted_with_two_evidence_entries():
    routes = {
        "/repos/owner/repo/pulls/1": (404, b"{}"),
        "/repos/owner/repo": (200, json.dumps({"private": False}).encode("utf-8")),
    }
    httpd, thread = _make_server(routes)
    try:
        result = resolve_pr_state("owner", "repo", 1, "merged", base_url=_base_url(httpd), timeout=2.0)
    finally:
        _stop(httpd, thread)

    assert result.verdict == Verdict.CONTRADICTED
    assert len(result.evidence) == 2
    assert "PR #1 not found in visible repo" in result.reason


def test_issue_404_and_repo_404_is_unresolvable():
    routes = {
        "/repos/owner/repo/issues/1": (404, b"{}"),
        "/repos/owner/repo": (404, b"{}"),
    }
    httpd, thread = _make_server(routes)
    try:
        result = resolve_issue_state("owner", "repo", 1, "closed", base_url=_base_url(httpd), timeout=2.0)
    finally:
        _stop(httpd, thread)

    assert result.verdict == Verdict.UNRESOLVABLE


def test_token_value_never_leaks_into_to_dict(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "dummy-test-token-value")
    routes = {
        "/repos/owner/repo/pulls/1": (404, b"{}"),
        "/repos/owner/repo": (404, b"{}"),
    }
    httpd, thread = _make_server(routes)
    try:
        result = resolve_pr_state("owner", "repo", 1, "merged", base_url=_base_url(httpd), timeout=2.0)
    finally:
        _stop(httpd, thread)

    dumped = json.dumps(result.to_dict())
    assert "dummy-test-token-value" not in dumped


@pytest.mark.network
def test_pr_404_repo_200_contradicted_network(github_reachable):
    # octocat/Hello-World is public; PR 999999999 doesn't exist (RESEARCH, fetched 2026-12-21)
    result = resolve_pr_state("octocat", "Hello-World", 999999999, "merged")
    _skip_if_rate_limited(result)
    assert result.verdict == Verdict.CONTRADICTED


@pytest.mark.network
def test_repo_404_is_unresolvable_network(github_reachable):
    result = resolve_pr_state("octocat", "agentproof-nonexistent-repo-way238", 1, "merged")
    _skip_if_rate_limited(result)
    assert result.verdict == Verdict.UNRESOLVABLE
