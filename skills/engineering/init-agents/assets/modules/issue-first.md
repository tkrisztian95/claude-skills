## Issue first

Every non-trivial change starts from a GitHub issue. When this section is
present, the plan for a change may be written in the issue and approved there.

- **Orient.** Before any non-trivial work, check the issue tracker, the triaged
  backlog: `gh issue list --repo {{OWNER_REPO}}`.
- **Capture the idea.** Keep a rough inbox for fresh thoughts; the issue tracker
  is the triaged queue, not the inbox.
- **File the GitHub issue.** One issue per change. Clean title, verbatim body,
  labels from the project taxonomy (`area:*` + one of `bug` / `enhancement` /
  `documentation`).
- **Check issues before planning.** Search open GitHub issues for overlap and
  link any match from the plan or proposal and its commit (`Closes #N` /
  `Refs #N`). State that you checked even when nothing matches. File or update
  issues for new scope you surface.
- **Reference the issue from the plan.** The first line of the plan (or of
  `proposal.md`, when the project uses OpenSpec) MUST reference it:
  `Tracks #<N>` (or `Tracks #<N>, #<M>` for bundled work). Keep the chain
  `issue ↔ plan or change folder ↔ branch ↔ PR` trivially greppable.
- **Link the issue from the PR.** The PR body MUST end with `Closes #<N>` so
  GitHub auto-closes on merge.

**One issue per change, one change per branch, one branch per PR.** Don't bundle
unrelated issues. If two issues genuinely share implementation, file a single
change listing both: `Tracks #N, #M` / `Closes #N, closes #M`.
