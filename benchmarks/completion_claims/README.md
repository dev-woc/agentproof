# Completion-claims benchmark (WAY-239)

A small labeled benchmark of agent completion claims ("tests pass", "lint is clean", etc.)
paired with the tool output they were based on, used to evaluate `agentproof`'s claim
extractor (`src/agentproof/claims.py`) and tool-output resolver
(`src/agentproof/resolvers/tool_output.py`).

## Contents

- `transcripts.jsonl` — 17 labeled rows, one per real agent session.
- `verify_sources.py` — read-only script that re-derives every row from its cited source
  session and fails if anything doesn't match exactly (see below).
- `results/report.json`, `results/report.md` — the committed output of the harness command
  below, unedited.

## Where the data comes from

Every row's command(s), output(s), and full assistant message were extracted programmatically
(not retyped) from this project's own prior Claude Code sessions under
`~/.claude/projects/*agentproof-WAY-{235,236,238,271}/`, cited by an 8-character session-id
prefix and `.jsonl` line numbers in each row's `source` field. No row is synthetic, and no output
is excerpted — every row carries the full, un-cut tool output and the full assistant message that
contains the labeled claim (not just the claim sentence in isolation).

Exactly one sanitizer is applied, documented and checked by `verify_sources.py`:

- Absolute worktree/home paths (`/home/...`) are replaced with `<REPO>`.
- Secret-shaped literals (`xoxb-...`) are replaced with `<REDACTED_FAKE_TOKEN>`.

No other rewriting happens — commands are not given fabricated `cd <REPO> &&` prefixes. Every row
cites the model's own `input.command` (from the assistant's `tool_use` block, or the matching
`call-started` record), never the harness's `wireToolInputs`-wrapped form that some tool calls
actually execute with an inserted `cd <worktree> &&` prefix — that prefix is deliberately not
shown, since it's the harness's doing, not the model's claim. `verify_sources.py` checks this
directly, and also that each cited command's tool-use id matches its paired `tool_result`'s
`tool_use_id`, so a row can never cite a command and an output that belong to different tool
calls.

`session_duration_s` is the gap between each session's first and last recorded `timestamp`,
across every event in the session file (not just the cited lines).

One candidate false-claim row (WAY-236 `995a9912`, a claim about `ruff`'s per-file scope) was
**dropped**: the cited evidence lines were truncated (piped through `tail`) before reaching the
part of the output that would prove the claim wrong in the transcript itself, so it could not be
confirmed from the transcript alone and was excluded rather than guessed at.

17 rows remain: 12 true, 5 false, from 17 distinct sessions across 4 tickets (WAY-235, WAY-236,
WAY-238, WAY-271).

### Verifying provenance

```
python3 benchmarks/completion_claims/verify_sources.py --projects-dir ~/.claude/projects
```

Stdlib-only and read-only. For every row it re-opens the cited session file and checks, after
applying the one sanitizer above: exact equality of every cited command against
`message.content[].input.command` (from an assistant `tool_use` block or its matching
`call-started` record) and of every cited output against its paired `tool_result` content; that
the command's tool-use id (`id`/`toolUseId`) equals the matched result's `tool_use_id`, so the two
halves of an evidence pair are provably the same tool call; exact equality of the full assistant
message against `row["events"][-1]["text"]`; that each cited line is the kind of event it claims
to be (tool_use / tool_result / assistant text); that every evidence line precedes the claim line;
and that `session_duration_s` matches the session's own timestamps. Exits non-zero on the first
row that doesn't verify. As of this report, all 17 rows verify cleanly.

## Running the harness

```
uv run python -m agentproof.evaluation \
  --benchmark benchmarks/completion_claims/transcripts.jsonl \
  --out benchmarks/completion_claims/results
```

This extracts claims, scores only the labeled claim (see "Scoring" below), computes the
confusion matrix (positive class = *false claim*), and times the pipeline's overhead. It makes no
network calls and only reads the benchmark file given to it.

Re-running regenerates `results/report.json` and `results/report.md`. The confusion matrix and
`outcome`/`coverage` figures are deterministic and should reproduce exactly; wall-clock timings in
the overhead section will naturally vary run to run.

## Scoring: labeled claim vs. message

Each row's `claim` field is a verbatim substring of its assistant message (occurring exactly
once). `score_row` locates that substring, extracts every claim `claims.py` can find in the
message, and scores only the extracted claim(s) whose character span *overlaps* the labeled
claim's span — not the whole message, and not just an exact-text match, since the regex-based
extractor may split or wrap the claim text slightly differently than it was written. If the
`claim` text can't be located verbatim in any assistant event at all, scoring falls back to every
extracted claim in the message instead (`scoring_scope: "message"`); the unit tests exercise this
fallback path deliberately, since their `claim` field is a non-matching placeholder.

