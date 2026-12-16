---
name: open-pr
description: >-
  Open a pull request with `gh` — push the branch, write a clear title and body
  (summary, changes, diagram, monitoring and alerts, test plan, attribution
  footer), and open it as a draft by default. Finds its ticket (searching the
  tracker if no key is given) and links it. Assigns the author and requests
  reviewers from config or CODEOWNERS (skipped on your own personal repo), tracks
  every test-plan item that can only be checked after merge or deploy in the
  originating ticket (or a new issue when there is none), moves the ticket out of the backlog once
  work starts (in one line), and rebases a branch that is behind its base instead of
  merging the base in. Use whenever the user wants to open, create, raise, submit,
  or "put up" a PR, or says "open a PR for this", "gh pr create", "make a pull
  request". Headline rule: never let a bare `#N` in the body auto-link to an
  unrelated PR/issue — use `#N` only for a genuine cross-reference, otherwise
  word it, escape it, or backtick it. Adds a mermaid diagram from the diff for
  database, data-flow, or state-machine changes, and can upload a screenshot
  through the PR's comment box with browser automation (see
  `github-image-upload`). Lays out screenshots and diagrams side by side in
  tables (before/after screenshots in one row, variants as columns, related
  diagrams as columns named by the part they show, extra diagrams collapsed)
  so the body stays short. After opening, offers `self-review` on the draft
  and suggests a `/rename` in the format `<Project> - <TICKET> <task> (<status>)`.
---

# Open a Pull Request

Create a well-formed PR and avoid the auto-link footguns that turn a tidy body
into a mess of accidental cross-references.

## ⚠️ The `#N` auto-link trap (the main reason this skill exists)

In GitHub-flavored markdown, **a bare `#` followed by a number always auto-links
to the issue/PR with that number** — in PR/issue bodies and comments. AI tools
constantly trip on this: they write an ordered list or label items as "`#1`",
"`#2`", "option `#3`", and GitHub silently renders each as a link to PR/issue 1,
2, 3 — which are unrelated and confusing.

The rule:

<!-- shared:auto-link -->
- **`#N` and `@name` auto-link.** In GitHub markdown a bare `#` followed by a
  number links to that issue/PR (`#2` → issue/PR 2), and a bare `@name` pings
  that user. Write `#N` only for a genuine cross-reference. Otherwise word it
  ("option 2"), escape it (`\#2`), or backtick it.
<!-- /shared:auto-link -->

Safe forms by intent:

| Intent | ❌ auto-links wrongly | ✅ safe |
| ------ | -------------------- | ------- |
| Enumerating | `Three fixes: #1 …, #2 …` | `Three fixes: 1) …, 2) …` (or a real markdown list) |
| Labeling an option | `Go with option #2` | `Go with option 2` / `option \#2` / `` option `#2` `` |
| Step / item number | `see step #3` | `see step 3` |
| Real cross-ref | — | `#412` (genuinely linking PR/issue 412) |

For a markdown list, just use `-` or `1.` syntax — never hand-number with `#`.
Same caution for a bare 7–40 char hex string (auto-links as a commit) — only use
it when you mean it.

## Before opening

1. **Branch.** Don't open a PR from the default branch. If on `main`/`master`,
   create a branch first. Confirm what's committed: `git status`, `git log
   <base>..HEAD --oneline`.
2. **Base.** Default base is the repo's default branch (usually `main`). Confirm
   if the repo uses a different integration branch.
3. **Up to date with the base.** `git fetch origin`, then
   `git rev-list --count HEAD..origin/<base>`. If the branch is behind, rebase
   it onto the base before you open the PR (rule below). If the rebase
   conflicts, stop, run `git rebase --abort` unless the user wants to resolve it
   now, and report the files in conflict.
4. **Push.** `git push -u origin HEAD` so the branch exists on the remote. A
   branch that was pushed before and then rebased needs the confirmed
   `--force-with-lease` push below.
5. **Find the ticket** the PR is for. First look for a key in the user's
   request, the branch name, the commits and any existing PR body
   (`Fixes #N`, `PROJ-123`). When none names one, **search the tracker**
   before you decide there is no ticket: the tracker the repo is configured
   for (a `.claude/` config such as `.claude/jira.md`, a rule in
   `CONTRIBUTING.md` / `AGENTS.md`), through its skill or CLI; GitHub issues
   by default, with 2–4 words from the change:
   `gh issue list --state all --search "<words>" --limit 10`. Read the
   likely matches. Show the best match (or "none found") with the PR draft,
   and link it in the body after the Summary: `Closes #N` when the PR does
   everything the ticket asks, `Refs #N` when it does part of it, and say
   which part is left. Ask when unsure: `Closes` shuts the ticket on merge.

