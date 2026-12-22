from __future__ import annotations

import re
from pathlib import Path

from .base import Evidence, Resolution, Verdict


def _unresolvable(checked: str, detail: str, observed: dict | None = None) -> Resolution:
    return Resolution(
        verdict=Verdict.UNRESOLVABLE,
        evidence=[Evidence("filesystem", checked, observed or {}, detail)],
        reason=detail,
    )


def resolve_file_exists(path: str) -> Resolution:
    checked = str(path)
    p = Path(path)
    try:
        exists = p.exists()
    except OSError as exc:
        return _unresolvable(checked, f"error checking path: {exc}")

    if not exists:
        return Resolution(
            verdict=Verdict.CONTRADICTED,
            evidence=[
                Evidence("filesystem", checked, {"exists": False}, f"{checked} does not exist")
            ],
            reason=f"{checked} does not exist",
        )

    try:
        stat = p.stat()
    except OSError as exc:
        return _unresolvable(checked, f"error statting path: {exc}")

    observed = {
        "exists": True,
        "is_file": p.is_file(),
        "size": stat.st_size,
        "mtime": stat.st_mtime,
    }
    return Resolution(
        verdict=Verdict.CONFIRMED,
        evidence=[Evidence("filesystem", checked, observed, f"{checked} exists")],
        reason=f"{checked} exists",
    )


def resolve_file_absent(path: str) -> Resolution:
    checked = str(path)
    p = Path(path)
    try:
        exists = p.exists()
    except OSError as exc:
        return _unresolvable(checked, f"error checking path: {exc}")

    if exists:
        return Resolution(
            verdict=Verdict.CONTRADICTED,
            evidence=[Evidence("filesystem", checked, {"exists": True}, f"{checked} still exists")],
            reason=f"{checked} still exists",
        )
    return Resolution(
        verdict=Verdict.CONFIRMED,
        evidence=[Evidence("filesystem", checked, {"exists": False}, f"{checked} is absent")],
        reason=f"{checked} is absent",
    )


def _excerpt(text: str, start: int, end: int, radius: int = 100) -> str:
    lo = max(0, start - radius)
    hi = min(len(text), end + radius)
    return text[lo:hi][:200]


def resolve_file_contains(
    path: str, expected: str, *, regex: bool = False, max_bytes: int = 10_000_000
) -> Resolution:
    checked = str(path)
    p = Path(path)

    try:
        exists = p.exists()
    except OSError as exc:
        return _unresolvable(checked, f"error checking path: {exc}")

    if not exists:
        return Resolution(
            verdict=Verdict.CONTRADICTED,
            evidence=[
                Evidence("filesystem", checked, {"exists": False}, f"{checked} does not exist")
            ],
            reason=f"{checked} does not exist",
        )

    try:
        is_dir = p.is_dir()
    except OSError as exc:
        return _unresolvable(checked, f"error checking path: {exc}")

    if is_dir:
        return _unresolvable(checked, f"{checked} is a directory")

    try:
        size = p.stat().st_size
    except OSError as exc:
        return _unresolvable(checked, f"error statting path: {exc}")

    if size > max_bytes:
        return _unresolvable(checked, f"{checked} exceeds max_bytes ({size} > {max_bytes})")

    try:
        content = p.read_text(encoding="utf-8", errors="replace")
    except PermissionError as exc:
        return _unresolvable(checked, f"permission denied reading {checked}: {exc}")
    except OSError as exc:
        return _unresolvable(checked, f"error reading {checked}: {exc}")

    match_start = match_end = None
    if regex:
        m = re.search(expected, content)
        if m is not None:
            match_start, match_end = m.start(), m.end()
    else:
        idx = content.find(expected)
        if idx != -1:
            match_start, match_end = idx, idx + len(expected)

    if match_start is None:
        observed = {"size": size, "matched": False}
        return Resolution(
            verdict=Verdict.CONTRADICTED,
            evidence=[
                Evidence(
                    "filesystem", checked, observed, f"{checked} does not contain {expected!r}"
                )
            ],
            reason="pattern not found",
        )

    excerpt = _excerpt(content, match_start, match_end)
    observed = {"size": size, "matched": True, "excerpt": excerpt}
    return Resolution(
        verdict=Verdict.CONFIRMED,
        evidence=[Evidence("filesystem", checked, observed, f"{checked} contains {expected!r}")],
        reason="pattern found",
    )
