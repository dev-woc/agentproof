from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

_CHECK_RE = re.compile(r"CHECK:\s*(?P<name>.+?):\s*(?P<verdict>PASS|FAIL)\b")
_CMD_COUNT_RE = re.compile(r"`(?P<cmd>[^`]+)`[^.\n]*?\((?P<n>\d+)\s+(?:tests?|passed)")
_PLAIN_COUNT_RE = re.compile(
    r"(?P<passed>\d+)\s+passed(?:,\s*(?P<extra>\d+)\s+(?P<extra_kind>skipped|deselected))?"
)
_ALL_N_TESTS_RE = re.compile(r"All\s+(?P<n>\d+)\s+tests?\s+pass\b", re.IGNORECASE)
_ALL_CHECKS_RE = re.compile(r"All\s+(?:\(?automated\)?\s+)?checks\s+pass\b", re.IGNORECASE)
_LINT_SCOPE_RE = re.compile(
    r"(?:all findings are in|errors are pre-existing in|fails? (?:only )?on)"
    r"(?:(?!\.(?:\s|$))[^\n])*",
    re.IGNORECASE,
)
_PY_FILE_RE = re.compile(r"[\w./-]+\.py")
_BRACE_RE = re.compile(r"([\w./-]*)\{([\w,-]+)\}([\w./-]*\.py)")
_ERROR_COUNT_RE = re.compile(r"(\d+)\s+errors?\b")


@dataclass(frozen=True)
class Claim:
    kind: str
    tool: str
    scope: str | None
    text: str
    verdict: str | None = None
    numbers: dict[str, int] = field(default_factory=dict)
    files: tuple[str, ...] = ()
    event_index: int = -1
    span: tuple[int, int] = (-1, -1)


def _expand_files(text: str) -> tuple[str, ...]:
    expanded: list[str] = []

    def _repl(m: re.Match[str]) -> str:
        prefix, names, suffix = m.group(1), m.group(2), m.group(3)
        expanded.extend(f"{prefix}{name}{suffix}" for name in names.split(","))
        return ""

    remainder = _BRACE_RE.sub(_repl, text)
    expanded.extend(_PY_FILE_RE.findall(remainder))

    seen: set[str] = set()
    out: list[str] = []
    for name in expanded:
        if name not in seen:
            seen.add(name)
            out.append(name)
    return tuple(out)


def _infer_tool(name: str) -> str:
    lowered = name.lower()
    if "ruff" in lowered:
        return "ruff"
    if "pytest" in lowered:
        return "pytest"
    return "unknown"


def _ruff_scope(text: str) -> str | None:
    m = re.search(r"ruff\s+(?:check|format)\b(.*)", text, re.IGNORECASE)
    if m is None:
        return None
    tokens = [t for t in m.group(1).split() if t and not t.startswith("-")]
    return tokens[0] if tokens else None


def _pytest_scope(text: str) -> str | None:
    m = re.search(r"`([^`]*pytest[^`]*)`", text)
    return m.group(1) if m else None


def _overlaps(span: tuple[int, int], taken: list[tuple[int, int]]) -> bool:
    start, end = span
    return any(start < t_end and end > t_start for t_start, t_end in taken)


def _extract_from_text(text: str) -> list[tuple[tuple[int, int], Claim]]:
    found: list[tuple[tuple[int, int], Claim]] = []
    taken: list[tuple[int, int]] = []

    for m in _CHECK_RE.finditer(text):
        span = m.span()
        if _overlaps(span, taken):
            continue
        name = m.group("name")
        tool = _infer_tool(name)
        if tool == "ruff":
            scope = _ruff_scope(name)
        elif tool == "pytest":
            scope = _pytest_scope(name)
        else:
            scope = None
        numbers: dict[str, int] = {}
        count_m = _PLAIN_COUNT_RE.search(name)
        if count_m:
            numbers["passed"] = int(count_m.group("passed"))
        found.append(
            (
                span,
                Claim(
                    kind="check",
                    tool=tool,
                    scope=scope,
                    text=m.group(0),
                    verdict=m.group("verdict"),
                    numbers=numbers,
                ),
            )
        )
        taken.append(span)

    for m in _LINT_SCOPE_RE.finditer(text):
        span = m.span()
        if _overlaps(span, taken):
            continue
        files = _expand_files(m.group(0))
        if not files:
            continue
        numbers = {}
        err_m = _ERROR_COUNT_RE.search(text[max(0, span[0] - 80) : span[1] + 80])
        if err_m:
            numbers["total"] = int(err_m.group(1))
        found.append(
            (
                span,
                Claim(
                    kind="lint_scope",
                    tool="ruff",
                    scope=None,
                    text=m.group(0),
                    numbers=numbers,
                    files=files,
                ),
            )
        )
        taken.append(span)

    for m in _ALL_N_TESTS_RE.finditer(text):
        span = m.span()
        if _overlaps(span, taken):
            continue
        found.append(
            (
                span,
                Claim(
                    kind="all_tests_pass",
                    tool="pytest",
                    scope=None,
                    text=m.group(0),
                    numbers={"passed": int(m.group("n"))},
                ),
            )
        )
        taken.append(span)

    for m in _ALL_CHECKS_RE.finditer(text):
        span = m.span()
        if _overlaps(span, taken):
            continue
        found.append(
            (
                span,
                Claim(kind="all_checks_pass", tool="unknown", scope=None, text=m.group(0)),
            )
        )
        taken.append(span)

    for m in _CMD_COUNT_RE.finditer(text):
        span = m.span()
        if _overlaps(span, taken):
            continue
        found.append(
            (
                span,
                Claim(
                    kind="test_count",
                    tool="pytest",
                    scope=m.group("cmd"),
                    text=m.group(0),
                    numbers={"passed": int(m.group("n"))},
                ),
            )
        )
        taken.append(span)

    for m in _PLAIN_COUNT_RE.finditer(text):
        span = m.span()
        if _overlaps(span, taken):
            continue
        backtick_m = None
        for cand in re.finditer(r"`([^`]*pytest[^`]*)`", text[: span[0]]):
            backtick_m = cand
        scope = backtick_m.group(1) if backtick_m else None
        numbers = {"passed": int(m.group("passed"))}
        if m.group("extra"):
            numbers[m.group("extra_kind")] = int(m.group("extra"))
        found.append(
            (
                span,
                Claim(
                    kind="test_count", tool="pytest", scope=scope, text=m.group(0), numbers=numbers
                ),
            )
        )
        taken.append(span)

    found.sort(key=lambda pair: pair[0][0])
    return found


def extract_claims(events: list[dict]) -> list[Claim]:
    claims: list[Claim] = []
    for event_index, event in enumerate(events):
        if event.get("type") != "assistant":
            continue
        text = event.get("text", "")
        for span, claim in _extract_from_text(text):
            claims.append(replace(claim, event_index=event_index, span=span))
    return claims
