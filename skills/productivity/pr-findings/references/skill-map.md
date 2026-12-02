# Loading relevant skills per lens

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
- **History lens** → none needed; it reads `git log` and `git show`. With a
  GitNexus index, use it to find other callers of the code a fix guarded (see
  "Code intelligence — GitNexus" below).
- **Checkers** → load skills by the topic of the claim, not by the lens that
  found it: `security-review` for an authz or injection claim, a framework skill
  for a framework-specific claim, a schema skill for a migration claim. Do not
  tell the checker which lens found it.
- **Tests lens** → any project testing skill; otherwise review coverage directly.
- **Proof lens** → `github-image-upload` to read how PR images are attached;
  `web-design-guidelines` when comparing before/after screenshots of a UI
  change.
- **Performance lens** → the triaged stack's framework skills (for example a
  React performance skill for re-renders) and any installed query or database
  skill for the data store in use.
- **Architecture lens** → none required; it reads the repository's own
  `CLAUDE.md`, `AGENTS.md`, `.claude/rules/`, architecture docs and ADRs. With
  a GitNexus index, use it to follow calls across boundaries (see below).
- **Refactoring-value lens** → none needed; it reads the diff and the code
  around it.
- **Doc-drift lens** → none needed; it reads the setup documents
  (`README.md`, `CONTRIBUTING.md`, `AGENTS.md`, `CLAUDE.md`, onboarding pages
  under `docs/`, an onboarding skill under `.claude/skills/`) and the diff.
- **Unsure what exists** → use `find-skills` to discover an installed skill for the
  lens before falling back to a from-scratch review.

## Code intelligence — GitNexus

[GitNexus](https://github.com/abhigyanpatwari/GitNexus) indexes a repository
into a call graph. With it, "who calls this?" and "what does this diff reach?"
come from the graph instead of a text search, so renamed imports, re-exports
and dynamic dispatch that `git grep` misses still count. It is the recommended
code-intelligence tool for this engine. It is optional: every lens works
without it.

**Detect it once, in triage** (see SKILL.md). The result is one of:

| State | How you know | What the agents do |
| ----- | ------------ | ------------------ |
| `fresh` | `gitnexus status` prints `Indexed commit:` equal to `Current commit:`, or the `gitnexus_*` MCP tools answer for this repo | use it; `git grep` only to cross-check |
| `stale` | `gitnexus status` prints `Status: ⚠️ stale` | use it as a lower bound, add `git grep` for code the diff adds, and say `stale index` next to every number |
| `none` | `gitnexus` is not on `PATH`, or `gitnexus status` prints `Repository not indexed.` | `git grep` only |

The index is built from the working tree. When the indexed commit is not
`$head` (you review a PR from another checkout), callers of code that exists
on both sides are still right, but callers the PR adds are missing: find those
with `git grep` on `$head`.

**Never re-index from a review agent.** `gitnexus analyze` writes `.gitnexus/`
and, by default, a GitNexus section into the repo's `AGENTS.md` and
`CLAUDE.md`. That breaks the read-only rule. A stale or missing index is a
line in the report, not something an agent fixes.

**Which call to use.** Prefer the MCP tools when the session has them; the CLI
gives the same answers from Bash:

| Question | MCP tool | CLI |
| -------- | -------- | --- |
| What does this diff touch, and which flows run through it? | `gitnexus_detect_changes({scope: "compare", base_ref: "<base>"})` | `gitnexus detect-changes --scope compare --base-ref $base` |
| Who depends on this symbol? | `gitnexus_impact({target: "<symbol>", direction: "upstream"})` | `gitnexus impact <symbol> --direction upstream` |
| Everything about one symbol (callers, callees, processes) | `gitnexus_context({name: "<symbol>"})` | `gitnexus context <symbol>` |
| How does A reach B? | — | `gitnexus trace <from> <to>` |

When the `gitnexus-impact-analysis` or `gitnexus-pr-review` skill is
installed, load it in the agents below for the details of reading the output.

**An empty caller list is not proof.** With no callers, `impact` returns
`"risk": "UNKNOWN"`: the graph misses some references (property access on a
plain object, a bare read of a module-level constant). Confirm "no callers"
with `git grep` before anyone relies on it.

**Who uses it:**

- **Impact helper** → reach: changed symbols and their upstream callers, from
  `detect-changes` then `impact` per symbol. Say `gitnexus` as the method.
- **Correctness and regressions lenses** → before claiming a caller breaks,
  list the callers with `impact`; before claiming none break, check that the
  list is empty and that `git grep` agrees.
- **History lens** → other callers of the code an earlier fix guarded.
- **Architecture lens** → follow calls and imports across package boundaries
  with `context` and `trace`.
- **Checkers** → a claim that rests on "nothing else calls this" or "every
  caller passes X" gets checked against `impact` (and `git grep` when the
  list is empty) before it is confirmed.

With `none`, all of these use `git grep -n -w '<symbol>' $head`, and the
report says so once (see SKILL.md, "The report").
