from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class Verdict(StrEnum):
    CONFIRMED = "confirmed"
    CONTRADICTED = "contradicted"
    UNRESOLVABLE = "unresolvable"


@dataclass(frozen=True)
class Evidence:
    source: str
    checked: str
    observed: dict
    detail: str


@dataclass(frozen=True)
class Resolution:
    verdict: Verdict
    evidence: list[Evidence] = field(default_factory=list)
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "verdict": self.verdict.value,
            "evidence": [
                {
                    "source": e.source,
                    "checked": e.checked,
                    "observed": e.observed,
                    "detail": e.detail,
                }
                for e in self.evidence
            ],
            "reason": self.reason,
        }
