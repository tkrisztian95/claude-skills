---
name: wrap
description: >-
  End-of-session / end-of-day finish-line sweep that reports every loose end and
  proposes one fix for each, changing nothing until you approve. Checks your
  open PRs across repos (stale drafts, merge conflicts, failing checks,
  unresolved review threads, approved but unmerged), local git in the current
  repo and its worktrees (unpushed or never-pushed branches, branches behind
  their remote, worktrees and branches whose PR merged or closed, uncommitted
  work, stashes), the current conversation (deferred "later" / "follow-up" /
  TODO items with no ticket, steps handed to you that never happened, promised
  ticket moves), today's other Claude Code sessions (still running, or ended
  waiting on your answer), recently merged PRs whose test plan still has unticked post-merge
  items not tracked in any ticket, and, when a Linear or Jira tool is available,
  tickets from recently merged PRs that are not done and tickets of open PRs still in the backlog. Outputs a numbered checklist (needs you
  now / can close / FYI) and applies only the items you pick. Use when the user
  says "/wrap", "wrap up", "let's wrap", "end of day", "before I log off", "what's
  left open", "loose ends", "finish line", "what did I forget", "close the
  loops", or "clean up before I stop" — even without the word "wrap". Not a
  handoff note: `nightowl:roost` saves a summary to resume tomorrow,
  `handoff` writes a file per task for an independent agent, `wrap` closes
  loops; `recap` summarizes one session.
allowed-tools:
  - Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/wrap_scan.py *)
  - Bash(python3 ${CLAUDE_SKILL_DIR}/../recap/scripts/recap_scan.py *)
  - Bash(python3 ${CLAUDE_SKILL_DIR}/../followups/scripts/followups_scan.py *)
---

# Wrap — close the loops before you log off

Work gets started and not closed: drafts that sit for weeks, branches that
conflict with main, worktrees nobody removes, "I'll do that later" with no
ticket, a force-push handed to the user that never happened. `wrap` finds those
and proposes one action per item. **It changes nothing on its own.**

`nightowl:roost` (if installed) writes a handoff so tomorrow can resume.
`handoff` writes one file per unfinished task so an independent agent can
pick it up. `wrap` closes loops so there is less to hand off. Run `wrap`
first.
`recap` tells the story of one session (what it was for, where it stopped);
`wrap` sweeps across all of them. `post-merge` closes out one PR right after
it merges; `wrap` catches the ones that were never closed out.

## Ground rules

- **Report first.** The scan is read-only. Every change (local or remote)
  waits for the user to pick it from the list.
- **Outward actions need their name.** Posting a comment, re-requesting review,
  marking ready, closing a PR, pushing, or moving a ticket happens only when the
  user names it ("close 4", "move ABC-12 to Done"). A blanket "yes" or "do all"
  covers the **local** items only; ask again for the outward ones.
- **No destructive shortcuts.** Use `git worktree remove` (no `--force`) and
  `git branch -d` (not `-D`). Never `git stash drop`, `git branch -D`,
  `--force` remove, or force-push unless the user names that exact command.
  If `-d` refuses (common after a squash merge), report it and ask.
<!-- shared:rebase-not-merge -->
- **Rebase onto the base, never merge it in.** When a branch is behind its
  base, update it with `git fetch origin` and `git rebase origin/<base>`.
  Never run `git merge <base>`, `git merge origin/<base>` or a plain
  `git pull` of the base into a feature branch. A rebased branch that is
  already on the remote needs `git push --force-with-lease`. Before each such
  push, name the branch and the commits it replaces, and wait for an explicit
  yes. A yes covers that one push only. Never use plain `--force`.
<!-- /shared:rebase-not-merge -->
- **Re-check before acting.** State moves between scan and action (another
  session may be using a worktree). Re-run `git -C <path> status --porcelain`
  and the unpushed check right before removing anything.
<!-- shared:never-merge -->
- **Never merge without explicit approval.** Merging is always a manual,
  user-approved action. Opening, reviewing, or fixing a PR never implies
  permission to merge, and neither does green CI, an approving review, or "looks
  good". Merge only on a clear instruction to merge this PR now, such as "merge
  it". This holds in auto/bypass permission modes and in background jobs too.