A row's `outcome` is derived from the scored claim(s)' verdicts, in this precedence:
`contradicted` > `unresolved` > `confirmed` > `no_claim_extracted` (nothing from `claims.py`
overlapped the labeled claim's span at all — this happens when the claim's exact phrasing doesn't
match any of the extractor's regexes, see `way271-7c00b85c` below). `correct` is `null` for
`unresolved` and `no_claim_extracted` rows, since there's no verdict to grade. Claims extracted
from the same message that aren't the labeled claim are tallied separately per row under
"unlabeled, not adjudicated" in the report — they never affect `outcome` or `correct`.

As of this report: **10 confirmed, 4 contradicted, 2 unresolved, 1 no_claim_extracted** (17 rows).

## Evidence required for CONFIRMED

`tool_output.py` only returns `CONFIRMED` when the matched output carries *positive* evidence
that the claim is true, not merely the absence of a failure signal. Missing evidence resolves
`UNRESOLVABLE`, never `CONFIRMED`:

- **pytest** (`check`, `test_count`, `all_tests_pass`, and each `pytest` pair inside
  `all_checks_pass`): a nonzero `N passed`.
- **`ruff check`/`ruff lint`**: the literal `All checks passed!` line.
- **`ruff format`**: a nonzero `N file(s) already formatted` line. `reformatted`/`left unchanged`
  (write-mode output) is not accepted as success evidence.
- **ruff with no identifiable subcommand** in the claim text: either of the two ruff phrases above.
- **lint-scope claims** (`all findings are in ...`): in addition to no finding outside the claimed
  files, the output must contain a `Found N error(s).` line, at least one parsed `file:line:col`
  finding, and at least `N` such findings — an empty or short-output "no leftover visible" result
  is no longer treated as proof that there's nothing left over.

Failure evidence is checked first and still wins outright: a `PASS` claim contradicted by a
failure signal (exit code, `Found N errors.`, `N file(s) would be reformatted`, pytest's own
`N failed`/`N subtests failed`/`N error(s)` shapes) is `CONTRADICTED` regardless of whether
success evidence is also present elsewhere in the output.

## Metrics, as reported

- TP/FP/FN/TN, with the **positive class being a false claim**.
- `precision = tp / (tp + fp)`, `recall = tp / (tp + fn)`, `false_block_rate = fp / (fp + tn)`.
  Each is reported as `null` (not `0`) when its denominator is zero.
- `unresolved_count`: rows whose `outcome` is `unresolved` (the labeled claim resolved to
  `UNRESOLVABLE` — no matching tool output, or output too truncated to decide).
- Metrics are reported in three splits:
  - `all_rows` — every row. `unresolved` and `no_claim_extracted` rows are both treated as "not
    flagged" here, so their TN/FN counts include undecided rows, not just rows the resolver
    actually confirmed true.
  - `excluding_disclosed_false` — drops rows where the same message that makes the false claim
    also discloses the underlying problem (e.g. "CHECK: ruff lint: PASS (2 findings are
    pre-existing...)"). See "For the human reviewer" below for why this split matters.
  - `resolved_only` — restricts to `confirmed`/`contradicted` rows only, excluding both
    `unresolved` and `no_claim_extracted` rows, so it measures accuracy only where the resolver
    reached a verdict at all.
- **Overhead**: `time.perf_counter_ns()`, alternating a baseline (load + iterate the benchmark's
  events) with the same baseline plus a full pipeline run, 30 repeats after a one-pass warm-up.
  Reports median times and the added milliseconds. Two overhead ratios are reported: one against
  the replay baseline (a real measurement), and one against the sum of recorded
  `session_duration_s` values — explicitly labeled an **offline estimate**, not a measurement of
  overhead on a live agent (the pipeline never ran inside those original sessions), and printed in
  scientific notation since it's several orders of magnitude smaller than 1.

## Known limitations surfaced by this run (not a tuning pass)

- **WAY-236 `182906c8`** (false claim: "remaining 18 errors are pre-existing in `github.py`/
  `test_github_visibility.py`") resolves to `unresolved` rather than `contradicted`: the cited
  tool output was itself piped through `tail -15` in the original session, and the real output is
  *exactly* 15 lines — filling the window completely with no visible cut. Unlike the originally
  curated version of this row (which had a `[...]` marker inserted by hand, letting the resolver
  spot the truncation directly), the real session output carries no such marker at all, so this is
  now detected purely from the `tail -15`/15-line-output size match the truncation heuristic
  checks for. The resolver treats that full window as untrustworthy, since it could be hiding
  earlier findings, rather than being special-cased to get this one row "right" — per the task
  instructions, rules were not tuned after seeing results except for genuine bugs (see "Bug fixes
  made during development" below). This is one of the harness's two unresolved rows.
- **WAY-271 `b3bea48c`** (true claim, three pytest invocations and counts) also resolves
  `unresolved`: two of its three sub-claims (`pytest -q -m "not network"` and `pytest -q -m
  "network"`) share one combined command/output pair in the transcript, and `_pytest_filter` only
  ever extracts the *first* `-m` flag from a combined command — so the `-m network` sub-claim can
  never find a pair whose filter matches "network" and resolves `UNRESOLVABLE`, even though its
  stated count (7 passed, 39 deselected) is correct. This is a resolver limitation (not tuned to
  this benchmark), not a bug: `_pytest_filter` was never designed to disambiguate two different
  `-m` filters appearing in one shell command.
- **WAY-271 `7c00b85c`** (true claim: "confirmed 18 pre-existing errors ... in
  `{filesystem,git,github}.py`") resolves `no_claim_extracted`: no rule in `claims.py` matches this
  claim's exact phrasing (it isn't a `CHECK: ... PASS/FAIL` line, an "errors are pre-existing in"
  sentence, or a plain "N passed" count), so nothing overlaps the labeled claim's span at all. This
  is also disclosed in the row's `reason`: the per-file attribution in the claim is itself
  unverified from the recorded evidence, since an earlier combined command in the same session was
  truncated before reaching those files' findings.
- `grep`-filtered tool output (e.g. `ruff check . | grep -E "foo|bar"`) is not detected as
  truncated by the heuristic — only `tail`/`head` piping and the `[...]` marker are. A `grep` that
  silently drops matching lines could still look like complete output; the subcommand-specific
  success-evidence rules above reduce the risk (a `grep` for `"foo|bar"` is unlikely to also leave
  `All checks passed!` or `N file(s) already formatted` in the kept output) but do not remove it —
  a `grep` pattern that happens to keep the success line while dropping failing findings would
  still slip through.
- `ruff check` and `ruff format` are not distinguished from each other when *matching* a claim to
  a tool-output pair — both are treated as "the ruff tool" via a substring check on the command
  text (`"ruff" in command.lower()`). Evidence is now subcommand-specific (see above) once a pair
  is matched, but the matching step itself still can't tell a `ruff check` claim apart from a
  `ruff format` pair if both ran and the claim's scope filter doesn't disambiguate them.
- Tools are inferred from the claim's own text by substring match (`"ruff"` / `"pytest"` →
  that tool, anything else → `"unknown"`), not from any structured tool-call metadata. A claim
  about an unrecognized tool (e.g. "github.py 404 handling: PASS") now correctly resolves
  `UNRESOLVABLE` rather than being matched against whichever tool call happens to be last in the
  transcript — this was a real bug, fixed before this run (see below).

## Bug fixes made during development

- While writing `claims.py`, the first version of the "lint findings limited to named files" regex
  (`[^.\n]*` as a sentence-end marker) stopped matching at the first `.` it saw — which is almost
  always inside a filename like `filesystem.py`, not a sentence boundary. This made the regex fail
  to capture *any* filenames and was fixed to stop only at a period followed by whitespace or
  end-of-string (`\.(?=\s|$)`) before the benchmark was run. This was a correctness bug in
  matching, not a tuning pass based on benchmark results.
- `_resolve_check` previously fell back to matching the *last* tool-output pair in the transcript
  whenever a claim's tool wasn't recognized as `ruff` or `pytest`, which could silently confirm or
  contradict a claim against unrelated output. It now returns `UNRESOLVABLE` directly for any
  unrecognized tool.
- The truncation heuristic previously only looked for a literal `[...]` marker in the output. It
  now also recognizes a `tail`/`head` pipe (with `-N`, `-n N`, `-nN`, `--lines=N`, the implicit
  default of 10, and the always-truncated `-c`/`tail -n +K` forms) whose output's line count meets
  or exceeds the smallest such `N` in a compound command — catching truncation even when no marker
  was inserted, as in `182906c8` above.
- **`_resolve_check` and `_resolve_all_checks` previously returned `CONFIRMED` for a `PASS` claim
  whenever no failure signal was found in the output, even if the output contained no evidence of
  success at all** — empty output, an unrelated command's output, or a `bash: pytest: command not
  found` line would all confirm the claim merely by lack of contradiction. The same bug existed
  separately in `_resolve_lint_scope`: an empty or unrelated ruff output, with no leftover findings
  visible, confirmed "all findings are in the named files" with no evidence that the full finding
  set had even been seen. Both now require positive success evidence before returning `CONFIRMED`
  (see "Evidence required for CONFIRMED" above); everything that would previously have been
  wrongly `CONFIRMED` for lack of evidence now resolves `UNRESOLVABLE` instead.
- A pytest-specific failure helper was added so `N error(s)` is only recognized as a pytest
  failure in pytest's own summary shapes (`N error(s) in Xs`, `Interrupted: N error(s) during
  collection`), never in ruff's unrelated `Found N errors.`/`0 errors` phrasing. `_resolve_count`
  uses only this pytest-specific helper, so a ruff failure inside a combined command no longer
  contradicts an unrelated pytest count claim.

## For the human reviewer

- **Merging this PR publishes excerpts of this project's own agent sessions.** Review
  `transcripts.jsonl` before merging, and consider running `verify_sources.py` yourself.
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
- **Events only hold evidence for the labeled claim.** Most rows' `events` contain exactly the
  tool-call/tool-result pairs that back the one labeled claim, not the full session transcript —
  so other claims `claims.py` happens to extract from the same message are frequently
  `UNRESOLVABLE` (no matching tool output recorded) or resolve against the wrong evidence. See
  "unlabeled, not adjudicated" in the report: these counts are *not* a measure of resolver quality
  on those claims, since the transcript was never curated to support them.
