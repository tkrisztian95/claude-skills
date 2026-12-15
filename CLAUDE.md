This repo is a shareable Claude Code plugin: a collection of agent skills others
can install with `/plugin install tkrisztian95-skills` or `link-skills.sh --all`. Keep
that in mind — everything below follows from "a stranger will install this."

## Buckets

Skills live in bucket folders under `skills/`:

- `engineering/` — daily code work
- `productivity/` — daily non-code workflow tools
- `personal/` — tied to my own setup, not promoted
- `in-progress/` — drafts not yet ready to ship

Every skill in `engineering/` or `productivity/` must have a reference in the
top-level `README.md` and an entry in `.claude-plugin/plugin.json`. Skills in
`personal/` and `in-progress/` must NOT appear in either — they're not shipped.

## Skill anatomy

Each skill is a folder with a `SKILL.md` — YAML frontmatter (`name`,
`description` required) then markdown instructions. Optional `references/`,
`scripts/`, and `assets/` subfolders hold on-demand docs, executable helpers, and
output templates.

The `description` is the trigger mechanism — it decides whether Claude loads the
skill. Make it describe what the skill does AND the contexts / phrases that should
invoke it. Lean slightly pushy; skills tend to under-trigger.

## Skills must be self-contained

A skill is installed by people who do **not** have my `~/.claude/CLAUDE.md` or my
machine config. So a skill must carry everything it needs to work:

- **Don't reference `~/.claude/CLAUDE.md`** (or any personal global config) for a
  rule the skill relies on — state the rule inline. A "see ~/.claude/CLAUDE.md"
  pointer dangles for every other installer.
- It's fine for a rule to *also* exist in my global CLAUDE.md as an always-on
  habit (e.g. the `#N` auto-link or never-merge rules). The skill restates it
  rather than deferring to it. Minor duplication is the price of portability.
- Don't hardcode org-specific config (a Jira site, a project key, an epic).
  Read it from the environment or a `.claude/` file, with placeholders the user
  fills. Org-tuned variants belong in a project-scoped `.claude/skills/` copy in
  the target repo, not here.
- The one exception is `tkrisztian95-skills-setup`, whose *job* is to read and
  write the user's machine config — it references CLAUDE.md deliberately.

## Adding / removing a skill

Add: create the folder under the right bucket, write `SKILL.md`, then register it
in `.claude-plugin/plugin.json` and the README table (link the skill name to its
`SKILL.md`) and the bucket `README.md`. Remove: reverse all three. In every
bucket, personal and in-progress too, also add the skill to `docs/usage.md` (a
diagram or the cheat sheet); `scripts/check-manifest.sh` fails when one is
missing.

For local testing, load the plugin from the working copy
(`CLAUDE_CODE_PLUGIN_DIRS=<repo>` or `claude --plugin-dir <repo>`) and run
`/reload-plugins` after a change. `./scripts/link-skills.sh` links only the
unshipped skills (`--all` links every skill); `./scripts/list-skills.sh` lists
them.

## Python scripts

CI runs `ruff check` and `ruff format --check` with a pinned version (see
`.github/workflows/validate.yml` and `ruff.toml`). Before committing a `.py`
change, run `pre-commit run --files <changed .py files>` (or
`uvx ruff@<pinned version> format <file>`). When you bump the ruff pin, bump
`rev` in `.pre-commit-config.yaml` too; `scripts/check-ruff-pin.sh` fails CI
when they differ.

## Releasing

A marketplace install is pinned to `version` in `.claude-plugin/plugin.json`.
Bump it in any PR that changes what the plugin ships (`skills/engineering/`,
`skills/productivity/`, `hooks/`, `.claude-plugin/`, the hook scripts
`scripts/*.py`); otherwise installed users never get the change.
`scripts/check-version-bump.sh` fails CI when a PR forgets. Installed users
update with `/plugin marketplace update tkrisztian95`.

## A how-question gets a plan first

When asked how something could, should or would be done, answer with a plan
(what changes, where, in what order) and a question about what to build, then
stop. Create no branches, files, PRs or other outward actions until approved,
even if the same message also asks to build. A direct "do it" / "build X" is
not a how-question.

The same goes for "what now?", "what's next?" or "merged, what now?": list the
next steps and stop. Don't pull, clean up, update or install anything until one
is picked.
