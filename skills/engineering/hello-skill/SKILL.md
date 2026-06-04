---
name: hello-skill
description: >-
  Placeholder example skill — delete this and replace it with your own. It
  exists so the repo scaffold is valid (plugin.json references it) and so you
  have a working SKILL.md to copy. Triggers when the user types /hello-skill or
  asks the assistant to "say hello from my skills repo".
---

# Hello Skill

This is a template. Copy this directory to create a new skill, then update the
`name` and `description` in the frontmatter above.

## How a skill is laid out

```
my-skill/
├── SKILL.md          # required — frontmatter (name, description) + instructions
├── references/       # optional — docs loaded on demand
├── scripts/          # optional — executable helpers
└── assets/           # optional — templates, files used in output
```

## The two things that matter most

1. **`description`** is the trigger. Claude reads it to decide whether to load
   the skill, so describe both *what* the skill does and *when* to use it —
   include the phrases a user would actually type. Be a little pushy; skills tend
   to under-trigger.

2. **The body** is loaded only after the skill triggers. Keep it focused, use
   imperative instructions, and explain the *why* behind each step so the model
   can reason past the literal wording.

When you're ready, delete this skill, add yours under the right bucket, and
register it in `.claude-plugin/plugin.json` and the READMEs (see CLAUDE.md).
