# ADR-0001: Record architecture decisions

- **Status:** Accepted
- **Date:** {{DATE}}

## Context

Decisions made early in a project (boundaries, frameworks, contracts between parts) shape everything built after them. Months later, the code shows what was chosen but not why, which alternatives lost, or what limits were accepted on purpose. When an AI agent writes much of the code, an unrecorded decision is also one the agent can quietly make differently next time.

## Decision

Record every significant architecture decision as an Architecture Decision Record in `docs/adrs/`, using the lightweight Nygard format defined in [`template.md`](template.md). An ADR is proposed, its open questions are answered, and it is accepted before the code that depends on it is written.

## Alternatives considered

- **Notes in the README only** — simple, but loses the reasoning and alternatives behind each decision as the README evolves.
- **No written record** — fastest, but decisions get re-argued or silently reversed.

## Consequences

- Each decision has a stable, linkable document.
- Small overhead per decision; keep ADRs short.
