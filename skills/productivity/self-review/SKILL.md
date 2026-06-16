---
name: self-review
description: >-
  Review a pull request you authored and report the findings in chat — read-only,
  never posts. Fetches the PR diff (by link or number), reviews it for correctness
  bugs, edge cases, and quality issues, and returns a findings report you can act
  on yourself. Use whenever you want to review your own PR before asking for human
  review, or the user says "self review", "review my PR but don't comment",
  "review the PR I opened (no comments)", "what's wrong with my change", "pre-review
  my diff", or wants findings reported without anything posted to GitHub. This is
  the report-only sibling of `pr-review`: that skill posts comments and tracks
  threads on GitHub; this one touches nothing and only tells you what it found.
---

# Self-review — review your own PR, report-only

This skill reviews a PR **you authored** and surfaces the findings **in the
conversation only**. It is the report-only counterpart to `pr-review`. The hard
line that defines it:

> **Read-only. Never post, never mutate GitHub state.** No review comments, no
> review-thread replies, no `gh pr review`, no approve/request-changes, no labels,
> no merge. The output is a findings report in chat — nothing else.

Use it to catch problems in your own change *before* you ask a human (or post a
real review with `pr-review`). If the user later wants any of these findings
posted to the PR, that's a separate, explicit step — hand off to `pr-review`,
which owns attribution and follow-through.

## Getting the diff

The default target is **a PR the user created**, identified by a link or number:

- From a URL like `https://github.com/<owner>/<repo>/pull/123` → PR `123`.
- From a bare `#123` or `123` in the current repo.

Pull the diff and context read-only:

```bash
gh pr view <num> --json title,body,baseRefName,headRefName,author,files,additions,deletions
gh pr diff <num>
```

- If no PR is given but the current branch has an open PR, use that
  (`gh pr view --json number` with no arg resolves the current branch's PR).
- If there's no PR at all, fall back to the local branch diff against its base
  (`git diff <base>...HEAD`) and say so — you're reviewing the change that *would*
  become the PR.
- For a large diff, review file-by-file rather than truncating. If you must bound
  scope, say what you skipped — never present a partial pass as complete.

## What to review

Find real problems, in roughly this priority order:

1. **Correctness** — logic errors, off-by-one, inverted conditions, wrong
   operators, mishandled async/await, races.
2. **Edge cases** — null/undefined/empty, boundary values, error paths, unexpected
   input, partial failure.
3. **Regressions & contracts** — does the change break existing callers, persisted
   shapes, or public APIs? Anything the diff touches that has wider blast radius.
4. **Security** — injection, missing authz checks, leaked secrets, unsafe
   deserialization, unvalidated input crossing a trust boundary.
5. **Tests** — does new logic have coverage? Do changed paths still have it? Call
   out untested branches.
6. **Quality** — naming, dead code, duplication, needless complexity. Keep these
   brief and clearly lower-priority; don't drown the real findings in nits.

Review against the surrounding code, not in a vacuum — match the codebase's
existing patterns. Skip pure style/formatting that a linter owns unless it changes
meaning.

## The findings report

Output in chat. Group by severity, most serious first. One finding per line where
you can, each anchored to `file:line` so it's clickable:

```
### Blocking
- src/lib/session.ts:142 — resume() divides by `total` without guarding 0; a
  zero-set plan throws. Guard before the divide.

### Should fix
- src/components/Timer.tsx:88 — interval isn't cleared on unmount; leaks a timer
  across navigations.

### Nits
- src/lib/storage.ts:30 — `cfg` reads clearer as `config`.

### Open questions / coverage
- No test covers the partial-failure path in importSession(). Intentional?
```

Then a one-paragraph **Overall**: is the change sound, what (if anything) blocks it,
what you'd want before it's ready for human review. Be honest — if it's clean, say
so plainly; don't manufacture findings to look thorough.

Severity buckets: **Blocking** (correctness/security/regression — would break prod
or callers), **Should fix** (real but not release-stopping), **Nits** (cosmetic),
**Open questions / coverage** (things to confirm, missing tests). Drop any bucket
that's empty.

## Guardrails

- **Never post or mutate.** This skill ends at the chat report. If you catch
  yourself reaching for `gh pr review`, `gh pr comment`, `gh api ... -X POST`, or
  any write — stop. That's `pr-review`'s job, and only on explicit instruction.
- **Don't merge, don't approve.** Reporting that a PR looks good is not approval to
  merge it.
- **Hand off cleanly.** If the user wants findings posted after seeing them, switch
  to `pr-review` for attribution and thread-tracking — don't post from here.
- **No `#N` surprises in the report.** When you mention a number that isn't a real
  cross-reference, word it or backtick it so it doesn't render as a link if the
  report is later pasted into GitHub.
