---
name: ship-stack
description: >-
  Take your open PR or stack of PRs from "code done" to "ready for review", and
  then from "merged" to "cleaned up". Rebases stacked branches in order (never
  merges the base in), waits for CI and reports failures with the log tail,
  fills a before/after screenshot table for UI changes (via open-pr), runs
  self-review (through `pr-findings`), tracks test-plan items that can only
  be checked after merge
  (in the originating ticket, or a new issue when there is none), then marks ready and requests reviewers from a per-repo
  config or CODEOWNERS, refreshes an optional status page for the stack, and
  after merge pulls main, retargets or rebases the next PR, removes merged
  branches and worktrees, and moves linked tickets to done. Never merges; asks
  before every force-push and every outward action.
  Runs only when the user types `/ship-stack`. It covers situations like "ship
  it", "ship the stack", "finish this PR", "get this ready for review", "mark
  ready", "add reviewers", "check if CI passed", "check again", "update the
  artifact", "update the status page", "merged", "it's merged, clean up".
disable-model-invocation: true
---

# Ship stack

Drive the user's open PRs through the rituals they would otherwise type by hand:
rebase, wait for CI, screenshots, self-review, mark ready, reviewers, status
page, and cleanup after merge. One PR is a stack of one.

This skill reuses other skills instead of repeating them:

- **`open-pr`**: screenshot capture and the safe way to edit a PR body.
- **`github-image-upload`**: uploading a screenshot through the PR's comment box.
- **`pr-findings`**: the findings shown before a PR is marked ready (the
  engine behind `self-review`, run report-only with `no-ask`).
- **`jira`**, a Linear MCP server, or `gh issue`: ticket moves after merge.

If a skill is not installed, do that step by hand with the same rules, or skip
it and say so.

## Guardrails

These rules hold in every step, in auto and bypass permission modes too.

<!-- shared:never-merge -->
- **Never merge without explicit approval.** Merging is always a manual,
  user-approved action. Opening, reviewing, or fixing a PR never implies
  permission to merge, and neither does green CI, an approving review, or "looks
  good". Merge only on a clear instruction to merge this PR now, such as "merge
  it". This holds in auto/bypass permission modes and in background jobs too.
<!-- /shared:never-merge -->
- **This skill never merges, even when asked.** The user merges in GitHub and
  then says "merged". If they ask you to merge, point them to the never-merge
  rule above and let them do it.
<!-- shared:rebase-not-merge -->
- **Rebase onto the base, never merge it in.** When a branch is behind its
  base, update it with `git fetch origin` and `git rebase origin/<base>`.
  Never run `git merge <base>`, `git merge origin/<base>` or a plain
  `git pull` of the base into a feature branch. A rebased branch that is
  already on the remote needs `git push --force-with-lease`. Before each such
  push, name the branch and the commits it replaces, and wait for an explicit
  yes. A yes covers that one push only. Never use plain `--force`.
<!-- /shared:rebase-not-merge -->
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
- **Outward actions need an explicit verb.** Marking ready, requesting
  reviewers, retargeting a PR, deleting a remote branch, posting to a shared
  status page, and moving a ticket all change what other people see. Do each
  one only when the user's message names it ("mark ready", "add reviewers",
  "move the ticket"). Green CI, a clean self-review, or "looks good" is not that
  verb. When unsure, ask.
<!-- shared:pr-quiz-gate -->
- **Quiz before ready or approve, if `pr-quiz` is installed.** Before a PR is
  marked ready or approved, look for `scripts/pr_quiz.py` in the first of these
  folders that exists: `${CLAUDE_PLUGIN_ROOT}/skills/productivity/pr-quiz`,
  `${CLAUDE_PROJECT_DIR}/.claude/skills/pr-quiz`, `~/.claude/skills/pr-quiz`.
  If none exists, skip this rule. Otherwise run
  `python3 <dir>/scripts/pr_quiz.py mode --repo <owner/name> --pr <n>` and act
  on its `mode`:
  - `off`: no quiz.
  - `soft`: offer `/pr-quiz` once. If the user declines, ask once for one
    line: "Why is the quiz not needed here?" Then log it with
    `pr_quiz.py log --repo <owner/name> --pr <n> --head-sha <headRefOid>
    --mode soft --result skip --reason "<their words>"`. If they decline to
    give one, use `--reason "none given"` and go on. Never write the reason
    for them. The script sets the log's author or review kind from `gh`.
  - `hard`: run `pr_quiz.py status --repo <owner/name> --pr <n>`. If
    `satisfied` is false, run `/pr-quiz` first. Go on only when `status` says
    `satisfied: true`. A skip in hard mode goes through `/pr-quiz`.

  For someone else's PR, use `/pr-quiz <n> review`. The quiz stays private:
  never post it.
