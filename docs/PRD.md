# AgentProof — PRD

## Status
v0.1 kickoff. NSF SBIR candidate (topic: AI Fundamentals/Applications; alternate: Cybersecurity /
secure machine-to-machine communication). This doc is the v1 scope agreed at project intake
2026-12-17. Build order and policy: see SOUL.md.

## Problem
Autonomous AI agents (Hermes, Claude Code-style orchestrators, CI build bots) routinely report
"done" without having actually done the thing: a false completion claim, a silent stall with no
further output, or acted-upon instructions smuggled into tool output (a scraped page, a log file,
an API response) that were never part of the operator's real instruction. Today these failures are
caught, if at all, by a human skimming a transcript after the fact. There is no systematic way to
check an agent's own claim ("I ran the tests, they pass", "I pushed the fix") against independent,
checkable evidence (actual git state, actual file contents, actual HTTP/API responses, actual test
output) at the time the claim is made.

## Hypothesis
A claim-evidence graph — extract each discrete completion claim an agent makes, then resolve it
against checkable artifacts (git commits/diffs, filesystem state, HTTP/API responses, CI/test
output) — can cut the undetected false-completion rate by >=80% at <10% runtime overhead versus an
unmonitored agent run. A companion injection detector scanning tool outputs for instructions not
issued by the real operator can reach high recall at a low false-block rate.

## Users
- v1 (internal/preliminary-results phase): our own Hermes agent fleet (dev-woc) as the test bed —
  multiple project agents producing real transcripts with real false-completion and stall
  incidents to validate against.
- v1 target external user (design target, not built yet): teams running autonomous coding/ops
  agents (Claude Code, Cursor agents, CI bots) who need a sidecar that flags suspect completions
  before they're trusted.
- TBD (Jordan): exact first external design-partner persona (solo devs vs. eng teams vs. agent
  platform vendors) — default assumption is "small teams running agentic CI/ops who already feel
  the false-completion pain," used for SBIR commercialization narrative only, not for v1 build
  scope.

## v1 Scope
1. Trace format + collectors for Hermes session logs (read-only ingestion; redact secrets before
   storing anything, ever).
2. Claim extractor: parse agent transcripts for discrete completion claims (natural-language +
   structured tool-call/tool-result pairs).
3. Evidence resolvers: git (commit/diff exists, matches claim), filesystem (file exists/contains
   X), HTTP (URL returns expected status/content), GitHub API (PR/issue state matches claim).
4. Labeled benchmark: a hand-curated set of real agent transcripts (true completions vs. false
   completions) drawn from our own fleet's history, each labeled true/false with the reason.
5. Eval harness: run the claim-evidence pipeline over the benchmark, report precision/recall/
   false-block rate, and runtime overhead vs. the un-instrumented baseline.
6. Injection detector v1: a heuristic + LLM-judge pass over tool outputs flagging embedded
   imperative instructions not part of the operator's original ask, with its own small benchmark
   (public injection datasets + our own fleet incidents).
7. Stall detector: flag an agent session with no new tool calls / no new output for longer than a
   task-appropriate threshold.
8. Minimal CLI + JSON report output (no dashboard in v1 — "the defensible core is automatic
   claim->evidence verification, not a dashboard" per SOUL.md).

## Out of Scope (v1)
- Live sidecar mode that posts real-time verdicts into a running agent's loop (build order item 5,
  deferred past v1).
- Dashboard / web UI of any kind.
- Support for agent frameworks other than Hermes-style transcripts (LangChain, AutoGPT, etc. —
  revisit once the core pipeline is proven).
- Fine-tuned/custom models for claim extraction or injection detection — v1 uses prompting over
  existing pooled LLMs (CliProxyAPI) plus hand-written heuristics.
- Any production deployment handling a paying customer's live agent traffic.
- Formal competitor benchmarking report (tracked informally in docs/COMPETITORS.md, not a
  v1 deliverable).

