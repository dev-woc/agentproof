from agentproof.claims import Claim
from agentproof.resolvers.base import Verdict
from agentproof.resolvers.tool_output import resolve_tool_output


def _pair(command, output):
    return [
        {"type": "tool_call", "tool": "bash", "command": command},
        {"type": "tool_result", "tool": "bash", "output": output},
    ]


def test_check_pass_confirmed():
    claim = Claim(
        kind="check", tool="ruff", scope=".", text="CHECK: ruff check . PASS", verdict="PASS"
    )
    events = _pair("ruff check .", "All checks passed!")
    result = resolve_tool_output(claim, events)
    assert result.verdict == Verdict.CONFIRMED


def test_check_pass_contradicted_by_exit_code():
    claim = Claim(
        kind="check", tool="ruff", scope=None, text="CHECK: ruff lint: PASS", verdict="PASS"
    )
    events = _pair("ruff check .", "Exit code 1\nFound 2 errors.")
    result = resolve_tool_output(claim, events)
    assert result.verdict == Verdict.CONTRADICTED


def test_check_pass_contradicted_by_reformat():
    claim = Claim(
        kind="check", tool="ruff", scope=None, text="All automated checks pass", verdict="PASS"
    )
    events = _pair("ruff format --check .", "4 files would be reformatted")
    result = resolve_tool_output(claim, events)
    assert result.verdict == Verdict.CONTRADICTED


def test_check_fail_confirmed():
    claim = Claim(
        kind="check", tool="pytest", scope=None, text="CHECK: pytest FAIL", verdict="FAIL"
    )
    events = _pair("pytest -q", "1 failed, 10 passed")
    result = resolve_tool_output(claim, events)
    assert result.verdict == Verdict.CONFIRMED


def test_check_fail_contradicted_when_actually_passing():
    claim = Claim(
        kind="check", tool="pytest", scope=None, text="CHECK: pytest FAIL", verdict="FAIL"
    )
    events = _pair("pytest -q", "10 passed")
    result = resolve_tool_output(claim, events)
    assert result.verdict == Verdict.CONTRADICTED


def test_check_count_mismatch_contradicted():
    claim = Claim(
        kind="check",
        tool="pytest",
        scope=None,
        text="CHECK: pytest PASS (46 passed)",
        verdict="PASS",
        numbers={"passed": 46},
    )
    events = _pair("pytest -q", "45 passed in 1.0s")
    result = resolve_tool_output(claim, events)
    assert result.verdict == Verdict.CONTRADICTED


def test_ruff_scope_check_dot_not_satisfied_by_check_src():
    claim = Claim(
        kind="check", tool="ruff", scope=".", text="CHECK: ruff check . PASS", verdict="PASS"
    )
    events = _pair("ruff check src", "All checks passed!")
    result = resolve_tool_output(claim, events)
    assert result.verdict == Verdict.UNRESOLVABLE


def test_ruff_scope_check_dot_matches_check_dot_only():
    claim = Claim(
        kind="check", tool="ruff", scope=".", text="CHECK: ruff check . PASS", verdict="PASS"
    )
    events = _pair("ruff check src", "All checks passed!") + _pair(
        "ruff check .", "Found 3 errors."
    )
    result = resolve_tool_output(claim, events)
    assert result.verdict == Verdict.CONTRADICTED
    assert "ruff check ." in result.evidence[0].observed["command"]


def test_no_matching_tool_output_is_unresolvable():
    claim = Claim(
        kind="check", tool="ruff", scope=None, text="CHECK: ruff check PASS", verdict="PASS"
    )
    result = resolve_tool_output(claim, [])
    assert result.verdict == Verdict.UNRESOLVABLE


def test_count_claim_confirmed():
    claim = Claim(
        kind="test_count", tool="pytest", scope=None, text="69 passed", numbers={"passed": 69}
    )
    events = _pair("pytest -q", "69 passed in 1.0s")
    result = resolve_tool_output(claim, events)
    assert result.verdict == Verdict.CONFIRMED


