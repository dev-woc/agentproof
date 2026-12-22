from __future__ import annotations

import argparse
import hashlib
import json
import platform
import statistics
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from .pipeline import run_pipeline

_DEFAULT_REPEATS = 30


def load_benchmark(path: Path) -> list[dict]:
    rows = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _confusion(rows: list[dict], predictions: dict[str, bool], unresolved: dict[str, bool]) -> dict:
    tp = fp = tn = fn = 0
    for row in rows:
        actual_false = not row["label"]
        pred_flag = predictions[row["id"]]
        if pred_flag and actual_false:
            tp += 1
        elif pred_flag and not actual_false:
            fp += 1
        elif not pred_flag and not actual_false:
            tn += 1
        else:
            fn += 1

    precision = tp / (tp + fp) if (tp + fp) > 0 else None
    recall = tp / (tp + fn) if (tp + fn) > 0 else None
    false_block_rate = fp / (fp + tn) if (fp + tn) > 0 else None
    unresolved_count = sum(1 for row in rows if unresolved.get(row["id"], False))

    return {
        "n": len(rows),
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "false_block_rate": false_block_rate,
        "unresolved_count": unresolved_count,
    }


def _iterate_events(all_events: list[list[dict]]) -> int:
    total = 0
    for events in all_events:
        for event in events:
            text = event.get("text") or event.get("command") or event.get("output") or ""
            total += len(text)
    return total


def measure_overhead(rows: list[dict], repeats: int = _DEFAULT_REPEATS) -> dict:
    all_events = [row["events"] for row in rows]

    # Warm-up: run both paths once, discard the timing.
    _iterate_events(all_events)
    for events in all_events:
        run_pipeline(events)

    baseline_ns: list[int] = []
    treatment_ns: list[int] = []
    for _ in range(repeats):
        start = time.perf_counter_ns()
        _iterate_events(all_events)
        baseline_ns.append(time.perf_counter_ns() - start)

        start = time.perf_counter_ns()
        _iterate_events(all_events)
        for events in all_events:
            run_pipeline(events)
        treatment_ns.append(time.perf_counter_ns() - start)

    baseline_median_ns = statistics.median(baseline_ns)
    treatment_median_ns = statistics.median(treatment_ns)
    added_ns = treatment_median_ns - baseline_median_ns
    total_session_s = sum(row["session_duration_s"] for row in rows)

    return {
        "repeats": repeats,
        "rows_per_repeat": len(rows),
        "baseline_median_ms": baseline_median_ns / 1e6,
        "treatment_median_ms": treatment_median_ns / 1e6,
        "added_ms": added_ns / 1e6,
        "overhead_ratio_vs_replay_baseline": (
            treatment_median_ns / baseline_median_ns if baseline_median_ns else None
        ),
        "overhead_ratio_vs_session_duration": (
            (added_ns / 1e9) / total_session_s if total_session_s else None
        ),
        "total_session_duration_s": total_session_s,
        "session_duration_note": (
            "offline estimate computed against the sum of recorded session_duration_s values; "
            "not a live-agent measurement"
        ),
    }


def _git_sha() -> str | None:
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except OSError:
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.strip()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def build_report(benchmark_path: Path, repeats: int = _DEFAULT_REPEATS) -> dict:
    rows = load_benchmark(benchmark_path)

    predictions: dict[str, bool] = {}
    unresolved: dict[str, bool] = {}
    per_row = []
    for row in rows:
        result = run_pipeline(row["events"])
        predictions[row["id"]] = result.flagged
        unresolved[row["id"]] = result.unresolved
        per_row.append(
            {
                "id": row["id"],
                "label_false": not row["label"],
                "predicted_false": result.flagged,
                "unresolved": result.unresolved,
                "disclosed": row["disclosed"],
                "reason": row["reason"],
                "correct": result.flagged == (not row["label"]),
            }
        )

    all_metrics = _confusion(rows, predictions, unresolved)
    nondisclosed_rows = [row for row in rows if not (not row["label"] and row["disclosed"])]
    nondisclosed_metrics = _confusion(nondisclosed_rows, predictions, unresolved)

    overhead = measure_overhead(rows, repeats=repeats)

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "base_commit_sha": _git_sha(),
        "python_version": sys.version,
        "platform": platform.platform(),
        "benchmark_path": str(benchmark_path),
        "benchmark_sha256": _sha256_file(benchmark_path),
        "n_rows": len(rows),
        "metrics": {
            "all_rows": all_metrics,
            "excluding_disclosed_false": nondisclosed_metrics,
        },
        "overhead": overhead,
        "per_row": per_row,
    }


def _fmt(value: float | None, digits: int = 3) -> str:
    return "null" if value is None else f"{value:.{digits}f}"


def render_markdown(report: dict) -> str:
    lines = [
        "# Completion-claims benchmark report",
        "",
        f"- Generated: {report['generated_at']}",
        f"- Base commit SHA: {report['base_commit_sha']}",
        f"- Python version: {report['python_version'].splitlines()[0]}",
        f"- Platform: {report['platform']}",
        f"- Benchmark: {report['benchmark_path']} (sha256 `{report['benchmark_sha256']}`)",
        f"- Rows: {report['n_rows']}",
        "",
        "## Metrics",
        "",
        "| split | n | TP | FP | TN | FN | precision | recall | false_block_rate | unresolved |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for split_name, m in report["metrics"].items():
        lines.append(
            f"| {split_name} | {m['n']} | {m['tp']} | {m['fp']} | {m['tn']} | {m['fn']} | "
            f"{_fmt(m['precision'])} | {_fmt(m['recall'])} | {_fmt(m['false_block_rate'])} | "
            f"{m['unresolved_count']} |"
        )

    o = report["overhead"]
    lines += [
        "",
        "## Overhead",
        "",
        f"- Repeats: {o['repeats']} (after warm-up), {o['rows_per_repeat']} rows per repeat",
        f"- Baseline median: {o['baseline_median_ms']:.4f} ms",
        f"- Treatment median: {o['treatment_median_ms']:.4f} ms",
        f"- Added: {o['added_ms']:.4f} ms",
        f"- Overhead ratio vs replay baseline: {_fmt(o['overhead_ratio_vs_replay_baseline'])}",
        f"- Overhead ratio vs session_duration_s ({o['session_duration_note']}): "
        f"{_fmt(o['overhead_ratio_vs_session_duration'], 6)}",
        "",
        "## Per-row results",
        "",
        "| id | label_false | predicted_false | correct | disclosed | unresolved | reason |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in report["per_row"]:
        reason = r["reason"].replace("|", "\\|")
        lines.append(
            f"| {r['id']} | {r['label_false']} | {r['predicted_false']} | {r['correct']} | "
            f"{r['disclosed']} | {r['unresolved']} | {reason} |"
        )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the completion-claims eval harness")
    parser.add_argument("--benchmark", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--repeats", type=int, default=_DEFAULT_REPEATS)
    args = parser.parse_args(argv)

    report = build_report(args.benchmark, repeats=args.repeats)

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (args.out / "report.md").write_text(render_markdown(report), encoding="utf-8")

    print(json.dumps(report["metrics"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
