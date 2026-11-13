# The diagrams lens

A reviewer should not have to rebuild a schema or a request path in their head
from the diff. When triage finds a database change or a data-flow change, this lens
checks that the PR description carries a picture of it. Have the agent:

1. **Classify the change.** One PR can need both.
   - **Database change** → needs a **schema diagram**: the tables or collections
     touched, their changed columns or fields, keys, and relations. A mermaid
     `erDiagram` is the default; a linked image or dbdiagram export is fine too.
   - **Data-flow change** → needs a **mermaid chart** in the PR description: a
     `sequenceDiagram` for request/response or event ordering, a `flowchart` for
     routing or branching. It shows the actors, the data that moves, and its
     direction.
2. **Read the PR description** (`gh pr view <num> --json body`) and any design doc
   it links. Look for a ```` ```mermaid ```` block, an embedded image, or a link to
   one.
3. **If it is missing, ask for it.** Report one finding per missing diagram,
   severity **Should fix**. Escalate to **Blocking** only when the repo's PR
   template or contributing guide requires a diagram. Anchor the finding to the
   migration or schema file (DB) or to the entry point of the changed flow
   (data flow).
4. **Offer a draft.** Build a starter diagram from the diff so the author corrects
   it instead of starting blank. Mark it as a draft, keep it to what the diff
   shows, and when the change alters an existing shape, draw the new state
   and mark the changed parts with a note or a "(new)" label. Do not draft a
   before diagram next to an after diagram.
   Example for a data-flow change:

   ````markdown
   ```mermaid
   sequenceDiagram
     participant UI as Web app
     participant API as Backend
     participant Q as Job queue
     UI->>API: POST /reports (filters)
     API->>Q: enqueue report job
     Q-->>API: report ready
     API-->>UI: SSE: report.completed
   ```
   ````

5. **If it is present, check it.** A diagram that contradicts the diff is worse
   than none. Flag a missing table or field, a renamed column, a wrong relation
   cardinality, a missing hop, or a reversed arrow. Cite the diagram line and the
   `code-file:line` it disagrees with.

Skip the lens when the change is not structural. Examples: a comment in a
migration, a renamed local variable, or a refactor that keeps every path.
