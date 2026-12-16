---
name: followups
description: >-
  Bring back post-merge checks that would otherwise be forgotten: test-plan
  items that can only be verified after a PR merged or deployed. A read-only
  scanner finds every open issue labeled `post-merge-check` and every merged
  PR whose test plan still has unticked, untracked boxes, reads each check's
  `verify after:` trigger (deploy, merge + N days, a date), and sorts them
  into due now, stale, ticked but still open, and not due yet. Then it helps
  run each due check and, on your yes, ticks it, closes the issue, snoozes it
  to a new date, or tracks an untracked one. Also sets up an optional weekly
  digest issue, kept current by a scheduled routine, and a SessionStart hint
  when checks are due in the repo you open. Use when the user says
  "followups", "what post-merge checks are due", "what did I promise to verify
  after deploy", "pending test plan items", "open checks from merged PRs",
  "did I ever verify X in prod", "snooze that check", or "set up the weekly
  follow-up digest", and when the session-start hint says checks are due.
  For closing out one PR that just merged, use `post-merge`; for the full
  end-of-day sweep, use `wrap`.
argument-hint: "[--here | --repo OWNER/NAME | digest | setup-digest]"
allowed-tools:
  - Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/followups_scan.py *)
---

# Followups: post-merge checks that come back

Some test-plan items can only be checked after the merge: a dashboard in
production, an error rate a day after rollout, the next run of a scheduled
job. `open-pr` and `post-merge` move each one into a ticket, but a ticket in
the backlog is as easy to forget as an unticked box. This skill finds those
checks again, says which are due, and helps close them.

How a check is marked, so this skill can find it:

```markdown
- [ ] Verify the dashboard in prod, from owner/repo#41 (verify after: deploy)
- [ ] Error rate stays under 1%, from owner/repo#41 (verify after: merge + 3d)
- [ ] Re-run the import with real data (verify after: 2027-01-15)
```

on an open issue with the `post-merge-check` label. No trigger means "due as
soon as the PR merged". A PR reference lets `merge + Nd` count from the merge;
without one it counts from when the issue was opened.

## Ground rules

- **The scan is read-only.** Run it without asking.
- **A what's-due question gets the list, not the work.** "what's due?",
  "what post-merge checks are open?": scan, present (section 3), and stop.
- **Every write needs a yes to that write.** Ticking a box, editing a
  trigger, closing an issue, commenting, creating a label, an issue or the
  digest: show the exact change (and the text, for anything written), then
  wait. A yes covers the writes you just listed, nothing more.
- **Tick a box only on evidence.** The check ran and passed, in this session
  or by the user's word ("I checked it, it's fine"). Never tick or close a
  check because it is old.
- **Never pick the action for the user.** Offer the options; the user picks.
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

## 1. Scan

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/followups_scan.py scan
```

Keep this exact form: it matches the skill's `allowed-tools` rule. Options:
`--here` (only the current repo), `--repo OWNER/NAME`, `--label NAME` (a
label other than `post-merge-check`), `--stale-days N` (default 14),
`--merged-days N` (limit the merged-PR sweep; default 0, no limit),
`--limit N` (default 200 issues and 200 PRs). Without `--here` or `--repo`
it scans open issues that involve the user and the user's merged PRs in all
repos.

<!-- shared:relay-warnings -->
The user sees only what you write, not this script's stderr or text a hook
injects. Repeat every warning and error the script prints, word for word. Do
not summarize one away.
<!-- /shared:relay-warnings -->

It prints JSON Lines. Don't paste them at the user.

- `status`: one per source (`labeled_issues`, `merged_prs`, `digest`). A
  `status` with `ok: false` means that source was not checked: say so with
  its `reason`. Never report "nothing due" when a source failed.
- `check`: one per check. `source` is `issue` (a labeled issue) or
  `merged_pr` (an unticked box in a merged PR's test plan that links no
  ticket, `untracked: true`). `state` is `due`, `waiting` (trigger not
  reached, or the PR is still open) or `all_ticked` (every box ticked, issue
  still open). `stale` marks a due check overdue for `--stale-days` or more.
  `note` explains a special case: "confirm it is deployed first", "PR closed
  without merge", "trigger not understood".
- `digest`: the open digest issue (section 5), with `age_days`. `stale: true`
  means the weekly routine stopped running.
- `summary`: counts. `ok: false` means a source failed.

## 2. Tracker checks (Linear, Jira)

The scanner reads GitHub only. When the work lives in Linear or Jira and a
tool for it is available (a Linear MCP server or `linear` skill, a Jira skill
or the `acli` CLI), list the open tickets labeled `post-merge-check` that are
assigned to or created by the user. Read each one's checklist and
`verify after:` trigger the same way, and add them to the list. Use the
workspace or site the tool is already configured for; never guess one.

No tracker tool: one FYI line, "Linear/Jira checks not scanned: no tracker
tool".

## 3. Present

Group, number continuously, one line per check. Collapse "not due yet" to a
count with the next due date, unless the user asks for it.

```
Followups — all repos, 2026-12-16

Due now
 1. owner/repo issue 57: dashboard in prod (from PR 41, merged 12-09;
    confirm it is deployed first)
 2. owner/repo PR 38: "verify the cron runs nightly" — untracked, only in
    the PR body
Stale (due 14+ days)
 3. owner/api issue 12: error rate after rollout — due 11-20, 26 days over
Ticked, still open
 4. owner/repo issue 49: every box ticked → close it?
