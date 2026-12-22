import json
import subprocess

import pytest

from agentproof.resolvers.base import Verdict
from agentproof.resolvers.git import (
    resolve_commit_exists,
    resolve_commit_message,
    resolve_diff_touches,
    resolve_pushed,
)

ABSENT_SHA = "0123456789abcdef0123456789abcdef01234567"


def _git(path, *args):
    return subprocess.run(
        ["git", "-C", path, "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        check=True,
        capture_output=True,
        text=True,
    )


@pytest.fixture
def repo(tmp_path):
    path = str(tmp_path)
    _git(path, "init")
    (tmp_path / "hello.txt").write_text("hello world\n")
    _git(path, "add", "hello.txt")
    _git(path, "commit", "-m", "add hello file")
    sha = _git(path, "rev-parse", "HEAD").stdout.strip()
    return path, sha


def test_commit_exists_confirmed(repo):
    path, sha = repo
    result = resolve_commit_exists(path, sha)
    assert result.verdict == Verdict.CONFIRMED
    assert result.evidence
    assert json.dumps(result.to_dict())


def test_commit_exists_contradicted(repo):
    path, _ = repo
    result = resolve_commit_exists(path, ABSENT_SHA)
    assert result.verdict == Verdict.CONTRADICTED
    assert result.evidence


def test_commit_exists_unresolvable_not_a_repo(tmp_path):
    result = resolve_commit_exists(str(tmp_path), "HEAD")
    assert result.verdict == Verdict.UNRESOLVABLE
    assert result.evidence


def test_commit_message_confirmed(repo):
    path, sha = repo
    result = resolve_commit_message(path, sha, "add hello file")
    assert result.verdict == Verdict.CONFIRMED


def test_commit_message_contradicted(repo):
    path, sha = repo
    result = resolve_commit_message(path, sha, "totally different message")
    assert result.verdict == Verdict.CONTRADICTED


def test_diff_touches_confirmed_with_contains(repo):
    path, sha = repo
    result = resolve_diff_touches(path, sha, "hello.txt", contains="hello world")
    assert result.verdict == Verdict.CONFIRMED
    assert result.evidence


def test_diff_touches_contradicted_wrong_path(repo):
    path, sha = repo
    result = resolve_diff_touches(path, sha, "nonexistent.txt")
    assert result.verdict == Verdict.CONTRADICTED


def test_diff_touches_contradicted_absent_commit(repo):
    path, _ = repo
    result = resolve_diff_touches(path, ABSENT_SHA, "hello.txt")
    assert result.verdict == Verdict.CONTRADICTED


def test_pushed_unresolvable_missing_remote(repo):
    path, _ = repo
    result = resolve_pushed(path, "master", remote="origin")
    assert result.verdict == Verdict.UNRESOLVABLE


def test_rejects_unsafe_rev(repo):
    path, _ = repo
    result = resolve_commit_exists(path, "--help")
    assert result.verdict == Verdict.UNRESOLVABLE
