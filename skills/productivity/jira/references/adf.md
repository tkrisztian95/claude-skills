# ADF reference

Atlassian Document Format (ADF) is the JSON tree Jira uses for rich text. `acli`
does not render Markdown, so any description or comment with a heading, list,
inline code, code block, link, or emphasis must be written as ADF. See
`SKILL.md` for the decision rule and the commands that take the file.

Top-level is always `{"type": "doc", "version": 1, "content": [...]}`. Common nodes:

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

## Minimal template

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

## Authoring workflow

1. Write the ADF JSON directly with a heredoc (`cat > /tmp/desc.json <<'EOF' ... EOF`) — this keeps the skill self-contained and avoids depending on any Markdown-to-ADF converter.
2. Validate the file: `jq empty /tmp/desc.json && echo ok` — catches trailing commas, unbalanced braces, etc. Do this **before** calling `acli`.
3. Pass the file with the flag that matches the command. The file holds the ADF `doc` node at the top level — **not** wrapped in `{"description": ...}`:

   | Command | Flag for an ADF file |
   |---|---|
   | `acli jira workitem create` / `edit` | `--description-file /tmp/desc.json` |
   | `acli jira workitem comment create` | `--body-file /tmp/comment.json` |
   | `acli jira workitem comment update` | `--body-adf /tmp/comment.json` (its `--body-file` is plain text only) |

   `--from-json` is different: it takes a whole work-item definition, and the ADF
   `doc` goes inside its `description` field. Scaffold one with
   `acli jira workitem create --generate-json` (or `edit --generate-json`).
4. Verify after write:
   ```bash
   acli jira workitem view KEY --json | jq '.fields.description.content | [.[] | .type]'
   ```
   For a rich description you should see multiple node types. If you see `["paragraph"]` only, Markdown got stored as plain text — rebuild as ADF and `acli jira workitem edit`.
