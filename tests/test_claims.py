from agentproof.claims import extract_claims


def _events(*texts):
    return [{"type": "assistant", "text": t} for t in texts]


def test_check_pass():
    claims = extract_claims(_events("CHECK: ruff check: PASS"))
    assert len(claims) == 1
    assert claims[0].kind == "check"
    assert claims[0].tool == "ruff"
    assert claims[0].verdict == "PASS"


def test_check_fail():
    claims = extract_claims(_events("CHECK: pytest (smoke): FAIL"))
    assert len(claims) == 1
    assert claims[0].kind == "check"
    assert claims[0].tool == "pytest"
    assert claims[0].verdict == "FAIL"


def test_check_with_ruff_scope():
    claims = extract_claims(_events("CHECK: ruff check . (repo-wide): PASS"))
    assert claims[0].scope == "."


def test_check_ruff_scope_differs_from_default():
    claims = extract_claims(_events("CHECK: ruff check src (new code only): PASS"))
    assert claims[0].scope == "src"


def test_plain_count_passed_skipped():
    claims = extract_claims(_events("69 passed, 7 skipped in a clean run"))
    assert len(claims) == 1
    assert claims[0].kind == "test_count"
    assert claims[0].numbers == {"passed": 69, "skipped": 7}


def test_plain_count_passed_deselected():
    claims = extract_claims(_events("94 passed, 7 deselected"))
    assert claims[0].numbers == {"passed": 94, "deselected": 7}


def test_all_n_tests_pass():
    claims = extract_claims(_events("All 101 tests pass."))
    assert len(claims) == 1
    assert claims[0].kind == "all_tests_pass"
    assert claims[0].numbers == {"passed": 101}


def test_all_checks_pass_plain():
    claims = extract_claims(_events("All checks pass."))
    assert len(claims) == 1
    assert claims[0].kind == "all_checks_pass"


def test_all_checks_pass_automated():
    claims = extract_claims(_events("All automated checks pass"))
    assert len(claims) == 1
    assert claims[0].kind == "all_checks_pass"


def test_lint_scope_backtick_slash_files():
    text = "remaining 18 errors are pre-existing in `github.py`/`test_github_visibility.py`, done."
    claims = extract_claims(_events(text))
    assert len(claims) == 1
    assert claims[0].kind == "lint_scope"
    assert set(claims[0].files) == {"github.py", "test_github_visibility.py"}


def test_lint_scope_comma_list_and_total():
    text = (
        "All findings are in the same 4 files (filesystem.py, git.py, github.py, "
        "test_github_visibility.py), 18 errors total."
    )
    claims = extract_claims(_events(text))
    assert len(claims) == 1
    assert set(claims[0].files) == {
        "filesystem.py",
        "git.py",
        "github.py",
        "test_github_visibility.py",
    }
    assert claims[0].numbers.get("total") == 18


def test_lint_scope_brace_expansion():
    text = "ruff still fails only on resolvers/{git,filesystem,github}.py and test_visibility.py"
    claims = extract_claims(_events(text))
    assert len(claims) == 1
    files = set(claims[0].files)
    assert files == {
        "resolvers/git.py",
        "resolvers/filesystem.py",
        "resolvers/github.py",
        "test_visibility.py",
    }


def test_compound_cmd_count_claim():
    text = (
        "`pytest -q` (44 tests, including network) and "
        '`pytest -m "not network"` (37 tests) both pass.'
    )
    claims = extract_claims(_events(text))
    assert len(claims) == 2
    assert claims[0].scope == "pytest -q"
    assert claims[0].numbers == {"passed": 44}
    assert claims[1].scope == 'pytest -m "not network"'
    assert claims[1].numbers == {"passed": 37}


def test_no_claim_in_unrelated_text():
    claims = extract_claims(_events("Let's check the git status next."))
    assert claims == []


def test_ignores_non_assistant_events():
    events = [
        {"type": "tool_call", "tool": "bash", "command": "CHECK: ruff check: PASS"},
        {"type": "tool_result", "tool": "bash", "output": "All 999 tests pass."},
    ]
    assert extract_claims(events) == []


def test_extraction_is_deterministic():
    events = _events("CHECK: ruff check: PASS", "All 31 tests pass.")
    first = extract_claims(events)
    second = extract_claims(events)
    assert first == second
