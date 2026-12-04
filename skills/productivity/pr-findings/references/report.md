# Report format

The exact layout of the pr-findings report: an example, then the rules for
each line and section. SKILL.md, "The report", says when to print it.

```
Re-checked 8 of 10 blocking and should-fix findings with 4 checkers. Showing confidence 80 or more.
Proof: partial — CI "test" green on head; src/lib/session.test.ts:40 fails on base (traced, not run); no screenshot for the Timer.tsx UI change.
Impact: high — resume() signature changed (7 callers in 3 packages, git grep); new persisted session shape, migration has a down step (rollback: needs care); no flag. Watch: resume errors in the API log; no alert covers them.
Business: every user who resumes a session (issue 41, "resume after crash"); visible: restored timers; no money or personal data; needs a release note.
Mergeable: conflicts with main (GitHub: CONFLICTING) in src/lib/session.ts, package-lock.json. Rebase onto main and resolve them.
### Blocking
- Blocking | src/lib/session.ts:142 | resume() divides by `total` without guarding 0 | return early when total is 0 | 95 | CONFIRMED | src/lib/session.ts:138: no zero check before the division
### Should fix
- Should fix | src/components/Timer.tsx:88 | interval isn't cleared on unmount; leaks a timer | clear it in the effect cleanup | 85 | CONFIRMED | src/components/Timer.tsx:80: the useEffect returns no cleanup
- Should fix | src/lib/c.ts:9 | the retry loop has no upper bound | cap it at 3 attempts | 80 | UNCHECKED | src/lib/c.ts:9: while (true) with no counter
- Should fix | src/components/Timer.tsx:88 | UI code changed (a refactor, no visual change expected) with no before/after screenshots and no tracked test-plan item | attach before/after screenshots of the timer, or add a tracked test-plan item for the visual check | 90 | CONFIRMED | PR body has no image; no comment has one
### Nits
- Nit | src/lib/storage.ts:30 | `cfg` reads clearer as `config` | rename | 90 | UNCHECKED | src/lib/storage.ts:30
### Open questions / coverage
- Open question | src/lib/import.ts:40 | no test covers the partial-failure path in importSession(). Intentional? | add a test | 80 | UNCHECKED | src/lib/import.test.ts: no partial-failure case
### Pre-existing (propose a follow-up)
- Should fix | src/lib/api.ts:55 | retry ignores 429 | honour Retry-After | 85 | CONFIRMED | src/lib/api.ts:55 is the same on main (blame 3f2a1c0)
### Already on the PR
SonarCloud: Quality Gate passed on the head commit, with 1 new issue, 0 security hotspots, 71.4% coverage and 0.0% duplication on new code.
- SonarCloud javascript:S8786 | src/utils/config.js:29 | regex has super-linear backtracking | open | https://sonarcloud.io/project/issues?id=…
- CodeRabbit | src/lib/session.ts:150 | unhandled rejection in resume() | outdated, the new code still has it | https://github.com/…#discussion_r123
- Reviewer (human) | — | asks whether the migration is reversible, no answer yet | open | https://github.com/…#issuecomment-456
Leave as is (refactoring value): src/legacy/export.ts:12 — long but stable, last changed a year ago.
Dropped after re-checking (2): src/a.ts:12 — guarded at src/a.ts:8; src/b.ts:40 — the rule is in docs/CLAUDE.md, not on this path.
Not shown: 3 at 50–79 (run with `all`), including Blocking src/e.ts:20; 1 below 50.
Not re-checked (over the agent budget): src/lib/c.ts:9, src/d.ts:77.
```

The **Proof** line comes right after the counts line, always, even when it is
`n/a`. It is the proof lens's summary line (see `references/proof.md`), with
`present`, `partial`, `missing` or `n/a`. The proof lens's findings sit in the
severity sections like any other finding.

The **Impact** and **Business** lines come right after the Proof line, always.
They are not findings and get no confidence score. Their format is in
`references/impact.md`.

The **Mergeable** line comes right after the Business line, always. It holds
`clean`, `behind base`, `conflicts` (with the conflicting files) or `unknown`,
the GitHub state in parentheses, and the source when there is no PR
(`local merge-tree only`). How to get it is in `references/pr-signals.md`,
"Merge state". It is not a finding and gets no confidence score.

Severity buckets: **Blocking** (correctness/security/regression — would break prod
or callers), **Should fix** (real but not release-stopping), **Nits** (cosmetic),
**Open questions / coverage** (things to confirm, missing tests). With `all`, add
**Lower confidence (50–79)** after them, with the same line format, and name
every finding below 50 by `file:line` in the "Not shown" line. Drop empty
sections, but always print the counts line, and the "Dropped", "Not shown" and
"Not re-checked" lines when their count is not zero. The "Not shown" line names
**every hidden Blocking finding** by `file:line`, so a Blocking claim that
scored under 80 never disappears from the decision to mark the PR ready.
Pre-existing findings don't count toward Blocking or toward "is this PR ready".

**Already on the PR** follows the pre-existing section. It starts
with one line per quality gate (result, commit, counts), then one line per
open signal: `source | file:line or — | what it says | state | link`. These
are not this run's findings and get no confidence score. They do count toward
"is this PR ready": an open Sonar issue, an unanswered thread, or a
`CHANGES_REQUESTED` review is work left on the PR. Omit the section only when
the PR has no gate and no open signal; say "Nothing open on the PR" then.

**Leave as is** follows "Already on the PR" when the refactoring-value lens
ran and its list is not empty: one line naming each spot by `file:line` with
the reason. These are not findings and get no confidence score. When the
architecture lens ran on a repository with no stated architecture, say so in
one line next to it, so the reader knows what it checked against.
