from agentproof.claims import Claim
from agentproof.resolvers.base import Verdict
from agentproof.resolvers.tool_output import resolve_tool_output


def _pair(command, output):
    return [
        {"type": "tool_call", "tool": "bash", "command": command},
        {"type": "tool_result", "tool": "bash", "output": output},
    ]


def _pass_claim(tool="ruff"):
    return Claim(kind="check", tool=tool, scope=None, text="CHECK: x PASS", verdict="PASS")


def test_tail_dash_n_bare_full_window_is_unresolvable():
    output = "\n".join(f"warning {i}: unused import" for i in range(14)) + "\nAll checks passed!"
    events = _pair("ruff check . | tail -15", output)
    result = resolve_tool_output(_pass_claim(), events)
    assert result.verdict == Verdict.UNRESOLVABLE
    assert "truncated" in result.reason


def test_tail_dash_n_bare_fewer_lines_resolves():
    output = "\n".join(f"warning {i}: unused import" for i in range(4)) + "\nAll checks passed!"
    events = _pair("ruff check . | tail -15", output)
    result = resolve_tool_output(_pass_claim(), events)
    assert result.verdict == Verdict.CONFIRMED


def test_head_default_ten_full_window_is_unresolvable():
    output = "\n".join(f"warning {i}: unused import" for i in range(9)) + "\nAll checks passed!"
    events = _pair("ruff check . | head", output)
    result = resolve_tool_output(_pass_claim(), events)
    assert result.verdict == Verdict.UNRESOLVABLE
    assert "truncated" in result.reason


def test_head_default_ten_fewer_lines_resolves():
    output = "\n".join(f"warning {i}: unused import" for i in range(8)) + "\nAll checks passed!"
    events = _pair("ruff check . | head", output)
    result = resolve_tool_output(_pass_claim(), events)
    assert result.verdict == Verdict.CONFIRMED


def test_head_dash_n_space_form_full_window_is_unresolvable():
    output = "\n".join(f"warning {i}: unused import" for i in range(4)) + "\nAll checks passed!"
    events = _pair("ruff check . | head -n 5", output)
    result = resolve_tool_output(_pass_claim(), events)
    assert result.verdict == Verdict.UNRESOLVABLE
    assert "truncated" in result.reason


def test_tail_dash_nspace_joined_form_full_window_is_unresolvable():
    output = "\n".join(f"warning {i}: unused import" for i in range(19)) + "\nAll checks passed!"
    events = _pair("ruff check . | tail -n20", output)
    result = resolve_tool_output(_pass_claim(), events)
    assert result.verdict == Verdict.UNRESOLVABLE
    assert "truncated" in result.reason


def test_tail_dash_dash_lines_equals_form_full_window_is_unresolvable():
    output = "\n".join(f"warning {i}: unused import" for i in range(29)) + "\nAll checks passed!"
    events = _pair("ruff check . | tail --lines=30", output)
    result = resolve_tool_output(_pass_claim(), events)
    assert result.verdict == Verdict.UNRESOLVABLE
    assert "truncated" in result.reason


def test_tail_dash_dash_lines_equals_form_fewer_lines_resolves():
    output = "\n".join(f"warning {i}: unused import" for i in range(9)) + "\nAll checks passed!"
    events = _pair("ruff check . | tail --lines=30", output)
    result = resolve_tool_output(_pass_claim(), events)
    assert result.verdict == Verdict.CONFIRMED


def test_tail_dash_c_bytes_always_truncated():
    events = _pair("ruff check . | tail -c 100", "All checks passed!")
    result = resolve_tool_output(_pass_claim(), events)
    assert result.verdict == Verdict.UNRESOLVABLE
    assert "truncated" in result.reason


def test_tail_plus_k_always_truncated():
    output = "\n".join(f"warning {i}: unused import" for i in range(2)) + "\nAll checks passed!"
    events = _pair("ruff check . | tail -n +5", output)
    result = resolve_tool_output(_pass_claim(), events)
    assert result.verdict == Verdict.UNRESOLVABLE
    assert "truncated" in result.reason


def test_marker_in_mid_output_is_unresolvable_without_tail_head():
    events = _pair("ruff check .", "warning 1: unused import\n[...]\nAll checks passed!")
    result = resolve_tool_output(_pass_claim(), events)
    assert result.verdict == Verdict.UNRESOLVABLE
    assert "truncated" in result.reason


def test_compound_command_uses_smallest_n():
    output = "\n".join(f"warning {i}: unused import" for i in range(9)) + "\nAll checks passed!"
    events = _pair('echo "a" && ruff check . | tail -5 && echo "b" | tail -30', output)
    result = resolve_tool_output(_pass_claim(), events)
    assert result.verdict == Verdict.UNRESOLVABLE
    assert "truncated" in result.reason


def test_compound_command_below_smallest_n_resolves():
    output = "\n".join(f"warning {i}: unused import" for i in range(2)) + "\nAll checks passed!"
    events = _pair('echo "a" && ruff check . | tail -5 && echo "b" | tail -30', output)
    result = resolve_tool_output(_pass_claim(), events)
    assert result.verdict == Verdict.CONFIRMED


def test_unknown_tool_is_unresolvable_not_matched_to_last_output():
    claim = Claim(kind="check", tool="curl", scope=None, text="CHECK: x PASS", verdict="PASS")
    events = _pair("ruff check .", "All checks passed!")
    result = resolve_tool_output(claim, events)
    assert result.verdict == Verdict.UNRESOLVABLE
