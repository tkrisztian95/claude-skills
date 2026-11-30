# Personal skills

Tied to my own setup, not promoted. Not listed in the top-level README or plugin.json.

- [kickoff](./kickoff/SKILL.md) — start a new project in a fixed order, one approved step at a time: project charter and CODEOWNERS, agent guidance via `init-agents`, foundation ADRs (each accepted by you), scaffold and CI, first vertical slice, optional OpenSpec. No code before an accepted ADR; reruns resume where the repo left off. The reasons are in its [playbook](./kickoff/references/playbook.md).
- [init-agents](./init-agents/SKILL.md) — write a repo's `AGENTS.md` (plan-first base workflow) and a thin `CLAUDE.md`, with opt-in modules: ADR workflow (creates the `docs/adrs` and `docs/diagrams` templates), OpenSpec workflow, issue-first, review skills, stack modules, AI usage record.
- [ship-stack](./ship-stack/SKILL.md) — take an open PR or a stack of PRs from "code done" to "ready for review" and from "merged" to "cleaned up": rebase in order, watch CI, fill a before/after screenshot table, self-review, track post-merge test items in the originating ticket (new issue only when needed), mark ready and request reviewers, refresh a status page, then clean up after merge. Never merges, and never merges the base into a branch; asks before every force-push and outward action. Per-repo facts live in `.claude/ship-stack.md`.