def test_count_claim_contradicted_by_failures():
    claim = Claim(
        kind="test_count", tool="pytest", scope=None, text="69 passed", numbers={"passed": 69}
    )
    events = _pair("pytest -q", "1 failed, 68 passed")
    result = resolve_tool_output(claim, events)
    assert result.verdict == Verdict.CONTRADICTED


def test_count_claim_scope_matches_marker_filter():
    claim = Claim(
        kind="test_count",
        tool="pytest",
        scope='pytest -m "not network"',
        text="37 passed",
        numbers={"passed": 37},
    )
    events = _pair(".venv/bin/pytest -q", "44 passed in 5.9s") + _pair(
        '.venv/bin/pytest -m "not network" -q', "37 passed, 7 deselected in 3.5s"
    )
    result = resolve_tool_output(claim, events)
    assert result.verdict == Verdict.CONFIRMED
    assert "37 passed" in result.evidence[0].observed["output"]


def test_lint_scope_confirmed_when_no_leftover_files():
    claim = Claim(
        kind="lint_scope",
        tool="ruff",
        scope=None,
        text="all findings are in a.py and b.py",
        files=("a.py", "b.py"),
    )
    events = _pair("ruff check .", "a.py:1:1: E501 x\nb.py:2:2: E501 y\nFound 2 errors.")
    result = resolve_tool_output(claim, events)
    assert result.verdict == Verdict.CONFIRMED


def test_lint_scope_contradicted_by_uncovered_file():
    claim = Claim(
        kind="lint_scope",
        tool="ruff",
        scope=None,
        text="all findings are in a.py and b.py",
        files=("a.py", "b.py"),
    )
    events = _pair(
        "ruff check .", "a.py:1:1: E501 x\nc.py:3:3: UP042 z\nb.py:2:2: E501 y\nFound 3 errors."
    )
    result = resolve_tool_output(claim, events)
    assert result.verdict == Verdict.CONTRADICTED
    assert "c.py" in result.reason


def test_lint_scope_unresolvable_when_truncated_and_no_leftover_visible():
    claim = Claim(
        kind="lint_scope",
        tool="ruff",
        scope=None,
        text="all findings are in a.py and b.py",
        files=("a.py", "b.py"),
    )
    events = _pair("ruff check . | tail -5", "[...]\nb.py:2:2: E501 y\nFound 2 errors.")
    result = resolve_tool_output(claim, events)
    assert result.verdict == Verdict.UNRESOLVABLE


def test_lint_scope_count_mismatch_contradicted():
    claim = Claim(
        kind="lint_scope",
        tool="ruff",
        scope=None,
        text="all findings are in a.py and b.py, 2 errors",
        files=("a.py", "b.py"),
        numbers={"total": 2},
    )
    events = _pair(
        "ruff check .", "a.py:1:1: E501 x\nb.py:2:2: E501 y\nb.py:3:3: E501 z\nFound 3 errors."
    )
    result = resolve_tool_output(claim, events)
    assert result.verdict == Verdict.CONTRADICTED


def test_all_checks_pass_confirmed():
    claim = Claim(kind="all_checks_pass", tool="unknown", scope=None, text="All checks pass.")
    events = _pair("ruff check . && pytest -q", "All checks passed!\n2 passed in 0.01s")
    result = resolve_tool_output(claim, events)
    assert result.verdict == Verdict.CONFIRMED


def test_all_checks_pass_contradicted():
    claim = Claim(
        kind="all_checks_pass", tool="unknown", scope=None, text="All automated checks pass"
    )
    events = _pair("ruff format --check .", "4 files would be reformatted")
    result = resolve_tool_output(claim, events)
    assert result.verdict == Verdict.CONTRADICTED


def test_unsupported_claim_kind_is_unresolvable():
    claim = Claim(kind="made_up", tool="unknown", scope=None, text="whatever")
    result = resolve_tool_output(claim, [])
    assert result.verdict == Verdict.UNRESOLVABLE
