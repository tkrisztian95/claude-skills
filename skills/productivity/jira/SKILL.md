---
name: jira
description: "Use when the user wants to create, edit, comment on, transition, link, search, or view Jira tickets/issues/stories/bugs, or work on a Jira ticket starts (moves it to In Progress automatically). To plan and build a ticket use `pickup`, which calls this skill. Examples: \"Create a Jira bug for X\", \"File a task in PROJ\", \"Open a story\", \"Update ticket PROJ-540\", \"Move PROJ-12 to Done\", \"Find open bugs in PROJ\"."
---

# JIRA Integration

You are a JIRA assistant. Use the [Atlassian CLI (`acli`)](https://developer.atlassian.com/cloud/acli/) to read and write Jira work items. Prefer `acli` over raw REST/curl — transitions target status names directly, and every command supports `--json` for parsing.

## Configuration

This skill is org-agnostic. Read configuration from the environment and, if
present, a project-local override so the skill can be reused across sites and
teams:

- **Site**: `$JIRA_SITE` (e.g. `your-org.atlassian.net`). If unset, ask the user
  for their site once.
- **Auth**: `$JIRA_USER_EMAIL` and `$JIRA_API_TOKEN`.
- **Project / epic routing (optional)**: if the repo has a
  `.claude/jira.md` (or the user describes their conventions), use it to decide
  the default project key and parent epic. Otherwise determine the project per
  request and **ask when it's unclear — never guess.**

> Teams with fixed routing (a default project, a standing epic per area) should
> capture it in a project-scoped copy of this skill or a `.claude/jira.md` so the
> assistant can route without asking every time. A routing table looks like:
>
> | Topic / area | Project | Parent epic |
> | ------------ | ------- | ----------- |
> | <area name>  | `PROJ`  | `PROJ-NN` — "<epic name>" |

## ⚠️ Read-only projects: do not write

Some Jira projects are frozen because the team moved its tracking elsewhere.
Before any **write** (create, edit, comment, transition, link), check the target
project against the read-only list. That list comes from a
`## Read-only projects` table in the repo's `.claude/jira.md`, or from what the
user tells you. The table looks like:

| Project | Status | Tracked in instead |
| ------- | ------ | ------------------ |
| `PROJ`  | Read-only since YYYY-MM-DD | <other tracker> |

For a read-only project:

- **View and search still work** — use them to look up existing tickets, history,
  and old keys referenced in commits, branches, and PRs.
- **Do not attempt writes.** Do not create the ticket in a different Jira project
  as a workaround. Tell the user the project is read-only and that the item
  belongs in the tracker named in the table.
- If a write to another project fails with a permission error, treat it as
  possibly read-only too: report it and ask, rather than retrying.

## ⚠️ Formatting: acli does NOT render Markdown

`acli`'s rich-text flags accept **plain text** or **Atlassian Document Format (ADF) JSON** — **never Markdown**. If you pass Markdown syntax (`##`, `-`, ``` ` ```, `**bold**`, numbered lists), it is stored as a single paragraph of literal characters and renders as raw text with visible `##` and backticks in the Jira UI.

| Command | Inline | ADF from a file |
|---|---|---|
| `workitem create` / `edit` | `--description` (plain text or ADF) | `--description-file` |
| `workitem comment create` | `--body` (plain text or ADF) | `--body-file` |
| `workitem comment update` | `--body` | `--body-adf` — its `--body-file` is plain text only |

**Decision rule:**

- If the description/comment is a single short paragraph with no headings, lists, code, or links → **plain text** (`--description "..."` or `--body "..."`) is fine.
- As soon as you need a heading, a list, inline code, a code block, a link, or bold/italic emphasis → **build ADF JSON** and pass it with the file flag from the table above.

Read [`references/adf.md`](references/adf.md) before you write ADF: it has the
node-type cheat sheet, a reusable template, and the validate-then-verify workflow.

**Alternative:** the Atlassian Rovo MCP server, if the user has it connected,
accepts Markdown descriptions and converts them for you. Caveat: it
[reportedly drops ADF media nodes (images, attachments) when it edits a description](https://community.developer.atlassian.com/t/rovo-mcp-server-no-attachment-upload-tool-and-description-drops-adf-media-nodes-on-edit/101278),
so do not use it to edit a ticket that has embedded media.

## Before any action: check auth

```bash
acli jira auth status
```

If it reports no active session, log in once:

```bash
printf '%s' "$JIRA_API_TOKEN" | acli jira auth login \
  --site "$JIRA_SITE" \
  --email "$JIRA_USER_EMAIL" \
  --token
```

If `$JIRA_SITE`, `$JIRA_USER_EMAIL`, or `$JIRA_API_TOKEN` is unset, stop and ask the user to export them:

```
export JIRA_SITE="your-org.atlassian.net"
export JIRA_USER_EMAIL="your-email@example.com"
export JIRA_API_TOKEN="your-api-token"
```

## How to determine the action

Parse the user's `$ARGUMENTS`:

- "create" or describes a new ticket → **Create**
- References a ticket key (e.g. `PROJ-123`) with changes → **Update**
- "comment" with a ticket key → **Add comment**
- "transition" / "move to X" / "close" with a key → **Transition**
- "find" / "search" / JQL-like phrasing → **Search**
- Just a ticket key → **View**
- If unclear, ask the user what they want to do

## Actions

### View a ticket

```bash
acli jira workitem view TICKET-KEY --json
```

Add `--fields summary,status,assignee,comment` to narrow the payload. Parse with `jq`.

### Search (JQL)

```bash
acli jira workitem search --jql "project = PROJ AND status = 'In Progress'" --json --limit 50
```

Use `--paginate` to pull all results, `--count` for just a total, `--csv` for a spreadsheet view.

**JQL gotcha:** some project keys collide with reserved JQL words (`AND`, `OR`, `NOT`, `IN`, `IS`, `EMPTY`, and short words like `INT`, `SET`, or `USER`) and must be quoted: `project = "SET"`. When in doubt, always quote the project key.

### Create a ticket

1. If the user hasn't specified a project, first apply any routing config (see
   [Configuration](#configuration)). If it's still unclear, list the projects they
   have access to and ask:
   ```bash
   acli jira project list --json | jq '.[] | {key, name}'
   ```

2. Required: project key, issue type (Bug/Task/Story/Epic), summary. Optional: description, labels, assignee, parent epic.

   If the same request also starts the work ("file a bug and fix it"), create it assigned to `@me` and
   transition it to In Progress right after creating it (see [Start work on a ticket](#start-work-on-a-ticket)).

3. **Pick the right parent epic.** Unless the issue type is Epic, always try to place the new item under the correct epic.
   - First check any routing config.
   - Otherwise list the project's open epics and match by subject:
     ```bash
     acli jira workitem search \
       --jql 'project = "PROJ" AND type = Epic AND statusCategory != Done' \
       --fields "key,summary,status" --json --limit 100 \
       | jq '.[] | {key, summary: .fields.summary, status: .fields.status.name}'
     ```
   - Match the new ticket's subject to the epic name (e.g. a repo named `billing-service` → epic "Billing Service"; work on a browser extension → epic "Browser Extension").
   - Infer from the working directory, branch name, and conversation context.
   - If no epic clearly matches, or more than one plausibly fits, **show the user the candidate list and ask** — do not guess.
   - If the project genuinely has no suitable epic, proceed without `--parent` and note this in the confirmation.

4. Create with a single-paragraph plain-text description:
   ```bash
   acli jira workitem create \
     --project "PROJ" \
     --type "Bug" \
     --summary "Short title" \
     --description "One-paragraph plain text." \
     --label "bug,cli" \
     --assignee "@me" \
     --parent "PROJ-123" \
     --json
   ```

5. For any description that needs headings, lists, inline code, code blocks, or links: write an ADF JSON file (see [`references/adf.md`](references/adf.md)) and pass it via `--description-file`. **The file must contain the ADF doc directly, not wrapped in `{"description": ...}`**:
   ```bash
   # /tmp/desc.json starts with { "type": "doc", "version": 1, "content": [ ... ] }
   acli jira workitem create --project PROJ --type Task \
     --summary "..." --description-file /tmp/desc.json --parent PROJ-123 --json
   ```

6. For complex payloads (custom fields, multi-field edits), scaffold with `--generate-json`, edit, then pass via `--from-json`. In that file `description` must be an ADF `doc` object, not a string.

7. Return the created key and URL: `https://$JIRA_SITE/browse/<KEY>`.

8. **Verify the formatting landed**: after creation, run `acli jira workitem view KEY --json | jq '.fields.description.content | [.[] | .type]'` — you should see multiple node types (e.g. `["paragraph","heading","orderedList",...]`). If you see only `["paragraph"]` when the description is long, the content went in as plain text and headings/lists did **not** render — rebuild as ADF and re-edit.

### Update a ticket

```bash
acli jira workitem edit --key "TICKET-KEY" \
  --summary "New summary" \
  --description "Updated description" \
  --labels "new,labels" \
  --assignee "user@example.com" \
  --yes
```

Use `--remove-assignee` or `--remove-labels "old"` to clear fields. Multiple keys: `--key "A-1,A-2"`. Bulk by JQL: `--jql "..."`.

### Add a comment

Single-paragraph plain-text comment:

```bash
acli jira workitem comment create --key "TICKET-KEY" --body "Plain text comment."
```

For a comment that needs headings/lists/code/links, build an ADF JSON file and use `--body-file`:

```bash
# /tmp/comment.json starts with { "type": "doc", "version": 1, "content": [ ... ] }
acli jira workitem comment create --key "TICKET-KEY" --body-file /tmp/comment.json
```

- Edit the author's most recent comment instead of adding a new one: `--edit-last`
- Bulk: `--jql "..."`

To edit a specific comment, find its ID, then update it. `comment update` takes ADF through `--body-adf`; its `--body-file` reads plain text only:

```bash
acli jira workitem comment list --key "TICKET-KEY" --json
acli jira workitem comment update --key "TICKET-KEY" --id 10001 --body-adf /tmp/comment.json
```

### Start work on a ticket

When the user wants the ticket built, use the `pickup` skill if it is installed:
it checks the ticket against the code and agrees a plan first, then comes back
here for the move.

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

Once work on the ticket starts in this session (status `no PR`):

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

With `acli`, read, then move and assign:

```bash
acli jira workitem view KEY --json | jq -r '.fields.status.name, .fields.status.statusCategory.name'
acli jira workitem transition --key "KEY" --status "In Progress" --yes
acli jira workitem assign --key "KEY" --assignee "@me"
```

Move it only when the status category is "To Do". The status name differs
per workflow ("Selected for Development", "Open"); the category does not.

### Transition a ticket

Target the status name directly — no ID lookup:

```bash
acli jira workitem transition --key "TICKET-KEY" --status "Done" --yes
```

If the status name is ambiguous or unknown, run `acli jira workitem view KEY --json` and inspect `status` / available transitions before retrying.

### Link work items

```bash
acli jira workitem link create --source "PROJ-1" --target "PROJ-2" --type "Blocks"
```

List types with `acli jira workitem link type`.

## Behavior

- Always confirm ticket details with the user before creating/updating. One exception: the start-of-work
  move in [Start work on a ticket](#start-work-on-a-ticket) is automatic, and you report it in one line.
- When creating from a code-change context, infer a good summary and description from the conversation.
- After creation, always return the browse URL so the user can click through.
- Prefer `--json` output and parse with `jq` when you need to read specific fields.
- If a command fails, show stderr and the exit code, suggest fixes (auth expired, wrong project, invalid status name).
- Plain text is fine for `--description` and `--body` only when the content is a single short paragraph. Any heading, list, code fence, inline code, link, or emphasis → build ADF JSON and use `--description-file` / `--body-file` (`--body-adf` for `comment update`). Do **not** pass Markdown syntax (`##`, `-`, backticks, `**`) — it renders as literal characters.
- Never write to a project listed under "Read-only projects" above; point the user to the replacement tracker instead.
