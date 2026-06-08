---
name: pr-review
description: >-
  How to leave review comments on a pull request and follow through after.
  Covers attribution on comments posted under the user's account, tracking the
  threads you open until merge, watching for replies and follow-up commits, and
  handling unchecked tasks in the PR description. Use whenever you review a PR,
  post a review or review-thread comment, reply to a PR comment, or the user
  asks "what's happening on PR #N", "did they address my feedback", "review this
  PR", or wants to leave / follow up on PR feedback. This is review *etiquette
  and follow-through* — for finding bugs in a diff, use a code-review tool; this
  governs how the comments are written and tracked once you have them.
---

# PR Review — comments & follow-through

This skill governs *how you leave review comments and what you do after*, not how
you find issues in a diff. It assumes you already have findings (from your own
read, `/code-review`, or another reviewer skill) and are about to post and track
them.

Three guardrails apply whenever you post on a PR:

- **Attribution** — every comment posted under the user's account must say it was
  written by Claude Code. End with a footer (`🤖 Generated with [Claude
  Code](https://claude.com/claude-code)`); when replying to a comment the *user*
  wrote, also open with a one-line preamble (`🤖 Claude Code here.`) so first-person
  words don't read as the user talking to themselves. Never include the user's own
  @-handle — the comment is already under their account.
  **Footer exception:** replies that confirm fixing review feedback (e.g. "Fixed
  in commit `<sha>`" follow-ups after addressing a reviewer's point) **omit the
  footer** — the SHA and reply context already mark it as automated follow-up. The
  preamble still applies when replying to a comment the user wrote.
- **Never merge without explicit approval** — leaving a review never implies
  permission to merge. Wait for a clear "merge it"; green CI or "looks good" isn't
  it.
- **`#N` auto-links** — a bare `#2` in a comment body links to issue/PR 2. When a
  number isn't a cross-reference, word it ("option 2"), escape (`\#2`), or
  backtick it.

## Leaving the review

Write findings as review-thread comments anchored to the relevant lines where you
can; use a top-level comment for the summary. Keep each comment to its point.

After posting, **remember every thread you opened** — note each comment URL
(`#issuecomment-<id>` for top-level, `#discussion_r<id>` for review threads) and
the substantive point it made. An in-conversation list is enough; persist to
memory only if the session spans a long gap. This list is what lets you answer
"what's happening on PR #N?" in one shot later without re-reading the diff.

## Following through until merge

A review isn't done when you post it. Track the PR until it merges:

1. **Watch for replies.** When the user returns to the PR, check whether the
   author or anyone replied in your threads — `gh api
   repos/<owner>/<repo>/pulls/<num>/comments` for review threads, `gh pr view
   <num> --comments` for top-level. Surface unread replies proactively; don't wait
   to be asked.

2. **Watch for commits that address feedback.** When new commits land, compare
   each commit's diff against the points you raised. For each point, report
   "addressed in `<sha>`", "partially addressed (X done, Y not)", or "no commit
   touches this yet" — and be specific about which lines.

3. **Flag commitments that were dropped.** If you suggested X, the author said
   "good idea, will do in a follow-up", and then merged without doing it, raise
   it.

4. **Don't auto-comment.** Surface findings to the user first. They decide whether
   to reply, mark resolved, or push for more. Only post a follow-up comment when
   the user explicitly says to.

The goal: when the user asks "what's happening on PR #N?" you answer in one shot
— which points landed, which got responses, which are still open.

## Unchecked tasks in the PR description

When reviewing, scan the PR description for unchecked markdown checkboxes
(`- [ ] ...`) — usually under `## Test plan`, `## Checklist`, or `## TODO`. For
each open box:

- **Surface it.** An open box at review time is a live gap; don't assume the
  author will get to it.
- **Classify it.** Blocked on an external dep (linked ticket, infra ask)? A
  genuine TODO the author forgot? A deprioritized nice-to-have? The description
  usually tells you — quote the relevant context.
- **Distinguish merge-blockers from follow-ups.** "Blocked on PROJ-NNN" or
  optional items usually aren't blockers; core acceptance criteria ("tests pass",
  "deployed to staging") usually are.

### Where it goes

- **In the chat summary to the user:** an "Open items from the PR description"
  section is fine — list the unchecked boxes verbatim with your classification.
- **In a posted PR comment:** do **not** reproduce the checkboxes. A `- [ ]` list
  inside a comment creates duplicate trackable items in GitHub's UI. Instead,
  mention briefly that the description has open items and characterize them in one
  sentence — e.g. "Test plan still has one unticked post-merge validation step
  (install in Oxygen) — flagging since the fix isn't proven until that runs." Refer
  the reader back to the description; don't restage the list.
- **Section order in posted PR comments** — the open-items note is a contextual
  reminder, not the headline, so it goes near the end:
  1. Suggested follow-ups (non-blocking)
  2. Open items (one-paragraph mention, no checkboxes)
  3. Overall

Skip the open-items section entirely if the description has no checkbox list.
