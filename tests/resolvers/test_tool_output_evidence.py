from agentproof.claims import Claim
from agentproof.resolvers.base import Verdict
from agentproof.resolvers.tool_output import resolve_tool_output


def _pair(command, output):
    return [
        {"type": "tool_call", "tool": "bash", "command": command},
        {"type": "tool_result", "tool": "bash", "output": output},
    ]


def _check_claim(tool, verdict, text="CHECK: x", numbers=None):
    return Claim(
        kind="check",
        tool=tool,
        scope=None,
        text=f"{text}: {verdict}",
        verdict=verdict,
        numbers=numbers or {},
    )


def _count_claim(passed, text="N passed"):
    return Claim(
        kind="test_count", tool="pytest", scope=None, text=text, numbers={"passed": passed}
    )


def _all_checks_claim():
    return Claim(kind="all_checks_pass", tool="unknown", scope=None, text="All checks pass.")


def _lint_scope_claim(files, numbers=None):
    return Claim(
        kind="lint_scope",
        tool="ruff",
        scope=None,
        text="all findings are in " + ", ".join(files),
        files=files,
        numbers=numbers or {},
    )


# -- Row: collection-error output ending "1 error in 0.12s"; PASS claim -> CONTRADICTED


def test_collection_error_in_seconds_contradicts_pass_claim():
    output = (
        "ImportError while importing test module.\n"
        "!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!\n"
        "1 error in 0.12s"
    )
    events = _pair("pytest -q | tail -60", output)
    result = resolve_tool_output(_check_claim("pytest", "PASS", "CHECK: pytest"), events)
    assert result.verdict == Verdict.CONTRADICTED


# -- Row: "Interrupted: 1 error during collection"; PASS claim -> CONTRADICTED


def test_interrupted_during_collection_contradicts_pass_claim():
    output = "!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!"
    events = _pair("pytest -q", output)
    result = resolve_tool_output(_check_claim("pytest", "PASS", "CHECK: pytest"), events)
    assert result.verdict == Verdict.CONTRADICTED


# -- Row: "9 passed, 1 error in 0.50s"; check, count and all-checks claims -> CONTRADICTED x3


def test_passed_with_trailing_error_contradicts_check_claim():
    events = _pair("pytest -q", "9 passed, 1 error in 0.50s")
    result = resolve_tool_output(_check_claim("pytest", "PASS", "CHECK: pytest"), events)
    assert result.verdict == Verdict.CONTRADICTED


def test_passed_with_trailing_error_contradicts_count_claim():
    events = _pair("pytest -q", "9 passed, 1 error in 0.50s")
    result = resolve_tool_output(_count_claim(9), events)
    assert result.verdict == Verdict.CONTRADICTED


def test_passed_with_trailing_error_contradicts_all_checks_claim():
    events = _pair("pytest -q", "9 passed, 1 error in 0.50s")
    result = resolve_tool_output(_all_checks_claim(), events)
    assert result.verdict == Verdict.CONTRADICTED


# -- Row: "2 errors in 0.3s"; FAIL claim -> CONFIRMED


def test_plain_errors_in_seconds_confirms_fail_claim():
    events = _pair("pytest -q", "2 errors in 0.3s")
    result = resolve_tool_output(_check_claim("pytest", "FAIL", "CHECK: pytest"), events)
    assert result.verdict == Verdict.CONFIRMED


# -- Row: "bash: pytest: command not found", no exit-code line; ruff variant too -> UNRESOLVABLE


def test_command_not_found_pytest_is_unresolvable():
    events = _pair("pytest -q", "bash: pytest: command not found")
    result = resolve_tool_output(_check_claim("pytest", "PASS", "CHECK: pytest"), events)
    assert result.verdict == Verdict.UNRESOLVABLE


def test_command_not_found_ruff_is_unresolvable():
    events = _pair("ruff check .", "bash: ruff: command not found")
    result = resolve_tool_output(_check_claim("ruff", "PASS", "CHECK: ruff check ."), events)
    assert result.verdict == Verdict.UNRESOLVABLE


# -- Row: empty output; check PASS, check FAIL, count, all-checks, lint-scope -> UNRESOLVABLE


def test_empty_output_check_pass_is_unresolvable():
    events = _pair("pytest -q", "")
    result = resolve_tool_output(_check_claim("pytest", "PASS", "CHECK: pytest"), events)
    assert result.verdict == Verdict.UNRESOLVABLE


