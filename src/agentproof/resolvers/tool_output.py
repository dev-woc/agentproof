from __future__ import annotations

import re

from ..claims import Claim
from .base import Evidence, Resolution, Verdict

_EXIT_CODE_RE = re.compile(r"Exit code (\d+)")
_FOUND_ERRORS_RE = re.compile(r"Found (\d+) errors?")
_REFORMAT_RE = re.compile(r"(\d+) files? would be reformatted")
_ALREADY_FORMATTED_RE = re.compile(r"(\d+) files? already formatted")
_ALL_CHECKS_PASSED_RE = re.compile(r"All checks passed!")
_PASSED_RE = re.compile(r"(\d+) passed")
_PYTEST_FAILED_RE = re.compile(r"(\d+)\s+(?:subtests )?failed\b")
_PYTEST_ERROR_RE = re.compile(r"(\d+)\s+errors?\s+(?:in\s+[\d.]+s\b|during collection\b)")
_RUFF_SUBCOMMAND_RE = re.compile(r"ruff\s+(format|check|lint)\b", re.IGNORECASE)
_CHECKER_PYTEST_RE = re.compile(r"\bpytest\b", re.IGNORECASE)
_FINDING_FILE_RE = re.compile(r"^\s*(?:-->\s*)?([\w./-]+\.py):\d+:\d+(?::|\s|$)", re.MULTILINE)


def _unresolvable(claim: Claim, detail: str) -> Resolution:
    return Resolution(
        verdict=Verdict.UNRESOLVABLE,
        evidence=[Evidence("tool_output", claim.text, {}, detail)],
        reason=detail,
    )


def _confirmed(claim: Claim, command: str, output: str, detail: str) -> Resolution:
    return Resolution(
        verdict=Verdict.CONFIRMED,
        evidence=[
            Evidence("tool_output", claim.text, {"command": command, "output": output}, detail)
        ],
        reason=detail,
    )


def _contradicted(claim: Claim, command: str, output: str, detail: str) -> Resolution:
    return Resolution(
        verdict=Verdict.CONTRADICTED,
        evidence=[
            Evidence("tool_output", claim.text, {"command": command, "output": output}, detail)
        ],
        reason=detail,
    )


_PIPE_TAIL_HEAD_RE = re.compile(r"\|\s*(tail|head)\b([^|;&\n]*)")
_FLAG_C_RE = re.compile(r"(?:^|\s)-c\b")
_FLAG_PLUS_RE = re.compile(r"-n\s*\+\d+|(?:^|\s)\+\d+\b")
_FLAG_N_EQ_RE = re.compile(r"--lines=(\d+)")
_FLAG_N_SPACE_RE = re.compile(r"-n\s*(\d+)\b")
_FLAG_BARE_N_RE = re.compile(r"(?:^|\s)-(\d+)\b")


def _is_truncated(command: str, output: str) -> bool:
    if "[...]" in output:
        return True

    ns: list[int] = []
    for _tool, rest in _PIPE_TAIL_HEAD_RE.findall(command):
        if _FLAG_C_RE.search(rest) or _FLAG_PLUS_RE.search(rest):
            return True
        m = (
            _FLAG_N_EQ_RE.search(rest)
            or _FLAG_N_SPACE_RE.search(rest)
            or _FLAG_BARE_N_RE.search(rest)
        )
        ns.append(int(m.group(1)) if m else 10)

    if not ns:
        return False

    return len(output.splitlines()) >= min(ns)


def _pytest_failure_signal(output: str) -> str | None:
    """Pytest-specific failure evidence: nonzero N failed/subtests failed, or N error(s).

    Errors are only recognized in pytest's own summary shapes (`N error(s) in Xs`,
    `Interrupted: N error(s) during collection`) so ruff's unrelated "Found N errors."
    (no trailing "in Xs"/"during collection") never counts as a pytest failure.
    """
    m = _PYTEST_FAILED_RE.search(output)
    if m and int(m.group(1)) > 0:
        return f"{m.group(1)} failed"
    m = _PYTEST_ERROR_RE.search(output)
    if m and int(m.group(1)) > 0:
        return f"{m.group(1)} error(s)"
    return None


def _failure_signal(output: str) -> str | None:
    m = _EXIT_CODE_RE.search(output)
    if m and int(m.group(1)) != 0:
        return f"exit code {m.group(1)}"
    m = _FOUND_ERRORS_RE.search(output)
    if m:
        return f"Found {m.group(1)} errors"
    m = _REFORMAT_RE.search(output)
    if m:
        return f"{m.group(1)} files would be reformatted"
    pytest_failure = _pytest_failure_signal(output)
    if pytest_failure:
        return pytest_failure
    return None


