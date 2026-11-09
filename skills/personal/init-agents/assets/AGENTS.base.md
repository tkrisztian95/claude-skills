# Agents

This file is the **single source of truth** for agent guidance in this repo.
`CLAUDE.md` is a thin pointer that imports it via `@AGENTS.md`, so Claude Code
loads the full contents automatically. Add or edit guidance **here**, not in
`CLAUDE.md`.

## Orient before acting

Before any non-trivial work, check, in order:

- `openspec/specs/` — existing requirements and history (what the system IS).
- `openspec/changes/` — changes planned or in progress (what's coming).
- `openspec/changes/archive/` — already-shipped changes (reuse capability names,
  build on the latest archived spec, don't re-propose settled scope).
- The GitHub issue tracker — the triaged backlog: `gh issue list --repo {{OWNER_REPO}}`.

## Workflow: idea → issue → spec → branch → PR

Every non-trivial change follows the same pipeline. Typo-level fixes may skip
steps; anything else does them in order.

1. **Capture the idea.** Keep a rough inbox for fresh thoughts; the issue tracker
   is the triaged queue, not the inbox.
2. **File the GitHub issue.** One issue per change. Clean title, verbatim body,
   labels from the project taxonomy (`area:*` + one of `bug` / `enhancement` /
   `documentation`).
3. **Propose the OpenSpec change.** Run `/opsx:propose` against the issue. The
   first line of `proposal.md` MUST reference it: `Tracks #<N>` (or
   `Tracks #<N>, #<M>` for bundled work). Keep the chain
   `issue ↔ change folder ↔ branch ↔ PR` trivially greppable.
4. **Branch and implement.** Branch from `main` named `<type>/<slug>` using the
   change slug. **Commit the proposal artifacts first** (see below), then work
   through `tasks.md` with `/opsx:apply`, committing per numbered task section.
5. **Open the PR, link the issue, archive on the branch.**
   - PR title in commit-subject style, e.g. `feat(<slug>): <summary>`.
   - PR body MUST end with `Closes #<N>` so GitHub auto-closes on merge.
   - Run `/opsx:archive` as the final commit on the branch — it lands in the same PR.

**One issue per change, one change per branch, one branch per PR.** Don't bundle
unrelated issues. If two issues genuinely share implementation, file a single
change listing both: `Tracks #N, #M` / `Closes #N, closes #M`.

## OpenSpec lifecycle

`/opsx:explore` (optional thinking partner) → `/opsx:propose` → `/opsx:apply` →
`/opsx:archive`. Artifacts live under `openspec/changes/<slug>/`
(`proposal.md`, `design.md`, `specs/**`, `tasks.md`).

### Best practices

- **Check issues AND the archive before proposing.** Search open GitHub issues
  for overlap; link any match from `proposal.md` and the proposal commit
  (`Closes #N` / `Refs #N`). Also scan `openspec/changes/archive/` to reuse
  capability names and avoid re-proposing shipped scope. State that you checked
  even when nothing matches. File or update issues for new scope you surface.
- **Branch per change.** Every `/opsx:propose` starts by creating `<type>/<slug>`
  off the current base (usually `main`). One change per branch. If already on a
  non-`main` branch, ask before branching off it.
- **Commit the proposal before applying — always.** Right after `/opsx:propose`
  generates the artifacts, make one clean commit containing **only**
  `openspec/changes/<slug>/**` — no source edits, no doc edits outside it.
  Subject: `<type>(<slug>): propose <summary>`; body lists the new + modified
  capabilities. **Never start `/opsx:apply` until this proposal commit exists.**
- **Validate before applying.** Run `openspec validate <slug> --strict` after
  propose and before apply.
- **Commit after each task section during `/opsx:apply`.** Make a commit at the
  end of every `## N.` task group, once every box in it is `[x]` and verified —
  e.g. `feat(<slug>): <group summary> (tasks N.x)`. Don't commit mid-section
  unless asked. Keeps the branch reviewable in spec-shaped slices.
- **Archive on the change branch before the PR merges.** Run `/opsx:archive
  <slug>` on the same branch; the move (deltas folded into `openspec/specs/`,
  change relocated under `openspec/changes/archive/YYYY-MM-DD-<slug>/`) lands as
  the final commit in the same PR. Re-scan the archive first so deltas fold
  cleanly onto the latest archived versions (no stale base, no duplicate
  requirement). If several changes touch one capability, archive in dependency
  order.
- **Commit after archiving.** Include the spec artifacts and any leftover doc
  edits in one commit linking specs to implementation.
- **Split complex tasks.** Too large or ambiguous → break into smaller
  propose → apply → archive cycles.

## Commit style

Follow [Conventional Commits](https://www.conventionalcommits.org/). Subject:
`<type>(<scope>)?: <imperative summary>` — under ~72 chars.

**Allowed types:** `feat`, `fix`, `chore`, `refactor`, `docs`, `test`, `perf`,
`build`, `ci`, `style`.

**Scope** optional, kebab-case. Prefer the OpenSpec change slug when one applies.

**Subject rules:** imperative mood ("add X"); lowercase after the colon; no
trailing period.

**Body** (optional): explain _why_, not what the diff already shows. Wrap ~72
chars. Reference the issue / PR / change directory when relevant.

**One change per branch.** Don't bundle unrelated work.

## Branches & identity

- Branch name: `<type>/<slug>`, the `<type>` from the allowed list above, the
  `<slug>` matching the `openspec/changes/<slug>/` directory.
- **Verify git identity before committing.** Run `git config user.email` and
  confirm it is the identity expected for this repo before any commit. If it's
  wrong, stop and flag it rather than committing under the wrong author. (Personal
  projects use the personal identity; identity is normally enforced by a
  conditional `includeIf` in `~/.gitconfig`.)

## PR & review etiquette

- **Never merge a PR without explicit user approval.** Opening a PR, pushing,
  green CI, or an approving review never implies approval to merge. Run
  `gh pr merge` (or merge by any means) only on an unambiguous instruction to
  merge _this_ PR now. If it looks ready, say so and ask. Holds in every
  permission mode and in background jobs.
- **Attribution on comments posted on the user's behalf.** Any comment posted
  under the user's account (PR/issue/review comments) gets a Claude Code
  attribution footer. Do **not** include the user's `@`-handle — it's redundant.
  Omit the footer on short replies that merely confirm review feedback was fixed
  (the commit SHA already makes it clear).
- **Avoid accidental `#N` auto-links.** In GitHub markdown a bare `#N` always
  links to that issue/PR. When the number is not a real cross-reference, word it
  ("option 2"), escape it (`\#2`), or backtick it. Only use `#N` to genuinely
  reference issue/PR N.

## Release

- **Propose a release when archiving warrants it.** After archiving, assess
  whether the shipped change merits a release (user-facing feature / fix /
  breaking change vs. internal churn). If so, propose cutting one — suggest the
  SemVer bump (`feat`→minor, `fix`→patch, breaking→major) and a short changelog
  drawn from the archived `proposal.md`. **Never tag or publish a release without
  explicit user approval** — propose, then wait.

<!-- MODULES -->
