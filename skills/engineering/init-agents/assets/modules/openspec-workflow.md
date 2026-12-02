## OpenSpec workflow

Features and behaviour changes go through an OpenSpec change. The OpenSpec
proposal is that plan: `/opsx:propose` satisfies the plan-before-changes rule,
and the user approves the proposal before `/opsx:apply`.

Three points where this section refines the base rules:

- **The plan is written as files.** Creating the proposal's own branch and
  files (`openspec/changes/<slug>/**`) and committing them is writing the plan,
  so it happens before approval. Nothing else is created or changed until the
  user approves the proposal.
- **Commit size during `/opsx:apply`.** Here one logical step is one task
  section of `tasks.md`: commit when the section is done, not after each box.
- **The user reviews the proposal files, instead of the approval dialog.** Do
  not copy the proposal into a dialog. Name the change and its files, and
  point the user to it in OpenSpecUI, the browser view of `openspec/`:
  <http://localhost:3100> when it is running. If it is not running, offer to
  start it (`npx openspecui@latest`, as a background process) and start it
  only on a yes. Then ask for approval.

### Orient

Before any non-trivial work, also check, in order:

- `openspec/specs/` — existing requirements and history (what the system IS).
- `openspec/changes/` — changes planned or in progress (what's coming).
- `openspec/changes/archive/` — already-shipped changes (reuse capability names,
  build on the latest archived spec, don't re-propose settled scope).

### Pipeline: spec → branch → PR

Every non-trivial change follows the same pipeline. Typo-level fixes may skip
steps; anything else does them in order.

1. **Propose the OpenSpec change.** Run `/opsx:propose` against the request (or
   the issue, when the project files issues first). Planning only: no code in
   the same step.
2. **Branch and implement.** Branch from `main` named `<type>/<slug>` using the
   change slug, so `<slug>` matches the `openspec/changes/<slug>/` directory.
   **Commit the proposal artifacts first** (see below), then work through
   `tasks.md` with `/opsx:apply`, committing per numbered task section.
3. **Open the PR, archive on the branch.**
   - PR title in commit-subject style, e.g. `feat(<slug>): <summary>`.
   - Run `/opsx:archive` as the final commit on the branch — it lands in the same PR.

**One change per branch, one branch per PR.** Don't bundle unrelated changes.

### Lifecycle

`/opsx:explore` (optional thinking partner) → `/opsx:propose` → `/opsx:apply` →
`/opsx:archive`. Artifacts live under `openspec/changes/<slug>/`
(`proposal.md`, `design.md`, `specs/**`, `tasks.md`).

### Best practices

- **Check the archive before proposing.** Scan `openspec/changes/archive/` to
  reuse capability names and avoid re-proposing shipped scope. State that you
  checked even when nothing matches.
- **Branch per change.** Every `/opsx:propose` starts by creating `<type>/<slug>`
  off the current base (usually `main`). One change per branch. If already on a
  non-`main` branch, ask before branching off it.
- **Commit the proposal before applying — always.** Right after `/opsx:propose`
  generates the artifacts, make one clean commit containing **only**
  `openspec/changes/<slug>/**` — no source edits, no doc edits outside it.
  Subject: `<type>(<slug>): propose <summary>`; body lists the new + modified
  capabilities. **Never start `/opsx:apply` until this proposal commit exists
  and the user has approved the proposal.**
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
- **Commit scope.** Prefer the OpenSpec change slug as the commit scope when
  one applies.
- **Propose a release when archiving warrants it.** After archiving, assess
  whether the shipped change merits a release (see "Release"). If so, propose
  one, with a short changelog drawn from the archived `proposal.md`. Do this at
  archive time, on the branch; do not wait for the merge.
