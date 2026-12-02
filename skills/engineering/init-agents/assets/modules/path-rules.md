## Path rules

Area-specific rules live in `.claude/rules/<area>.md`, not in this file. Each
rule starts with YAML frontmatter that has a `paths:` list of globs relative to
the repository root. Claude Code loads a rule only when it reads a file that
matches, so a rule costs nothing elsewhere. See `.claude/rules/README.md` for
how to write one.

- **Put in a rule** the constraints, gotchas and where-things-live pointers an
  agent must know before its first edit in that area.
- **Keep out of a rule** multi-step procedures (those are skills), facts the
  code already shows, and rules for the whole repository (those stay in this
  file).
- **Size:** about 150 lines per rule. Split a rule that grows past that.
- **Other tools** do not read `.claude/rules/`. They read a nested `AGENTS.md`
  beside the code. Never edit a nested file by hand: it is rendered from the
  rule and the next render overwrites it. Add the rule to
  `.claude/rules/rules-map.json`, then run
  `python3 scripts/render-agent-rules.py --write` to render and
  `python3 scripts/render-agent-rules.py` to check. A change to a rule is not
  done until the check passes.
