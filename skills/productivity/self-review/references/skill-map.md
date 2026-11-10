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
- **Checkers** → load the same skill as the lens the finding came from, if the
  claim depends on it (e.g. `security-review` for an authz claim). Do not tell
  the checker which lens that was.
- **Tests lens** → any project testing skill; otherwise review coverage directly.
- **Unsure what exists** → use `find-skills` to discover an installed skill for the
  lens before falling back to a from-scratch review.

If this repo has its own code-intelligence tooling (e.g. GitNexus) wired into the
project's agent guidance, have the correctness/regression lenses use it for impact
analysis instead of guessing at blast radius.
