---
paths:
  - ".claude/rules/**"
---
# Path rules

A rule is a short file in this folder that holds the constraints for one area
of the code. Claude Code loads it only when the agent reads a file that
matches its `paths:` globs, so the guidance costs nothing elsewhere.

This README is not a rule. Claude Code loads every `.md` file in this folder,
so the README has its own `paths:` frontmatter: it loads only when the agent
reads a file in `.claude/rules/`. Do not list it in `rules-map.json` or in the
map below.

## Write a rule

Create `.claude/rules/<area>.md`. Start it with frontmatter:

```markdown
---
paths:
  - "src/api/**"
  - "tests/api/**"
---
# API rules

- One short rule per line.
```

- `paths:` is a list of globs relative to the repository root.
- Put in a rule what an agent must know before its first edit in that area:
  constraints, gotchas, and pointers to where things live.
- Leave out multi-step procedures (write a skill), facts the code already
  shows, and rules for the whole repository (those stay in the root
  `AGENTS.md`).
- Keep a rule to about 150 lines. Split it when it grows.

## Nested AGENTS.md for other tools

Tools that do not read `.claude/rules/` read an `AGENTS.md` beside the code.
Do not write that file by hand. List it in `rules-map.json` and render it from
the rules:

```bash
python3 scripts/render-agent-rules.py --write   # write the nested files
python3 scripts/render-agent-rules.py           # check them; exit 1 if stale
```

`rules-map.json` maps each target path to an ordered list of rule files, both
relative to the repository root. The rules are joined in that order, without
their frontmatter, under a header that says the file is generated.

Example (copy a block into `rules-map.json` and edit it):

```json
{
  "src/api/AGENTS.md": [".claude/rules/api.md"],
  "src/web/AGENTS.md": [".claude/rules/web.md", ".claude/rules/a11y.md"]
}
```

A rule file named in the map must exist, or the script exits with an error.
Run the check in CI so a rule change never leaves a nested file stale.

## Map

Fill this table when you add a target to `rules-map.json`.

| Rendered file | Source rules |
| --- | --- |
