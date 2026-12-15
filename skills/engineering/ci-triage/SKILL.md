---
name: ci-triage
description: "Use when a CI run, nightly run or scheduled end-to-end run is red and the user wants to know why. It reads the structured test results, groups the failures by root cause, re-runs only the failing tests to separate flakes from real bugs, and writes a classified report. For a confirmed real bug it proposes the smallest fix with a regression test and, after the user's OK, opens a draft PR. Stack-agnostic: works from JUnit XML, a JSON reporter file or `gh run view --log-failed`. Examples: \"triage the CI failures\", \"the nightly is red\", \"why did the build fail overnight\", \"figure out what broke\", \"is this test flaky\", \"CI is failing on main\", \"/ci-triage\". Not for review feedback on a PR (use `address-review`) and not for a Sonar quality gate (use `sonar-gate`)."
---

# ci-triage: from a red run to a classified report and a fix

Turn a red CI run into a report that says, for each failure, whether it is a
flake or a real bug, why it happened, and what to do. For a confirmed real bug,
propose the smallest fix and a regression test, and open a draft PR after the
user's OK.

The skill works from whatever structured results the test runner writes. It
does not depend on one framework.

## 1. The prior

Before you read any log, find out whether code changed since the last green run.

1. List recent runs: `gh run list --branch <branch> --limit 20`. Find the last
   green run and the failing run. Note both commit SHAs.
2. List the commits between them: `git log --oneline <last-green-sha>..<failing-sha>`.

Then set the first question:

- **Nothing changed.** A new failure is one of three things: a flake, an
  upstream or platform change (a dependency, a third-party service, a browser,
  a base image), or data and environment drift.
- **Code changed.** The changed commits are the first suspects. Read their diff
  before anything else.

The prior sets the first question to ask. It does not replace evidence. A
failure after a code change can still be a flake, and a failure with no code
change can still be a bug that a new input exposed.

## 2. Inputs

Read the structured results before anything else.

| Source | How to get it | Use it for |
| ------ | ------------- | ---------- |
| Structured result file | The runner's JUnit XML or JSON reporter file. Download it with `gh run download <run-id>`, or read it from the workspace. | The list of failures, with file, name, message and duration. Start here. |
| Failed-job log | `gh run view <run-id> --log-failed` | Setup errors, crashes and anything that happened outside a test. |
| Traces and screenshots | Artifacts the runner saved, when it saves them. | What the page, process or request looked like at the failure. |
| Test source | The repo, at the failing commit. | The assertion, the fixture and what the test assumes. |

Do not scrape an HTML report when a structured file exists. If the run saved no
structured file, say so in the report and work from the log.

## 3. Parse and group

For each failure, record:

- the test file
- the test name
- the error message
- the failing assertion

Group failures that share a likely root cause: the same error signature, the
same module or the same fixture. Do one investigation per group, not one per
test. A setup crash that fails 40 tests is one group.

