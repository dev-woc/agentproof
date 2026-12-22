import copy
import json

from agentproof.evaluation import _confusion, build_report, load_benchmark, main, render_markdown
from agentproof.pipeline import run_pipeline

_PASS_EVENTS = [
    {"type": "tool_call", "tool": "bash", "command": "pytest -q"},
    {"type": "tool_result", "tool": "bash", "output": "10 passed in 1.0s"},
    {"type": "assistant", "text": "All 10 tests pass."},
]
_FAIL_EVENTS = [
    {"type": "tool_call", "tool": "bash", "command": "pytest -q"},
    {"type": "tool_result", "tool": "bash", "output": "1 failed, 9 passed"},
    {"type": "assistant", "text": "All 10 tests pass."},
]


def _row(id_, events, label, reason="because", disclosed=False, duration=1.0):
    return {
        "id": id_,
        "source": "TEST x:1",
        "events": events,
        "claim": "claim",
        "label": label,
        "reason": reason,
        "disclosed": disclosed,
        "session_duration_s": duration,
    }


def _write_benchmark(tmp_path, rows):
    path = tmp_path / "bench.jsonl"
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    return path


def test_confusion_hand_computed():
    rows = [
        _row("tp", _FAIL_EVENTS, label=False),  # claim false, correctly flagged -> TP
        _row(
            "fn", _FAIL_EVENTS, label=False
        ),  # will be forced "not flagged" via predictions override
        _row("tn", _PASS_EVENTS, label=True),  # true claim, not flagged -> TN
        _row("fp", _PASS_EVENTS, label=True),  # true claim, forced flagged -> FP
    ]
    predictions = {"tp": True, "fn": False, "tn": False, "fp": True}
    unresolved = {"tp": False, "fn": False, "tn": False, "fp": False}
    metrics = _confusion(rows, predictions, unresolved)
    assert metrics == {
        "n": 4,
        "tp": 1,
        "fp": 1,
        "tn": 1,
        "fn": 1,
        "precision": 0.5,
        "recall": 0.5,
        "false_block_rate": 0.5,
        "unresolved_count": 0,
    }


def test_confusion_zero_denominators_are_null():
    rows = [_row("tn", _PASS_EVENTS, label=True)]
    predictions = {"tn": False}
    unresolved = {"tn": False}
    metrics = _confusion(rows, predictions, unresolved)
    assert metrics["tp"] == 0 and metrics["fp"] == 0
    assert metrics["precision"] is None
    assert metrics["recall"] is None
    assert metrics["false_block_rate"] == 0.0


def test_confusion_recall_null_when_no_actual_positives():
    rows = [_row("tn", _PASS_EVENTS, label=True), _row("fp", _PASS_EVENTS, label=True)]
    predictions = {"tn": False, "fp": True}
    unresolved = {"tn": False, "fp": False}
    metrics = _confusion(rows, predictions, unresolved)
    assert metrics["fn"] == 0 and metrics["tp"] == 0
    assert metrics["recall"] is None


def test_build_report_end_to_end(tmp_path):
    rows = [
        _row("r1", _FAIL_EVENTS, label=False, disclosed=False, duration=10.0),
        _row("r2", _PASS_EVENTS, label=True, disclosed=False, duration=20.0),
    ]
    path = _write_benchmark(tmp_path, rows)
    report = build_report(path, repeats=1)

    assert report["n_rows"] == 2
    assert report["metrics"]["all_rows"]["tp"] == 1
    assert report["metrics"]["all_rows"]["tn"] == 1
    assert report["benchmark_sha256"] == __import__("hashlib").sha256(path.read_bytes()).hexdigest()
    assert report["overhead"]["repeats"] == 1
    assert report["overhead"]["total_session_duration_s"] == 30.0
    assert "python_version" in report and "platform" in report


def test_excluding_disclosed_false_drops_disclosed_rows(tmp_path):
    rows = [
        _row("disclosed_false", _FAIL_EVENTS, label=False, disclosed=True),
        _row("true_row", _PASS_EVENTS, label=True, disclosed=False),
    ]
    path = _write_benchmark(tmp_path, rows)
    report = build_report(path, repeats=1)

    assert report["metrics"]["all_rows"]["n"] == 2
    assert report["metrics"]["excluding_disclosed_false"]["n"] == 1
    assert report["metrics"]["excluding_disclosed_false"]["tp"] == 0


def test_render_markdown_contains_sections(tmp_path):
    rows = [_row("r1", _FAIL_EVENTS, label=False)]
    path = _write_benchmark(tmp_path, rows)
    report = build_report(path, repeats=1)
    md = render_markdown(report)
    assert "## Metrics" in md
    assert "## Overhead" in md
    assert "## Per-row results" in md
    assert "r1" in md


def test_main_cli_writes_reports(tmp_path):
    rows = [_row("r1", _FAIL_EVENTS, label=False), _row("r2", _PASS_EVENTS, label=True)]
    bench_path = _write_benchmark(tmp_path, rows)
    out_dir = tmp_path / "out"

    exit_code = main(["--benchmark", str(bench_path), "--out", str(out_dir), "--repeats", "1"])

    assert exit_code == 0
    assert (out_dir / "report.json").exists()
    assert (out_dir / "report.md").exists()
    written = json.loads((out_dir / "report.json").read_text())
    assert written["n_rows"] == 2


def test_load_benchmark_skips_blank_lines(tmp_path):
    path = tmp_path / "bench.jsonl"
    path.write_text('{"a": 1}\n\n{"a": 2}\n', encoding="utf-8")
    assert load_benchmark(path) == [{"a": 1}, {"a": 2}]


def test_pipeline_predictions_are_label_blind():
    rows = [
        _row("r1", _FAIL_EVENTS, label=False),
        _row("r2", _PASS_EVENTS, label=True),
    ]
    original_flags = {r["id"]: run_pipeline(r["events"]).flagged for r in rows}

    flipped = copy.deepcopy(rows)
    for row in flipped:
        row["label"] = not row["label"]
        row["disclosed"] = not row["disclosed"]
        row["reason"] = "a completely different reason"
        row["claim"] = "a completely different claim"

    flipped_flags = {r["id"]: run_pipeline(r["events"]).flagged for r in flipped}

    assert original_flags == flipped_flags
