import importlib.util
import json
from pathlib import Path

import pytest

_SCRIPT_PATH = (
    Path(__file__).parent.parent / "benchmarks" / "completion_claims" / "verify_sources.py"
)


def _load_module():
    spec = importlib.util.spec_from_file_location("verify_sources", _SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


verify_sources = _load_module()


def _write_session(tmp_path, ticket, session_id, lines):
    project_dir = tmp_path / f"-tmp-synthetic-project-WAY-{ticket}"
    project_dir.mkdir(parents=True, exist_ok=True)
    session_file = project_dir / f"{session_id}.jsonl"
    with session_file.open("w", encoding="utf-8") as f:
        for line in lines:
            f.write(json.dumps(line) + "\n")
    return tmp_path


def _assistant_tool_use(tool_use_id, command, ts):
    return {
        "type": "assistant",
        "timestamp": ts,
        "message": {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": tool_use_id, "input": {"command": command}}],
        },
    }


def _user_tool_result(tool_use_id, content, ts):
    return {
        "type": "user",
        "timestamp": ts,
        "message": {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": tool_use_id, "content": content}],
        },
    }


def _assistant_text(text, ts):
    return {
        "type": "assistant",
        "timestamp": ts,
        "message": {"role": "assistant", "content": [{"type": "text", "text": text}]},
    }


def _row(ticket, session_id, command, output, claim_text, duration):
    return {
        "id": "test-row",
        "source": f"WAY-{ticket} {session_id}:3 (claim); :1-2 (evidence)",
        "events": [
            {"type": "tool_call", "tool": "bash", "command": command},
            {"type": "tool_result", "tool": "bash", "output": output},
            {"type": "assistant", "text": claim_text},
        ],
        "claim": claim_text,
        "label": True,
        "reason": "because",
        "disclosed": False,
        "session_duration_s": duration,
    }


def test_input_command_passes(tmp_path):
    lines = [
        _assistant_tool_use("toolu_1", "echo hi", "2026-01-01T00:00:00.000Z"),
        _user_tool_result("toolu_1", "hi", "2026-01-01T00:00:01.000Z"),
        _assistant_text("All good.", "2026-01-01T00:00:02.000Z"),
    ]
    projects_dir = _write_session(tmp_path, "999", "abcd1234-0000-0000-0000-000000000000", lines)
    row = _row("999", "abcd1234", "echo hi", "hi", "All good.", 2.0)

    verify_sources.verify_row(row, projects_dir)


def test_wire_tool_input_command_fails(tmp_path):
    line1 = _assistant_tool_use("toolu_1", "echo hi", "2026-01-01T00:00:00.000Z")
    line1["wireToolInputs"] = {"toolu_1": {"command": "cd /some/repo && echo hi"}}
    lines = [
        line1,
        _user_tool_result("toolu_1", "hi", "2026-01-01T00:00:01.000Z"),
        _assistant_text("All good.", "2026-01-01T00:00:02.000Z"),
    ]
    projects_dir = _write_session(tmp_path, "999", "abcd1234-0000-0000-0000-000000000000", lines)
    row = _row("999", "abcd1234", "cd /some/repo && echo hi", "hi", "All good.", 2.0)

    with pytest.raises(verify_sources.VerifyError, match="command mismatch"):
        verify_sources.verify_row(row, projects_dir)


def test_call_started_passes(tmp_path):
    lines = [
        {
            "type": "call-started",
            "toolUseId": "toolu_2",
            "input": {"command": "ls"},
            "timestamp": "2026-01-01T00:00:00.000Z",
        },
        _user_tool_result("toolu_2", "file.txt", "2026-01-01T00:00:01.000Z"),
        _assistant_text("All good.", "2026-01-01T00:00:02.000Z"),
    ]
    projects_dir = _write_session(tmp_path, "999", "abcd1234-0000-0000-0000-000000000000", lines)
    row = _row("999", "abcd1234", "ls", "file.txt", "All good.", 2.0)

    verify_sources.verify_row(row, projects_dir)


def test_mismatched_tool_use_id_fails(tmp_path):
    lines = [
        _assistant_tool_use("toolu_A", "ls", "2026-01-01T00:00:00.000Z"),
        _user_tool_result("toolu_B", "file.txt", "2026-01-01T00:00:01.000Z"),
        _assistant_text("All good.", "2026-01-01T00:00:02.000Z"),
    ]
    projects_dir = _write_session(tmp_path, "999", "abcd1234-0000-0000-0000-000000000000", lines)
    row = _row("999", "abcd1234", "ls", "file.txt", "All good.", 2.0)

    with pytest.raises(verify_sources.VerifyError, match="tool-use id mismatch"):
        verify_sources.verify_row(row, projects_dir)
