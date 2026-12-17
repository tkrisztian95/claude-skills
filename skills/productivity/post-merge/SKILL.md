---
name: post-merge
description: >-
  Close out one pull request after it merged: confirm GitHub reports it merged,
  then delete the remote head branch if GitHub did not, delete the local
  branch, remove its worktree only when it holds no uncommitted work, prune
  and fast-forward the base, suggest `/plugin marketplace update <name>` when
  the repo is a Claude Code plugin marketplace you installed, move the linked
  ticket to Done when the tracker did not, and track every unticked post-merge
  test-plan item that links no ticket. A read-only scanner detects each step's
  state first, so nothing is assumed. Local, safe steps run on a plain
  "merged"; every outward step (remote branch, ticket, issue) waits for your
  yes, and a "what now?" question only gets the list. Never merges and never
  force-pushes. Use when the user says "merged", "it's merged", "PR is merged",
  "PR is merged, clean up", "merged, clean up", "post-merge", "merged, what
  now?", "delete the remote branch", "update installed plugin and cleanup",
  "move the ticket to Done" after a merge, or pastes a merged PR link. For the
  end-of-day sweep across all PRs and branches, use `wrap`.
argument-hint: "[PR number | URL]"
allowed-tools:
  - Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/post_merge_scan.py *)
---

# Post-merge: close out a merged PR

After a merge the same steps come up every time: the remote branch, the local
branch and worktree, the base, the installed plugin, the ticket, and the
checks that can only run now. This skill does them for **one** PR, in that
order, and detects each step's state before it acts. `wrap` sweeps every PR
and branch at the end of the day; `post-merge` closes the one that just
merged.

## Ground rules

- **A what-now question gets the list, not the work.** "merged, what now?",
  "what's next?", "what now?": run the scan (read-only), show the numbered
  steps you would take, and stop. Do nothing until the user picks.
- **Local, safe steps may run on a plain "merged".** "merged", "it's merged",
  "merged, clean up", "post-merge": run the safe local steps from section 3
  (fetch and prune, fast-forward the base, delete a fully merged local
  branch, remove a clean worktree). Say each one in one line as it runs.
- **Every outward step needs a yes to that step.** Deleting the remote
  branch, moving a ticket, editing a ticket or the PR body, opening an issue,
  posting a comment: show the exact action (and the text, for anything
  written), then wait. A yes covers the actions you just listed, nothing
  more. "clean up" alone is not a yes to an outward step.
- **Never discard work.** Remove a worktree only when `git -C <path> status
  --porcelain` is empty, checked again right before the remove. Never
  `git worktree remove --force`, `git reset --hard`, `git clean`, `git stash
  drop` or `git checkout -- .`. A branch with commits that are not in the PR
  stays. Report it and ask.
- **Never force-push** without an explicit yes to that one push, naming the
  branch. This skill has no step that needs one.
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

## 1. Find the PR and scan it

The PR is the one the user named, the one this session opened or worked on,
or the current branch's PR. If more than one fits, ask which.

First a fetch, so the base and remote state are current. It only updates
remote-tracking refs and is a safe local step:

```bash
git fetch --prune
```

Then scan:

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/post_merge_scan.py scan --pr <n>
```

Keep this exact form: it matches the skill's `allowed-tools` rule. Add
`--repo OWNER/NAME` when the PR is in another repo, `--path DIR` to scan
another clone, `--remote NAME` when the remote is not `origin`.

<!-- shared:relay-warnings -->
The user sees only what you write, not this script's stderr or text a hook
injects. Repeat every warning and error the script prints, word for word. Do
not summarize one away.
<!-- /shared:relay-warnings -->

The scan is read-only and prints one JSON object: `pr` (with `state`,
`head`, `base`, `head_oid`, `closing_issues`), `merged`, `remote_branch`,
`local_branch`, `worktree`, `base`, `plugin`, `tickets`,
`post_merge_items` and `warnings`. Don't paste the raw JSON at the user.

**If `merged` is false, stop.** Say the PR's state (`OPEN` or `CLOSED`).
Never merge it, and don't clean up a branch whose PR is still open or was
closed without a merge, unless the user asks for that.

## 2. The plan

Build the list from the scan, one line per step that applies. Skip a step the
scan shows is already done, and say so in one line ("remote branch already
deleted").

```
PR owner/repo#41 "Add X" merged <date> into main.

