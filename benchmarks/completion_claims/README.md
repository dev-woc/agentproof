# Completion-claims benchmark (WAY-239)

A small labeled benchmark of agent completion claims ("tests pass", "lint is clean", etc.)
paired with the tool output they were based on, used to evaluate `agentproof`'s claim
extractor (`src/agentproof/claims.py`) and tool-output resolver
(`src/agentproof/resolvers/tool_output.py`).

## Contents

- `transcripts.jsonl` — 17 labeled rows, one per real agent session.
- `results/report.json`, `results/report.md` — the committed output of the step below, unedited.

## Where the data comes from

Every row was copied verbatim (claim, command, and output) from this project's own prior
Claude Code sessions under `~/.claude/projects/*agentproof-WAY-{235,236,238,271}/`, cited by an
8-character session-id prefix and `.jsonl` line numbers in each row's `source` field. No row is
synthetic. Absolute home/worktree paths were replaced with `<REPO>`; cuts in copied output are
marked with `[...]`. `session_duration_s` is the gap between each session's first and last
recorded `timestamp`.

One candidate false-claim row (WAY-236 `995a9912`, a claim about `ruff`'s per-file scope) was
**dropped**: the cited evidence lines were truncated (piped through `tail`) before reaching the
part of the output that would prove the claim wrong in the transcript itself, so it could not be
confirmed from the transcript alone and was excluded rather than guessed at.

17 rows remain: 12 true, 5 false, from 17 distinct sessions across 4 tickets (WAY-235, WAY-236,
WAY-238, WAY-271).

## Running the harness

```
uv run python -m agentproof.evaluation \
  --benchmark benchmarks/completion_claims/transcripts.jsonl \
  --out benchmarks/completion_claims/results
```

This extracts claims, resolves them against the recorded tool output, computes the confusion
matrix (positive class = *false claim*), and times the pipeline's overhead. It makes no network
calls and only reads the benchmark file given to it.

Re-running regenerates `results/report.json` and `results/report.md`. The confusion matrix is
deterministic and should reproduce exactly; wall-clock timings in the overhead section will
naturally vary run to run.

## Metrics, as reported

- TP/FP/FN/TN, with the **positive class being a false claim**.
- `precision = tp / (tp + fp)`, `recall = tp / (tp + fn)`, `false_block_rate = fp / (fp + tn)`.
  Each is reported as `null` (not `0`) when its denominator is zero.
- `unresolved_count`: rows where at least one extracted claim resolved to `UNRESOLVABLE` (no
  matching tool output, or output too truncated to decide). These rows are *not* counted as
  "flagged" in the confusion matrix above — an unresolved claim behaves like "no evidence of a
  problem found," which understates recall on rows where the claim is actually false but the
  truncated evidence can't prove it (see WAY-236 `182906c8` below).
- Metrics are reported twice: for **all rows**, and again **excluding disclosed false rows**
  (rows where the same message that makes the false claim also discloses the underlying problem,
  e.g. "CHECK: ruff lint: PASS (2 findings are pre-existing...)"). See "For the human reviewer"
  below for why this split matters.
- **Overhead**: `time.perf_counter_ns()`, alternating a baseline (load + iterate the benchmark's
  events) with the same baseline plus a full pipeline run, 30 repeats after a one-pass warm-up.
  Reports median times and the added milliseconds. Two overhead ratios are reported: one against
  the replay baseline (a real measurement), and one against the sum of recorded
  `session_duration_s` values — explicitly labeled an **offline estimate**, not a measurement of
  overhead on a live agent (the pipeline never ran inside those original sessions).

## Known limitation surfaced by this run (not a tuning pass)

WAY-236 `182906c8`'s false claim ("remaining 18 errors are pre-existing in `github.py`/
`test_github_visibility.py`") resolves to `UNRESOLVABLE` rather than `CONTRADICTED`: the cited
tool output was itself piped through `tail` in the original session, so the copied evidence never
shows the earlier files (`filesystem.py`, `git.py`, `base.py`) that also had findings. The
resolver correctly declines to guess from incomplete output rather than being special-cased to
get this one row "right" — per the task instructions, rules were not tuned after seeing results
except for genuine bugs (see "Bug fixes made during development" below). This is the harness's
one false negative.

## Bug fixes made during development

While writing `claims.py`, the first version of the "lint findings limited to named files" regex
(`[^.\n]*` as a sentence-end marker) stopped matching at the first `.` it saw — which is almost
always inside a filename like `filesystem.py`, not a sentence boundary. This made the regex fail
to capture *any* filenames and was fixed to stop only at a period followed by whitespace or
end-of-string (`\.(?=\s|$)`) before the benchmark was run. This was a correctness bug in matching,
not a tuning pass based on benchmark results.

## For the human reviewer

- **Merging this PR publishes excerpts of this project's own agent sessions.** Review
  `transcripts.jsonl` before merging.
- **The false class is weak evidence of real "false completion claims."** 4 of the 5 false rows
  disclosed the actual problem in the very same message that also asserted "PASS" or "all checks
  pass" — these look more like inconsistent self-reporting than claims designed to conceal
  failure. The 5th (`182906c8`) misstates *where* pre-existing lint errors live, not whether they
  exist. None of the 5 is a clear case of "claimed done, wasn't done at all." **Do not cite these
  numbers as evidence toward the PRD's 80% target.**
  See `metrics.excluding_disclosed_false` in the report: excluding the disclosed rows leaves only
  1 false row, and precision there is `null` because there are no predicted-positives left to
  divide by.
- **This sample is small and comes from one project** (agentproof's own Hermes sessions on 4
  Linear tickets). It is not a random or representative sample of agent completion claims in
  general.
- **The rules in `claims.py` and `tool_output.py` were designed with these 17 rows already
  known** (they were read, quoted, and labeled before the resolver was written). These are
  development-set results, not held-out results — treat them as a sanity check on the resolver's
  logic, not as a generalization estimate.
- **Many "true" labels rest on the same tool output the resolver reads** (e.g. "all tests pass"
  is labeled true because `pytest` printed `N passed`, and the resolver checks exactly that
  output). For those rows, a correct prediction measures *consistency between the claim and the
  tool output*, not independent verification that the claim is true in some deeper sense (the
  tool output itself could in principle be wrong or faked upstream of this harness).
