---
name: self-review
description: >-
  Review a pull request you authored using a fan-out of parallel review agents,
  and report the merged findings in chat — read-only, never posts. Fetches the PR
  diff (by link or number), triages what it touches, spawns one read-only agent per
  review lens (correctness, edge cases, security, tests, stack-specific quality,
  an always-on spec-compliance lens, a diagrams lens that asks for a schema
  diagram on database changes and a mermaid chart on data-flow changes, and an
  input-validation lens for UI form fields)
  with the relevant skills loaded, then dedupes their findings into one report you
  can act on yourself. Use whenever you want to review your own PR before asking for
  human review, or the user says "self review", "review my PR but don't comment",
  "review the PR I opened (no comments)", "what's wrong with my change", "pre-review
  my diff", or wants findings reported without anything posted to GitHub. This is
  the report-only sibling of `pr-review`: that skill posts comments and tracks
  threads on GitHub; this one touches nothing and only tells you what it found.
---

# Self-review — review your own PR, report-only

This skill reviews a PR **you authored** and surfaces the findings **in the
conversation only**. It is the report-only counterpart to `pr-review`. The hard
line that defines it:

> **Read-only. Never post, never mutate GitHub state.** No review comments, no
> review-thread replies, no `gh pr review`, no approve/request-changes, no labels,
> no merge. The output is a findings report in chat — nothing else.

Use it to catch problems in your own change *before* you ask a human (or post a
real review with `pr-review`). If the user later wants any of these findings
posted to the PR, that's a separate, explicit step — hand off to `pr-review`,
which owns attribution and follow-through.

## Getting the diff

The default target is **a PR the user created**, identified by a link or number:

- From a URL like `https://github.com/<owner>/<repo>/pull/123` → PR `123`.
- From a bare `#123` or `123` in the current repo.

Pull the diff and context read-only:

```bash
gh pr view <num> --json title,body,baseRefName,headRefName,author,files,additions,deletions
gh pr diff <num>
```

- If no PR is given but the current branch has an open PR, use that
  (`gh pr view --json number` with no arg resolves the current branch's PR).
- If there's no PR at all, fall back to the local branch diff against its base
  (`git diff <base>...HEAD`) and say so — you're reviewing the change that *would*
  become the PR.
- For a large diff, review file-by-file rather than truncating. If you must bound
  scope, say what you skipped — never present a partial pass as complete.

## Triage — decide the lenses

Before reviewing, look at the changed file list and diff and classify what the PR
touches. This drives which review lenses you run and which skills each one loads:

- **Languages / frameworks** — TS/JS, React/Next, Python, Go, etc.
- **Surface area** — UI components, API/route handlers, persisted data shapes,
  auth, build/CI config, docs.
- **Database change?** — migrations, DDL, ORM models / schema files, indexes,
  constraints, collection validators, seed data that changes shape. Yes → run
  the diagrams lens.
- **Data-flow change?** — data takes a new or different path between components,
  services, or stores: a new or rerouted API call, event, queue, webhook, IPC
  message, cache layer, sync job, or third-party integration; a change in which
  side owns or transforms a value. A refactor that keeps every path is not one.
  Yes → run the diagrams lens.
- **User input in the UI?** — added or changed form fields, inputs, textareas,
  selects, editable cells, file pickers, or their validation schema. Yes → run the
  input-validation lens.
- **Blast radius** — does it change public APIs, shared utilities, or stored data
  others depend on?

Keep this triage to a couple of sentences in your head (or a short note to the
user). It's the input to the next two steps.

## Review with parallel agents

Don't review the whole diff in one linear pass. **Fan out**: spawn one read-only
review agent per lens via the `Agent` tool, in a **single message** so they run
concurrently. Each agent gets the PR diff (or the file list plus instructions to
read what it needs), reviews through its one lens, and returns structured findings
— it does not fix anything and does not touch GitHub.

Run the lenses that triage flagged as relevant — skip ones that don't apply (no
auth change → no dedicated security lens beyond the baseline). Typical set:

1. **Correctness & logic** — off-by-one, inverted conditions, wrong operators,
   mishandled async/await, races.
2. **Edge cases & errors** — null/undefined/empty, boundary values, error paths,
   partial failure.
3. **Regressions & contracts** — broken callers, changed persisted shapes, public
   API drift, wider blast radius.
4. **Security** — injection, missing authz, leaked secrets, unsafe deserialization,
   unvalidated input crossing a trust boundary.
5. **Tests & coverage** — new logic without tests, changed paths that lost
   coverage, untested branches.
6. **Stack-specific quality** — one or more agents for the frameworks triage found
   (see skill loading below).