<!-- /shared:pr-quiz-gate -->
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
- **PR bodies keep the footer.** When you edit a PR body, keep its last line,
  the footer from **Footer text**. Add it if the body has none and the footer
  is on.
<!-- shared:auto-link -->
- **`#N` and `@name` auto-link.** In GitHub markdown a bare `#` followed by a
  number links to that issue/PR (`#2` → issue/PR 2), and a bare `@name` pings
  that user. Write `#N` only for a genuine cross-reference. Otherwise word it
  ("option 2"), escape it (`\#2`), or backtick it.
<!-- /shared:auto-link -->
- **Stop on surprise.** A rebase conflict, a PR that is not the user's, a
  branch with unpushed work, or a failing safety check stops the step. Report
  what you found and wait.

## Config: `.claude/ship-stack.md`

Read `.claude/ship-stack.md` in the repo root first. It holds the facts the user
would otherwise retype: base branch, default reviewers, dev server command and
port, which paths are UI, the status page target, and the ticket tracker. The
seed is [assets/ship-stack-template.md](./assets/ship-stack-template.md).

- If the file is missing, use the defaults below and offer once to write it
  from the seed. Show the draft and write it only on a yes.
- If the user states a repo fact during the session ("the dev server is always
  on port 5173"), offer to add it to the config so they do not type it again.
- Never put people's names in the skill. Reviewers come only from the config or
  CODEOWNERS.

Defaults when a value is missing: base is the repo's default branch
(`gh repo view --json defaultBranchRef --jq .defaultBranchRef.name`), reviewers
come from CODEOWNERS, no status page, no tracker.

## Step 0: Map the stack

```bash
gh pr list --author "@me" --state open \
  --json number,title,headRefName,baseRefName,isDraft,url,headRefOid
git worktree list
```

Build the chain: the bottom PR targets the base branch, and each next PR
targets the previous PR's head branch. If the user named PRs, use only those.
If several chains exist and the user did not say which, ask.

Show the stack as a table before doing anything:

| Order | PR | Branch | Base | Draft | Worktree |
| ----- | -- | ------ | ---- | ----- | -------- |

Use `PR 123` or the full URL in tables you post to GitHub. A bare `#123` is
fine only when you mean to link that PR.

A branch checked out in another worktree must be rebased from inside that
worktree. Note which worktree owns each branch.

## Step 1: Pre-flight (rebase and CI)

### Rebase in order

Branches are updated by rebasing only (see the guardrail): never merge the
base into a branch, even to clear a conflict quickly.

1. `git fetch origin`. Check each worktree with `git status --porcelain`. If one
   has uncommitted changes, stop and ask.
2. Record two tips per branch before you rebase: the local tip
   (`git rev-parse <branch>`), which `--onto` needs, and the remote tip
   (`git rev-parse origin/<branch>`), which the lease needs. If the local tip
   is ahead of the remote one, the branch has unpushed commits: say so.
3. Rebase bottom-up. The bottom branch goes onto `origin/<base>`. Each next
   branch goes onto the new tip of its parent:

   ```bash
   git rebase origin/<base>                            # bottom branch
   git rebase --onto <parent> <old-parent-tip> <branch>   # each next branch
   ```

   On git 2.38 or later, `git rebase --update-refs origin/<base>` from the top
   branch rebases the whole chain in one go. It works only when no branch in
   the chain is checked out in another worktree.
4. If a rebase conflicts, stop. Run `git rebase --abort` unless the user wants
   to resolve it now. Report the files in conflict.
5. If nothing moved (each branch already sits on its parent's tip), skip the
   push.

### Push (needs a yes each time)

List each branch with its old tip, new tip, and `git log --oneline
<old>..<new>` count, then ask: "Force-push these N branches with
`--force-with-lease`?" Only on a yes:

```bash
git push --force-with-lease=<branch>:<recorded-remote-tip> origin <branch>
```

Pass the recorded remote tip so the push fails if someone else pushed in the
meantime. If it fails, stop and report. Do not retry with a weaker lease.

### Wait for CI

Do not make the user type "check again". Watch CI in the background and report
once it settles:

```bash
gh pr checks <n> --watch --fail-fast --interval 30
```

Run it with `run_in_background`, or use the Monitor tool or `/loop` if the
session has them. For a stack, watch every PR. Add `--required` when the config
says to watch only required checks.

When a check fails, find the failed run and show the tail of the failing job:

```bash
gh pr checks <n> --json name,state,link,workflow
gh run view <run-id> --log-failed | tail -n 80
```

Report per PR: check name, failing step, the last lines that show the error,
and the run link. Do not fix the code unprompted. Offer a fix, or offer to
rerun a flaky job (`gh run rerun <run-id> --failed`) when the log points to
infrastructure rather than the change.

## Step 2: Screenshots (UI-visible changes only)

A PR is UI-visible when its diff touches the config's UI paths, or, with no
config, files that render UI: components, pages, templates, styles, or assets.
Skip refactors, backend, CI, and docs, and put `N/A — <reason>` in the
screenshot slot.

For a UI-visible PR:

1. Start the dev server with the config's command and URL. Use the worktree
   that owns the port. If the port is taken by another worktree, ask before
   stopping that server.
2. Capture **before** on the PR's base branch and **after** on the PR branch,
   at the same URL, viewport, and state. If the page needs sign-in and the
   browser is not signed in, ask the user to sign in, then go on.
3. Upload with the `github-image-upload` skill. Check each image for secrets,
   personal data, and customer content before upload. Never post a comment to
   get the upload URL.
4. Edit the body with `open-pr`'s "Updating an existing PR body" flow: fetch
   the body, replace only the screenshot section, keep everything else
   (existing images, checkbox state, footer), then `gh pr edit --body-file`.

The table to fill:

```markdown
## Screenshot

| Before | After |
| ------ | ----- |
| <img width="400" alt="Settings page before" src="https://github.com/user-attachments/assets/<id>" /> | <img width="400" alt="Settings page after" src="https://github.com/user-attachments/assets/<id>" /> |
```

Add one row per screen or state that changed. If the browser tool is missing
or the upload fails, leave the slot for the user and say so. Never invent an
image URL.

Write temporary body files to the session scratchpad, not to the repo.

## Step 3: Ready for review

1. **Self-review.** Run `pr-findings <pr> no-ask` on each PR, bottom first
   (the report-only engine behind `self-review`; this step asks one question
   for the whole stack instead of one per PR). Show the merged findings.
   Ask that one question whenever there is anything to decide: shown
   findings, or lower-confidence ones (`pr-findings`
   `references/verification.md`, "Second pass"). Offer: fix, verify the
   lower-confidence ones first, or go on. Blocking findings make it a stop,
   including one named in the report's "Not shown" line: a low confidence
   score does not clear it. Fixes follow `self-review` step 4: on the
   reviewed head only, red before green, ask before pushing. `pr-findings`
   never posts, and neither does this step.
2. **Track post-merge checks.** Read each PR's `## Test plan`. For every
   unticked item that can only be verified after merge or deploy and has no
   tracking link (`#N`, a tracker key or a URL on the line), place it per the
   post-merge rule in Guardrails. Draft the ticket edits and new issues, and
   show them. Write them only after the user says so, then add each link to its
   item with a fetch-edit-`gh pr edit --body-file` round trip. Do this before marking
   ready. If the user declines, say in the report which item is untracked.
3. **Quiz gate.** Apply the pr-quiz rule in Guardrails to each PR before you
   ask to mark it ready. Skip this item when `pr-quiz` is not installed.
4. **Wait for the verb.** Ask: "Mark PR 123 ready and request reviewers?" For a
   stack, ask whether to mark only the bottom PR or all of them.
5. **Mark ready** only when the user said "mark ready", "ready", or equivalent:

   ```bash
   gh pr ready <n>
   ```

6. **Reviewers.** Build the list, then show it:
   - Default reviewers from `.claude/ship-stack.md`.
   - Code owners for the changed files, from `.github/CODEOWNERS`, `CODEOWNERS`,
     or `docs/CODEOWNERS`. GitHub requests code owners by itself when a PR
     leaves draft, so list them but add only the ones it did not.
   - Drop the PR author and anyone already requested
     (`gh pr view <n> --json reviewRequests`).

   Request only when the user said "add reviewers", "request review", or named
   the reviewers:

   ```bash
   gh pr edit <n> --add-reviewer <login>,<org/team-slug>
   ```

   If the list is empty, say so and ask who to add. Never guess a reviewer.

7. **Slack ask.** When `pr-ask-review` is installed and at least one PR is now
   ready, offer it once, as the last question of this step: "Write the Slack
   message asking for review of this stack?" On yes, run it with one `--pr`
   per PR of the stack, so it does not have to guess the batch. It prints the
   text to paste and posts nothing.

## Step 4: Track (optional)

Skip this step when the config has no status page target and the user did not
ask for one.

Collect the state of every PR in the stack:

```bash
gh pr view <n> --json number,title,url,isDraft,state,reviewDecision,statusCheckRollup,mergedAt
```

Render one row per PR: order, PR link, title, draft or ready, CI (passing,
failing, pending), review (approved, changes requested, pending), merge state.
Add a "last updated" time.

Write it to the configured target:

| Target | How | Needs a verb |
| ------ | --- | ------------ |
| claude.ai artifact | republish to the same artifact URL (read it first) | no, it is private |
| local file | edit the file in place | no |
| GitHub issue or PR comment | `gh issue edit` or `gh api` PATCH of the existing comment | yes, the first time each session |

Refresh after each step only when the config says "after each step", or when the
user says "update the artifact" or "update the status page". Update the
existing target. Never create a second page or a second comment.

## Step 5: After merge

Start when the user says "merged". Check it first:

```bash
gh pr view <n> --json state,mergedAt,headRefName,headRefOid,baseRefName
```

If `state` is not `MERGED`, stop and say so.

1. **Update the base.** In the main worktree:

   ```bash
   git switch <base> && git pull --ff-only
   ```

   If the fast-forward fails, stop. Do not reset.
2. **Next PR in the stack.** Find the PR whose base was the merged branch.
   - GitHub retargets it to `<base>` by itself when the merged branch is
     deleted. Check `baseRefName`. If it still points at the merged branch,
     retarget only after the user says so:
     `gh pr edit <next> --base <base>`.
   - With squash or rebase merges, the next branch still carries the old
     commits. Rebase it onto the new base, dropping them:

     ```bash
     git rebase --onto origin/<base> <merged-headRefOid> <next-branch>
     ```

     `<merged-headRefOid>` is the merged PR's `headRefOid` from the check above.

   - Then the same force-push rule as step 1: show the commits, ask, and push
     with `--force-with-lease=<branch>:<recorded-remote-tip>`. Re-run step 1's
     CI watch.
3. **Delete the merged local branch and its worktree** after these checks pass:
   - the PR is `MERGED`;
   - the local branch tip equals the PR's `headRefOid`, or every local commit
     is already on the remote branch (`git log origin/<branch>..<branch>` is
     empty), so no unpushed work is lost;
   - the worktree has no uncommitted or untracked files
     (`git -C <path> status --porcelain` is empty).

   Then:

   ```bash
   git worktree remove <path>     # never --force
   git branch -D <branch>         # -D because squash merges defeat -d
   ```

   If a check fails, keep the branch, report which check failed, and ask.
4. **Remote branch.** If the repo did not delete it on merge, ask before
   `git push origin --delete <branch>`.
5. **Tickets.** Find the linked ticket from the config's key pattern in the
   branch name, PR title, or body. If a tracker tool is available (the `jira`
   skill, a Linear MCP server, or `gh issue`), show the ticket and its current
   state, and move it to the done state only after the user says so. If no tool
   is available, list the tickets for the user to close.
6. **Status page.** Refresh it (step 4) so the merged PR shows as merged.

End with a short report: what merged, what was rebased or retargeted, what was
deleted, what is next in the stack.

## Verbs at a glance

| Action | Runs on |
| ------ | ------- |
| Rebase locally, watch CI, read logs, run self-review | the skill being invoked |
| Force-push a rebased branch | a yes to the push you just listed |
| Edit the PR body (screenshot table) | the skill being invoked for a UI PR |
| Add post-merge checks to the originating ticket, or create a new issue | a yes to the drafts you just showed |
| Mark ready | "mark ready", "ready" |
| Request reviewers | "add reviewers", "request review", or named reviewers |
| Retarget a PR, delete a remote branch | a yes to that action |
| Post to a shared status page | "update the status page" or a yes |
| Move a ticket | "move the ticket", "close the ticket", or a yes |
| Merge | never, the user merges |