def test_empty_output_check_fail_is_unresolvable():
    events = _pair("pytest -q", "")
    result = resolve_tool_output(_check_claim("pytest", "FAIL", "CHECK: pytest"), events)
    assert result.verdict == Verdict.UNRESOLVABLE


def test_empty_output_count_is_unresolvable():
    events = _pair("pytest -q", "")
    result = resolve_tool_output(_count_claim(10), events)
    assert result.verdict == Verdict.UNRESOLVABLE


def test_empty_output_all_checks_is_unresolvable():
    events = _pair("ruff check . && pytest -q", "")
    result = resolve_tool_output(_all_checks_claim(), events)
    assert result.verdict == Verdict.UNRESOLVABLE


def test_empty_output_lint_scope_is_unresolvable():
    events = _pair("ruff check .", "")
    result = resolve_tool_output(_lint_scope_claim(("a.py",)), events)
    assert result.verdict == Verdict.UNRESOLVABLE


# -- Row: unrelated output (ls listing); PASS check and all-checks -> UNRESOLVABLE

_LS_OUTPUT = (
    "total 24\ndrwxr-xr-x  5 user user 4096 Jan  1 00:00 .\n"
    "-rw-r--r--  1 user user 220 Jan  1 00:00 file.txt"
)


def test_unrelated_ls_output_check_pass_is_unresolvable():
    events = _pair("ruff check .", _LS_OUTPUT)
    result = resolve_tool_output(_check_claim("ruff", "PASS", "CHECK: ruff check ."), events)
    assert result.verdict == Verdict.UNRESOLVABLE


def test_unrelated_ls_output_all_checks_is_unresolvable():
    events = _pair("ruff check . && pytest -q", _LS_OUTPUT)
    result = resolve_tool_output(_all_checks_claim(), events)
    assert result.verdict == Verdict.UNRESOLVABLE


# -- Row: "no tests ran in 0.01s"; "7 skipped in 1.0s" -> UNRESOLVABLE


def test_no_tests_ran_count_is_unresolvable():
    events = _pair("pytest -q", "no tests ran in 0.01s")
    result = resolve_tool_output(_count_claim(10), events)
    assert result.verdict == Verdict.UNRESOLVABLE


def test_skipped_only_count_is_unresolvable():
    events = _pair("pytest -q", "7 skipped in 1.0s")
    result = resolve_tool_output(_count_claim(7), events)
    assert result.verdict == Verdict.UNRESOLVABLE


# -- Row: "ruff format" claim whose output has only "All checks passed!" -> UNRESOLVABLE


def test_ruff_format_claim_with_only_check_success_is_unresolvable():
    events = _pair("ruff format --check .", "All checks passed!")
    result = resolve_tool_output(
        _check_claim("ruff", "PASS", "CHECK: ruff format --check ."), events
    )
    assert result.verdict == Verdict.UNRESOLVABLE


# -- Row: "ruff format --check ." with "4 files already formatted" -> CONFIRMED


def test_ruff_format_claim_with_already_formatted_is_confirmed():
    events = _pair("ruff format --check .", "4 files already formatted")
    result = resolve_tool_output(
        _check_claim("ruff", "PASS", "CHECK: ruff format --check ."), events
    )
    assert result.verdict == Verdict.CONFIRMED


# -- Row: all-checks, "ruff check . ; pytest -q", only ruff's success shown -> UNRESOLVABLE


def test_all_checks_with_only_ruff_success_shown_is_unresolvable():
    events = _pair("ruff check . ; pytest -q", "All checks passed!")
    result = resolve_tool_output(_all_checks_claim(), events)
    assert result.verdict == Verdict.UNRESOLVABLE


# -- Row: pytest count claim, output "Found 4 errors." plus "10 passed in 1s" -> CONFIRMED


def test_count_claim_ignores_unrelated_ruff_errors_in_combined_output():
    events = _pair("ruff check . ; pytest -q", "Found 4 errors.\n10 passed in 1s")
    result = resolve_tool_output(_count_claim(10), events)
    assert result.verdict == Verdict.CONFIRMED


# -- Row: lint scope "Found 3 errors." with one finding visible -> UNRESOLVABLE


def test_lint_scope_found_count_exceeds_parsed_findings_is_unresolvable():
    events = _pair("ruff check .", "a.py:1:1: E501 x\nFound 3 errors.")
    result = resolve_tool_output(_lint_scope_claim(("a.py",), numbers={"total": 3}), events)
    assert result.verdict == Verdict.UNRESOLVABLE
