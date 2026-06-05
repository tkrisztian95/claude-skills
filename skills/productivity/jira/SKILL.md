---
name: jira
description: "Use when the user wants to create, edit, comment on, transition, link, search, or view Jira tickets/issues/stories/bugs. Examples: \"Create a Jira bug for X\", \"File a task in PROJ\", \"Open a story\", \"Update ticket PROJ-540\", \"Move PROJ-12 to Done\", \"Find open bugs in PROJ\"."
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

## ⚠️ Formatting: acli does NOT render Markdown

`acli`'s `--description`, `--description-file`, `--body`, and `--body-file` flags accept **plain text** or **Atlassian Document Format (ADF) JSON** — **never Markdown**. If you pass Markdown syntax (`##`, `-`, ``` ` ```, `**bold**`, numbered lists), it is stored as a single paragraph of literal characters and renders as raw text with visible `##` and backticks in the Jira UI.

**Decision rule:**

- If the description/comment is a single short paragraph with no headings, lists, code, or links → **plain text** (`--description "..."` or `--body "..."`) is fine.
- As soon as you need a heading, a list, inline code, a code block, a link, or bold/italic emphasis → **build ADF JSON** and pass it via `--description-file` / `--body-file`.

See the [ADF reference](#adf-reference) at the bottom of this file for the node-type cheat sheet and a reusable template.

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

**JQL gotcha:** some project keys collide with reserved JQL words (`AND`, `OR`, `NOT`, `IN`, `IS`, `EMPTY`, and short keys like `INT`) and must be quoted: `project = "INT"`. When in doubt, always quote the project key.

### Create a ticket

1. If the user hasn't specified a project, first apply any routing config (see
   [Configuration](#configuration)). If it's still unclear, list the projects they
   have access to and ask:
   ```bash
   acli jira project list --json | jq '.[] | {key, name}'
   ```

2. Required: project key, issue type (Bug/Task/Story/Epic), summary. Optional: description, labels, assignee, parent epic.

3. **Pick the right parent epic.** Unless the issue type is Epic, always try to place the new item under the correct epic.
   - First check any routing config.
   - Otherwise list the project's open epics and match by subject:
     ```bash
     acli jira workitem search \
       --jql 'project = "PROJ" AND type = Epic AND statusCategory != Done' \
       --fields "key,summary,status" --json --limit 100 \
       | jq '.[] | {key, summary: .fields.summary, status: .fields.status.name}'
     ```
   - Match the new ticket's subject to the epic name (e.g. a repo named `aem-guides` → epic "AEM Guides"; work on a Chrome extension → epic "Chrome Extension").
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

5. For any description that needs headings, lists, inline code, code blocks, or links: write an ADF JSON file (see [ADF reference](#adf-reference)) and pass it via `--description-file`. **The file must contain the ADF doc directly, not wrapped in `{"description": ...}`**:
   ```bash
   # /tmp/desc.json starts with { "type": "doc", "version": 1, "content": [ ... ] }
   acli jira workitem create --project PROJ --type Task \
     --summary "..." --description-file /tmp/desc.json --parent PROJ-123 --json
   ```

6. For complex payloads (custom fields, multi-field edits), scaffold with `--generate-json`, edit, then pass via `--from-json`.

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

- Always confirm ticket details with the user before creating/updating.
- When creating from a code-change context, infer a good summary and description from the conversation.
- After creation, always return the browse URL so the user can click through.
- Prefer `--json` output and parse with `jq` when you need to read specific fields.
- If a command fails, show stderr and the exit code, suggest fixes (auth expired, wrong project, invalid status name).
- Plain text is fine for `--description` and `--body` only when the content is a single short paragraph. Any heading, list, code fence, inline code, link, or emphasis → build ADF JSON and use `--description-file` / `--body-file`. Do **not** pass Markdown syntax (`##`, `-`, backticks, `**`) — it renders as literal characters.

## ADF reference

Atlassian Document Format is a JSON tree. Top-level is always `{"type": "doc", "version": 1, "content": [...]}`. Common nodes:

| Element | ADF node |
|---|---|
| Paragraph | `{"type": "paragraph", "content": [<inline nodes>]}` |
| Heading (level 1–6) | `{"type": "heading", "attrs": {"level": 2}, "content": [{"type": "text", "text": "..."}]}` |
| Bullet list | `{"type": "bulletList", "content": [<listItem>...]}` |
| Numbered list | `{"type": "orderedList", "content": [<listItem>...]}` |
| List item | `{"type": "listItem", "content": [<paragraph>, (optional nested list)]}` |
| Code block | `{"type": "codeBlock", "attrs": {"language": "typescript"}, "content": [{"type": "text", "text": "const x = 1;"}]}` |
| Horizontal rule | `{"type": "rule"}` |

Inline text nodes live inside a `paragraph`/`heading`/`listItem` and take `marks` for formatting:

| Mark | JSON |
|---|---|
| Bold | `{"type": "text", "text": "...", "marks": [{"type": "strong"}]}` |
| Italic | `{"type": "text", "text": "...", "marks": [{"type": "em"}]}` |
| Inline code | `{"type": "text", "text": "...", "marks": [{"type": "code"}]}` |
| Link | `{"type": "text", "text": "label", "marks": [{"type": "link", "attrs": {"href": "https://..."}}]}` |
| Strikethrough | `{"type": "text", "text": "...", "marks": [{"type": "strike"}]}` |

### Minimal template

Save this to a file and adapt it. Every entry that used to be a Markdown heading/list becomes a proper ADF node.

```json
{
  "type": "doc",
  "version": 1,
  "content": [
    {
      "type": "paragraph",
      "content": [{ "type": "text", "text": "Short context paragraph." }]
    },
    {
      "type": "heading",
      "attrs": { "level": 2 },
      "content": [{ "type": "text", "text": "Changes" }]
    },
    {
      "type": "bulletList",
      "content": [
        {
          "type": "listItem",
          "content": [{
            "type": "paragraph",
            "content": [
              { "type": "text", "text": "First change. Touches " },
              { "type": "text", "text": "src/foo.ts", "marks": [{ "type": "code" }] },
              { "type": "text", "text": "." }
            ]
          }]
        },
        {
          "type": "listItem",
          "content": [{
            "type": "paragraph",
            "content": [
              { "type": "text", "text": "Second change. See the " },
              { "type": "text", "text": "PR", "marks": [{ "type": "link", "attrs": { "href": "https://github.com/org/repo/pull/1" } }] },
              { "type": "text", "text": "." }
            ]
          }]
        }
      ]
    },
    {
      "type": "heading",
      "attrs": { "level": 2 },
      "content": [{ "type": "text", "text": "Verification" }]
    },
    {
      "type": "codeBlock",
      "attrs": { "language": "bash" },
      "content": [{ "type": "text", "text": "npm test\nnpm run build" }]
    }
  ]
}
```

### Authoring workflow

1. Write the ADF JSON directly with a heredoc (`cat > /tmp/desc.json <<'EOF' ... EOF`) — this keeps the skill self-contained and avoids depending on any Markdown-to-ADF converter.
2. Validate the file: `jq empty /tmp/desc.json && echo ok` — catches trailing commas, unbalanced braces, etc. Do this **before** calling `acli`.
3. Pass it via `--description-file /tmp/desc.json` (or `--body-file` for comments). The file must contain the ADF `doc` node at the top level — **not** wrapped in `{"description": ...}`.
4. Verify after write:
   ```bash
   acli jira workitem view KEY --json | jq '.fields.description.content | [.[] | .type]'
   ```
   For a rich description you should see multiple node types. If you see `["paragraph"]` only, Markdown got stored as plain text — rebuild as ADF and `acli jira workitem edit`.