def _tool_pairs(events: list[dict]) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    pending_cmd: str | None = None
    for event in events:
        kind = event.get("type")
        if kind == "tool_call":
            pending_cmd = event.get("command", "")
        elif kind == "tool_result" and pending_cmd is not None:
            pairs.append((pending_cmd, event.get("output", "")))
            pending_cmd = None
    return pairs


def _ruff_scope(text: str) -> str | None:
    m = re.search(r"ruff\s+(?:check|format)\b(.*)", text, re.IGNORECASE)
    if m is None:
        return None
    tokens = [t for t in m.group(1).split() if t and not t.startswith("-")]
    return tokens[0] if tokens else None


def _ruff_subcommand_from_text(text: str) -> str | None:
    m = _RUFF_SUBCOMMAND_RE.search(text)
    return m.group(1).lower() if m else None


def _pytest_filter(text: str) -> str | None:
    m = re.search(r'-m\s+"([^"]+)"', text)
    if m:
        return m.group(1).strip()
    m = re.search(r"-m\s+(\S+)", text)
    if m:
        return m.group(1).strip()
    return None


def _match_ruff(claim: Claim, pairs: list[tuple[str, str]]) -> tuple[str, str] | None:
    candidates = [(c, o) for c, o in pairs if "ruff" in c.lower()]
    if claim.scope is not None:
        candidates = [(c, o) for c, o in candidates if _ruff_scope(c) == claim.scope]
    return candidates[-1] if candidates else None


def _match_pytest(claim: Claim, pairs: list[tuple[str, str]]) -> tuple[str, str] | None:
    candidates = [(c, o) for c, o in pairs if "pytest" in c.lower()]
    if claim.scope is not None:
        wanted = _pytest_filter(claim.scope)
        candidates = [(c, o) for c, o in candidates if _pytest_filter(c) == wanted]
    return candidates[-1] if candidates else None


def _ruff_finding_files(output: str) -> set[str]:
    return set(_FINDING_FILE_RE.findall(output))


def _success_evidence(tool: str, ruff_subcommand: str | None, output: str) -> str | None:
    """Positive evidence that `tool` (and, for ruff, `ruff_subcommand`) actually succeeded."""
    if tool == "pytest":
        m = _PASSED_RE.search(output)
        if m and int(m.group(1)) > 0:
            return f"{m.group(1)} passed"
        return None

    if tool == "ruff":
        if ruff_subcommand in ("check", "lint"):
            return "All checks passed!" if _ALL_CHECKS_PASSED_RE.search(output) else None
        if ruff_subcommand == "format":
            m = _ALREADY_FORMATTED_RE.search(output)
            return f"{m.group(1)} files already formatted" if m and int(m.group(1)) > 0 else None
        if _ALL_CHECKS_PASSED_RE.search(output):
            return "All checks passed!"
        m = _ALREADY_FORMATTED_RE.search(output)
        if m and int(m.group(1)) > 0:
            return f"{m.group(1)} files already formatted"
        return None

    return None


def _checkers_in_command(command: str) -> list[tuple[str, str | None]]:
    checkers: list[tuple[str, str | None]] = []
    for m in _RUFF_SUBCOMMAND_RE.finditer(command):
        checkers.append(("ruff", m.group(1).lower()))
    if _CHECKER_PYTEST_RE.search(command):
        checkers.append(("pytest", None))
    return checkers


def _resolve_check(claim: Claim, events: list[dict]) -> Resolution:
    pairs = _tool_pairs(events)
    if claim.tool == "ruff":
        match = _match_ruff(claim, pairs)
    elif claim.tool == "pytest":
        match = _match_pytest(claim, pairs)
    else:
        return _unresolvable(claim, f"unrecognized tool {claim.tool!r} for this claim")

    if match is None:
        return _unresolvable(claim, "no matching tool output found for this claim's tool/scope")

    command, output = match
    signal = _failure_signal(output)
    truncated = _is_truncated(command, output)
    ruff_subcommand = _ruff_subcommand_from_text(claim.text) if claim.tool == "ruff" else None
    evidence = _success_evidence(claim.tool, ruff_subcommand, output)

    count_mismatch: str | None = None
    if "passed" in claim.numbers:
        m = _PASSED_RE.search(output)
        if m and int(m.group(1)) != claim.numbers["passed"]:
            count_mismatch = (
                f"claimed {claim.numbers['passed']} passed, output shows {m.group(1)} passed"
            )

    if claim.verdict == "FAIL":
        if signal:
            return _confirmed(
                claim, command, output, f"claimed FAIL, output confirms failure ({signal})"
            )
        if truncated:
            return _unresolvable(claim, "output truncated, cannot confirm claimed failure")
        if evidence:
            return _contradicted(
                claim, command, output, f"claimed FAIL but output shows success ({evidence})"
            )
        return _unresolvable(
            claim, "claimed FAIL but output shows neither failure nor success evidence"
        )

    if signal:
        return _contradicted(claim, command, output, f"claimed PASS but output shows {signal}")
    if count_mismatch:
        return _contradicted(claim, command, output, count_mismatch)
    if truncated:
        return _unresolvable(claim, "output truncated, cannot confirm claimed pass")
    if not evidence:
        return _unresolvable(
            claim, "no success evidence found in output, cannot confirm claimed pass"
        )
    return _confirmed(
        claim,
        command,
        output,
        f"output shows success evidence ({evidence}), claimed PASS confirmed",
    )