Not due yet: 3 (next: owner/repo issue 60 on 12-19)
FYI
 - weekly digest last updated 11 days ago: the routine may have stopped
 - Linear/Jira checks not scanned: no tracker tool

Which should I work on? Numbers, or "none".
```

Nothing due and every source ok: say "No post-merge checks due" with the
not-due-yet count, in one line.

## 4. Work a check

For each picked check, offer the actions that fit. The user picks.

- **Run it now.** Read the check and find a read-only way to verify it:
  `gh run list` / `gh run view` for a scheduled job, `curl` for an endpoint,
  a logs or metrics tool if one is connected, `gh api
  repos/OWNER/REPO/deployments` or `gh release list` to confirm a deploy.
  When it needs something you cannot reach (a dashboard behind a login, a
  device, production data), say what the user should look at and ask for the
  result. Report the evidence: the command and what it showed.
- **Passed: tick it.** Fetch the body (`gh issue view <n> --json body -q
  .body`), change only that one box from `[ ]` to `[x]`, show the line, and
  on a yes write it back (`gh issue edit <n> --body-file <file>`). A box in a
  comment: edit that comment the same way through `gh api`. When every box
  is then ticked, offer to close the issue with a short comment naming the
  evidence: `gh issue close <n> --reason completed --comment "<text>"`. For
  an untracked box in a merged PR, tick it in the PR body (`gh pr edit <n>
  --body-file <file>`).
- **Failed: it is a bug now.** Keep the check open. Offer a bug issue or
  ticket that links the check and the PR, drafted first, created on a yes.
- **Not yet: snooze it.** Ask for a date, or propose one ("deploy is
  Thursday: snooze to 2026-12-19?"). On a yes, rewrite only that line's
  trigger to `(verify after: <date>)`.
- **Drop it.** The check no longer applies. On a yes, close the issue as not
  planned with the user's reason (`gh issue close <n> --reason "not planned"
  --comment "<reason>"`), or, when other checks remain, strike the line
  (`- [x] ~~<check>~~ dropped: <reason>`).
- **Untracked: track it.** For a `merged_pr` check:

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

- **Ticked, still open.** Offer to close it, naming that every box is ticked.
- **PR closed without merge.** The check may never apply. Offer to drop it,
  or to move it to the PR that replaced this one.

Edit only the line you were asked to change. Another session or person may
have edited the issue since the scan: fetch the body again right before each
write.

## 5. Weekly digest (optional)

The scan only runs when someone asks. A weekly routine keeps one digest
issue current, so a due check reaches the user through a normal GitHub
notification even when no session runs.

**Set it up** ("set up the weekly follow-up digest", or `setup-digest`):

1. Ask which repo holds the digest issue (a personal repo is fine; it only
   needs `gh` access).
2. Show both drafts, and create them on one yes:
   - the issue: title "Post-merge checks digest", label `post-merge-digest`
     (create the label if missing), assigned to the user, body from
     `followups_scan.py digest`;
   - a weekly scheduled routine with the `schedule` skill (`/schedule`), on
     that repo, with this prompt:

     > Run the `followups` skill in digest mode: run `followups_scan.py
     > digest`, replace the body of the open issue labeled
     > `post-merge-digest` with its output, and when it lists checks under
     > "Due now" or "Stale", add one comment that names how many, ending
     > with the attribution footer. Change nothing else.

   If the `schedule` skill is not available, say so and give the user the
   prompt to schedule themselves.
3. The yes to the setup covers the routine's weekly edit of that one issue
   and its one comment. It never covers ticking, closing or editing any
   other issue.

**Digest mode** (`/followups digest`, run by the routine):

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/followups_scan.py digest > "$TMPDIR/digest.md"
gh issue list --label post-merge-digest --state open --json number,repository
gh issue edit <n> --repo <owner/name> --body-file "$TMPDIR/digest.md"
```

`digest` takes the same options as `scan`. Comment only when something is
due. When the output starts with scan problems, still update the issue: the
problems are then visible in it. The routine's environment needs this plugin
and an authenticated `gh`. When either is missing the routine cannot update
the issue, and the stale heartbeat below is how that shows.

**When the routine stops.** The digest issue's update time is its heartbeat.
A `digest` record with `stale: true` (older than 8 days) goes under **FYI**
in section 3, and `wrap` shows it too: "weekly digest last updated N days
ago: check the routine with `/schedule list`".

## 6. Session-start hint

The plugin's `SessionStart` hook (`followups_scan.py hook session-start`)
reads a per-repo cache in `~/.cache/tkrisztian95-skills/followups/` and adds
one line to the session when checks are due in the repo you opened. The cache
is refreshed in the background when it is older than 6 hours, so the hint
lags by one session at most. Outside a GitHub repo it stays silent. Turn it
off with `TKRISZTIAN95_FOLLOWUPS=0`.

When the hint appears, mention it once at the end of your first reply and
suggest `/followups`. When it says `followups hook: <reason>`, repeat that
line: the check did not run.

## 7. Report

End with one line per check you touched: ticked, closed, snoozed to a date,
tracked, dropped, or still open with why. Then the count still due.

```
Followups:
 ticked   owner/repo issue 57: dashboard in prod (curl /health → 200, on your yes)
 closed   owner/repo issue 57: every check passed
 snoozed  owner/api issue 12 → 2026-12-19
 tracked  PR 38 "cron runs nightly" → issue 61, labeled post-merge-check
Still due: 1 (owner/repo issue 49).
```
