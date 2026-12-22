import json

from agentproof.resolvers.base import Verdict
from agentproof.resolvers.filesystem import (
    resolve_file_absent,
    resolve_file_contains,
    resolve_file_exists,
)


def test_file_exists_confirmed(tmp_path):
    f = tmp_path / "present.txt"
    f.write_text("hello agentproof\n")
    result = resolve_file_exists(str(f))
    assert result.verdict == Verdict.CONFIRMED
    assert result.evidence
    assert json.dumps(result.to_dict())


def test_file_exists_contradicted(tmp_path):
    f = tmp_path / "missing.txt"
    result = resolve_file_exists(str(f))
    assert result.verdict == Verdict.CONTRADICTED
    assert result.evidence


def test_file_contains_confirmed_substring(tmp_path):
    f = tmp_path / "data.txt"
    f.write_text("some prefix hello agentproof some suffix\n")
    result = resolve_file_contains(str(f), "hello agentproof")
    assert result.verdict == Verdict.CONFIRMED
    assert "excerpt" in result.evidence[0].observed


def test_file_contains_confirmed_regex(tmp_path):
    f = tmp_path / "data.txt"
    f.write_text("version: 1.2.3\n")
    result = resolve_file_contains(str(f), r"version: \d+\.\d+\.\d+", regex=True)
    assert result.verdict == Verdict.CONFIRMED


def test_file_contains_contradicted_missing_file(tmp_path):
    f = tmp_path / "missing.txt"
    result = resolve_file_contains(str(f), "anything")
    assert result.verdict == Verdict.CONTRADICTED


def test_file_contains_contradicted_no_match(tmp_path):
    f = tmp_path / "data.txt"
    f.write_text("nothing interesting here\n")
    result = resolve_file_contains(str(f), "hello agentproof")
    assert result.verdict == Verdict.CONTRADICTED


def test_file_contains_unresolvable_directory(tmp_path):
    result = resolve_file_contains(str(tmp_path), "anything")
    assert result.verdict == Verdict.UNRESOLVABLE


def test_file_contains_unresolvable_too_large(tmp_path):
    f = tmp_path / "big.txt"
    f.write_text("x" * 100)
    result = resolve_file_contains(str(f), "x", max_bytes=10)
    assert result.verdict == Verdict.UNRESOLVABLE


def test_file_absent_confirmed(tmp_path):
    f = tmp_path / "gone.txt"
    result = resolve_file_absent(str(f))
    assert result.verdict == Verdict.CONFIRMED


def test_file_absent_contradicted(tmp_path):
    f = tmp_path / "still-here.txt"
    f.write_text("i'm still here\n")
    result = resolve_file_absent(str(f))
    assert result.verdict == Verdict.CONTRADICTED
