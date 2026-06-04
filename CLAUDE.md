Skills are organized into bucket folders under `skills/`:

- `engineering/` — daily code work
- `productivity/` — daily non-code workflow tools
- `personal/` — tied to my own setup, not promoted
- `in-progress/` — drafts not yet ready to ship

Every skill in `engineering/` or `productivity/` must have a reference in the
top-level `README.md` and an entry in `.claude-plugin/plugin.json`. Skills in
`personal/` and `in-progress/` must NOT appear in either — they're not shipped.

Each skill lives in its own folder containing a `SKILL.md` with YAML frontmatter
(`name`, `description` required) followed by markdown instructions. Optional
`references/`, `scripts/`, and `assets/` subfolders hold on-demand docs,
executable helpers, and output templates.

When adding a skill: create the folder under the right bucket, write its
`SKILL.md`, then register it in `.claude-plugin/plugin.json` and the README table
(link the skill name to its `SKILL.md`). When removing one, reverse both.

The `description` frontmatter is the trigger mechanism — it decides whether
Claude loads the skill. Make it describe what the skill does AND the contexts /
phrases that should invoke it.
