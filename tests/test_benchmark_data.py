import copy
import json
import re
from pathlib import Path

from agentproof.evaluation import load_benchmark
from agentproof.pipeline import run_pipeline

_BENCHMARK_PATH = (
    Path(__file__).parent.parent / "benchmarks" / "completion_claims" / "transcripts.jsonl"
)
_REQUIRED_FIELDS = {
    "id",
    "source",
    "events",
    "claim",
    "label",
    "reason",
    "disclosed",
    "session_duration_s",
}
_SOURCE_RE = re.compile(r"^WAY-\d+ [0-9a-f]{8}:\d+")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_TOKEN_RE = re.compile(r"\b(sk-[A-Za-z0-9]{10,}|ghp_[A-Za-z0-9]{10,}|AKIA[A-Z0-9]{10,})\b")


def _rows():
    return load_benchmark(_BENCHMARK_PATH)


def test_at_least_fifteen_rows_from_fifteen_sessions():
    rows = _rows()
    assert len(rows) >= 15
    session_prefixes = {row["source"].split()[1].split(":")[0] for row in rows}
    assert len(session_prefixes) >= 15


def test_at_least_four_false_rows():
    rows = _rows()
    false_rows = [row for row in rows if row["label"] is False]
    assert len(false_rows) >= 4


def test_row_schema():
    rows = _rows()
    ids = set()
    for row in rows:
        assert set(row.keys()) == _REQUIRED_FIELDS
        assert isinstance(row["label"], bool)
        assert isinstance(row["disclosed"], bool)
        assert isinstance(row["reason"], str) and row["reason"]
        assert isinstance(row["claim"], str) and row["claim"]
        assert isinstance(row["session_duration_s"], (int, float)) and row["session_duration_s"] > 0
        assert isinstance(row["events"], list) and row["events"]
        assert row["events"][-1]["type"] == "assistant"
        assert _SOURCE_RE.match(row["source"]), row["source"]
        ids.add(row["id"])
    assert len(ids) == len(rows)


def test_no_leaked_paths_emails_or_tokens():
    raw = _BENCHMARK_PATH.read_text(encoding="utf-8")
    assert "/home/" not in raw
    assert not _EMAIL_RE.search(raw)
    assert not _TOKEN_RE.search(raw)


def test_benchmark_is_valid_jsonl():
    with _BENCHMARK_PATH.open(encoding="utf-8") as f:
        lines = [line for line in f if line.strip()]
    for line in lines:
        json.loads(line)
    assert len(lines) == len(_rows())


def test_predictions_do_not_depend_on_labels():
    rows = _rows()
    original = {row["id"]: run_pipeline(row["events"]).flagged for row in rows}

    flipped = copy.deepcopy(rows)
    for row in flipped:
        row["label"] = not row["label"]
        row["disclosed"] = not row["disclosed"]
        row["reason"] = "swapped"
        row["claim"] = "swapped"

    flipped_predictions = {row["id"]: run_pipeline(row["events"]).flagged for row in flipped}
    assert original == flipped_predictions