7. **Spec compliance** — **always run, never skipped by triage.** Checks the change
   against what it claims to implement (see below).
8. **Diagrams** — runs when triage found a database change or a data-flow change.
   Asks for a schema diagram or a mermaid chart in the PR description (see below).
9. **Input validation** — runs when triage found user input in the UI. Checks each
   field for length, format, range, and cross-field rules (see below).

### The spec-compliance lens

Code can be internally consistent and still not do what was promised. This lens
reviews the diff against its **governing spec**, not against itself. Have the agent:

1. **Find the spec.** Look in this order and use everything that applies:
   - spec files the PR adds or touches, and the main specs for the area it changes
     (e.g. OpenSpec `openspec/specs/**`, `openspec/changes/**` including `archive/`,
     `design.md`, ADRs, RFCs);
   - machine contracts the code must honour (OpenAPI / AsyncAPI / JSON Schema,
     published type definitions);
   - the linked ticket's acceptance criteria (Jira / Linear / GitHub issue in the PR
     body);
   - the PR description's own claims ("no adapter change", "exactly once per
     check", "scoped per organization").
   If none exists, say so in the findings. Don't invent one.
2. **Check requirement text, not just scenarios.** For every MUST / SHALL / "at
   most" / "exactly" in a requirement the change touches, trace the code path that
   satisfies it, including transitions *between* runs: start, cancel, re-run,
   switch, reload. Scenarios are examples. When the requirement is stricter than
   its scenarios, the code has to meet the requirement.
3. **Flag scenario gaps.** If a requirement's wording forbids a behaviour that no
   scenario or test covers, report it. Suggest the missing scenario, and report the
   test that copies the narrower scenario wording.
4. **Verify the PR's claims.** Each factual claim in the description is a mini-spec.
   Confirm it against the code and contracts, e.g. that no new value crosses a
   published interface when the PR says "no contract change".
5. **Flag undocumented behaviour.** A behaviour change with no requirement backing
   it (a new side effect, a widened scope, a changed default) is a finding even if
   the code is correct. The spec should record it.

Spec-compliance findings cite **both** sides: `spec-file:line` for the requirement
and `code-file:line` for the violation. Where possible, include the concrete
sequence that breaks the requirement.

### The diagrams lens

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
   shows, and show before → after when the change alters an existing shape.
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

### The input-validation lens

Every user-editable field is a contract between what the UI accepts, what the
backend stores, and what the user is told. This lens checks each **added or
changed** field in the diff, not the whole form. Have the agent:

1. **List the fields.** Native inputs and their attributes (`required`,
   `maxLength`, `minLength`, `pattern`, `min`, `max`, `step`, `type`), component
   props, and the schema that validates them (zod, yup, valibot, Joi,
   react-hook-form rules, Formik, class-validator, Angular validators, server DTOs).
2. **Check each field against these rules.** Report only the rules that apply to
   the field's type and meaning.
   - **Required and empty** — empty string, whitespace only, `null` after clear.
     Trim before the required check unless whitespace is meaningful.
   - **Length** — a max length on every free-text field; a min length where it has
     meaning. The UI limit matches the backend or DB column limit. If the DB column
     is `varchar(255)` and the UI allows 1000, that is a finding. Count what the
     backend counts: characters, bytes, or UTF-16 units. Emoji differ.
   - **Format / regex** — email, URL, phone, slug, IDs, dates. Check that the regex
     is anchored (`^…$`) and free of catastrophic backtracking (ReDoS). Check that
     it does not reject valid input such as `+` in emails, non-ASCII names, or IDN
     domains. Prefer a vetted validator over a hand-rolled regex.
   - **Numbers and ranges** — min, max, integer vs. decimal, negative, `NaN`,
     empty-to-`0` coercion, locale decimal separators, `step` mismatch.
   - **Contradictions and cross-field rules** — start ≤ end, min ≤ max, confirm
     field equals the original, mutually exclusive options, a field required only
     when another field has a given value, and a value that conflicts with
     existing data (duplicate name, overlapping range). Check that a rule fires
     again when the *other* field changes.
   - **Enumerations** — a select or radio value is checked against the allowed set
     on the server too, not only through the UI options.
   - **Normalization** — trim, case-fold, and Unicode-normalize where the value is
     compared or must be unique. Strip invisible characters from identifiers.
   - **Files** — type checked by content as well as extension, a size limit, a
     count limit.
   - **Server-side mirror** — client-side validation is UX, not security. If the
     backend handler is in the diff or in the repo, confirm it enforces the same
     rules. Missing server enforcement on a field that crosses a trust boundary is
     **Blocking** and also belongs to the security lens. Report it once.
   - **Feedback and accessibility** — the error text is visible and specific, it
     is linked with `aria-describedby`, the field sets `aria-invalid`, and the
     error appears at a sensible time (on blur or submit, not on every keystroke
     of the first entry). Submit is blocked or the errors are shown when the form
     is invalid. Pasted and IME-composed input is validated too.
