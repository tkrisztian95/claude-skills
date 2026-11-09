---
name: pr-review
description: >-
  How to leave review comments on a pull request and follow through after.
  Covers attribution on comments posted under the user's account, tracking the
  threads you open until merge, watching for replies and follow-up commits, and
  handling unchecked tasks in the PR description. Use whenever you review a PR,
  post a review or review-thread comment, reply to a PR comment, or the user
  asks "what's happening on PR #N", "did they address my feedback", "review this
  PR", or wants to leave / follow up on PR feedback. If you don't already have
  findings, it generates them with the same multi-agent fan-out as `self-review`
  (parallel read-only lens agents, each loading the relevant skills), shows the
  findings and the exact draft comments to the user, and posts nothing until the
  user explicitly approves; then governs how the approved findings are posted,
  attributed, and tracked through to merge. Asks
  the author for a schema diagram when the PR changes the database and for a
  mermaid chart in the PR description when it changes data flow, and checks UI
  input fields for length, format/regex, range, and contradictory-value
  validation.
---

# PR Review — comments & follow-through

This skill covers *finding the issues, leaving the review comments, and following
through after*. The finding stage is a multi-agent fan-out (see below); if you
already have findings — from your own read, `/code-review`, `self-review`, or
another reviewer skill — skip straight to the approval gate, then posting and
tracking.

Four guardrails apply whenever you post on a PR:

- **Show before posting** — never post a review, inline thread, summary comment
  or reply before the user has seen the findings and the exact comment text in
  chat and explicitly said to post. "Review this PR" asks you to *find and show*
  findings, not to publish them. See "Approval gate" below. This holds in
  auto/bypass permission modes and in background jobs too.
