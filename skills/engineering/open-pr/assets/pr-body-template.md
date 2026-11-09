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
Build it from the diff only, show before → after if an existing shape changes,
and add one sentence under it saying what to look at.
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
here (see the skill's "Adding a screenshot through the browser").
For a bug fix, prefer a before/after pair.
No UI surface (refactor, build/CI, docs-only)? Keep the heading, write: `N/A — <reason>`.
-->

## Test plan

- <How this was verified, or steps a reviewer should run.>
- [ ] <Use a checkbox only for something genuinely meant to be tracked.>

---

🤖 Generated with [Claude Code](https://claude.com/claude-code)
