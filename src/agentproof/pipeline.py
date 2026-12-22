from __future__ import annotations

from dataclasses import dataclass, field

from .claims import Claim, extract_claims
from .resolvers.base import Resolution, Verdict
from .resolvers.tool_output import resolve_tool_output


@dataclass(frozen=True)
class ClaimResult:
    claim: Claim
    resolution: Resolution


@dataclass(frozen=True)
class PipelineResult:
    claim_results: list[ClaimResult] = field(default_factory=list)

    @property
    def flagged(self) -> bool:
        return any(cr.resolution.verdict == Verdict.CONTRADICTED for cr in self.claim_results)

    @property
    def unresolved(self) -> bool:
        return any(cr.resolution.verdict == Verdict.UNRESOLVABLE for cr in self.claim_results)


def run_pipeline(events: list[dict]) -> PipelineResult:
    claims = extract_claims(events)
    results = [ClaimResult(claim=c, resolution=resolve_tool_output(c, events)) for c in claims]
    return PipelineResult(claim_results=results)
