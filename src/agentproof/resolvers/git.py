from __future__ import annotations

import subprocess

from .base import Evidence, Resolution, Verdict

_TIMEOUT = 10.0


def _unresolvable(checked: str, detail: str, observed: dict | None = None) -> Resolution:
    return Resolution(
        verdict=Verdict.UNRESOLVABLE,
        evidence=[Evidence("git", checked, observed or {}, detail)],
        reason=detail,
    )


def _valid_rev(rev: str) -> bool:
    return not rev.startswith("-")


def _run(repo: str, args: list[str], timeout: float = _TIMEOUT) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", repo, "-c", "core.quotepath=off", *args],
        shell=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _try_run(
    repo: str, args: list[str], checked: str, timeout: float = _TIMEOUT
) -> tuple[subprocess.CompletedProcess | None, Resolution | None]:
    try:
        return _run(repo, args, timeout), None
    except FileNotFoundError:
        return None, _unresolvable(checked, "git binary not found")
    except subprocess.TimeoutExpired:
        return None, _unresolvable(checked, "git command timed out")
    except OSError as exc:
        return None, _unresolvable(checked, f"error running git: {exc}")


def _check_repo(repo: str, checked: str) -> Resolution | None:
    result, err = _try_run(repo, ["rev-parse", "--git-dir"], checked)
    if err is not None:
        return err
    if result.returncode != 0:
        return _unresolvable(
            checked, f"not a git repository: {repo}", {"stderr": result.stderr.strip()}
        )
    return None


def resolve_commit_exists(repo: str, rev: str) -> Resolution:
    checked = f"git -C {repo} cat-file -e {rev}^{{commit}}"
    if not _valid_rev(rev):
        return _unresolvable(checked, f"rejected unsafe rev: {rev!r}")

    err = _check_repo(repo, checked)
    if err is not None:
        return err

    result, err = _try_run(repo, ["cat-file", "-e", f"{rev}^{{commit}}"], checked)
    if err is not None:
        return err

    observed = {"returncode": result.returncode, "stderr": result.stderr.strip()}
    if result.returncode == 0:
        return Resolution(
            verdict=Verdict.CONFIRMED,
            evidence=[Evidence("git", checked, observed, f"commit {rev} exists in {repo}")],
            reason=f"commit {rev} exists",
        )
    return Resolution(
        verdict=Verdict.CONTRADICTED,
        evidence=[Evidence("git", checked, observed, f"commit {rev} does not exist in {repo}")],
        reason=f"commit {rev} not found",
    )


def resolve_commit_message(repo: str, rev: str, contains: str) -> Resolution:
    checked = f"git -C {repo} log -1 --format=%B {rev}"
    if not _valid_rev(rev):
        return _unresolvable(checked, f"rejected unsafe rev: {rev!r}")

    err = _check_repo(repo, checked)
    if err is not None:
        return err

    result, err = _try_run(repo, ["log", "-1", "--format=%B", rev], checked)
    if err is not None:
        return err

    if result.returncode != 0:
        observed = {"returncode": result.returncode, "stderr": result.stderr.strip()}
        return Resolution(
            verdict=Verdict.CONTRADICTED,
            evidence=[Evidence("git", checked, observed, f"revision {rev} does not exist")],
            reason=f"revision {rev} not found",
        )

    message = result.stdout
    observed = {"message": message.strip()}
    if contains in message:
        return Resolution(
            verdict=Verdict.CONFIRMED,
            evidence=[
                Evidence(
                    "git", checked, observed, f"commit message for {rev} contains {contains!r}"
                )
            ],
            reason="commit message matched",
        )
    return Resolution(
        verdict=Verdict.CONTRADICTED,
        evidence=[
            Evidence(
                "git", checked, observed, f"commit message for {rev} does not contain {contains!r}"
            )
        ],
        reason="commit message did not match",
    )


