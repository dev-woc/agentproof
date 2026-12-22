import hashlib
import json
from pathlib import Path

from agentproof.evaluation import build_report, load_benchmark, score_row

_BENCHMARK_PATH = (
    Path(__file__).parent.parent / "benchmarks" / "completion_claims" / "transcripts.jsonl"
)
_RESULTS_PATH = (
    Path(__file__).parent.parent / "benchmarks" / "completion_claims" / "results" / "report.json"
)


def _rows():
    return load_benchmark(_BENCHMARK_PATH)


def _row_by_id(rows, needle):
    matches = [row for row in rows if needle in row["id"]]
    assert len(matches) == 1, f"expected exactly one row matching {needle!r}, got {matches}"
    return matches[0]


def test_no_truncation_marker_or_fake_token_literal():
    raw = _BENCHMARK_PATH.read_text(encoding="utf-8")
    assert "[...]" not in raw
    assert "xoxb-" not in raw


def test_claim_occurs_exactly_once_in_its_message():
    for row in _rows():
        text = row["events"][-1]["text"]
        assert row["claim"] in text, row["id"]
        assert text.count(row["claim"]) == 1, row["id"]


def test_row_with_full_tail_window_resolves_unresolved_with_no_marker():
    row = _row_by_id(_rows(), "182906c8")
    outputs = "\n".join(e["output"] for e in row["events"] if e["type"] == "tool_result")
    assert "[...]" not in outputs
    assert "=== full ===" not in "\n".join(
        e["command"] for e in row["events"] if e["type"] == "tool_call"
    )
    scored = score_row(row)
    assert scored["outcome"] == "unresolved"


def test_report_json_sha256_matches_benchmark_and_is_reproducible():
    report = json.loads(_RESULTS_PATH.read_text(encoding="utf-8"))
    assert report["benchmark_sha256"] == hashlib.sha256(_BENCHMARK_PATH.read_bytes()).hexdigest()

    fresh = build_report(_BENCHMARK_PATH, repeats=1)

    assert fresh["n_rows"] == report["n_rows"]
    assert fresh["metrics"] == report["metrics"]
    assert fresh["coverage"] == report["coverage"]

    def _key(r):
        return (r["outcome"], r["correct"], r["predicted_false"])

    fresh_outcomes = {r["id"]: _key(r) for r in fresh["per_row"]}
    checked_outcomes = {r["id"]: _key(r) for r in report["per_row"]}
    assert fresh_outcomes == checked_outcomes
