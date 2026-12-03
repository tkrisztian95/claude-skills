# Lay out images and diagrams side by side

How open-pr arranges screenshots and diagrams in a PR body. Read it whenever
the body gets two or more images or diagrams.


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
SKILL.md, "Diagrams for structural changes"). Diagrams share a row because they belong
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
