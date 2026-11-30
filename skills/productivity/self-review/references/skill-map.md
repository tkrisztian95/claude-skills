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
- **History lens** → none needed; it reads `git log` and `git show`. Use repo
  code-intelligence, if present, to find other callers of the code a fix
  guarded.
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
  `CLAUDE.md`, `AGENTS.md`, `.claude/rules/`, architecture docs and ADRs. Use
  repo code-intelligence, if present, to follow imports across boundaries.
- **Refactoring-value lens** → none needed; it reads the diff and the code
  around it.
- **Doc-drift lens** → none needed; it reads the setup documents
  (`README.md`, `CONTRIBUTING.md`, `AGENTS.md`, `CLAUDE.md`, onboarding pages
  under `docs/`, an onboarding skill under `.claude/skills/`) and the diff.
- **Unsure what exists** → use `find-skills` to discover an installed skill for the
  lens before falling back to a from-scratch review.

If this repo has its own code-intelligence tooling (e.g. GitNexus) wired into the
project's agent guidance, have the correctness/regression lenses use it for impact
analysis instead of guessing at blast radius.