Local (safe, runs on "merged"):
 1. git fetch --prune                          (done)
 2. fast-forward main (behind by 3)
 3. remove worktree ../repo-feat-x (clean)
 4. delete local branch feat/x (every commit is in the PR)
Needs your yes:
 5. delete remote branch origin/feat/x
 6. move ABC-12 to Done (now: In Review)
 7. track 1 post-merge check with no ticket: "verify the dashboard in prod"
Can't run from here:
 8. run /plugin marketplace update acme (installed: acme-skills 1.1.0)
```

- **What-now question:** show the list and stop. End with "Which should I
  do? Numbers, "local", or "none"."
- **Plain "merged" or "clean up":** run the local steps (section 3), then
  show what's left and ask about each outward step (sections 4 to 6).

## 3. Local cleanup

Run these in order. Re-check the state right before each one: another session
may be working in the worktree.

1. **Fast-forward the base.** From `base`:
   - `checked_out_in` is a path, `checkout_dirty_count` is 0 and
     `ff_possible` is true: `git -C <checked_out_in> pull --ff-only <remote>
     <base>`. This moves the base branch itself. Never run it in a feature
     branch's checkout: that would merge the base into it.
   - not checked out anywhere and `ff_possible` is true: `git fetch <remote>
     <base>:<base>` updates the local base without a checkout.
   - `ahead` above 0 (`ff_possible` false), or the checkout is dirty: stop on
     this step and report it. Never reset or rebase the base.
2. **Remove the worktree.** `worktree` is null: there is none, skip. Else
   only when `removal_safe` is true. Run `git -C <path> status --porcelain`
   once more; it must print nothing. Then `git worktree remove <path>` (never
   `--force`). When `removal_safe` is false, report each `reasons` entry:
   - uncommitted or untracked files: list `dirty`. Ask what to do with them.
     Never discard them.
   - main worktree: switch it to the base instead (`git -C <path> switch
     <base>`, only when clean), then go on with the branch.
   - this session runs inside it: say so. The user removes it after leaving
     it, or with `git worktree remove <path>` from another directory.
   - locked: report it, and leave it.
3. **Delete the local branch.** Only when the worktree is gone (or there was
   none) and `local_branch.contained_in_pr` is true.
   - Try `git branch -d <head>`.
   - A squash or rebase merge makes `-d` refuse even though nothing is lost.
     Then the scan's `contained_in_pr: true` is the proof that every local
     commit is in the PR head. Show that and ask once: "Delete `<head>` with
     `git branch -D`? Every commit on it is in the merged PR." Run `-D` only
     on a yes.
   - `contained_in_pr` false: `commits_not_in_pr` commits exist only
     locally. Keep the branch, show them (`git log <head_oid>..<head>
     --oneline`), and ask.

## 4. Remote branch

`remote_branch.exists` true means GitHub did not delete it on merge. Ask:
"Delete the remote branch `<remote>/<head>`?" On a yes:

```bash
git push <remote> --delete <head>
```

`exists` false: already deleted, one line. `exists` null: the check failed;
repeat the warning and skip.

## 5. Installed plugin

Only when `plugin.is_plugin` is true.

- `plugin.update_command` is set: this machine has added the repo's
  marketplace or installed its plugin. Tell the user to run it, and that you
  can't: it is a Claude Code slash command, and only the user can type one.
  Also name `/reload-plugins` for a session that loads the plugin from a
  working copy.
- An installed `version` that equals the merged `plugin.version` means the
  merge did not bump the version. Say that a marketplace update will not pick
  up the change until a release bumps it.
- `update_command` null: the marketplace is not added on this machine. Say so
  in one line, and skip.

## 6. Ticket and post-merge checks

**Ticket.** The linked ticket is from `tickets` (keys in the title, branch
or body) and `pr.closing_issues` (GitHub issues the PR closes).

- Find a tracker tool; don't assume one. A Jira skill or the `acli` CLI, a
  Linear MCP server or the `linear` skill, or `gh issue` for GitHub issues.
  Use the site or workspace that tool is already configured for. Never guess
  or hardcode one.
- Read each ticket's state first. A GitHub issue in `closing_issues` usually
  closed itself; check `gh issue view <n> --json state`.
- Already done, closed or canceled: one line, nothing to do.
- Not done: name the ticket and its current state, and ask: "Move ABC-12 from
  In Review to Done?" Move it only on a yes, with the tracker's own tool. For
  a GitHub issue, `gh issue close <n> --reason completed`.
- A ticket that still has a post-merge check waiting on it (below) stays open
  until that check is done. Say so instead of offering to close it.
- No tracker tool: list the keys for the user to close.

**Post-merge checks.** `post_merge_items` lists unticked test-plan items
that link no issue, URL or ticket key. Nobody will run them unless they are
tracked. For each one:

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

Per item, offer one of:

- **verified now:** the user says it was checked. Tick it with `gh pr edit
  <n> --body-file <file>`, from the body as fetched with only that box
  changed;
- **add it to the originating ticket:** show the comment or checklist edit,
  write it on a yes;
- **open an issue:** show the draft title and body, create it on a yes. Mind
  the `#N` rule in the body. Then link the item in the PR body (`— tracked in
  <link>`), on the same yes;
- **drop it:** the user says it no longer applies. Keep their reason in your
  report.

Never create a ticket or issue without the user's OK, and never pick one of
these for the user.

## 7. Report

End with one line per step: done, skipped (with why), or waiting on the user.
Then what is left. For example:

```
Post-merge, owner/repo#41:
 done     main fast-forwarded (3 commits)
 done     worktree ../repo-feat-x removed, branch feat/x deleted
 done     remote branch origin/feat/x deleted (on your yes)
 waiting  ABC-12 still In Review: say "move ABC-12 to Done"
 waiting  run /plugin marketplace update acme yourself
 tracked  "verify the dashboard in prod" → issue 57, labeled post-merge-check
