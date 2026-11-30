## Which workflow?

- **Architectural decision** (structure, contracts, technology, cross-cutting
  rules) → the ADR workflow below.
- **Feature or behaviour change within accepted ADRs** → the feature track: the
  OpenSpec workflow when this file has that section, otherwise an approved plan
  (see "Plan before changes").
- **A feature that needs a new architectural decision** runs the ADR workflow
  first, then continues on the feature track once the ADR is accepted.

On the light process level, only cross-cutting decisions need an ADR; a
decision that stays inside one module goes in the plan for the change.

## ADR workflow

Architecture decisions are made **ADR-first**: write the ADR, get it accepted,
update the diagrams, then implement. Do not write code for an architectural
change that has no accepted ADR. Decisions live in `docs/adrs/`, diagrams in
`docs/diagrams/`.

The ADR proposal is that plan: for an architectural decision, writing the
proposed ADR on its branch satisfies the plan-before-changes rule, so no
separate plan comes first. Nothing else is created or changed until the user
accepts the ADR.

If this repo already kept decision records before this section was added (in
`doc/adr`, `docs/adr`, `docs/decisions` or `docs/adrs` with its own template),
follow the existing folder, template, numbering and index wherever they differ
from the paths and names below. The steps and the rules stay the same.

### 1. Propose

- Next free number, file `docs/adrs/NNNN-short-kebab-title.md`, four digits,
  never reuse a number.
- Start from `docs/adrs/template.md`. Sections: Context, Decision, Open
  questions, Alternatives considered, Consequences.
- `Status: Proposed`, `Date:` today (YYYY-MM-DD).
- **Context:** link `docs/charter.md` when it exists (and `docs/task.md` when
  the project has an outside brief) and the earlier ADRs the decision builds
  on. State the forces, not the answer. An ADR that conflicts with the charter
  stops until the charter or the ADR changes.
- **Decision:** concrete and checkable: module names, versions, rules. Include
  a Mermaid diagram when structure changes.
- **Alternatives:** each with a one-line reason it lost.
- **Open questions:** every gap, edge case or choice the decision does not
  settle yet. Each with options and a recommendation. Hunt for these actively
  before proposing; a Proposed ADR without open questions should be the result
  of checking, not of skipping.
- **Consequences:** easier / harder / risks with mitigation / which earlier ADR
  it amends / follow-up decisions.
- Add a row to the index in `docs/adrs/README.md` with status `Proposed`.
- Commit alone on a new `docs/adr-NNNN-<slug>` branch off `main`:
  `docs(adr): propose ADR-NNNN <title>`.
- Summarise the decision and the rejected alternatives to the user. Flag claims
  that come from outside the charter or the brief so the user can verify them.
  Wait for acceptance; never self-accept.

### 2. Resolve open questions

Before an ADR can be accepted, its open questions must be answered.

- When the user says "accept" (or similar) and the ADR still has open
  questions, or you find new gaps while re-reading it, **do not accept yet**.
  List the open questions with options and your recommendation, and ask the
  user to answer them.
- Fold each answer into the Decision (or Alternatives) section. A question that
  is deliberately deferred moves to Consequences as a known limit or a
  follow-up decision, with the reason.
- Remove the Open questions section once it is empty, or leave it reading
  "None".
- Commit the updated proposal (`docs(adr): resolve open questions in ADR-NNNN`),
  then accept.

### 3. Accept

When the user accepts and no open questions remain:

- Set `Status: Accepted` in the ADR and its index row.
- If it amends or supersedes an earlier ADR, update **only the status line** of
  the old ADR (e.g. `Accepted — module list amended by ADR-NNNN` or
  `Superseded by ADR-NNNN`) and its index row. Never rewrite the body of an
  accepted ADR.
- Update diagrams (step 4) and the README in the same commit:
  `docs: accept ADR-NNNN and update diagrams`.

If the user rejects or changes the proposal, rewrite the proposed ADR in place.
Once accepted, its body is fixed; later changes touch only its status line
(amended or superseded) and index row.

### 4. Update diagrams

Every accepted ADR must leave the docs consistent with it:

- `docs/diagrams/*.md` — Mermaid only, one topic per file, intro line linking
  the ADRs it reflects. Add new files to the table in `docs/diagrams/README.md`.
- `README.md` — its architecture overview and repository layout, when it has
  them.
- Replace "TBD" placeholders the decision resolves.
- If code does not match the decision yet, say so in the diagram or layout
  (e.g. "placeholder; to be split …") rather than drawing the code as already
  done.
- Never edit `docs/task.md` — it is a verbatim transcript of the brief.

### 5. Implement

- Code follows accepted ADRs. If implementation reveals the ADR is wrong, stop
  and propose a new or amended ADR instead of silently diverging.
- A plan or spec proposal for a feature lists the ADRs it relies on, and says
  whether it needs a new or amended one.
- Reference the ADR in code comments only where a rule would otherwise look
  arbitrary.

### Branches for ADR work

- One kind of work per branch and PR. An ADR branch `docs/adr-NNNN-<slug>`
  holds only the ADR workflow commits: propose, resolve open questions,
  accept + diagrams.
- Stacked PRs are allowed: a feature branch may start from its ADR branch, with
  the PR based on that branch, instead of waiting for the ADR PR to merge.
- **Exception, project kickoff only:** while a project has no code yet and the
  user is accepting the foundation ADRs one at a time, the ADR commits may go
  straight to `main`, with the same commit subjects, when the user has agreed
  to that. Once the first feature branch exists, the branch rule applies.