Every branch update follows one rule:

<!-- shared:rebase-not-merge -->
- **Rebase onto the base, never merge it in.** When a branch is behind its
  base, update it with `git fetch origin` and `git rebase origin/<base>`.
  Never run `git merge <base>`, `git merge origin/<base>` or a plain
  `git pull` of the base into a feature branch. A rebased branch that is
  already on the remote needs `git push --force-with-lease`. Before each such
  push, name the branch and the commits it replaces, and wait for an explicit
  yes. A yes covers that one push only. Never use plain `--force`.
<!-- /shared:rebase-not-merge -->

## Writing the PR

**Title** — a single concise line, conventional-commit style where the repo uses
it (`feat(scope): …`, `fix: …`). Titles don't auto-link `#N`, but keep them clean
anyway.

**Body** — use the template in [assets/pr-body-template.md](./assets/pr-body-template.md).
Structure:

- **Summary** — what changes and why, in a sentence or two.
- **Changes** — a markdown bullet list of the notable changes (use `-`, not `#`).
- **Diagram** — only for a structural change; see "Diagrams for structural
  changes" below. Omit the heading when the change is not structural.
- **Screenshot** — keep the heading. If you have browser automation, you can
  take the screenshot and upload it yourself; see "Adding a screenshot through
  the browser" below. Otherwise leave the slot for the author to fill. Never
  invent an image URL. If the change has no UI surface (refactor, build/CI,
  docs-only), write `N/A — <reason>`. Lay out two or more images in a table,
  not one under another; see "Lay out images and diagrams side by side".
- **Monitoring and alerts** — required; see "Monitoring and alerts" below.
- **Test plan** — how it was/should be verified. Use `- [ ]` checkboxes only for
  things genuinely meant to be tracked; otherwise plain bullets. An item that
  can only be verified after merge or deploy links the ticket that tracks it; see
  "Post-merge checks get tracked" below.
- **Footer** — the body ends with the footer from **Footer text** below. When
  the footer is off, the body ends with the test plan and has no `---` rule
  before it. Don't add the user's `@`-handle; the PR is already opened under
  their account.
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

Scan the finished body once for stray `#N` / `@name` before creating.

If the repo has its own PR template (`.github/PULL_REQUEST_TEMPLATE.md`, or rules
in `CONTRIBUTING.md` / `AGENTS.md` / `CLAUDE.md`), that template wins: keep its
headings in its order. Put the diagram under the template's closest section
(usually Summary or Changes) as a `### Diagram` subsection instead of adding a
new top-level heading.

## Monitoring and alerts