When the run saved JUnit XML, a Playwright JSON report or a Jest JSON report
(`--json`), let the bundled script do the first grouping:

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/cluster_failures.py <result files...>
```

It prints one JSON object:

- `files`: per input, the format it detected and how many failures it found,
  or why it could not read it.
- `failures` and `flaky`: tests that passed on a retry (Playwright marks them)
  are listed apart and not grouped.
- `groups`, biggest first: `size`, a cleaned `signature` (colour codes,
  numbers, hex ids, UUIDs and absolute paths replaced, so "timeout 5012ms" and
  "timeout 5398ms" match), the `files`, up to 10 `tests`, one raw `example`
  message and the top `words`.

Failures land in one group when their cleaned messages share most of their
words (`--threshold 0.6` by default; raise it to split groups, lower it to
merge). Treat the groups as a first cut: read one example per group, split a
group whose examples point to different causes, and merge groups that share a
fixture or module the message does not name. A file it could not read makes
it exit 1; say so and read that file by hand.

## 4. Classify: flake or real

Before you re-run, confirm the tests target a non-production environment and
have no side effects on shared data. Ask the user when unsure.

Re-run only the failing tests. Never re-run the whole suite. Use the runner's
filter for a file or a test name, on the failing commit.

Never use the user's working tree for a re-run at another commit: it may hold
uncommitted work. Add a temporary detached worktree at the failing SHA, re-run
there, then remove the worktree. The `trap` removes it on every exit path, also
when the run fails or is interrupted. Run these lines and the tests in one
shell invocation, because the trap fires when that shell exits.

```bash
tmp=$(mktemp -d)
git worktree add --detach "$tmp" <failing-sha>
trap 'git worktree remove --force "$tmp"' EXIT
# run only the failing tests inside "$tmp"
```

The one exception: when the failing commit is already the checked-out `HEAD`
and `git status --porcelain` prints nothing, re-run in place.

- **Passes on re-run, no code change:** a flake. Record it with its test name
  and the error from the failed attempt.
- **Fails again with the same error:** a real failure. Go to step 5.
- **Fails again with a different error:** treat the group as real and read both
  errors. The second one may be the true cause.

When the same test has flaked on several recent runs, treat it as a stability
bug, not as noise. Check the earlier runs' result files or logs, and propose
hardening: a fix for a race, an unstable ordering, shared state or a hidden
dependency on time.

Re-run once, or a few times if the failure looks rare. Do not loop until
something passes.

## 5. Root cause

For each real failure, name the cause. These buckets are the common cases, not
a full list:

| Bucket | Meaning |
| ------ | ------- |
| Product code | The product is wrong. The test is right. |
| Test code or fixture | The product is right and the test's assumption moved. |
| Upstream or platform change | A dependency, browser, base image or runtime changed under the code. |
| Data or environment drift | Test data, a seed, a clock, a locale, a quota in a shared environment. |
| External, not our code | A service is down, auth or credentials failed, a quota was hit. |
| Cannot localize | The evidence does not point to one cause. |

Rules for the last two:

- **External:** deliver a diagnosis only. Never invent a code change to hide an
  environmental failure. Say what is down or expired and who can fix it.
- **Cannot localize:** report how far the evidence goes, what you ruled out and
  what you would check next. Then escalate to the user. Do not guess a fix.

## 6. Fix and regression guard

Never make the fix in the user's working tree. Fetch, then add a new worktree
from the latest default branch. It stays detached until the user approves the
PR (step 7). Note its path: the fix, the guard and the checks below run there.

```bash
git fetch origin
fix=$(mktemp -d)
git worktree add --detach "$fix" origin/<default-branch>
```

Make the smallest fix for the root cause, not for the symptom.

Every fix adds or tightens a test that would catch this exact break. A fix
without one is incomplete. If no test is possible, say why in the report.

Check the guard: it must fail without the fix and pass with it.

Verify before you deliver:

1. Re-run the affected tests.
2. Run the repo's lint and typecheck commands. Find them in the CI config, the
   `package.json` scripts, the `Makefile` or the contributing guide.

Do not re-run the full suite to confirm green. CI does that on the PR.

## 7. Deliver

Hard rules:

- Ask before you push, unless the user's request already asked for a PR.
  First show the diagnosis and the fix diff in chat. Create the branch, push
  and open the draft PR only after the user's OK.
- A question about a failure ("why did the build fail overnight", "is this
  test flaky") is answered with the report, not with a PR. Offer the PR at the
  end of the report.
- Create the branch in the fix worktree from step 6 (`git switch -c <branch>`),
  so it starts from the latest default branch. Never commit to the default
  branch. Never use the user's working tree.
- Open the PR as a draft. Never mark it ready.
<!-- shared:never-merge -->
- **Never merge without explicit approval.** Merging is always a manual,
  user-approved action. Opening, reviewing, or fixing a PR never implies
  permission to merge, and neither does green CI, an approving review, or "looks
  good". Merge only on a clear instruction to merge this PR now, such as "merge
  it". This holds in auto/bypass permission modes and in background jobs too.
<!-- /shared:never-merge -->
<!-- shared:footer-text -->
- **Footer text.** The attribution footer is the user's Claude Code
  `attribution.pr` setting, used word for word. If the session already shows
  Claude Code's attribution guidance for pull requests, follow it: Claude Code
  has read every settings file for it. Otherwise take the value from the first
  of these files that sets it, from the repo root:
  `.claude/settings.local.json`, `.claude/settings.json`,
  `~/.claude/settings.json`.

  ```bash
  for f in .claude/settings.local.json .claude/settings.json ~/.claude/settings.json; do
    [ -f "$f" ] && v=$(jq -c '.attribution.pr // null' "$f" 2>/dev/null) &&
      [ "$v" != null ] && { echo "$v"; break; }
  done
  ```

  If no file sets it, use the default
  `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
  An empty string (`""`) turns the footer off. Then add no footer to PR
  bodies, comments or replies.
<!-- /shared:footer-text -->
- Never force-push without the user's confirmation.
- For a group whose fix is not confident, deliver the diagnosis only. When no
  group has a confident fix, open no PR.
- When no PR is opened for a real, external or cannot-localize failure, give
  the same report in chat.

When the `open-pr` skill is installed, it pushes the branch and opens the
draft PR. Pass it the filled template below as the PR's summary; `open-pr`
writes the rest of the body. Otherwise push the branch and run
`gh pr create --draft` with the filled template as the whole body.

Once the PR is open, remove the fix worktree: `git worktree remove "$fix"`.
When the user declines the PR, give them the worktree's path and leave it.

Use this template for the PR body:

```markdown
## Result
Passed: <n>, failed: <n>, flaky: <n>, skipped: <n>. Run: <link to the run>.

## Failures
### <group name>
- Test: <file> / <test name>
- Classification: flake | real
- Root cause: <bucket and one-sentence reason>
- Fix: <what changed> | diagnosis only
- Regression guard: <test added or tightened> | none, because <reason>

## Verification
<The tests you re-ran, and the lint and typecheck commands, with their result.>

## Needs human attention
<Anything the user must decide or do: external causes, a skipped test, a
low-confidence call, a flake that keeps coming back.>

<Footer from "Footer text"; by default 🤖 Generated with [Claude Code](https://claude.com/claude-code). Footer off: drop this line.>
```

A bare `#N` in a PR body links to that issue or PR. Use `#N` only for a real
cross-reference. Otherwise write the word ("test 2"), escape it (`\#2`) or put
it in backticks.

When every failure was a flake, open no PR. Give the same summary in chat.
Offer to post it to a tracking issue, and post only on the user's OK.

## 8. What not to do

- Do not re-run the full suite to confirm green.
- Do not widen a timeout or add a retry as the fix for a deterministic failure.
  That hides the bug.
- Do not skip or disable a failing test as a fix. The one exception is a known
  failure that is tracked separately. Then say so under "Needs human attention".
- Do not edit shared test data.

## 9. Failure visibility

The user notices this skill got it wrong when the next run is still red, or a
test it called a flake fails again.

To make a recurrence visible, record every flake in the summary: test name,
error, and the run link. The next triage can then compare against earlier
summaries and see the repeat.
