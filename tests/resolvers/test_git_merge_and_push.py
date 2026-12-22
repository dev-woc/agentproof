import subprocess
from pathlib import Path

import pytest

from agentproof.resolvers.base import Verdict
from agentproof.resolvers.git import resolve_diff_touches, resolve_pushed


def _git(path, *args):
    return subprocess.run(
        ["git", "-C", path, "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        check=True,
        capture_output=True,
        text=True,
    )


def _default_branch(path):
    return _git(path, "symbolic-ref", "--short", "HEAD").stdout.strip()


@pytest.fixture
def merge_repo(tmp_path):
    path = str(tmp_path)
    _git(path, "init")
    default_branch = _default_branch(path)
    (tmp_path / "hello.txt").write_text("hello world\n")
    _git(path, "add", "hello.txt")
    _git(path, "commit", "-m", "base commit")

    _git(path, "checkout", "-b", "feature")
    (tmp_path / "feat.txt").write_text("feature line\n")
    _git(path, "add", "feat.txt")
    _git(path, "commit", "-m", "add feature")

    _git(path, "checkout", default_branch)
    _git(path, "merge", "--no-ff", "feature", "-m", "merge feature")
    merge_sha = _git(path, "rev-parse", "HEAD").stdout.strip()
    return path, merge_sha


def test_merge_commit_confirmed_for_merged_branch_file(merge_repo):
    path, merge_sha = merge_repo
    result = resolve_diff_touches(path, merge_sha, "feat.txt", contains="feature line")
    assert result.verdict == Verdict.CONFIRMED


def test_merge_commit_contradicted_for_untouched_file(merge_repo):
    path, merge_sha = merge_repo
    result = resolve_diff_touches(path, merge_sha, "hello.txt")
    assert result.verdict == Verdict.CONTRADICTED


@pytest.fixture
def pushed_repo(tmp_path):
    local_path = tmp_path / "local"
    local_path.mkdir()
    local = str(local_path)
    _git(local, "init")
    default_branch = _default_branch(local)
    (local_path / "hello.txt").write_text("hello world\n")
    _git(local, "add", "hello.txt")
    _git(local, "commit", "-m", "base commit")

    bare_path = tmp_path / "remote.git"
    _git(str(tmp_path), "init", "--bare", str(bare_path))

    _git(local, "remote", "add", "origin", str(bare_path))
    _git(local, "push", "origin", default_branch)
    _git(local, "fetch", "origin")

    return local, default_branch


def test_pushed_confirmed_after_push(pushed_repo):
    local, branch = pushed_repo
    result = resolve_pushed(local, branch)
    assert result.verdict == Verdict.CONFIRMED


def test_pushed_contradicted_after_local_commit_diverges(pushed_repo):
    local, branch = pushed_repo
    (Path(local) / "more.txt").write_text("more\n")
    _git(local, "add", "more.txt")
    _git(local, "commit", "-m", "second commit")

    result = resolve_pushed(local, branch)
    assert result.verdict == Verdict.CONTRADICTED
