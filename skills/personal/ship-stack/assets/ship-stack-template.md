# ship-stack config

<!--
Per-repo config for the ship-stack skill. Copy to `.claude/ship-stack.md` in the
repo and fill the <placeholders>. Delete a line to fall back to the default.
Never commit secrets here.
-->

## Repo

- Base branch: <main>
- Merge style: <squash | merge | rebase>
- Remote branch deleted on merge: <yes | no>

## Reviewers

<!-- GitHub logins or org/team slugs. Leave empty to use CODEOWNERS only. -->
- Default reviewers: <login-1>, <org/team-slug>
- Skip CODEOWNERS: <no>

## Dev server (for screenshots)

- Start command: <npm run dev>
- URL: <http://localhost:5173>
- Worktree that owns the port: <path or "any">
- UI paths: <src/components/**, src/app/**, *.css>
- Sign-in needed: <no | yes: how to reach a signed-in session>

## CI

- Required checks only: <yes | no>
- Poll interval (seconds): <30>

## Status page

<!-- Where the stack's status table lives. Leave "none" to skip step 4. -->
- Target: <none | artifact: <claude.ai artifact URL> | file: <path> | issue: <owner/repo issue number> | comment: <PR comment URL>>
- Refresh: <on request | after each step>

## Tickets

<!-- How to find and close the ticket linked to a PR. -->
- Tracker: <none | jira | linear | github-issues>
- Ticket key pattern: <ABC-123 in branch name or PR title>
- Done state: <Done>

## Other repo facts

<!-- Anything you keep typing by hand: ports, test accounts (no passwords), release rules. -->
- <fact>
