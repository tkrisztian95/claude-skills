---
name: rename-suggest
description: >-
  Companion to Claude Code's built-in `/rename`: `/rename` sets a name you
  type, `/rename-suggest` builds it for you. Names the session in one fixed
  format, so parallel
  sessions stay easy to tell apart in `claude --resume`, `/recap` and the
  session list: `<Project> - <TICKET> <task> (<status>)`, for example
  `shop-api - ABC-123 fix login redirect (draft PR #42)`. Reads the project,
  ticket key and PR status (no PR, draft, in review, merged, closed) from git
  and `gh`, so the format is never typed by hand. Suggests the `/rename` line,
  or applies the name directly when asked. A bundled hook suggests it on its
  own when a branch starts or a PR is opened, marked ready, merged or closed.
  Use when the user says "/rename-suggest", "name this session", "rename this
  session", "suggest a session name", "what should I call this session",
  "update the session name", "rename it to the PR status", or "I'm lost
  between my sessions".
argument-hint: "[apply] [task words]"
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/rename_suggest.py *)
---

# Rename suggest: one name format for every session

The built-in `/rename <name>` sets whatever name you type. `/rename-suggest`
is its companion: it builds the name in a fixed format and gives you the
`/rename` line to run, or sets the name itself with `apply`.

Several sessions run in parallel, each on its own ticket or PR. Their names
only help when they say which work each one holds and how far it got. This
skill builds the name from git and `gh`, so the format is always the same.

## The format

```
<Project> - <TICKET> <task> (<status>)
```

| Part | Where it comes from |
|---|---|
| Project | The repo's folder name (the main checkout, also from a worktree). |
| TICKET | The ticket key in the branch name or the PR title (`ABC-123`, or `#42` for a GitHub issue). Left out when there is none. |
| task | 2-6 words on what the session does. You write them. |
| status | `no PR`, `draft PR #N`, `PR #N in review`, `PR #N merged`, or `PR #N closed`, from `gh pr view` on the current branch. |

Examples:

```
shop-api - ABC-123 fix login redirect (draft PR #42)
shop-api - ABC-130 rate limit webhooks (no PR)
docs-site - #17 dark mode toggle (PR #18 merged)
dotfiles - zsh startup cleanup (PR #9 in review)
```

## Steps

1. **Pick the task words.** 2-6 plain words on what this session does, from
   the user's argument, the PR title, the ticket or the conversation. No ticket
   key, no status, no `feat:` prefix: the script adds or strips those.
2. **Build the name.**

   ```bash
   python3 ${CLAUDE_SKILL_DIR}/scripts/rename_suggest.py suggest --task "<task words>"
   ```

   It prints JSON: `name`, `rename` (the line to copy), the parts it found,
   `current` (the name set with `/rename`, or null) and `up_to_date`. When
   `up_to_date` is true, say the name already fits and stop.
   Pass `--ticket ABC-123` when the work has a ticket that the branch and PR
   title do not name. `gh` missing or not signed in means status `no PR`; say
   so when a PR exists.
3. **Suggest or apply.**
   - Default (`/rename-suggest`): show the `rename` line in one line the user
     can copy, for example "Rename this session? `/rename shop-api - ABC-123
     fix login redirect (draft PR #42)`".
   - When the user asked to apply it (`/rename-suggest apply`, "rename it",
     "yes" to a suggestion), run the same command with `apply` in place of
     `suggest`. It appends the name to this session's transcript, the same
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
- Never put secrets or customer names in a session name.

## The hook (on by default)

`hooks/hooks.json` runs `rename_suggest.py hook` after Bash, `EnterWorktree` and
MCP pull-request tools. When a branch or worktree starts (`no PR`), or a PR is
opened, marked ready, merged or closed (`gh pr`, `glab mr`, or an MCP
`create_pull_request` / `update_pull_request` / `merge_pull_request`), it asks
Claude to end its reply with the `/rename` line for the new status, and to run
`apply` if the user says yes. It stays quiet when the current name already
ends with that status, and on a new branch when the name already follows the
format. Turn it off with `TKRISZTIAN95_RENAME_SUGGEST=0` in `env` of
`~/.claude/settings.json`. It never blocks; an error shows
`rename-suggest hook: <reason>, hint is OFF for this call`.