- **Attribution** — every comment posted under the user's account must say it was
  written by Claude Code. End with a footer (`🤖 Generated with [Claude
  Code](https://claude.com/claude-code)`). Never include the user's own
  @-handle — the comment is already under their account.
  **Footer exception:** replies that confirm fixing review feedback (e.g. "Fixed
  in commit `<sha>`" follow-ups after addressing a reviewer's point) **omit the
  footer** — the SHA and reply context already mark it as automated follow-up.
- **Never merge without explicit approval** — leaving a review never implies
  permission to merge. Wait for a clear "merge it"; green CI or "looks good" isn't
  it.
- **`#N` auto-links** — a bare `#2` in a comment body links to issue/PR 2. When a
  number isn't a cross-reference, word it ("option 2"), escape (`\#2`), or
  backtick it.

## Finding the issues (multi-agent fan-out)

When you don't already have findings, generate them the same way `self-review`
does — don't review the whole diff in one linear pass:

1. **Triage** the changed file list and diff: languages/frameworks, surface area
   (UI, API, persisted shapes, auth, build/CI, docs), blast radius. Also answer
   three yes/no questions: does it change the **database**, does it change **data
   flow**, does it add or change **user input in the UI**? (Definitions in
   `self-review` → "Triage — decide the lenses".)
2. **Fan out** one read-only review agent per relevant lens via the `Agent` tool,
   spawned in a **single message** so they run concurrently: correctness, edge
   cases, regressions/contracts, security, tests/coverage, stack-specific quality,
   **spec compliance**, **diagrams**, and **input validation**. Skip lenses that
   don't apply, **except spec compliance, which always runs**. It checks the diff
   against its governing spec (spec files, contracts, ticket acceptance criteria,
   the PR description's own claims) at the level of requirement text, not just
   scenarios.
   - **Diagrams** runs when the PR changes the database or data flow. Database
     change → ask for a schema diagram (mermaid `erDiagram` by default). Data-flow
     change → ask for a mermaid chart in the PR description. If one is there,
     check it matches the diff.
   - **Input validation** runs when the PR adds or changes UI input fields. It
     checks each field for required/empty, length (UI limit vs. storage limit),
     format/regex, numeric range, contradictory or cross-field values,
     normalization, server-side enforcement, and accessible error feedback.

   Lens detail for all three lives in `self-review` → "The spec-compliance lens",
   "The diagrams lens", and "The input-validation lens". Pass that section to the
   lens agent.
3. **Load skills per lens** — each agent pulls the skills matching its lens and the
   triaged stack via the `Skill` tool (UI → `frontend-design` / `ui-ux-pro-max` /
   `web-design-guidelines`; React/Next → `vercel-react-best-practices`; security →
   `security-review`; docs → `writing-guidelines`; unsure → `find-skills`). Use
   repo code-intelligence (e.g. GitNexus) for blast radius when wired in.
4. **Standing rules for every agent:** read-only (Read/Grep/Glob + read-only Bash;
   no edits, no `gh` writes), review against surrounding code, return each finding
   as `severity | file:line | problem | fix`, and return *only* the findings list.
5. **Merge** — you (the orchestrator) dedupe overlapping findings, drop false
   positives, resolve severity toward the higher one. This is the finding set you
   take to the approval gate below.

The mechanics mirror `self-review` (its single source for lens detail); the
difference is the destination — `self-review` stops at a chat report, this skill
goes on to post (after approval) and track. If `/code-review` or `self-review`
already produced findings, skip this section and take those to the approval gate.

## Approval gate — show findings before posting

Nothing goes to GitHub until the user has seen it. After the findings are merged,
**stop and show them in chat**, then wait for an explicit go-ahead. This step is
mandatory and is never skipped:

- a request like "review this PR" or a pasted PR link does not count as approval
  to post;
- auto/bypass permission modes do not count either;
- in a background job, end the turn with the findings and ask. Do not post and
  report afterwards.

Show, for each finding:

- severity (blocker / should-fix / nit) and `file:line`;
- the problem and the evidence (the trace, test or probe that confirmed it);
- the **exact comment text** you would post, including any `suggestion` block
  and the attribution footer, so the user approves the words, not a paraphrase.

Then show:

- the draft top-level summary comment, in full;
- the review event you propose — `COMMENT`, `REQUEST_CHANGES` or `APPROVE` — and
  why. Never approve or request changes on your own; propose it and let the user
  choose;
- anything you deliberately left out (false positives, pre-existing issues you
  would raise as follow-ups instead), in one line each, so the user can bring
  them back.

Ask which findings to post, with what edits, and with which event. Post only what
the user approves, with their edits applied. If they approve only some findings,
post only those; never add new findings at posting time without showing them
first. The same gate applies to any later comment on the PR: a follow-up reply,
a re-review, or an approval after fixes.

## Leaving the review

Only after the approval gate above. Write findings as review-thread comments anchored to the relevant lines where you
can; use a top-level comment for the summary. Keep each comment to its point.

- **Diagram requests** are about the PR description, not a line of code. Put them
  in the top-level summary comment under a short "Diagrams" heading. Say which
  diagram is missing and why the change needs it (e.g. "adds `orders.status` and
  a FK to `customers`", "check results now go through the queue instead of
  returning inline"). Put the draft diagram from the lens inside a
  `<details><summary>Draft diagram</summary>` block, label it as a draft built
  from the diff, and ask the author to correct it and add it to the description.
  If the description has a diagram that contradicts the diff, anchor that finding
  to the code line it disagrees with and quote the wrong part of the diagram.
- **Input-validation findings** are anchored to the field's line (the input
  element or its schema rule). Name the field, the missing rule, and the concrete
  value that gets through (e.g. "a 300-character name passes the form and fails
  the `varchar(255)` insert"). Use a GitHub `suggestion` block when the fix is a
  one-line schema or attribute change.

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

3. **Re-check requested diagrams.** If you asked for a diagram, re-read the PR
   description (`gh pr view <num> --json body`). Report whether it was added, and
   whether it still matches the code after later commits. A schema or flow that
   changes after the diagram was drawn makes the diagram stale; flag that too.

4. **Flag commitments that were dropped.** If you suggested X, the author said
   "good idea, will do in a follow-up", and then merged without doing it, raise
   it.

5. **Don't auto-comment.** Surface findings to the user first. They decide whether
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
  1. Diagrams (requested diagrams with their drafts; omit when none)
  2. Suggested follow-ups (non-blocking)
  3. Open items (one-paragraph mention, no checkboxes)
  4. Overall

Skip the open-items section entirely if the description has no checkbox list.
