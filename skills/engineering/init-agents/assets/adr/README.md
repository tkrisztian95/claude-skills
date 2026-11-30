# Architecture Decision Records

This folder records significant architecture decisions using the format described by Michael Nygard in [Documenting Architecture Decisions](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions).

## Conventions

- One decision per file, named `NNNN-short-title.md` (e.g. `0002-web-api-framework.md`).
- Numbers are sequential and never reused.
- Start from [`template.md`](template.md).
- Open questions must be answered before an ADR is accepted; answers are folded into the Decision.
- The body of an **Accepted** ADR is never rewritten. To change a decision, write a new ADR. Only the old ADR's status line and index row change:
  - `Accepted — <what> amended by ADR-NNNN` when the new ADR changes part of the decision (index: `Accepted (amended by NNNN)`);
  - `Superseded by ADR-NNNN` when it replaces the whole decision.
- A **Proposed** ADR may be rewritten in place until it is accepted.

## Status values

`Proposed` · `Accepted` · `Deprecated` · `Superseded`

An amendment does not change the status: an amended ADR stays `Accepted`, with the amending ADR named on its status line.

## Index

| ADR | Title | Status |
| --- | --- | --- |
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted |
