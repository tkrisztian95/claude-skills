---
name: rename-suggest
description: >-
  Companion to Claude Code's built-in `/rename`: `/rename` sets a name you
  type, `/rename-suggest` builds it in a fixed format per kind of session,
  so parallel sessions stay apart in `claude --resume` and `/recap`. Your
  own work: `[bucket] <Project> - <TICKET> <task> (<phase>, <status>)`. The
  bucket tag (`[work]`, `[personal]`) is optional; the phase says what the
  session does now. Earlier PRs stay: `(draft PR #45, after #42)`. E.g.
  `shop-api - ABC-123 fix login redirect (self-review, draft PR #42)`. Also
  review (`- review ABC-77 cart totals (approved alice's PR #88)`), investigate
  (`(investigating)`) and planning-only (`- game plan ABC-300 checkout
  redesign (plan published)`) names, and `OBSOLETE - ABC-123 fix login (now in
  web-app)` for a session in the wrong place. Reads project, ticket key, PR status
  and your review state from git and `gh`. Suggests the `/rename` line, or
  applies it when asked. A bundled hook suggests it when a branch starts, a
  PR changes state, you review someone else's PR, `game-plan` starts or
  publishes its map, or the work changes phase. Use
  when the user says "/rename-suggest", "name this session", "rename this
  session", "suggest a session name", "update the session name", "rename it
  to the PR status", "keep the earlier PRs in the name", "show the phase in
  the name", "show work or personal in the name", "name this review
  session", "wrong session", "mark this session obsolete", or "I'm lost between
  my sessions".
argument-hint: "[apply] [review <PR> | investigate | plan | obsolete] [phase] [task words]"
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
| work | `[bucket] <Project> - <TICKET> <task> (<phase>, <status>)` | Your own branch and PR. The default. |
| review | `[bucket] <Project> - review <TICKET> <task> (<review status>)` | Someone else's PR: reviewing, testing or quizzing it. |
| investigate | `[bucket] <Project> - <TICKET> <task> (investigating)` | No PR planned: debugging, a question, a spike. `(done)` when finished. |
| plan | `[bucket] <Project> - game plan <TICKET> <task> (<plan status>)` | A planning session: it breaks a goal into steps (the `game-plan` skill), maybe publishes a map as an artifact, and builds nothing itself. The `game plan` words make it stand out from the work sessions it hands off to. |
| obsolete | `OBSOLETE - <TICKET> <task> (now in <repo>)` | A session to leave: it was started in the wrong repo or folder, or all of its work was handed to another session. The word comes first, in capitals, with no bucket or project, so the row stands out in a list and in a title that is cut off. |

