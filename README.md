# AgentProof 🔍

Runtime verification for autonomous AI agents: checks what an agent CLAIMS it did against
independent evidence (git, filesystem, HTTP/API state, test output), flags silent stalls, and
detects instructions injected through tool output before they're acted on.

NSF SBIR candidate (topic: AI Fundamentals/Applications; alternate: Cybersecurity / secure
machine-to-machine communication). Our own Hermes agent fleet is the first test bed.

See [docs/PRD.md](docs/PRD.md) for problem statement, v1 scope, stack, data sources, risks, and
milestones.

## Status

Kickoff stage. See PRD milestones and the project's Linear issues (team WAY) for current build
order.

## Evidence resolvers

`src/agentproof/resolvers/` checks a discrete claim against real, independently observable state.
Each `resolve_*` function returns a `Resolution` with a `verdict`:

- `confirmed` — the real state matches the claim.
- `contradicted` — the check ran fine and the real state disagrees with the claim.
- `unresolvable` — the check itself couldn't run (missing binary, bad path, network/DNS error,
  timeout, rate limit, 5xx) — never used just because a claim turned out false.

Modules:

- `git.py` — commit existence, commit message content, whether a diff touched/added given text to
  a path, and whether a local branch has been pushed to a remote. Shells out to `git` via
  `subprocess.run(..., shell=False)`.
- `filesystem.py` — file existence, file content (substring or regex), and file absence.
- `http.py` — fetches a URL via stdlib `urllib` and checks status/content. `follow_redirects=False`
  stops at the first redirect response instead of following it, so a claimed redirect status
  (e.g. 301/302) can itself be confirmed.
- `github.py` — checks PR/issue state via the GitHub REST API. `GITHUB_TOKEN` is optional; without
  it, requests are unauthenticated and limited to 60 requests/hour per IP. A 404 on a PR or issue
  counts as contradicted only when the repo itself is visible (a follow-up `GET /repos/{owner}/{repo}`
  returns 200); if the repo is also 404 (GitHub hides private repos behind 404 rather than 403),
  the result is unresolvable, since that 404 can't distinguish "doesn't exist" from "exists but
  not visible to us".

## Stack

Python (uv). LLM calls route through the CliProxyAPI pool. No dashboard in v1; a future hosted
demo would use the house default (Next.js + Neon on Vercel).

## Boundaries

- Never commits raw agent transcripts/logs (secrets risk) — always redacted first.
- Read-only toward other Hermes agents' own files.
- No metric is reported as measured until the eval harness actually produced it.
