# Agents

This file is the **single source of truth** for agent guidance in this repo.
`CLAUDE.md` is a thin pointer that imports it via `@AGENTS.md`, so Claude Code
loads the full contents automatically. Add or edit guidance **here**, not in
`CLAUDE.md`.

<!-- PROCESS-LEVEL -->

## Orient before acting

Before any non-trivial work, check, in order:

- `docs/charter.md`, when it exists — the project's purpose, goals, non-goals
  and owners. A change that conflicts with it stops until one of them changes.
- The sections below that this project's workflow adds (decision records,
  specs, an issue tracker) and the places they point to.
- Open branches and pull requests, so you don't redo or collide with work in
  progress.

## Plan before changes

**Every non-trivial change starts with a plan the user approves before any
code, file or branch.** The plan says what changes, where, in what order, and
how a failure would be noticed (logs, metrics, errors; `n/a` and why for a
change with no runtime surface). Typo-level fixes may skip it.

- **Ask for approval in an approval dialog.** When the agent has a question
  dialog, use it: in Claude Code, `ExitPlanMode` in plan mode, otherwise
  `AskUserQuestion` with "Approve" and "Change it" options. The dialog can hide
  earlier chat text, so put the plan inside the dialog (the question, or an
  option's preview), not only in the chat above it. Without a dialog, ask in
  chat and wait for an explicit yes. A section below that writes the plan as
  files says how that plan is reviewed instead.
- Approval covers what was shown. If the plan changes while you work, stop and
  get the changed plan approved.
- A question about how something could or should be done is answered with a
  plan, not with a change.

The default flow for every change: plan → the user approves → branch from
`main` → small commits → draft PR → the user marks it ready and merges.

## Commit style

Follow [Conventional Commits](https://www.conventionalcommits.org/). Subject:
`<type>(<scope>)?: <imperative summary>` — under ~72 chars.

**Allowed types:** `feat`, `fix`, `chore`, `refactor`, `docs`, `test`, `perf`,
`build`, `ci`, `style`.

**Scope** optional, kebab-case.

**Subject rules:** imperative mood ("add X"); lowercase after the colon; no
trailing period.

**Body** (optional): explain _why_, not what the diff already shows. Wrap ~72
chars. Reference the issue / PR / change directory when relevant.

**Small commits, one per logical step.** Each commit holds one self-contained
change that builds and passes tests on its own. Commit as soon as a step is
done. A message that needs "and" to describe it is two commits.

**One change per branch.** Don't bundle unrelated work.

## Branches & identity

- Branch name: `<type>/<slug>`, the `<type>` from the allowed list above, the
  `<slug>` a short kebab-case name for the change.
- **Verify git identity before committing.** Run `git config user.email` and
  confirm it is the identity expected for this repo before any commit. If it's
  wrong, stop and flag it rather than committing under the wrong author. (Personal
  projects use the personal identity; identity is normally enforced by a
  conditional `includeIf` in `~/.gitconfig`.)

## PR & review etiquette

- **Every PR opens as a draft.** The user marks it ready for review.
- **Never merge a PR without explicit user approval.** Opening a PR, pushing,
  green CI, or an approving review never implies approval to merge. Run
  `gh pr merge` (or merge by any means) only on an unambiguous instruction to
  merge _this_ PR now. If it looks ready, say so and ask. Holds in every
  permission mode and in background jobs.
- **Attribution on comments posted on the user's behalf.** Any comment posted
  under the user's account (PR/issue/review comments) gets a Claude Code
  attribution footer: the text of Claude Code's `attribution.pr` setting, or
  `🤖 Generated with [Claude Code](https://claude.com/claude-code)` when it is
  unset. An empty `attribution.pr` turns the footer off. Do **not** include the user's `@`-handle — it's redundant.
  Omit the footer on short replies that merely confirm review feedback was fixed
  (the commit SHA already makes it clear).
- **Avoid accidental `#N` auto-links.** In GitHub markdown a bare `#N` always
  links to that issue/PR. When the number is not a real cross-reference, word it
  ("option 2"), escape it (`\#2`), or backtick it. Only use `#N` to genuinely
  reference issue/PR N.

## Release

- **Propose a release when a merged change warrants it.** After a change
  merges (or at the point a workflow section below names instead), assess whether it merits a release (user-facing feature / fix /
  breaking change vs. internal churn). If so, propose cutting one — suggest the
  SemVer bump (`feat`→minor, `fix`→patch, breaking→major) and a short changelog.
  **Never tag or publish a release without explicit user approval** — propose,
  then wait.

## When the workflow fails

When a step of this workflow goes wrong (work started without a plan, two
kinds of work in one PR, a decision made silently), propose a rule for this
file that would have prevented it. Put it on its own `docs/<slug>` branch,
with nothing else in the PR, and wait for the user to accept it.

<!-- MODULES -->