| Part | Where it comes from |
|---|---|
| bucket | Optional, off by default. `[work]`, `[personal]` ...: the bucket whose folder holds the repo, so work and personal sessions are told apart at a glance. Turn it on in `env` of `~/.claude/settings.json`: `TKRISZTIAN95_RENAME_BUCKET=1` (or `full`) shows the name, `[personal]`; `short` shows the shortest prefix no other bucket shares, `[p]` (`[wo]` when `work` sits next to `writing`). Read from the `buckets` path rules in `~/.claude/focus/config.json` (the `focus` skill's file; `$CLAUDE_FOCUS_DIR` moves it), for example `[{"name": "work", "paths": ["~/code/work"]}, {"name": "personal", "paths": ["~/code/personal"]}]`. The longest matching path wins; the main checkout decides, also from a worktree. No file or no match: no tag. `--bucket <name>` overrides it, `--bucket none` hides it. |
| Project | The repo's folder name (the main checkout, also from a worktree). |
| TICKET | The ticket key in the branch name or the PR title (`ABC-123`, or `#42` for a GitHub issue). For a review, the reviewed PR's branch and title. Left out when there is none. |
| task | 2-6 words on what the session does. You write them. For a review, the PR title when you give none. |
| phase | Work only: what the session does now, 1-3 words. Usually one of `planning`, `implementing`, `testing`, `debugging`, `self-review`, `fixing review`, `fixing CI`, `rebasing`. Left out once the PR is merged or closed, and when the session only waits (a PR marked ready, waiting for reviewers). You pick it from the conversation; the hook names it when a phase signal fires. |
| status | `no PR`, `draft PR #N`, `PR #N in review`, `PR #N merged`, or `PR #N closed`, from `gh pr view` on the current branch. A branch with no PR of its own that tracks or started from another branch's open PR (a local branch made to rebase or fix that PR) takes that PR's status. |
| earlier PRs | Work only: `, after #42, #43` behind the status when the session went on after a PR, with a follow-up or a second PR. The newest PR leads, the earlier ones stay so the session is still found by them. Read from the current name; `--after` sets them by hand. A merged PR followed by a new branch gives `(no PR, after #42)`. PRs of another repo are not kept: their numbers would point at the wrong PRs. |
| review status | `alice's PR #N` while you review it, `commented on alice's PR #N`, `changes requested on alice's PR #N`, `approved alice's PR #N`, then `alice's PR #N merged` or `alice's PR #N closed`. The author is named by GitHub login; when `gh` cannot read it, the status is `reviewing PR #N`, `approved PR #N` and so on. Your own latest verdict counts, as on GitHub: an approval or change request wins over a later comment, a dismissal resets it. |
| plan status | `planning` while the steps are worked out, `plan published` once the map is out (an artifact or a local page), `watching` while a watch pass keeps the map current, `done` when every step shipped or the plan was dropped. For a plan, `task` names the goal (`checkout redesign`), and TICKET is the goal's ticket. |

Examples:

```
shop-api - ABC-690 agent access gate (planning, no PR)
[work] shop-api - ABC-690 agent access gate (planning, no PR)
[personal] dotfiles - zsh startup cleanup (implementing, no PR)
[p] dotfiles - zsh startup cleanup (implementing, no PR)
shop-api - ABC-130 rate limit webhooks (implementing, no PR)
shop-api - ABC-123 fix login redirect (self-review, draft PR #42)
shop-api - ABC-123 fix login redirect (fixing review, PR #42 in review)
shop-api - ABC-123 fix login redirect (PR #42 in review)
shop-api - ABC-123 login rate limit (planning, no PR, after #42)
shop-api - ABC-123 login rate limit (self-review, draft PR #45, after #42)
docs-site - #17 dark mode toggle (PR #18 merged)
dotfiles - zsh startup cleanup (PR #9 in review)
shop-api - review ABC-77 cart totals (alice's PR #88)
shop-api - review ABC-77 cart totals (changes requested on alice's PR #88)
shop-api - ABC-140 why checkout is slow (investigating)
shop-api - game plan ABC-300 checkout redesign (planning)
shop-api - game plan ABC-300 checkout redesign (plan published)
OBSOLETE - ABC-123 fix login redirect (now in web-app)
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
   - **obsolete**: the user says this is the wrong session, or a handoff moved
     all of its work to another session. Not for a side task handed off while
     this session goes on.
   - **work**: anything else. When unsure, leave the kind out: `--kind auto`
     (the default) picks `review` when the PR's author is not the signed-in
     `gh` user, `plan` when the session already has a plan name and its
     branch has no PR, else `work`.
2. **Pick the phase** (work only). What the session does right now, from
   the conversation: `planning` (working out how before any code, plan
   mode), `implementing`, `testing`, `debugging`, `self-review`, `fixing
   review` (answering review comments), `fixing CI`, `rebasing`. Another 1-3
   words when none fits. Leave it out when the session only waits. The
   `planning` phase is not the `plan` kind: a work session plans its own
   change and then builds it; a `game plan` session only plans for others.
3. **Pick the task words.** 2-6 plain words on what this session does, from
   the user's argument, the PR title, the ticket or the conversation. No ticket
   key, no PR number, no status, no `review` word, no `feat:` prefix: the
   script adds or strips those. For a review you may leave them out; the PR
   title is used.
4. **Build the name.**

   ```bash
   python3 ${CLAUDE_SKILL_DIR}/scripts/rename_suggest.py suggest --phase "<phase>" --task "<task words>"
   python3 ${CLAUDE_SKILL_DIR}/scripts/rename_suggest.py suggest --pr <N> --task "<task words>"
   python3 ${CLAUDE_SKILL_DIR}/scripts/rename_suggest.py suggest --kind investigate --task "<task words>"
   python3 ${CLAUDE_SKILL_DIR}/scripts/rename_suggest.py suggest --kind plan --task "<goal words>" --status "plan published"
   python3 ${CLAUDE_SKILL_DIR}/scripts/rename_suggest.py suggest --kind obsolete --task "<task words>" --to <repo>
   ```

   For `obsolete`, `--to` is the folder name of the repo the work went to; leave
   it out when nobody knows yet. Without `--task` and `--ticket`, the key and
   words of the current name are reused.

   Pass `--pr <N>` for a review whose PR is not the checked-out branch's: the
   kind is then `review` unless you wrote the PR. It prints JSON: `name`,
   `kind`, `rename` (the line to copy), the parts it found, `current` (the name
   set with `/rename`, or null) and `up_to_date`. When `up_to_date` is true,
   say the name already fits and stop.
   `--phase` is shown first in the parentheses: `(planning, no PR)`. Left
   out, the phase the current name has is kept; `--phase none` drops it. It
   is dropped on its own once the PR is merged or closed, and ignored for
   review, investigate and plan names.
   Pass `--ticket ABC-123` when the work has a ticket that the branch and PR
   title do not name. The PRs in the current name are kept on their own:
   `(PR #42 merged)` becomes `(draft PR #45, after #42)` once the branch has
   PR #45. When this session opened earlier PRs that the name misses (a
   suggestion the user ignored), pass them: `--after "42, 43"`; `--after
   none` drops them. A follow-up that has no branch yet (still on the default
   branch) needs `--status "no PR"`: without it the name keeps the last PR's
   status. Pass `--status done` to close an investigation or a
   plan. A plan keeps the status its current name has when you pass none. `gh`
   missing or not signed in means status `no PR` for work and `reviewing PR
   #N` for a review; say so when that is wrong.
5. **Suggest or apply.**
   - Default (`/rename-suggest`): show the `rename` line in one line the user
     can copy, for example "Rename this session? `/rename shop-api - ABC-123
     fix login redirect (self-review, draft PR #42)`".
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
- Never drop an earlier PR of the session from its name. A session that
  shipped PR #42 and now works on #45 is `(draft PR #45, after #42)`; the
  user still looks for it by #42. Only PRs the session worked on count, not
  ones it only read or linked.
- Name whose PR a review session is about: `(alice's PR #88)`, not
  `(PR #88 in review)`, which reads as your own.
- Keep the phase current. A name that says `implementing` while the session
  answers review comments misleads like a stale PR status. When the session
  clearly moves on (plan approved, PR opened, review comments to fix, CI
  red), suggest the name with the new phase, once.
- Never give a review session a work status. `(no PR)` on a session that
  reviews PR #88 reads as "my own work, not started". Use `--pr 88` or
  `--kind review`.
- Never give a planning session a work or investigate status. `(no PR)`
  hides the plan among the work sessions; `(investigating)` hides that it
  produced a plan. Use `--kind plan`.
- Never put secrets or customer names in a session name.

- Name work after the repo it is in. A branch or PR made in another repo
  (`cd <other repo> && git worktree add ...`) gets that repo's name: pass
  `--cwd <folder in that repo>`.

## The hook (on by default)

**"Wrong session"** in a short message (also "wrong repo", "I'm in the wrong
place") gets the `OBSOLETE` line. It stays quiet when the name already starts
with that word, also when you typed it by hand.

**A review you ask for** is named at once. `/pr-review <link or number>` (also
`pr-findings`, `pr-quiz`, `code-review`), or a short message such as "review
<link>", says what the session is for, so the hook does not have to guess: it
gives the `review` name with `(alice's PR #88)`, or `(reviewing PR #88)` when
GitHub does not answer. It stays quiet for your own PR, for a PR of another
repo, and when the session holds other work that is still going on.

`hooks/hooks.json` also runs `rename_suggest.py hook` after Bash, `EnterWorktree`,
`EnterPlanMode`, `ExitPlanMode`, `Skill`, MCP pull-request tools and MCP artifact publish tools. When a branch or worktree starts (`no PR`), or a PR is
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
costs no `gh` call. When the PR in the name is merged or closed, a new branch
is a follow-up and gets `(<phase>, no PR, after #42)`; the next PR gets
`(<phase>, draft PR #45, after #42)`. A merge or close of an earlier PR
(`#42` here) stays quiet: the name is about the newest one. A submitted review (`gh pr review N --approve`,
`--request-changes` or `--comment`, or an MCP `create_pull_request_review`,
`pull_request_review_write` or `submit_pending_pull_request_review` with an
event) gets a `review` name with the review status; a merge or close in a
session whose name starts with `review` keeps that word. The Skill tool
loading `game-plan` (not a `game-plan watch` pass) gets a `plan` name with
`(planning)`, unless the name already is a plan name. An artifact publish
(MCP `publish_version` or `publish_files`) in a session with a plan name
gets `(plan published)`; outside a planning session it stays quiet. A
`/game-plan` you type does not call the Skill tool, so `game-plan` itself
suggests the name at its start. A phase change in a work session gets the
work name with the new phase: plan mode on (`EnterPlanMode`, `planning`) or
off (`ExitPlanMode`, `implementing`), or the Skill tool loading
`self-review`, `address-review` (`fixing review`), `ci-triage` (`fixing
CI`), `brainstorming` or `writing-plans` (`planning`),
`systematic-debugging` or `diagnosing-bugs` (`debugging`). The PR status
comes from the current name, else from `gh` (no `gh` call on the default
branch). It stays quiet in a review, game plan or investigate session,
once the PR is merged or closed, and when the name already has that phase.
Every other suggestion for work in progress carries a `<phase>` slot that
Claude fills from the conversation. It stays quiet when
the current name already ends with that status (with or without a phase), and on a new branch when the
name already follows the work format and its PR is not merged or closed. A new branch after a review or an
investigation does get a suggestion: the session now holds work of its own. Turn it off with `TKRISZTIAN95_RENAME_SUGGEST=0` in `env` of
`~/.claude/settings.json`. When GitHub does not answer, it stays quiet rather
than guess `no PR`. It never blocks; an error shows
`rename-suggest hook: <reason>, hint is OFF for this call`.
