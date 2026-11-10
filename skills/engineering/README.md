# Engineering skills

Daily code-work skills.

- [open-pr](./open-pr/SKILL.md) — open a PR with `gh` as a draft by default (you mark it ready): rebase onto the base if behind (never merge it in), push, write title/body/monitoring-and-alerts/test-plan + attribution footer, add a mermaid diagram for database / data-flow / state-machine changes, set assignee and reviewers (skipped on your own repo), track post-merge checks in the originating ticket (new issue only when there is none or the check is a bigger blocked task), and avoid bare `#N`/`@name` auto-link traps in the body.
- [pre-mortem](./pre-mortem/SKILL.md) — pre-release risk review: imagine the release already failed, brainstorm scenarios, score each (cause / fix / worth-it), output a timestamped go/no-go report.
- [second-opinion](./second-opinion/SKILL.md) — send a brief (summary + open decision points) to a separate model — Gemini (cloud) or Ollama (local) — for an independent second opinion, then relay its take. Invoke with `/second-opinion [gemini|ollama] [model]` or say "ask gemini" / "ask ollama".
- [server-audit](./server-audit/SKILL.md) — read-only security audit of a Linux host (Pi, homelab, VPS): collect facts with a redacting script, grade findings by exposure, write a timestamped report that diffs against the last run; fix only on request with lockout safeguards.
- [tkrisztian95-skills-setup](./tkrisztian95-skills-setup/SKILL.md) — first-run setup: check prerequisites and wire up per-repo config (Jira site/routing, Sonar org/project map, PR-review attribution) for the installed skills, and offer optional plan-first (with monitoring and alerts) and PR-norms rules for `~/.claude/CLAUDE.md`.
- [sonar-gate](./sonar-gate/SKILL.md) — make a PR pass its quality gate: ask the gate what fails, then fix only those dimensions (issues, duplications, coverage). Listing issues and single-issue fixes are left to Sonar's official `sonarqube` plugin.