def _resolve_count(claim: Claim, events: list[dict]) -> Resolution:
    pairs = _tool_pairs(events)
    match = _match_pytest(claim, pairs)
    if match is None:
        return _unresolvable(claim, "no matching pytest output found for this claim's scope")

    command, output = match
    truncated = _is_truncated(command, output)

    pytest_failure = _pytest_failure_signal(output)
    if pytest_failure:
        return _contradicted(claim, command, output, f"output shows {pytest_failure}")

    passed_m = _PASSED_RE.search(output)
    if passed_m is None or int(passed_m.group(1)) == 0:
        return _unresolvable(claim, "no pass count found in matched output")

    actual = int(passed_m.group(1))
    expected = claim.numbers.get("passed")
    if expected is not None and actual != expected:
        return _contradicted(
            claim, command, output, f"claimed {expected} passed, output shows {actual} passed"
        )
    if truncated:
        return _unresolvable(claim, "output truncated, cannot confirm claimed count")
    return _confirmed(claim, command, output, f"output shows {actual} passed, matching the claim")


def _resolve_all_checks(claim: Claim, events: list[dict]) -> Resolution:
    pairs = _tool_pairs(events)
    if not pairs:
        return _unresolvable(claim, "no tool output found")

    combined = "\n".join(output for _command, output in pairs)
    signal = _failure_signal(combined)
    if signal:
        return _contradicted(
            claim, "", combined, f"claimed all checks pass but output shows {signal}"
        )
    if any(_is_truncated(command, output) for command, output in pairs):
        return _unresolvable(claim, "output truncated, cannot confirm all checks pass")

    found_checker = False
    missing: list[str] = []
    for command, output in pairs:
        for tool, subcommand in _checkers_in_command(command):
            found_checker = True
            if _success_evidence(tool, subcommand, output) is None:
                missing.append(f"{tool} {subcommand}".strip())

    if not found_checker:
        return _unresolvable(claim, "no recognized checker command found in tool output")
    if missing:
        return _unresolvable(claim, f"no success evidence for checker(s): {', '.join(missing)}")
    return _confirmed(
        claim, "", combined, "success evidence found for every checker invoked, claim confirmed"
    )


def _resolve_lint_scope(claim: Claim, events: list[dict]) -> Resolution:
    pairs = _tool_pairs(events)
    match = _match_ruff(claim, pairs)
    if match is None:
        return _unresolvable(claim, "no matching ruff output found for this claim's scope")

    command, output = match
    found_files = _ruff_finding_files(output)
    found_basenames = {f.rsplit("/", 1)[-1] for f in found_files}
    claimed_basenames = {f.rsplit("/", 1)[-1] for f in claim.files}
    leftover = sorted(found_basenames - claimed_basenames)

    total_m = _FOUND_ERRORS_RE.search(output)
    expected_total = claim.numbers.get("total")
    count_mismatch = (
        expected_total is not None
        and total_m is not None
        and int(total_m.group(1)) != expected_total
    )

    if leftover:
        return _contradicted(
            claim,
            command,
            output,
            f"finding(s) in {leftover} not covered by claimed files {sorted(claimed_basenames)}",
        )
    if count_mismatch:
        return _contradicted(
            claim,
            command,
            output,
            f"claimed total {expected_total} errors, output shows {total_m.group(1)}",
        )
    if _is_truncated(command, output):
        return _unresolvable(claim, "output truncated, cannot confirm complete finding set")
    if total_m is None:
        return _unresolvable(claim, "no 'Found N error(s)' summary line found in output")
    total = int(total_m.group(1))
    if not found_files:
        return _unresolvable(claim, "no parsed findings in output to support the claimed total")
    if len(found_files) < total:
        return _unresolvable(
            claim,
            f"output claims {total} total error(s) but only {len(found_files)} finding(s) "
            "were parsed from it",
        )
    return _confirmed(
        claim, command, output, "no finding outside the claimed files, claim confirmed"
    )


def resolve_tool_output(claim: Claim, events: list[dict]) -> Resolution:
    if claim.kind == "check":
        return _resolve_check(claim, events)
    if claim.kind in ("test_count", "all_tests_pass"):
        return _resolve_count(claim, events)
    if claim.kind == "all_checks_pass":
        return _resolve_all_checks(claim, events)
    if claim.kind == "lint_scope":
        return _resolve_lint_scope(claim, events)
    return _unresolvable(claim, f"unsupported claim kind: {claim.kind}")
