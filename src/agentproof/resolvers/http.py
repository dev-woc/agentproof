from __future__ import annotations

import urllib.error
import urllib.request
from urllib.parse import urlparse

from .base import Evidence, Resolution, Verdict

_USER_AGENT = "agentproof-resolver/0.1"


def _unresolvable(checked: str, detail: str, observed: dict | None = None) -> Resolution:
    return Resolution(
        verdict=Verdict.UNRESOLVABLE,
        evidence=[Evidence("http", checked, observed or {}, detail)],
        reason=detail,
    )


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def resolve_url(
    url: str,
    *,
    expected_status: int = 200,
    contains: str | None = None,
    timeout: float = 10.0,
    max_bytes: int = 1_000_000,
    follow_redirects: bool = True,
) -> Resolution:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return _unresolvable(url, f"unsupported scheme: {parsed.scheme!r}")

    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})

    status = None
    final_url = url
    content_type = ""
    location = None
    body = b""
    try:
        try:
            if follow_redirects:
                opened = urllib.request.urlopen(request, timeout=timeout)
            else:
                opener = urllib.request.build_opener(_NoRedirectHandler)
                opened = opener.open(request, timeout=timeout)
            with opened as response:
                status = response.status
                final_url = response.geturl()
                content_type = response.headers.get("Content-Type", "")
                location = response.headers.get("Location")
                body = response.read(max_bytes + 1)
        except urllib.error.HTTPError as exc:
            status = exc.code
            final_url = exc.geturl() or url
            content_type = exc.headers.get("Content-Type", "") if exc.headers else ""
            location = exc.headers.get("Location") if exc.headers else None
            body = exc.read(max_bytes + 1)
    except urllib.error.URLError as exc:
        return _unresolvable(url, f"network error: {exc.reason}")
    except TimeoutError:
        return _unresolvable(url, "request timed out")
    except OSError as exc:
        return _unresolvable(url, f"socket error: {exc}")

    truncated = len(body) > max_bytes
    body = body[:max_bytes]
    text_body = body.decode("utf-8", errors="replace")
    excerpt = text_body[:500]

    observed = {
        "final_url": final_url,
        "status": status,
        "content_type": content_type,
        "body_excerpt": excerpt,
        "truncated": truncated,
        "redirected": final_url != url,
        "location": location,
    }

    if status != expected_status:
        return Resolution(
            verdict=Verdict.CONTRADICTED,
            evidence=[
                Evidence("http", url, observed, f"expected status {expected_status}, got {status}")
            ],
            reason=f"status mismatch: expected {expected_status}, got {status}",
        )

    if contains is not None and contains not in text_body:
        return Resolution(
            verdict=Verdict.CONTRADICTED,
            evidence=[Evidence("http", url, observed, f"body does not contain {contains!r}")],
            reason="body did not contain expected text",
        )

    return Resolution(
        verdict=Verdict.CONFIRMED,
        evidence=[Evidence("http", url, observed, f"{url} matched expectations")],
        reason="status and content matched",
    )