<!-- /shared:never-merge -->
<!-- shared:footer-text -->
- **Footer text.** The attribution footer is the user's Claude Code
  `attribution.pr` setting, used word for word. If the session already shows
  Claude Code's attribution guidance for pull requests, follow it: Claude Code
  has read every settings file for it. Otherwise take the value from the first
  of these files that sets it, from the repo root:
  `.claude/settings.local.json`, `.claude/settings.json`,
  `~/.claude/settings.json`.

  ```bash
  for f in .claude/settings.local.json .claude/settings.json ~/.claude/settings.json; do
    [ -f "$f" ] && v=$(jq -c '.attribution.pr // null' "$f" 2>/dev/null) &&
      [ "$v" != null ] && { echo "$v"; break; }
  done
  ```

  If no file sets it, use the default
  `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
  An empty string (`""`) turns the footer off. Then add no footer to PR
  bodies, comments or replies.
<!-- /shared:footer-text -->
<!-- shared:attribution -->
- **Attribution.** Every comment posted under the user's account says it was
  written by Claude Code: end it with the footer from **Footer text**. When
  the footer is off, add none. Never add
  the user's own @-handle — the comment is already posted under their account.
  **Footer exception:** a reply that only confirms a fix to review feedback
  ("Fixed in commit `<sha>` …") omits the footer — the SHA and reply context
  already mark it as automated follow-up. Pushback, follow-up notes, and
  questions keep it.
<!-- /shared:attribution -->
<!-- shared:auto-link -->
- **`#N` and `@name` auto-link.** In GitHub markdown a bare `#` followed by a
  number links to that issue/PR (`#2` → issue/PR 2), and a bare `@name` pings
  that user. Write `#N` only for a genuine cross-reference. Otherwise word it
  ("option 2"), escape it (`\#2`), or backtick it.
<!-- /shared:auto-link -->

## 1. Run the scanner

From the repo the user is working in:

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/wrap_scan.py all
```

Keep this exact form, with a subcommand (`all`, `prs` or `local`): it matches
the skill's `allowed-tools` rule, so it runs without a permission prompt.

<!-- shared:relay-warnings -->
The user sees only what you write, not this script's stderr or text a hook
injects. Repeat every warning and error the script prints, word for word. Do
not summarize one away.
<!-- /shared:relay-warnings -->

It prints JSON Lines, one record per finding, and takes 10–30 s with many PRs.
Records: `status` (what ran, what was skipped and why), `pr` (your open PRs
with flags), `pr_ticket` (an open PR of yours that names ticket keys in its
title or branch), `merged_pr` (merged in the last 7 days, with ticket keys found in
title/branch/body, and `untracked_test_items`: unticked `- [ ]` lines under the
body's Test plan heading with no `#N`, URL or ticket key on the line),
`worktree`, `branch`, `stash`, `summary`. Items without
flags are counted, not printed. Don't paste the raw JSON at the user.

Options: `prs --here` (or `--repo OWNER/NAME`) limits PRs to one repo;
`--draft-days N` (default 3), `--stale-days N` (default 14), `--merged-days N`
(default 7); `--path DIR` scans another repo; `--fetch` runs `git fetch --all`
first (updates remote-tracking refs, nothing else). If `last_fetch_hours` is
over 12, say ahead/behind may be stale and offer a `--fetch` re-run.

**Degrades, never fails:** no `gh` or not logged in gives a `status` record
with `ok: false`; the local scan still runs, without PR state. Not in a git
repo: the PR scan still runs. Report each skipped check in FYI with its reason.

## 2. Scan this conversation and today's sessions

No script can see the transcript; you can, because you run inside the session.
Read back over it (what is still in context) and list:

- **Deferrals** — "later", "follow-up", "TODO", "next", "out of scope",
  "separate PR", "remind me" — with no ticket, issue or PR created afterwards.
- **Handoffs** — "you'll need to …", "run this yourself", "once you've pushed",
  "after you approve" — where nothing later shows it happened (a command
  output, the user saying "done", the scan showing the result).
- **Promised ticket moves** — "I'll move X to In Review", "close the ticket once
  merged" — not done.

Only list items with no evidence of completion. Quote a few words so the user
recognises it. If the context was compacted or `/wrap` opened the session, say
the session scan is partial.

### Today's other sessions

