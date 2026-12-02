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

- **Before requesting human review — self-review (your own PR).** Run the
  `self-review` skill on your own PR, usually right after opening the draft. It
  runs the `pr-findings` engine (fans out the review agents, dedupes their
  findings, re-checks each serious one with a separate checker agent, scores its
  confidence), reports them **in chat only**, and offers to fix them on your
  branch. It never posts or merges. Treat a clean self-review as the bar for
  "ready for review", not a formality.
- **When reviewing someone else's PR — pr-review.** Use the `pr-review` skill. It
  runs the same `pr-findings` engine (when you don't already have findings), then
  owns the etiquette: attribution on every comment, no `@`-handle, no accidental
  `#N` auto-links, tracking each thread you open through to merge, and **never
  merging without explicit approval**.

The split: `self-review` is the private pre-flight on your own PR (nothing
leaves the chat); `pr-review` is the public, tracked review of someone else's.
Same finding engine (`pr-findings`), different destination. If a tool like
`/code-review` already produced findings, hand those to `pr-review` instead of
re-running the fan-out.
