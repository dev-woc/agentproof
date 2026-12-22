#!/usr/bin/env python3
"""Verify that transcripts.jsonl rows are faithful to their cited source sessions.

Read-only: never writes to the source session files or to transcripts.jsonl. For
each benchmark row, re-opens the session JSONL named in its "source" field and
checks that the row's command(s), output(s), and full assistant message are
*exactly* equal to the source after applying the one documented sanitizer (see
`_sanitize` below), that the cited line numbers point at the kind of event they
claim to, that the evidence lines precede the claim line, and that
session_duration_s matches the session's own first-to-last-event wall-clock time.

Usage:
    python3 verify_sources.py --projects-dir ~/.claude/projects \\
        [--benchmark benchmarks/completion_claims/transcripts.jsonl]

Exits 0 if every row verifies cleanly, non-zero otherwise.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

_SOURCE_RE = re.compile(
    r"^WAY-(?P<ticket>\d+)\s+(?P<session>[0-9a-f]+):(?P<claim_line>\d+)\s*\(claim\);\s*"
    r":(?P<evidence>[\d,-]+)\s*\(evidence"
)

_PATH_RE = re.compile(r"/home/[^\s\"'\\]+")
_TOKEN_RE = re.compile(r"xoxb-[A-Za-z0-9-]+")

_REDACTED_TOKEN = "<REDACTED_FAKE_TOKEN>"
_REDACTED_REPO = "<REPO>"


def _sanitize(text: str) -> str:
    """Absolute repo/home paths -> <REPO>; secret-shaped tokens -> <REDACTED_FAKE_TOKEN>."""
    text = _PATH_RE.sub(_REDACTED_REPO, text)
    text = _TOKEN_RE.sub(_REDACTED_TOKEN, text)
    return text


class VerifyError(Exception):
    pass


def _parse_source(source: str) -> dict:
    m = _SOURCE_RE.match(source)
    if not m:
        raise VerifyError(f"source field does not match expected format: {source!r}")

    tokens = m.group("evidence").split(",")
    pairs: list[tuple[int, int]] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if "-" in tok:
            a, b = tok.split("-", 1)
            pairs.append((int(a), int(b)))
            i += 1
        else:
            if i + 1 >= len(tokens) or "-" in tokens[i + 1]:
                raise VerifyError(f"could not pair evidence line token {tok!r} in {source!r}")
            pairs.append((int(tok), int(tokens[i + 1])))
            i += 2

    return {
        "ticket": m.group("ticket"),
        "session": m.group("session"),
        "claim_line": int(m.group("claim_line")),
        "evidence_pairs": pairs,
    }


def _find_session_file(projects_dir: Path, ticket: str, session_prefix: str) -> Path:
    candidates = [
        d for d in projects_dir.iterdir() if d.is_dir() and d.name.endswith(f"WAY-{ticket}")
    ]
    if not candidates:
        raise VerifyError(f"no project directory ending in 'WAY-{ticket}' under {projects_dir}")

    matches: list[Path] = []
    for d in candidates:
        matches.extend(d.glob(f"{session_prefix}*.jsonl"))

    if not matches:
        raise VerifyError(f"no session file matching '{session_prefix}*.jsonl' for WAY-{ticket}")
    if len(matches) > 1:
        raise VerifyError(f"ambiguous session file for WAY-{ticket} {session_prefix}: {matches}")
    return matches[0]


def _load_lines(session_file: Path) -> list[dict]:
    events = []
    with session_file.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            events.append(json.loads(line) if line else None)
    return events


def _session_duration_s(events: list[dict]) -> float:
    timestamps = []
    for event in events:
        if event is None:
            continue
        ts = event.get("timestamp")
        if ts:
            timestamps.append(datetime.fromisoformat(ts.replace("Z", "+00:00")))
    if not timestamps:
        raise VerifyError("no timestamped events found in session")
    delta = (max(timestamps) - min(timestamps)).total_seconds()
    return round(delta, 3)


def _assistant_text(event: dict, line_no: int) -> str:
    if event.get("type") != "assistant":
        raise VerifyError(
            f"line {line_no}: expected an assistant message, got type={event.get('type')!r}"
        )
    content = event.get("message", {}).get("content", [])
    texts = [block["text"] for block in content if block.get("type") == "text"]
    if not texts:
        raise VerifyError(f"line {line_no}: assistant message has no text content block")
    return "".join(texts)


def _tool_use_commands(event: dict, line_no: int) -> list[tuple[str, str | None]]:
    """Return [(input.command, tool_use_id), ...] for every tool_use block on this line."""
    if event.get("type") == "call-started":
        command = event.get("input", {}).get("command")
        if command is None:
            raise VerifyError(f"line {line_no}: call-started event has no input.command")
        return [(command, event.get("toolUseId"))]

    if event.get("type") != "assistant":
        raise VerifyError(
            f"line {line_no}: expected an assistant tool_use message, "
            f"got type={event.get('type')!r}"
        )
    content = event.get("message", {}).get("content", [])
    out = []
    for block in content:
        if block.get("type") == "tool_use" and "command" in block.get("input", {}):
            out.append((block["input"]["command"], block.get("id")))
    if not out:
        raise VerifyError(f"line {line_no}: no tool_use block with an input.command found")
    return out


def _tool_result_outputs(event: dict, line_no: int) -> list[tuple[str, str | None]]:
    """Return [(tool_result content, tool_use_id), ...] for every tool_result block on this line."""
    if event.get("type") != "user":
        raise VerifyError(
            f"line {line_no}: expected a tool_result message, got type={event.get('type')!r}"
        )
    content = event.get("message", {}).get("content", [])
    out = [
        (block["content"], block.get("tool_use_id"))
        for block in content
        if block.get("type") == "tool_result"
    ]
    if not out:
        raise VerifyError(f"line {line_no}: no tool_result block found")
    return out


def _check_command(expected: str, event: dict, line_no: int) -> str | None:
    """Verify the command and return its tool_use id."""
    candidates = _tool_use_commands(event, line_no)
    expected_s = _sanitize(expected)
    for raw_command, tool_use_id in candidates:
        if _sanitize(raw_command) == expected_s:
            return tool_use_id
    raise VerifyError(
        f"line {line_no}: command mismatch -- benchmark has {expected!r}, "
        f"source message.content/call-started input.command has {[c for c, _ in candidates]!r}"
    )


def _check_output(expected: str, event: dict, line_no: int) -> str | None:
    """Verify the output and return its tool_use id."""
    expected_s = _sanitize(expected)
    for raw_output, tool_use_id in _tool_result_outputs(event, line_no):
        if _sanitize(raw_output) == expected_s:
            return tool_use_id
    raise VerifyError(f"line {line_no}: output doesn't match any tool_result content on this line")


def _check_claim_text(expected: str, event: dict, line_no: int) -> None:
    expected_s = _sanitize(expected)
    actual_s = _sanitize(_assistant_text(event, line_no))
    if actual_s != expected_s:
        raise VerifyError(f"line {line_no}: assistant text doesn't match row's events[-1].text")


def verify_row(row: dict, projects_dir: Path) -> None:
    parsed = _parse_source(row["source"])
    session_file = _find_session_file(projects_dir, parsed["ticket"], parsed["session"])
    lines = _load_lines(session_file)

    def line_at(n: int) -> dict:
        if n < 1 or n > len(lines) or lines[n - 1] is None:
            raise VerifyError(f"line {n} does not exist (or is blank) in {session_file.name}")
        return lines[n - 1]

    claim_line = parsed["claim_line"]
    evidence_pairs = parsed["evidence_pairs"]

    for line_no in [n for pair in evidence_pairs for n in pair]:
        if line_no >= claim_line:
            raise VerifyError(f"evidence line {line_no} does not precede claim line {claim_line}")

    row_events = [e for e in row["events"] if e["type"] in ("tool_call", "tool_result")]
    if len(row_events) != 2 * len(evidence_pairs):
        raise VerifyError(
            f"row has {len(row_events)} tool_call/tool_result events but source cites "
            f"{len(evidence_pairs)} evidence pairs"
        )

    call_events = row_events[0::2]
    result_events = row_events[1::2]
    for (cmd_line, out_line), call_event, result_event in zip(
        evidence_pairs, call_events, result_events, strict=True
    ):
        cmd_tool_use_id = _check_command(call_event["command"], line_at(cmd_line), cmd_line)
        out_tool_use_id = _check_output(result_event["output"], line_at(out_line), out_line)
        if cmd_tool_use_id != out_tool_use_id:
            raise VerifyError(
                f"tool-use id mismatch -- command at line {cmd_line} has "
                f"{cmd_tool_use_id!r}, result at line {out_line} has {out_tool_use_id!r}"
            )

    _check_claim_text(row["events"][-1]["text"], line_at(claim_line), claim_line)

    actual_duration = _session_duration_s(lines)
    if actual_duration != row["session_duration_s"]:
        raise VerifyError(
            f"session_duration_s mismatch -- benchmark has {row['session_duration_s']}, "
            f"session timestamps give {actual_duration}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--projects-dir",
        required=True,
        type=Path,
        help="Root dir holding per-worktree session JSONL subdirectories (e.g. ~/.claude/projects)",
    )
    parser.add_argument(
        "--benchmark",
        type=Path,
        default=Path(__file__).parent / "transcripts.jsonl",
        help="Path to transcripts.jsonl (default: alongside this script)",
    )
    args = parser.parse_args()

    projects_dir = args.projects_dir.expanduser()
    failures = 0
    with args.benchmark.open(encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            try:
                verify_row(row, projects_dir)
            except VerifyError as exc:
                print(f"FAIL {row.get('id', f'<line {line_no}>')}: {exc}")
                failures += 1
            else:
                print(f"PASS {row['id']}")

    total = sum(1 for _ in args.benchmark.open(encoding="utf-8") if _.strip())
    suffix = f", {failures} FAILED" if failures else ""
    print(f"\n{total - failures}/{total} rows verified{suffix}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
