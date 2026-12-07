# Lens text for lenses 11–15, and the built-in /code-review option

Read by the lens agent that runs one of these lenses: read only your lens's
section. The orchestrator reads "Built-in /code-review" when it considers
using it in place of agents A and B.

## Contents

- Proof (lens 11)
- Performance (lens 12)
- Architecture (lens 13)
- Refactoring value (lens 14)
- Doc drift (lens 15)
- Skills for lenses 12–15
- Built-in /code-review

## Lenses 11–15

11. **Proof** — **always run, never skipped by triage.** Checks that the PR
    shows the change works, not only that the code looks right: a test that
    exercises the change (for a bug fix, one that would fail on `$base`),
    checks green on `$head`, a test plan that was run, before/after
    screenshots for any change to UI code (a refactor or a change with no
    visual change expected too), compared when the images can be opened,
    request and response for an API change, output for a migration. When the
    screenshots are not feasible in the PR, it requires a test-plan item for
    the visual check, tracked in a ticket. Checks that the proof exists, covers the change, and is newer
    than the last change to the code it proves. When a test or check fails on
    `$head`, it determines whether the failure also occurs on the merge-base
    (`git merge-base $base $head`): from the base branch's latest CI run when
    one exists, and otherwise by running that one test on the merge-base in a
    temporary worktree. A failure that also occurs on the merge-base is
    reported as pre-existing, listed separately, does not count against the
    PR, and comes with a suggestion to track it in a follow-up. A failure that
    occurs only on `$head` is introduced by the PR. When neither source can
    answer (including when no shell is available), the lens says the origin
    is unknown and does not guess: the problem starts with `origin unknown:`
    and the report row keeps that prefix. Returns its findings and one
    `Proof:` summary line for the report. Lens detail: `references/proof.md`.
12. **Performance** — runs on performance-relevant code. Looks for a query or
    network call inside a loop (N+1); an unbounded query, or a list endpoint
    with no pagination; blocking I/O on an async path; repeated expensive
    computation; a large payload passed where a reference would do; avoidable
    re-renders in UI code; an algorithm that is quadratic or worse where the
    input can be large. It ranks by hot path: a finding on a user-facing or
    high-frequency path outranks one on a cold path, and a micro-optimization
    on a cold path is not a finding. Each finding says why it matters (user
    impact, cost or scale) and gives a concrete fix.
13. **Architecture** — runs on a structural change. Checks the diff against
    the repository's own stated structure: `CLAUDE.md`, `AGENTS.md`,
    `.claude/rules/`, architecture docs and ADRs when they exist. Looks for a
    dependency that points the wrong way across a documented boundary;
    business logic in a transport or UI layer, or data access outside the
    documented data layer; a new abstraction with one caller; a bypass of a
    documented single entry point. When the repository documents no
    structure, it reports only clear layering breaks visible in the diff, and
    says it had no stated architecture to check against.
14. **Refactoring value** — runs on a large change. Reports only refactorings
    worth doing in this PR or soon after: logic duplicated three or more
    times, or duplicated so that one change needs several edits; a function
    the diff made markedly longer or more deeply nested; a conditional that
    needs a name. Two similar functions with different purposes, explicit
    boilerplate and duplicated test setup are not findings. It also returns
    an explicit **Leave as is** list: code that looks untidy but is stable and
    rarely touched, so the author is not pushed to polish it.
15. **Doc drift** — runs when setup files changed. Reads the documents that
    describe setup, at `$head`, so a document the PR already updated is not
    flagged: `README.md`, `CONTRIBUTING.md`, `AGENTS.md`, `CLAUDE.md`,
    onboarding pages under `docs/`, and an onboarding skill under
    `.claude/skills/`. Reports each statement in them that the diff made false
    or incomplete: a tool or version no longer required or newly required, a
    changed command, a new environment variable, a new setup step. A finding
    names the document, the line and the diff hunk that contradicts it: its
    `file:line` is the document line, and its problem names the hunk by path
    and line range. The scope of a doc-drift finding is judged by that hunk,
    not by blame on the document line: drift caused by a hunk in this PR is
    introduced, even when the document line is old. It reports nothing when
    the documents never mention the changed thing.

## Skills for lenses 12–15

The performance lens loads the triaged stack's framework
skills (for example a React performance skill for re-renders) and any installed
query or database skill; the architecture lens uses repo code-intelligence, if
present, to follow imports across boundaries; the refactoring-value and
doc-drift lenses need none.

## Built-in /code-review

**Built-in `/code-review` (optional).** When it is available, you MAY use it in
place of agents A and B (the generic correctness / edge-case / security pass)
and keep your own agents for the rest. Run it on the PR: pass the PR number as
its target. It stays report-only: **never pass `--comment`, `--fix` or
`--post`**, and don't pick the `max` or `ultra` level unless the user asked for
it. It may start its own subagents, which this skill's cap does not control, so
prefer your own agents A and B when the budget is tight. Normalize its output
before the merge: map each finding to a
`severity | file:line | problem | suggested fix` row, keep its severity when it
gives one, and make a correctness finding with no severity **Should fix**. Its
findings then go through the checkers like any lens's.
