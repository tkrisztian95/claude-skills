---
name: rename-suggest
description: >-
  Companion to Claude Code's built-in `/rename`: `/rename` sets a name you
  type, `/rename-suggest` builds it for you. Names the session in a fixed
  format per kind of session, so parallel sessions stay easy to tell apart in
  `claude --resume`, `/recap` and the session list. Your own work:
  `<Project> - <TICKET> <task> (<status>)`, for example `shop-api - ABC-123
  fix login redirect (draft PR #42)`. Reviewing someone else's PR:
  `shop-api - review ABC-77 cart totals (approved alice's PR #88)`. Investigating
  with no PR planned: `shop-api - slow checkout (investigating)`. A planning
  session (game plan, plan map artifact, no code) stands out as
  `shop-api - game plan ABC-300 checkout redesign (plan published)`. Reads
  the project, ticket key, PR status and your own review state (reviewing,
  commented, changes requested, approved) from git and `gh`, so the format is
  never typed by hand. Suggests the `/rename` line, or applies the name
  directly when asked. A bundled hook suggests it on its own when a branch
  starts, a PR is opened, marked ready, merged or closed, you check out
  someone else's PR or submit a review, `game-plan` starts, or a planning session publishes its map. Use
  when the user says "/rename-suggest", "name this session", "rename this
  session", "suggest a session name", "what should I call this session",
  "update the session name", "rename it to the PR status", "name this review
  session", "name this planning session", "mark this as the game plan", or
  "I'm lost between my sessions".
argument-hint: "[apply] [review <PR> | investigate | plan] [task words]"
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/rename_suggest.py *)
---

# Rename suggest: one name format for every session

The built-in `/rename <name>` sets whatever name you type. `/rename-suggest`
is its companion: it builds the name in a fixed format and gives you the
`/rename` line to run, or sets the name itself with `apply`.

Several sessions run in parallel, each on its own ticket or PR. Their names
only help when they say which work each one holds and how far it got. This
skill builds the name from git and `gh`, so the format is always the same.

## The formats

Not every session ships a PR of its own. The name follows what the session
does:

| Kind | Format | When |
|---|---|---|
| work | `<Project> - <TICKET> <task> (<status>)` | Your own branch and PR. The default. |
| review | `<Project> - review <TICKET> <task> (<review status>)` | Someone else's PR: reviewing, testing or quizzing it. |
| investigate | `<Project> - <TICKET> <task> (investigating)` | No PR planned: debugging, a question, a spike. `(done)` when finished. |
| plan | `<Project> - game plan <TICKET> <task> (<plan status>)` | A planning session: it breaks a goal into steps (the `game-plan` skill), maybe publishes a map as an artifact, and builds nothing itself. The `game plan` words make it stand out from the work sessions it hands off to. |

| Part | Where it comes from |
|---|---|
| Project | The repo's folder name (the main checkout, also from a worktree). |
| TICKET | The ticket key in the branch name or the PR title (`ABC-123`, or `#42` for a GitHub issue). For a review, the reviewed PR's branch and title. Left out when there is none. |
| task | 2-6 words on what the session does. You write them. For a review, the PR title when you give none. |
| status | `no PR`, `draft PR #N`, `PR #N in review`, `PR #N merged`, or `PR #N closed`, from `gh pr view` on the current branch. A branch with no PR of its own that tracks or started from another branch's open PR (a local branch made to rebase or fix that PR) takes that PR's status. |
| review status | `alice's PR #N` while you review it, `commented on alice's PR #N`, `changes requested on alice's PR #N`, `approved alice's PR #N`, then `alice's PR #N merged` or `alice's PR #N closed`. The author is named by GitHub login; when `gh` cannot read it, the status is `reviewing PR #N`, `approved PR #N` and so on. Your own latest verdict counts, as on GitHub: an approval or change request wins over a later comment, a dismissal resets it. |
| plan status | `planning` while the steps are worked out, `plan published` once the map is out (an artifact or a local page), `watching` while a watch pass keeps the map current, `done` when every step shipped or the plan was dropped. For a plan, `task` names the goal (`checkout redesign`), and TICKET is the goal's ticket. |

Examples:

```
shop-api - ABC-123 fix login redirect (draft PR #42)
shop-api - ABC-130 rate limit webhooks (no PR)
docs-site - #17 dark mode toggle (PR #18 merged)
dotfiles - zsh startup cleanup (PR #9 in review)
shop-api - review ABC-77 cart totals (alice's PR #88)
shop-api - review ABC-77 cart totals (changes requested on alice's PR #88)
shop-api - ABC-140 why checkout is slow (investigating)
shop-api - game plan ABC-300 checkout redesign (planning)
shop-api - game plan ABC-300 checkout redesign (plan published)
```

## Steps

1. **Pick the kind.** From the conversation:
   - **review**: the session reads someone else's PR (a review, findings, a
     quiz, a local test of their branch). Note its number.
   - **plan**: the session plans and builds nothing: it runs `game-plan`,
     breaks a goal into steps or tickets, or draws and publishes a plan map
     as an artifact.
   - **investigate**: the session debugs or answers a question, and no
     branch or PR of its own is planned yet.
   - **work**: anything else. When unsure, leave the kind out: `--kind auto`
     (the default) picks `review` when the PR's author is not the signed-in
     `gh` user, `plan` when the session already has a plan name and its
     branch has no PR, else `work`.
