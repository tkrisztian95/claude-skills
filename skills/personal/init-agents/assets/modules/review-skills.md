## Reviewing changes

Two review passes, two skills — both run a multi-agent fan-out (parallel
read-only lens agents for correctness, edge cases, regressions, security, tests,
stack-specific quality, and spec compliance, plus a diagrams lens on database or
data-flow changes and an input-validation lens on UI form fields, each loading the
skills relevant to its lens) and merge the results into one report.

- **Before requesting human review — self-review (report-only).** Run the
  `self-review` skill on your own PR. It fans out the review agents, dedupes their
  findings, re-checks each serious one with a separate checker agent, scores its
  confidence, and reports them **in chat only** — it never posts, edits, or merges.
  Fix what it surfaces before you hand the PR to a human. Treat a clean self-review
  as the bar for "ready for review", not a formality.
- **When posting a review — pr-review.** Use the `pr-review` skill to post. It runs
  the same fan-out to generate findings (when you don't already have them), then
  owns the etiquette: attribution on every comment, no `@`-handle, no accidental
  `#N` auto-links, tracking each thread you open through to merge, and **never
  merging without explicit approval**.

The split: `self-review` is the private pre-flight (nothing leaves the chat);
`pr-review` is the public, tracked review. Same finding engine, different
destination. If a tool like `/code-review` already produced findings, hand those
to `pr-review` instead of re-running the fan-out.