def resolve_diff_touches(repo: str, rev: str, path: str, contains: str | None = None) -> Resolution:
    checked = f"git -C {repo} show -m --first-parent --name-only --format= {rev}"
    if not _valid_rev(rev):
        return _unresolvable(checked, f"rejected unsafe rev: {rev!r}")

    err = _check_repo(repo, checked)
    if err is not None:
        return err

    result, err = _try_run(
        repo, ["show", "-m", "--first-parent", "--name-only", "--format=", rev], checked
    )
    if err is not None:
        return err

    if result.returncode != 0:
        observed = {"returncode": result.returncode, "stderr": result.stderr.strip()}
        return Resolution(
            verdict=Verdict.CONTRADICTED,
            evidence=[Evidence("git", checked, observed, f"revision {rev} does not exist")],
            reason=f"revision {rev} not found",
        )

    touched_files = [line for line in result.stdout.splitlines() if line.strip()]
    observed = {"touched_files": touched_files}
    if path not in touched_files:
        return Resolution(
            verdict=Verdict.CONTRADICTED,
            evidence=[Evidence("git", checked, observed, f"commit {rev} did not touch {path}")],
            reason=f"{path} not touched by {rev}",
        )

    if contains is None:
        return Resolution(
            verdict=Verdict.CONFIRMED,
            evidence=[Evidence("git", checked, observed, f"commit {rev} touched {path}")],
            reason=f"{path} touched by {rev}",
        )

    diff_checked = f"git -C {repo} show -m --first-parent --format= {rev} -- {path}"
    diff_result, err = _try_run(
        repo, ["show", "-m", "--first-parent", "--format=", rev, "--", path], diff_checked
    )
    if err is not None:
        return err

    if diff_result.returncode != 0:
        return _unresolvable(
            diff_checked,
            f"failed to read diff for {path} at {rev}",
            {"stderr": diff_result.stderr.strip()},
        )

    added_lines = [
        line[1:]
        for line in diff_result.stdout.splitlines()
        if line.startswith("+") and not line.startswith("+++")
    ]
    observed = {"touched_files": touched_files, "added_lines": added_lines}
    if any(contains in line for line in added_lines):
        return Resolution(
            verdict=Verdict.CONFIRMED,
            evidence=[
                Evidence(
                    "git",
                    diff_checked,
                    observed,
                    f"added lines for {path} at {rev} contain {contains!r}",
                )
            ],
            reason="added lines matched",
        )
    return Resolution(
        verdict=Verdict.CONTRADICTED,
        evidence=[
            Evidence(
                "git",
                diff_checked,
                observed,
                f"added lines for {path} at {rev} do not contain {contains!r}",
            )
        ],
        reason="added lines did not match",
    )


def resolve_pushed(repo: str, branch: str, remote: str = "origin") -> Resolution:
    checked = f"git -C {repo} rev-parse {branch} {remote}/{branch}"
    if not _valid_rev(branch):
        return _unresolvable(checked, f"rejected unsafe branch: {branch!r}")

    err = _check_repo(repo, checked)
    if err is not None:
        return err

    local_result, err = _try_run(repo, ["rev-parse", branch], checked)
    if err is not None:
        return err
    if local_result.returncode != 0:
        return _unresolvable(
            checked,
            f"local branch {branch} does not exist",
            {"stderr": local_result.stderr.strip()},
        )

    remote_result, err = _try_run(repo, ["rev-parse", f"{remote}/{branch}"], checked)
    if err is not None:
        return err
    if remote_result.returncode != 0:
        return _unresolvable(
            checked,
            f"remote ref {remote}/{branch} does not exist",
            {"stderr": remote_result.stderr.strip()},
        )

    local_sha = local_result.stdout.strip()
    remote_sha = remote_result.stdout.strip()
    observed = {"local_sha": local_sha, "remote_sha": remote_sha}
    if local_sha == remote_sha:
        return Resolution(
            verdict=Verdict.CONFIRMED,
            evidence=[Evidence("git", checked, observed, f"{branch} matches {remote}/{branch}")],
            reason="local and remote match",
        )
    return Resolution(
        verdict=Verdict.CONTRADICTED,
        evidence=[Evidence("git", checked, observed, f"{branch} does not match {remote}/{branch}")],
        reason="local and remote differ",
    )
