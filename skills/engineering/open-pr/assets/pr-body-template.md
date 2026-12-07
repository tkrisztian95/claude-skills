## Summary

<What this PR changes and why, in 1–2 sentences.>

## Changes

- <Notable change. Use `-` bullets — never hand-number with `#1`, `#2`.>
- <Another change.>

## Diagram

<!--
Only for a structural change. Delete this whole section otherwise.
- Database change → mermaid erDiagram of the tables/fields/keys/relations touched.
- Data-flow change → mermaid sequenceDiagram (ordering) or flowchart (routing).
- State machine / lifecycle change → mermaid stateDiagram-v2.
Build it from the diff only. If an existing shape changes, draw the new state
and mark the changed parts with a note or a "(new)" label; no before/after
diagram pairs (before/after columns are for screenshots only). Add one
sentence under it saying what to look at.
Small diagrams (about 8 nodes or fewer each) of the same thing — different
parts of it, or different views of it — go side by side in an HTML <table>:
one <td> each, a column header naming the part or view, and a blank line on
both sides of each ```mermaid fence. A pipe table cannot hold a fenced block.
An extra diagram that is not part of the same thing? Keep the main one open;
put the extra one in <details><summary>Diagram: …</summary> … </details>.
-->

```mermaid
sequenceDiagram
  participant A as Caller
  participant B as Service
  A->>B: what moves
```

<One sentence: what changed in this picture.>

## Screenshot

<!--
Slot for the author to drop a screenshot or short screen recording (drag it into
the PR on GitHub — uploads to a https://github.com/user-attachments/assets/… URL).
With browser automation, an agent can paste the image into the PR's comment box,
copy the URL GitHub inserts, clear the box without commenting, and put the URL
here (see the github-image-upload skill).
For a bug fix, prefer a before/after pair.
Two or more images go side by side in a table, never stacked:
- before/after → one row, two columns;
- variants (light/dark, desktop/mobile) → one column each;
- steps of a flow → a grid, at most 3 columns per row.
Give each <img> a fixed width (400 for two columns, 260 for three) and an alt.
One image → a single <img>, no table.
No UI surface (refactor, build/CI, docs-only)? Keep the heading, write: `N/A — <reason>`.
-->

| Before | After |
| ------ | ----- |
| <img width="400" alt="<what it shows, before>" src="https://github.com/user-attachments/assets/<id>" /> | <img width="400" alt="<what it shows, after>" src="https://github.com/user-attachments/assets/<id>" /> |

## Monitoring and alerts

<!--
Required. Assume this change will fail somewhere. 2–5 bullets:
- Noticed by: which logs, metrics, error-tracker events or dashboards show it.
- Alerts: which existing alerts cover it; which must be created (a missing
  alert not added in this PR is a post-merge item and gets tracked).
- First move: rollback, revert, flag off, or manual fix.
No runtime surface (docs, tests, tooling)? Write: `n/a — <reason>`.
-->

- Noticed by: <logs / metrics / errors / dashboard>
- Alerts: <existing alert, or the one to create>
- First move: <rollback / revert / flag off>

## Test plan

- <How this was verified, or steps a reviewer should run.>
- [ ] <Use a checkbox only for something genuinely meant to be tracked.>
- [ ] <Item verifiable only after merge or deploy> — tracked in <ticket key or issue link>

---

<Footer from "Footer text" in SKILL.md; by default 🤖 Generated with [Claude Code](https://claude.com/claude-code). Footer off: drop this line and the --- above it.>