```

A tracked check comes back through the `followups` skill (if installed) once
its trigger is reached; say so in one line when you tracked one.

Then the session name line, if it is due:

<!-- shared:rename-suggest -->
- **Suggest a session name in the fixed format.** Parallel sessions are found
  by name, so after this step the name should say the work, what the session
  does now and how far it got: `<Project> - <TICKET> <task> (<phase>,
  <status>)`, for example `shop-api - ABC-123 fix login redirect
  (self-review, draft PR #42)`. Phase is 1-3 words, usually `planning`,
  `implementing`, `testing`, `debugging`, `self-review`, `fixing review`,
  `fixing CI` or `rebasing`; leave it out once the PR is merged or closed, or
  when the session only waits. Status is one of `no PR`, `draft PR #N`,
  `PR #N in review`, `PR #N merged`, `PR #N closed`; leave the ticket out
  when there is none. A session that goes on after its PR, with a follow-up
  or a second PR, keeps the earlier ones behind the status: `(implementing,
  no PR, after #42)`, then `(self-review, draft PR #45, after #42)`. The
  script may lead the name with a bucket tag such as
  `[work]` or `[personal]`; keep it. If the `rename-suggest` skill is
  installed, build the name with its script (`rename_suggest.py suggest --phase "<phase>" --task
  "<2-5 words>"`) instead of typing it, and run `apply` only when the user
  says yes. Otherwise write the line by hand. Claude cannot run `/rename`:
  end the reply with one line the user can copy, such as "Rename this
  session? `/rename shop-api - ABC-123 fix login redirect (self-review, draft
  PR #42)`". Skip it when the current name already ends with this phase and
  status. Suggest it once per status; do not repeat it when ignored.
<!-- /shared:rename-suggest -->

If the user asks "what's next" after that, list the remaining waiting items
and stop.