Plan for the change to fail somewhere (Murphy's law). The reviewer should see
how that failure would be noticed, not find out from a user. Keep the section
short, two to five bullets:

- **Noticed by** — which logs, metrics, error-tracker events or dashboards would
  show this change failing. Name them; "check the logs" is not an answer.
- **Alerts** — which existing alerts cover it, and which must be created. An
  alert that must exist but is not part of this PR is a post-merge item: it is
  tracked like any other (see below).
- **First move** — rollback, revert, feature flag off, or a manual fix.

A change with no runtime surface writes `n/a — <reason>`, for example
`n/a — docs only, nothing runs` or `n/a — CI config; a failure shows as a red
check`. Tooling, tests and docs PRs usually qualify. For a risky change (data
migration, auth, payments, a new external dependency, a wide rollout), suggest
running the `pre-mortem` skill (if installed) first and link its report.

## Post-merge checks get tracked

Some test-plan items can only be verified after the PR is merged or deployed:
a check in staging or production, a metric after rollout, a scheduled job's
next run, a live run of a tool on a real repo. An unticked box on a merged PR
is forgotten.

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

1. **Spot them** while writing the test plan: anything that cannot be checked
   before merge.
2. **Find the originating ticket**: the one from step 5 of "Before opening"
   (a key in the request, branch, commits or PR body, else a tracker search).
   Before creating a new issue, search for an existing one
   (`gh issue list --state open --search "<words>"`).
3. **Draft the follow-up** per the rule above: the checklist item or comment for
   the originating ticket, or a new issue (title, what to verify, how, where,
   what "done" looks like, the PR URL). Add the `post-merge-check` label, the
   PR reference and a `verify after:` trigger when it is not due right at the
   merge (see "Mark it so it comes back"). Show the drafts with the PR draft.
4. **Write them only after the user's OK.** Create the PR first, then edit the
   ticket or create the issue with the PR URL in it, then add the link to each
   test-plan item with the safe-edit flow in "Updating an existing PR body".
   A `#123` written there is a real cross-reference, so it may auto-link.
5. **If the user declines**, keep the item and say in your report that it is
   not tracked anywhere.

## The ticket moves when the PR opens

A ticket that is being built but still shows Backlog misleads everyone who
reads the board. Some repos are connected to their tracker and move the ticket
on PR open; many are not.

<!-- shared:ticket-start -->
- **Move the ticket when work starts.** When work on a ticket begins (a
  branch or worktree for it, its first commit, or its PR), read the ticket's
  current state. If it is still not started (Backlog, Todo, Triage, Open),
  move it to the tracker's started state: In Progress, or In Review when the
  PR is ready for review. Assign it to the user if it has no assignee. For a
  tracker with no states, such as a plain GitHub issue, assigning it is the
  move. Do not ask first; say it in one line: "Moved PROJ-12 to In Progress
  (work started)." Reading first matters: a repo connected to the tracker may
  already have moved it on PR open, and a ticket must never go backwards
  (In Review to In Progress) or skip to Done. Leave it as is when its project
  is read-only or the user said to leave it.
- **File work that starts now in the started state.** A ticket created for
  work that starts in the same request ("file a ticket and fix it") is
  created in progress and assigned to the user, not left in the backlog.
<!-- /shared:ticket-start -->

1. **Find the ticket** the PR is for, as in step 5 of "Before opening": a key
   in the request, branch or commits, else a tracker search.
2. **After `gh pr create`**, read the ticket. If it already shows the PR (an
   integration attached it) and a started state, do nothing. Otherwise move it
   per the rule above (In Progress for a draft PR, In Review for a PR that is
   ready) and link the PR from it if the tracker has no link yet.
3. **Report it** in the one line with the PR URL. No ticket found: say nothing.

## Diagrams for structural changes

A reviewer should not have to rebuild a schema or a request path in their head
from the diff. Before writing the body, look at the changed files and the diff
and decide whether the PR is structural. One PR can need more than one diagram.

| The PR changes… | Examples | Add |
| --------------- | -------- | --- |
| **The database** | migrations, DDL, ORM models or schema files, indexes, constraints, collection validators, seed data that changes shape | a schema diagram: mermaid `erDiagram` of the tables or collections touched, their changed columns or fields, keys and relations |
| **The data flow** | a new or rerouted API call, event, queue, webhook, IPC message, cache layer, sync job or third-party integration; a change in which side owns or transforms a value | a `sequenceDiagram` for request/response or event ordering, or a `flowchart` for routing and branching: the actors, the data that moves, and its direction |
| **A state machine or lifecycle** | new or changed statuses, transitions, or who may trigger a transition | a `stateDiagram-v2` of the states and transitions |

Not structural, so no diagram: a renamed local variable, a comment in a
migration, a copy or styling change, or a refactor that keeps every path.

How to write the diagram:

1. **Build it from the diff, nothing else.** Every table, field, actor, arrow and
   state must trace to a changed file. Do not draw parts of the system the PR
   does not touch, except as the minimum context to anchor the change (e.g. the
   existing table a new foreign key points to).
2. **Draw the new state and mark what changed.** When the PR alters an existing
   shape or path, draw it as it is after the PR and call out the changed parts
   in a note (`Note over API: new in this PR`) or a label (`Q["Job queue (new)"]`).
   Do not draw a before diagram next to an after diagram: before/after columns
   are for screenshots only. The sentence under the diagram says what moved.
3. **Keep it small.** Aim for under about 15 nodes or messages. If it is bigger,
   split by concern or leave out what did not change.
4. **Add one sentence under it** that says what to look at, e.g. "Check results
   now go through the job queue instead of returning inline."
5. **Keep it renderable.** GitHub renders ```` ```mermaid ```` blocks; a syntax
   error shows an error box instead. Quote labels that contain parentheses,
   colons, brackets or `#` (`A["POST /reports (filters)"]`), and avoid
   `end` as a bare node id in flowcharts. If `mmdc` (`@mermaid-js/mermaid-cli`)
   is available, render the block once to check it.
6. **Mark what you are unsure of.** If the diff does not settle a detail (a
   relation's cardinality, whether a call is sync or async), say so in the
   sentence under the diagram instead of guessing.

Example for a data-flow change:

````markdown
## Diagram

```mermaid
sequenceDiagram
  participant UI as Web app
  participant API as Backend
  participant Q as Job queue
  UI->>API: POST /reports (filters)
  API->>Q: enqueue report job
  Note over API,Q: new in this PR (was a synchronous build)
  Q-->>API: report ready
  API-->>UI: SSE report.completed
```

Report builds move off the request thread: the API enqueues a job and pushes
`report.completed` over SSE when it is done.
````

Example for a database change:

````markdown
## Diagram

```mermaid
erDiagram
  CUSTOMERS ||--o{ ORDERS : places
  ORDERS {
    uuid id PK
    uuid customer_id FK
    text status "new, one of pending, paid, shipped"
  }
```

Adds `orders.status` and a foreign key from `orders.customer_id` to `customers`.
````

## Lay out images and diagrams side by side

A reviewer compares images, not scrolls past them. Images or diagrams stacked
one under another make a long body and hide the difference. Put related visuals
in one table row, one column each, so they are seen together.

| You have… | Layout |
| --------- | ------ |
| One screenshot | a single `<img>`, no table |
| A before/after pair (bug fix, UI change) | one row, two columns: `Before`, `After` |
| The same screen in two or three variants (light/dark, desktop/mobile, empty/filled, error/success) | one row, one column per variant, the variant as the column header |
| Several screens or steps of a flow | a grid, at most 3 columns per row; a caption row or the column header says which step each is |
| Two or three small diagrams (about 8 nodes or fewer each) of the same thing: different parts of it (the upload request, the background job), or different views of it (the request flow, the states it drives) | one row, in an HTML table (below); each column header names the part or view the diagram shows |
| A large diagram, or an extra diagram that is not part of the same thing | the main one open; each extra one in a `<details>` block |

Before/after columns are for screenshots only. Never put an old diagram next to
a new one to compare them: draw the new state and mark what changed (see
"Diagrams for structural changes"). Diagrams share a row because they belong
together, and the column header says which part or view each one is.

Screenshots in a markdown table. Give every `<img>` a fixed `width` (400 for two
columns, 260 for three) and an `alt` that says what it shows:

```markdown
| Before | After |
| ------ | ----- |
| <img width="400" alt="Settings dialog before: Save button hidden" src="https://github.com/user-attachments/assets/<id>" /> | <img width="400" alt="Settings dialog after: Save button visible" src="https://github.com/user-attachments/assets/<id>" /> |
```

```markdown
| Light | Dark | Mobile |
| ----- | ---- | ------ |
| <img width="260" alt="…" src="…" /> | <img width="260" alt="…" src="…" /> | <img width="260" alt="…" src="…" /> |
```

Diagrams in an HTML table. A markdown pipe table cannot hold a fenced
```` ```mermaid ```` block, so use `<table>` and leave a blank line on both
sides of each fence, or GitHub shows the raw code:

````markdown
<table>
<tr><th>Request: enqueue the report</th><th>Worker: build and notify</th></tr>
<tr>
<td>

```mermaid
flowchart LR
  UI --> API --> Q["Job queue (new)"]
```

</td>
<td>

```mermaid
flowchart LR
  Q[Job queue] --> W[Worker] --> DB
  W --> UI["UI via SSE"]
```

</td>
</tr>
</table>

Report builds move to the job queue; the worker writes the result and notifies
the UI.
````

Extra or large diagrams collapse, so they do not push the test plan off the
screen:

````markdown
<details>
<summary>Diagram: full report lifecycle (stateDiagram)</summary>

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> running
  running --> done
```

</details>
````

Rules:

- **Tables only for related visuals.** Each row shows one thing. Do not put
  unrelated screenshots or diagrams in one row to save space.
- **Column headers say what differs.** For screenshots: `Before` / `After`, or
  the variant. For diagrams: the part or view, never `Before` / `After`.
- **Never collapse the only diagram or the before/after screenshot pair.**
  Those are what the reviewer came for. Collapse only extra views.
- **Side by side only when it fits.** Two columns halve the width of each
  diagram. A wide `sequenceDiagram` or a diagram above about 8 nodes becomes
  unreadable; give it its own row, or collapse it if it is an extra view.
- **Keep the sentence under the table.** The table shows the change, the
  sentence says where to look.
- **Check that it renders.** After creating the PR, open it once (`gh pr view
  <n> --web`, or the browser tool) and look at the tables. A missing blank line
  around a fence, or a `|` inside an `alt` text, breaks the layout.

## Creating it

**Open every PR as a draft.** The user reviews it and marks it ready for review
themselves. Open a non-draft PR only when the user explicitly asks for one in
this request ("open it ready for review", "not a draft"). Never run `gh pr ready`
(or flip the draft state any other way) unless the user explicitly asks; a green
CI run or "looks good" is not that ask.

### Assignee and reviewers

A PR with no owner and no reviewer sits. Set both, unless the repo is the
user's own:

1. **Own repo: skip both.** Compare `gh repo view --json owner --jq .owner.login`
   with `gh api user --jq .login`. If they match, the user is the only owner and
   reviewer: set no assignee, request no reviewers, and say so in one line.
2. **Assignee.** The PR author: `--assignee @me`.
3. **Reviewers.** Take them from, in this order: the repo's config (a `.claude/`
   file, or a `CONTRIBUTING.md` / `AGENTS.md` rule that names default
   reviewers), then `CODEOWNERS` (`.github/CODEOWNERS`, `CODEOWNERS` or
   `docs/CODEOWNERS`) for the changed files, else ask the user. Drop the author.
   **Never guess a reviewer** from `git log`, names in the code, or chat.
   A review request notifies people, so show the list with the PR draft and
   wait for the user's OK when they did not name the reviewers themselves.
   GitHub requests code owners by itself when a PR leaves draft; list them, but
   do not request them twice.

### Create

Pass the body via a file or heredoc (avoids shell-escaping the markdown):

```bash
gh pr create --draft --base main --head "$(git branch --show-current)" \
  --title "feat(x): …" --body-file /tmp/pr-body.md \
  --assignee @me --reviewer <login>,<org/team-slug>   # omit both on your own repo
```

Or `--body "$(cat <<'EOF' … EOF)"`. Add `--web` to open it in the browser for
final review.

Return the PR URL and say it is a draft, with the command to mark it ready:
`gh pr ready <n>`. If `pr-quiz` is installed, remind the user to run
`/pr-quiz <n>` before they mark it ready (a statement, not a question; the
rule in "After opening" applies when they mark it ready). If `pr-ask-review`
is installed, add in the same statement that once the PR (or the whole stack)
is ready, `/pr-ask-review` writes the Slack message that asks the team to
review it. GitHub doesn't notify reviewers about a draft, so the ask comes
after ready, not before. Then write the approved ticket edits or issues and link them (see
"Post-merge checks get tracked").

## Adding a screenshot through the browser

`gh` cannot upload images, but GitHub's web comment box can. When the change has
a UI surface and you have browser automation in a browser signed in to GitHub,
save the screenshot to disk as a PNG (a before/after pair for a bug fix) after
`gh pr create`, then follow the **`github-image-upload`** skill: check the
image for secrets, crop the original PNG with its bundled script, upload that
file's bytes through the PR's comment box, copy the `user-attachments` URL, clear
the box without posting, and put the URL in the `## Screenshot` slot with the
safe-edit flow in "Updating an existing PR body" below. Two or more images go
in a table (see "Lay out images and diagrams side by side").

Short version, if that skill is not installed: drop the original PNG file onto
the comment textarea (never click "add files": it opens a native picker; never
upload a browser screenshot of the image: it re-encodes to a scaled JPEG and
blurs text), wait until the
`Uploading…` placeholder turns into a
`https://github.com/user-attachments/assets/<id>` URL, copy it, clear the box,
and never click Comment.

If the browser tool is missing, the user is not signed in, or the upload fails,
leave the slot for the author and say so. Never invent an image URL, and never
post a comment just to get one. If linking a tracked issue ("Closes #123"),
that's a legitimate `#N` — keep it.

## Updating an existing PR body

Never overwrite a PR description from scratch — you'll wipe content the author
added by hand. Fetch first, edit surgically:

```bash
gh pr view <n> --json body --jq .body > /tmp/pr-body.md   # current body
# edit /tmp/pr-body.md, then:
gh pr edit <n> --body-file /tmp/pr-body.md
```

When editing, **preserve**:

- **Screenshots / recordings** — any `https://github.com/user-attachments/assets/…`
  URL under `## Screenshot` (or anywhere). These were uploaded by the author and
  cannot be regenerated; keep them verbatim, including the surrounding `<img>` /
  `![]()` markup and the table or `<details>` block they sit in. To add an
  image to an existing table, add a cell or a row; do not rebuild the table.
- **Checkbox progress** — the `[x]`/`[ ]` state in `## Test plan`, and the
  tracking link on each post-merge item.
- **Footer references** — any auto-appended issue/tracker links.

**Keep the diagram in sync.** When new commits change the schema, the data flow
or the states, update the diagram in the same edit. A diagram that contradicts
the code is worse than none. If a later commit makes the PR structural and it
has no diagram yet, add one (see "Diagrams for structural changes").

Only rewrite the sections you actually mean to change. If unsure whether a line
is author-added, leave it.

## After opening

- **Close the report in this order:** the PR URL and `gh pr ready <n>` (with
  the pr-quiz reminder, when the quiz rule applies, and the `pr-ask-review`
  pointer, both as statements), then the
  rename line below if there is one, then one question: the self-review offer.
  Never end with two questions.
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
- **Offer a self-review** as the closing question: "Draft is up. Run
  `self-review` on it now?" (it hardens the PR before a human sees it). Only
  offer: a self-review starts up to 10 agents, so wait for the user's yes.
  Skip it when `self-review` or `pr-findings` is not installed.
<!-- shared:never-merge -->
- **Never merge without explicit approval.** Merging is always a manual,
  user-approved action. Opening, reviewing, or fixing a PR never implies
  permission to merge, and neither does green CI, an approving review, or "looks
  good". Merge only on a clear instruction to merge this PR now, such as "merge
  it". This holds in auto/bypass permission modes and in background jobs too.
<!-- /shared:never-merge -->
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

<!-- shared:relay-warnings -->
The user sees only what you write, not this script's stderr or text a hook
injects. Repeat every warning and error the script prints, word for word. Do
not summarize one away.
<!-- /shared:relay-warnings -->

- **Branch falls behind the base** while the PR is open: rebase it, as in
  "Before opening". Never merge the base into it, and push only with a
  confirmed `--force-with-lease`.
- For hardening your own PR, that's `self-review`. For feedback reviewers
  leave on it, that's `address-review`. For reviewing someone else's PR,
  that's `pr-review`.
