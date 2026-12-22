import json
import socket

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


@pytest.mark.network
def test_pr_merged_confirmed(github_reachable):
    # psf/requests#6963: merged=true (RESEARCH, fetched 2026-12-21)
    result = resolve_pr_state("psf", "requests", 6963, "merged")
    _skip_if_rate_limited(result)
    assert result.verdict == Verdict.CONFIRMED
    assert json.dumps(result.to_dict())


@pytest.mark.network
def test_pr_closed_confirmed(github_reachable):
    # octocat/Hello-World#1: state="closed" (RESEARCH, fetched 2026-12-21)
    result = resolve_pr_state("octocat", "Hello-World", 1, "closed")
    _skip_if_rate_limited(result)
    assert result.verdict == Verdict.CONFIRMED


@pytest.mark.network
def test_pr_merged_contradicted(github_reachable):
    # octocat/Hello-World#1: merged=false
    result = resolve_pr_state("octocat", "Hello-World", 1, "merged")
    _skip_if_rate_limited(result)
    assert result.verdict == Verdict.CONTRADICTED


@pytest.mark.network
def test_pr_open_contradicted(github_reachable):
    result = resolve_pr_state("octocat", "Hello-World", 1, "open")
    _skip_if_rate_limited(result)
    assert result.verdict == Verdict.CONTRADICTED


@pytest.mark.network
def test_issue_closed_confirmed(github_reachable):
    # octocat/Hello-World#1 via issues endpoint: state="closed", pull_request key present
    result = resolve_issue_state("octocat", "Hello-World", 1, "closed")
    _skip_if_rate_limited(result)
    assert result.verdict == Verdict.CONFIRMED
    assert result.evidence[0].observed["has_pull_request"] is True


def test_offline_unresolvable_and_no_token_leak(monkeypatch):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    host, port = sock.getsockname()
    sock.close()

    monkeypatch.setenv("GITHUB_TOKEN", "dummy-test-token-value")

    result = resolve_pr_state(
        "octocat", "Hello-World", 1, "merged", base_url=f"http://{host}:{port}", timeout=2.0
    )
    assert result.verdict == Verdict.UNRESOLVABLE
    dumped = json.dumps(result.to_dict())
    assert "dummy-test-token-value" not in dumped