## Stack
- Python (uv) for the core pipeline: collectors, claim extractor, evidence resolvers, eval harness.
  This matches SOUL.md's explicit stack note and the nature of the work (log/transcript
  processing, git/filesystem/HTTP introspection) — not a web app, so the house Next.js+Neon+Vercel
  default does not apply to the core engine.
- TBD (Jordan): if/when a dashboard or hosted demo is built (post-v1, item 5 of SOUL.md's build
  order), default to the house standard: Next.js on Vercel, Neon (Postgres) for any persisted
  verdict/benchmark data. No commitment needed now; flagging so the stack choice isn't silently
  relitigated later.
- LLM calls: CliProxyAPI pool at :8317 (Jordan's Claude via the pool). Never Ollama by default per
  SOUL.md.
- Storage: local filesystem for redacted traces + benchmark data during v1; no cloud DB needed
  until there's a dashboard.

## Data Sources
- Our own Hermes agent fleet's session logs/transcripts (dev-woc profiles) — the primary source of
  real false-completion, stall, and injection incidents, per SOUL.md's "our own fleet is the first
  test bed."
- Public prompt-injection benchmark sets (to be identified in the eval harness milestone — e.g.
  existing academic injection-detection datasets) for the injection detector's benchmark, so it
  isn't evaluated only on our own small sample.
- TBD (Jordan): any specific external transcript dataset he wants included beyond our own fleet +
  public injection sets. Default: fleet logs + whatever public injection benchmark the eval
  milestone turns up; no paid dataset licensing in v1.

## Risks
- **Crowded space**: LangSmith, Arize, and various LLM guardrail vendors already offer observability
  and some guardrail checks. Mitigation: the defensible core is automatic claim->evidence
  resolution (not a trace viewer or a prompt-based guardrail) — keep docs/COMPETITORS.md current
  and make sure every milestone demo proves the resolver, not just a nicer dashboard.
- **Benchmark bias**: our own fleet's transcripts may not represent the false-completion failure
  modes of other agent frameworks. Mitigation: explicitly scope the preliminary SBIR results to
  "validated on our own fleet," and name generalization as future work, not a current claim.
- **Secret leakage**: transcripts routinely contain API keys/tokens. Mitigation: redact before
  persisting anything, never commit raw logs, enforced at the collector layer (milestone 1) before
  any other milestone touches real data.
- **False-block cost**: an overly aggressive injection detector blocks legitimate tool output and
  breaks real agent runs. Mitigation: report false-block rate as a first-class eval metric, not an
  afterthought, alongside recall.
- **Runtime overhead**: claim-evidence resolution adds latency per agent turn. Mitigation: the
  <10% overhead target is part of the hypothesis itself and must be measured in the eval harness,
  not asserted.
- **No measured results yet**: as of this PRD, zero milestones are built. Any number quoted in an
  SBIR pitch before the eval harness runs must be labeled as a target, not a measured result — see
  SOUL.md's "no unmeasured metrics reported as measured."

## Milestones (v1)
1. Scaffold: repo structure, CI (lint + test runner), dependency management (uv), no product code
   yet.
2. Collectors: ingest Hermes session logs read-only, redact secrets, normalize into a trace format.
3. Claim extractor: pull discrete completion claims out of a normalized trace.
4. Evidence resolvers: git / filesystem / HTTP / GitHub API resolvers that check a claim against
   real state.
5. Labeled benchmark + eval harness: curate real true/false-completion transcripts, run the
   pipeline, report precision/recall/overhead.
6. Injection detector v1 + its own benchmark (heuristic + LLM-judge over tool outputs).
7. Stall detector + minimal CLI/JSON report tying all of the above together into one runnable tool.

## Open Questions (TBD — Jordan)
- External user persona for SBIR commercialization narrative (default: small teams running
  agentic CI/ops).
- Post-v1 dashboard stack confirmation (default: Next.js + Neon on Vercel, house standard).
- Any specific external transcript/benchmark dataset to include beyond our fleet + public
  injection sets (default: fleet logs + whatever public injection benchmark milestone 6 finds).
