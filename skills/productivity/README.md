# Productivity skills

Daily non-code workflow tools.

- [address-review](./address-review/SKILL.md) — address review feedback on a PR you're working on with evidence: probe each claim both ways, fix with red→green plus an inverse check, split pre-existing issues into follow-ups unless strictly required. Per-PR ledger plus a PreToolUse hook, on once the skill runs, that blocks replying to/resolving a thread until its record holds the evidence. Inbound sibling of `pr-review`.
- [jira](./jira/SKILL.md) — create/edit/comment/transition/search Jira work items via the `acli` CLI, with an ADF (rich-text) reference. Org-agnostic; reads site/project from config.
- [pr-review](./pr-review/SKILL.md) — find issues via a multi-agent fan-out (when you don't already have findings), show the findings and draft comments for approval, then leave the approved PR review comments and follow through: attribution, tracking threads until merge, watching for replies/commits, handling unticked description tasks. Asks for a schema diagram on DB changes and a mermaid chart on data-flow changes; checks UI input validation.
- [self-review](./self-review/SKILL.md) — review a PR you authored with a fan-out of parallel read-only review agents (each lens loading the relevant skills, including diagram and UI input-validation lenses) and report the merged findings in chat. Report-only sibling of `pr-review`: posts nothing.