Work spreads over several sessions, and a fresh `/wrap` session has none of
them in context. List them with the `recap` skill's scanner, which ships in the
same plugin:

```bash
python3 ${CLAUDE_SKILL_DIR}/../recap/scripts/recap_scan.py list --since today
```

Use `--since yesterday` when `/wrap` opened the session before noon, so last
night's work counts. Repeat its `status` warnings word for word. If the file is
missing (`recap` not installed), add one FYI line, "other sessions not
checked: recap skill not installed", and go on.

From each `session` record (skip `current: true`, already covered above):

- **pending**: `state` is `ended` and the last `marker` is `needs input:` or
  `failed:`, or `ends_with_question` is true, or `deferrals` holds a "later" /
  "follow-up" with no ticket, PR or issue in the session. Put it under **Needs
  you now** with its title, the open point, and its `resume` command.
- **still open**: `state` is `running` or `idle`. FYI, with where it runs
  (`cwd`). Never resume it from here: two processes on one transcript
  conflict.
- **done**: ended with a `result:` marker and nothing pending. Count these;
  don't list them.

For the full story of one session, point at `/recap <id>`. Don't read whole
transcripts here.

## 3. Ticket drift (optional)

Only when `pr_ticket` or `merged_pr` records with `tickets` exist, or this
session created or worked on a ticket, **and** a tracker tool is available. Detect;
don't assume:

- an MCP server whose tools read issues (names containing `linear`, `jira` or
  `atlassian`; use ToolSearch if tools are deferred), or
- a CLI on `PATH`: `acli` (Atlassian), `jira` (jira-cli), `linear`.

Use whatever site/workspace that tool is already configured for. Never guess
or hardcode one. Look up each key read-only (cap about 20). Flag:

- **merged, not done**: a `merged_pr` ticket not in a done state (Jira status
  category "Done"; Linear state type `completed` or `canceled`);
- **in progress, still in the backlog**: a `pr_ticket` ticket, a ticket in
  the current branch name, or a ticket created or worked on in this session,
  that is still in a not-started state (Jira status category "To Do"; Linear
  state type `backlog`, `unstarted` or `triage`) while its branch or PR
  exists. Proposed action: move it to In Progress (In Review if its PR is
  ready for review).
 Keys the tracker doesn't know are regex noise; drop them silently.
No tool found: one FYI line, "ticket drift not checked: no Linear/Jira tool".

## 4. Unverified checks on merged PRs

A `merged_pr` record with the `test_items_no_followup` flag lists test-plan
items that were never ticked and link no issue or ticket. Where such a check
belongs:

<!-- shared:post-merge-followup -->
- **Track every post-merge check outside the PR.** A test-plan item that can
  only be verified after merge or deploy must live in a ticket, so it stays in
  the backlog even if its box is never ticked. Pick the place:
  - **The work started from a ticket** (a GitHub issue, Jira, Linear): add the
    check to that ticket as a checklist item or comment saying what to verify,
    how and where. Make sure the merge does not close it before the check is
    done: use `Refs #N` instead of `Fixes #N`, or reopen it.
  - **A new issue** only when there is no originating ticket, or when the
    verification is a bigger piece of work of its own that can start only after
    this work is done. Link it to the PR and mark it blocked by (depends on) the
    original ticket.
  - Link the item to where it is tracked: `- [ ] Verify X in prod — tracked in
    PROJ-123`. Show the ticket edit or the new issue as a draft first, and write
    it only after the user's OK.
- **Mark it so it comes back.** A check in a ticket is still forgotten when
  nothing raises it again. Give every tracked check a way back, in the same
  draft:
  - the `post-merge-check` label on the issue or ticket that holds it. On
    GitHub, create the label once per repo when `gh label list` lacks it:
    `gh label create post-merge-check --description "Check to run after
    merge or deploy"`. In Linear or Jira, use a label of the same name;
  - the PR it came from on the check's line (`from owner/repo#41`), so a
    trigger can count from the merge;
  - a trigger at the end of the check's line when it is not due right after
    the merge: `(verify after: deploy)`, `(verify after: merge + 3d)` or
    `(verify after: 2027-01-15)`.

  The `followups` skill, if installed, finds labeled checks again and says
  which are due. Remove the label, or close the issue, once every check on it
  has passed.
<!-- /shared:post-merge-followup -->