3. **Check the tests.** For each rule, look for a test at the boundary: max, max
   + 1, empty, and the invalid cross-field pair. A missing boundary test goes to
   **Open questions / coverage**.

Severity: a missing server-side check on a trust boundary, or a UI limit above the
storage limit (data loss or a 500), is **Blocking**. A missing length, format,
range, or cross-field rule is **Should fix**. Error-message wording is a **Nit**.
Return one finding per field per missing rule, e.g. `Should fix |
src/settings/ProfileForm.tsx:58 | displayName has no max length; the users.name
column is varchar(100) | add max(100) to the zod schema and maxLength to the
input`.

Give every agent the same standing rules: **read-only** (Read/Grep/Glob and
read-only Bash only — no edits, no `gh` writes), review against the surrounding
code rather than in a vacuum, skip pure formatting a linter owns, and return each
finding as `severity | file:line | problem | suggested fix`. Tell each agent to
return *nothing but* its findings list (its output is data for you to merge, not a
message to the user).

### Loading relevant skills per lens

Each agent should pull in the skills that match its lens and the triaged stack, via
the `Skill` tool — and you should mention in the agent's prompt which to consider.
Load only what's installed and relevant; don't force-load everything. Common maps:

- **UI / frontend changes** → `frontend-design`, `ui-ux-pro-max`,
  `web-design-guidelines` (accessibility, layout, interaction states).
- **React / Next.js** → `vercel-react-best-practices`, `vercel:react-best-practices`,
  `vercel-composition-patterns`.
- **Security lens** → the `security-review` skill if present.
- **Docs / prose in the diff** → `writing-guidelines`.
- **Diagrams lens** → any installed schema-design or migration skill for the
  database in use (e.g. `mongodb-schema-design`) to read the change correctly.
- **Input-validation lens** → `web-design-guidelines` and `accessibility` for the
  error-feedback rules, and `security-review` for the server-side mirror.
- **Tests lens** → any project testing skill; otherwise review coverage directly.
- **Unsure what exists** → use `find-skills` to discover an installed skill for the
  lens before falling back to a from-scratch review.

If this repo has its own code-intelligence tooling (e.g. GitNexus) wired into the
project's agent guidance, have the correctness/regression lenses use it for impact
analysis instead of guessing at blast radius.

## Aggregating the findings

When the agents return, **you** (the orchestrator) merge their outputs — the
sub-agents never report to the user directly. Dedupe overlapping findings (two
lenses often flag the same line), drop anything that's clearly wrong on a second
look, and resolve severity conflicts toward the higher one. Note in passing if a
lens came back empty — silence is a signal, not a gap to hide.

Then output in chat. Group by severity, most serious first. One finding per line
where you can, each anchored to `file:line` so it's clickable:

```
### Blocking
- src/lib/session.ts:142 — resume() divides by `total` without guarding 0; a
  zero-set plan throws. Guard before the divide.

### Should fix
- src/components/Timer.tsx:88 — interval isn't cleared on unmount; leaks a timer
  across navigations.

### Nits
- src/lib/storage.ts:30 — `cfg` reads clearer as `config`.

### Open questions / coverage
- No test covers the partial-failure path in importSession(). Intentional?
```

Then a one-paragraph **Overall**: is the change sound, what (if anything) blocks it,
what you'd want before it's ready for human review. Be honest — if it's clean, say
so plainly; don't manufacture findings to look thorough.

Severity buckets: **Blocking** (correctness/security/regression — would break prod
or callers), **Should fix** (real but not release-stopping), **Nits** (cosmetic),
**Open questions / coverage** (things to confirm, missing tests). Drop any bucket
that's empty.

## Guardrails

- **Never post or mutate — orchestrator or sub-agent.** This skill ends at the chat
  report. Every review agent is read-only too. If you (or any agent) catch yourself
  reaching for `gh pr review`, `gh pr comment`, `gh api ... -X POST`, an `Edit`, or
  any other write — stop. That's `pr-review`'s job, and only on explicit instruction.
- **Don't merge, don't approve.** Reporting that a PR looks good is not approval to
  merge it.
- **Hand off cleanly.** If the user wants findings posted after seeing them, switch
  to `pr-review` for attribution and thread-tracking — don't post from here.
- **No `#N` surprises in the report.** When you mention a number that isn't a real
  cross-reference, word it or backtick it so it doesn't render as a link if the
  report is later pasted into GitHub.