2. **Pick the task words.** 2-6 plain words on what this session does, from
   the user's argument, the PR title, the ticket or the conversation. No ticket
   key, no PR number, no status, no `review` word, no `feat:` prefix: the
   script adds or strips those. For a review you may leave them out; the PR
   title is used.
3. **Build the name.**

   ```bash
   python3 ${CLAUDE_SKILL_DIR}/scripts/rename_suggest.py suggest --task "<task words>"
   python3 ${CLAUDE_SKILL_DIR}/scripts/rename_suggest.py suggest --pr <N> --task "<task words>"
   python3 ${CLAUDE_SKILL_DIR}/scripts/rename_suggest.py suggest --kind investigate --task "<task words>"
   python3 ${CLAUDE_SKILL_DIR}/scripts/rename_suggest.py suggest --kind plan --task "<goal words>" --status "plan published"
   ```

   Pass `--pr <N>` for a review whose PR is not the checked-out branch's: the
   kind is then `review` unless you wrote the PR. It prints JSON: `name`,
   `kind`, `rename` (the line to copy), the parts it found, `current` (the name
   set with `/rename`, or null) and `up_to_date`. When `up_to_date` is true,
   say the name already fits and stop.
   Pass `--ticket ABC-123` when the work has a ticket that the branch and PR
   title do not name, and `--status done` to close an investigation or a
   plan. A plan keeps the status its current name has when you pass none. `gh`
   missing or not signed in means status `no PR` for work and `reviewing PR
   #N` for a review; say so when that is wrong.
4. **Suggest or apply.**
   - Default (`/rename-suggest`): show the `rename` line in one line the user
     can copy, for example "Rename this session? `/rename shop-api - ABC-123
     fix login redirect (draft PR #42)`".
   - When the user asked to apply it (`/rename-suggest apply`, "rename it",
     "yes" to a suggestion), run the same command with `apply` in place of
     `suggest` and the same flags. It appends the name to this session's transcript, the same
     record `/rename` writes, so `claude --resume`, `/recap` and the session
     list show it. Report the name in one line. The running session's own
     title may keep the old name until it is resumed; if the user wants it
     there now, give the `/rename` line too.

## Rules

- Claude cannot run `/rename`. `apply` is the only way to set the name for
  the user; it needs `CLAUDE_CODE_SESSION_ID` and finds the transcript under
  `~/.claude/projects/`. If it fails, show the `/rename` line instead.
- Apply only when the user asked for it. A suggestion the user ignored is not
  a yes; do not repeat it in the same session for the same status.
- Keep the user's own words. When the current name already has task words or
  a ticket key that still fit, reuse them and change only the status.
- Never call a session `(no PR)` while it works on an open PR, and never put
  the PR number in the task words: `PR 162 rebase ruff hook (no PR)` says two
  opposite things. The status names the PR.
- Name whose PR a review session is about: `(alice's PR #88)`, not
  `(PR #88 in review)`, which reads as your own.
- Never give a review session a work status. `(no PR)` on a session that
  reviews PR #88 reads as "my own work, not started". Use `--pr 88` or
  `--kind review`.
- Never give a planning session a work or investigate status. `(no PR)`
  hides the plan among the work sessions; `(investigating)` hides that it
  produced a plan. Use `--kind plan`.
- Never put secrets or customer names in a session name.

## The hook (on by default)

`hooks/hooks.json` runs `rename_suggest.py hook` after Bash, `EnterWorktree`,
`Skill`, MCP pull-request tools and MCP artifact publish tools. When a branch or worktree starts (`no PR`), or a PR is
opened, marked ready, merged or closed (`gh pr`, `glab mr`, or an MCP
`create_pull_request` / `update_pull_request` / `merge_pull_request`), it asks
Claude to end its reply with the `/rename` line for the new status, and to run
`apply` if the user says yes. A new branch that starts from, or tracks, another
branch with an open PR (`git worktree add -b rebase-pr-9 <dir> origin/feat-x`)
gets that PR's status, not `no PR`: the session works on an existing PR. When
that PR is someone else's, the line is a `review` name with `(alice's PR #88)`.
`git worktree add --detach <dir> <sha>`, how the review skills read a PR's
code, is never a work start: on a commit of someone else's open PR it gives
the same `review` name, and on your own PR, a base commit or a commit in no
open PR it stays quiet. A branch or worktree off the default branch
costs no `gh` call. A submitted review (`gh pr review N --approve`,
`--request-changes` or `--comment`, or an MCP `create_pull_request_review`,
`pull_request_review_write` or `submit_pending_pull_request_review` with an
event) gets a `review` name with the review status; a merge or close in a
session whose name starts with `review` keeps that word. The Skill tool
loading `game-plan` (not a `game-plan watch` pass) gets a `plan` name with
`(planning)`, unless the name already is a plan name. An artifact publish
(MCP `publish_version` or `publish_files`) in a session with a plan name
gets `(plan published)`; outside a planning session it stays quiet. A
`/game-plan` you type does not call the Skill tool, so `game-plan` itself
suggests the name at its start. It stays quiet when
the current name already ends with that status, and on a new branch when the
name already follows the work format. A new branch after a review or an
investigation does get a suggestion: the session now holds work of its own. Turn it off with `TKRISZTIAN95_RENAME_SUGGEST=0` in `env` of
`~/.claude/settings.json`. It never blocks; an error shows
`rename-suggest hook: <reason>, hint is OFF for this call`.