Per item, propose one of:

- **tick it** (`gh pr edit` with the fetched body, only that box changed) when
  the user says it was verified;
- **track it** per the rule above: add it to the originating ticket, or create
  a new issue when that rule calls for one; then add the link to the item. Show
  the draft first; writing it is outward, so it needs the user to name it;
- **drop it**, with the user's reason, when the check no longer applies.

### Tracked checks that are due

A check that was tracked in a ticket has a link, so the merged-PR scan above
no longer sees it. The `followups` skill, from the same plugin, finds those
again (issues labeled `post-merge-check`, with `verify after:` triggers) and
watches the weekly digest:

```bash
python3 ${CLAUDE_SKILL_DIR}/../followups/scripts/followups_scan.py scan
```

Repeat its failed `status` lines word for word. Use only its `summary` and
`digest` records here, not each check:

- `summary.due` above 0: one line under **Needs you now**, "N post-merge
  checks due (M stale) → `/followups`".
- `summary.all_ticked` above 0: one line under **Can close**, "N issues with
  every check ticked, still open → `/followups`".
- a `digest` record with `stale: true`: **FYI**, "weekly digest last updated
  N days ago: check the routine with `/schedule list`".

If the file is missing (`followups` not installed), add one FYI line,
"tracked post-merge checks not checked: followups skill not installed", and
go on.

## 5. Present the checklist

Group, number continuously, one proposed action per line. Collapse repeats
("9 branches with merged PRs, all safe to delete: a, b, c …"). Aim for one
screen.

| Group | What goes there |
|---|---|
| **Needs you now** | PR `conflicting` (action: rebase onto the base, never merge it in), `checks_failing`, `changes_requested`, `unresolved_threads`, `approved_unmerged` (action: "ready for you to merge"; never merge). Merged PR with `test_items_no_followup` (step 4). Post-merge checks due (step 4, `followups`). Branch `unpushed` with an open PR. `uncommitted` / `operation_in_progress` in a worktree. Session handoffs and deferrals. Pending sessions from today (action: answer it, via its `resume` command). Ticket drift. |
| **Can close** | Worktree with `removal.safe: true` (`git worktree remove <path>`, then `git branch -d <branch>`). `prunable` worktree (`git worktree prune`). Branch `pr_merged`/`pr_closed` with `deletion_safe: true`. `draft_stale` / `stale` PR (close, or mark ready and ping a reviewer). Old stashes (show `git stash show -p <ref>` first). Issues with every post-merge check ticked (step 4). |
| **FYI** | Sessions still running or idle, and the count of done ones. `removal.safe: false` with its reasons. `behind_base` (action: rebase onto the base, never merge it in). `behind_remote`, `detached`, `no_commits_no_pr`, `never_pushed` with no PR. Stale weekly digest (step 4). Skipped checks. |

A worktree with `index_age_hours` under 1 is probably in use by another
session: list it under FYI as "active", never as removable.

```
Wrap — <scope>, <date>

Needs you now
 1. [PR] owner/repo#41 "Add X" — conflicts with main → rebase onto main, resolve
 2. [session] "you'll need to force-push feat/y" — not done → run it, or I can
 3. [merged] owner/repo#38 "Add Y" — 1 unticked post-merge check, no issue →
    add it to the PR's ticket, or tick it if verified
 4. [session] "Fix login redirect" (ended 15:40) — needs input: confirm the
    push → cd ../repo && claude --resume a1b2c3d4-…
Can close
 5. [worktree] ../repo-feat-z — PR merged, clean → remove worktree + branch -d
FYI
 - 1 session still running: "Docs cleanup" in ../docs; 3 sessions done today
 - ../repo-spike — 2 uncommitted files, PR closed; not removable as is
 - ticket drift not checked: no Linear/Jira tool

Which should I do? Numbers ("1, 3"), "all local", or "none".
```

## 6. Apply only what was picked

Do the picked items one at a time, re-checking each first (ground rules). For
fixes that are real work (resolving conflicts, addressing review), start the
work or hand off to a matching skill if one is installed (for example
`address-review`, `open-pr`). Finish with one line per item: done, refused
(with git's message), or skipped. Then list what is still open, so a handoff
can carry it, and offer `handoff` (if installed) for items another agent or a
fresh session should finish.
