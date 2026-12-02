## Reviewing changes

Two review passes, two skills — both run a multi-agent fan-out of parallel
read-only lens agents, each loading the skills relevant to its lens, and merge
the results into one report. The lenses:

- **Core:** correctness, edge cases, regressions, security, tests and
  stack-specific quality. Spec compliance and proof (does the PR show the
  change works) run on every review.
- **When the diff calls for it:** diagrams (database or data-flow changes),
  input validation (UI form fields), history (files with recent fixes),
  performance, architecture, refactoring value, and doc drift (setup files
  changed, so setup docs may be stale).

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
