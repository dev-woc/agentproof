# AgentProof 🔍

Runtime verification for autonomous AI agents: checks what an agent CLAIMS it did against
independent evidence (git, filesystem, HTTP/API state, test output), flags silent stalls, and
detects instructions injected through tool output before they're acted on.

NSF SBIR candidate (topic: AI Fundamentals/Applications; alternate: Cybersecurity / secure
machine-to-machine communication). Our own Hermes agent fleet is the first test bed.

See [docs/PRD.md](docs/PRD.md) for problem statement, v1 scope, stack, data sources, risks, and
milestones.

## Status

Kickoff stage. No code yet — see PRD milestones and the project's Linear issues (team WAY) for
current build order.

## Stack

Python (uv). LLM calls route through the CliProxyAPI pool. No dashboard in v1; a future hosted
demo would use the house default (Next.js + Neon on Vercel).

## Boundaries

- Never commits raw agent transcripts/logs (secrets risk) — always redacted first.
- Read-only toward other Hermes agents' own files.
- No metric is reported as measured until the eval harness actually produced it.
