# Engineering skills

Daily code-work skills.

- [grill-me](./grill-me/SKILL.md) — interview the user relentlessly about a plan/design, one question at a time down the decision tree, until shared understanding. Adapted from Matt Pocock.
- [open-pr](./open-pr/SKILL.md) — open a PR with `gh` as a draft by default (you mark it ready): push, write title/body/test-plan + attribution footer, add a mermaid diagram for database / data-flow / state-machine changes, and avoid bare `#N`/`@name` auto-link traps in the body.
- [pre-mortem](./pre-mortem/SKILL.md) — pre-release risk review: imagine the release already failed, brainstorm scenarios, score each (cause / fix / worth-it), output a timestamped go/no-go report.
- [second-opinion](./second-opinion/SKILL.md) — send a brief (summary + open decision points) to a separate model — Gemini (cloud) or Ollama (local) — for an independent second opinion, then relay its take. Invoke with `/second-opinion [gemini|ollama] [model]` or say "ask gemini" / "ask ollama".
- [server-audit](./server-audit/SKILL.md) — read-only security audit of a Linux host (Pi, homelab, VPS): collect facts with a redacting script, grade findings by exposure, write a timestamped report that diffs against the last run; fix only on request with lockout safeguards.
- [setup-tkrisztian95-skills](./setup-tkrisztian95-skills/SKILL.md) — first-run setup: check prerequisites and wire up per-repo config (Jira site/routing, Sonar org/project map, PR-review attribution) for the installed skills.
- [sonar-list](./sonar-list/SKILL.md) — list open SonarCloud/SonarQube issues by severity. Read-only; org-agnostic (reads org/projects from config).
- [sonar-fix](./sonar-fix/SKILL.md) — fix one Sonar issue by key: fetch issue + rule, edit, run repo checks, commit.
- [sonar-fix-pr](./sonar-fix-pr/SKILL.md) — clear a PR's whole quality gate: issues, duplications, and missing coverage.
