# Productivity skills

Daily non-code workflow tools.

- [jira](./jira/SKILL.md) — create/edit/comment/transition/search Jira work items via the `acli` CLI, with an ADF (rich-text) reference. Org-agnostic; reads site/project from config.
- [pr-review](./pr-review/SKILL.md) — find issues via a multi-agent fan-out (when you don't already have findings), then leave PR review comments and follow through: attribution, tracking threads until merge, watching for replies/commits, handling unticked description tasks. Asks for a schema diagram on DB changes and a mermaid chart on data-flow changes; checks UI input validation.
- [self-review](./self-review/SKILL.md) — review a PR you authored with a fan-out of parallel read-only review agents (each lens loading the relevant skills, including diagram and UI input-validation lenses) and report the merged findings in chat. Report-only sibling of `pr-review`: posts nothing.
