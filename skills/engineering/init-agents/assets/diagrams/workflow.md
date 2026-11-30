# Workflow

How work moves from an idea to merged code ([ADR-0001](../adrs/0001-record-architecture-decisions.md)). Details in `AGENTS.md`.

```mermaid
flowchart LR
    idea["Idea / request"] --> q{"Architectural<br/>decision needed?"}
    q -- yes --> adr["ADR<br/>propose → resolve open questions → accept<br/>docs/adrs/"]
    adr --> diagrams["Update diagrams<br/>docs/diagrams/"]
    diagrams --> change
    q -- no --> change["Feature track:<br/>spec or approved plan"]
    change --> approve{"User approves"}
    approve --> build["Implement<br/>small commits, tests"]
    build --> pr["Branch → draft PR → CI"]
    pr --> merge{"User says merge"}
```

| Artifact | Answers | Lives in | Changes how |
| --- | --- | --- | --- |
| ADR | Why is the architecture like this? | `docs/adrs/` | New ADR; the old one's status line marks it amended or superseded |
| Plan or spec | What are we about to build, and how? | The chat, the issue, or the spec folder | Proposed, approved, then built |
