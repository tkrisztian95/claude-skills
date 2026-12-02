---
name: init-agents
description: >-
  Scaffold or refresh a project's agent guidance — a unified AGENTS.md with a
  plan-first base workflow (every change gets an approved plan, small commits,
  draft PRs, Conventional Commits, branch/identity rules, PR & review
  etiquette, never-merge and release guardrails) plus a thin CLAUDE.md pointer
  that imports it. Pick which modules to include: ADR workflow (with the
  docs/adrs and docs/diagrams templates), OpenSpec workflow, issue-first, review
  skills, GitNexus, data-structure-doc sync, Playwright visual checks,
  ui-ux-pro-max, accessible component library, ideas inbox, AI usage record,
  path rules (area rules in `.claude/rules/` with rendered nested AGENTS.md).
  Plans are approved in a dialog; with OpenSpec, it offers to start
  OpenSpecUI so proposals are reviewed in the browser. Use when the
  user wants to set up AGENTS.md / CLAUDE.md for a new repo, consolidate or
  standardize their per-project agent guidance, "add the workflow to this
  project", "add ADRs to this repo", "scaffold agent guidance", "init agents",
  or "/init-agents". To start a whole new project in order, use `kickoff`,
  which calls this skill.
---

# /init-agents — scaffold a project's agent guidance

Write a project's `AGENTS.md` (single source of truth) and a thin `CLAUDE.md`
that imports it via `@AGENTS.md`. The base is a small, complete workflow: plan,
approval, branch, small commits, draft PR, the user merges. Everything else
(decision records, specs, an issue tracker, stack-specific concerns) is an
opt-in module, so every project converges on the same baseline and only
diverges where it actually differs.

Templates live in this skill's `assets/`:

- `assets/AGENTS.base.md` — the base workflow, with a `<!-- PROCESS-LEVEL -->`
  marker and a `<!-- MODULES -->` marker.
- `assets/CLAUDE.thin.md` — the thin pointer.
- `assets/modules/<name>.md` — opt-in sections appended at the marker.
- `assets/adr/`, `assets/diagrams/`, `assets/ai-usage.md`, `assets/path-rules/` — files a picked
  module needs in the target repo (step 6).

## Steps

1. **Confirm the target.** Run from the repo root. Bail if there's no `.git`
   (offer `git init`). If `AGENTS.md` or `CLAUDE.md` already exist, read them and
   treat this as a **refresh** (see "Refresh" below): the template parts are
   regenerated, hand-written sections are kept.

2. **Detect context** (don't ask what you can infer):
   - Repo slug — `gh repo view --json nameWithOwner -q .nameWithOwner` (fallback:
     parse `git remote get-url origin`). On a refresh with no remote, reuse the
     slug the existing `AGENTS.md` already has. With no slug at all, use the
     literal `OWNER/REPO` and say in the report that it must be filled in.
   - Git identity — `git config user.email` (report it; the base just says to
     verify before committing, no hardcoded address).
   - Process level — `full` or `light`, when the caller passed one or
     `docs/charter.md` states one under "Process level". Otherwise none.
   - Signals to pre-select modules:
     - A decision-record folder (`docs/adrs`, `docs/adr`, `doc/adr`,
       `docs/decisions`) → **adr-workflow**.
     - `openspec/` dir → **openspec-workflow**.
     - A GitHub remote → **issue-first**.
     - `.gitnexus/` or a GitNexus index / MCP → **gitnexus**.
     - `docs/data-structure.md` or a `src/lib/storage.ts` + `types.ts` → **data-structure-sync**.
     - `@playwright/*` or Playwright MCP → **playwright-visual**.
     - `next`/`react` deps → likely **ui-ux-pro-max** + **ui-accessible-components**.
     - `@radix-ui/*` or `components/ui` (shadcn) → **ui-accessible-components**.
     - `docs/ideas.md` → **ideas-inbox**.
     - `self-review` / `pr-review` / `pr-findings` skills installed, or any GitHub PR workflow →
       **review-skills** (stack-agnostic process module; pre-select by default).
     - A `.claude/rules/` directory, or two or more nested `AGENTS.md` or
       `CLAUDE.md` files → **path-rules**.
     - `docs/ai-usage.md` → **ai-usage-record**. Without that file it is never
       pre-selected.
   - **On a refresh, keep what the old file had.** An existing `AGENTS.md` that
     contains `/opsx:` or `openspec/` pre-selects **openspec-workflow**; one that
     contains `Tracks #` or `Closes #` pre-selects **issue-first**. Earlier
     versions of the base carried both, so a refresh must not drop those rules.

3. **Pick modules.** Use the **AskUserQuestion tool** (multiSelect) to confirm
   which modules to include, pre-checking the detected ones. Available modules:
   `adr-workflow`, `openspec-workflow`, `issue-first`, `review-skills`,
   `gitnexus`, `data-structure-sync`, `playwright-visual`, `ui-ux-pro-max`,
   `ui-accessible-components`, `ideas-inbox`, `ai-usage-record`, `path-rules`.
   The user can take all, none, or a subset. With none, `AGENTS.md` is still a
   complete plan-first workflow.
   - **A caller may pass pre-selections and a process level.** When another
     skill (such as `kickoff`) invokes this one with modules to pre-select or a
     process level, use them as the defaults and still show the question.
   - **On the light process level, do not pre-select `openspec-workflow`** by
     default. A repo that already uses it (an `openspec/` folder, or a refresh
     of an `AGENTS.md` that has it) keeps it pre-selected; say that this does
     not match the light level and let the user choose.
   - **Don't inject a generic module when a bespoke equivalent already exists.**
     If the existing `AGENTS.md`/`CLAUDE.md` already has a richer project-specific
     section covering a module's concern (e.g. its own Accessible-Components
     conventions, its own GitNexus or data-model doc-sync section), **preserve the
     bespoke section and skip the generic module** — modules fill gaps, they never
     override richer existing content. On a mature repo most modules will be
     skipped this way; that's expected. Modules shine on clean/new repos.

4. **Compose `AGENTS.md`:**
   - Start from `assets/AGENTS.base.md`.
   - Replace the `<!-- PROCESS-LEVEL -->` marker with `**Process level:** full`
     or `**Process level:** light` when step 2 found one. Otherwise delete the
     marker and its blank line.
   - Replace the `<!-- MODULES -->` marker with the chosen `assets/modules/*.md`
     contents, in this order: adr-workflow, openspec-workflow, issue-first,
     review-skills, gitnexus, data-structure-sync, playwright-visual,
     ui-ux-pro-max, ui-accessible-components, ideas-inbox, ai-usage-record,
     path-rules. Separate each with a blank line. Drop the marker if no modules are chosen.
   - Replace `{{OWNER_REPO}}` everywhere in the composed text (it appears in
     modules, not in the base) with the slug from step 2.
   - On a refresh, append the hand-written sections (see "Refresh").
   - No `<!-- … -->` template marker and no `{{…}}` placeholder may remain.
   - Write it to `./AGENTS.md`.

5. **Compose `CLAUDE.md`:**
   - If `CLAUDE.md` doesn't exist, write `assets/CLAUDE.thin.md` verbatim.
   - If it exists and is already thin (imports `@AGENTS.md`), leave it; only add
     the `@AGENTS.md` import if missing.
   - If it exists and is fat (rules live in it directly), move the **hand-written**
     rules into `AGENTS.md` verbatim (each bespoke section carried over as-is) and
     replace `CLAUDE.md` with the thin pointer.
   - **Generated harness blocks stay in `CLAUDE.md` — never move them to
     `AGENTS.md`.** A block between markers like
     `<!-- gitnexus:start -->…<!-- gitnexus:end -->` (and any settings/tool block a
     hook regenerates) is owned by that hook and must remain in `CLAUDE.md` under
     its markers, or the hook re-injects it and you get duplication. If you want
     the *prose* rules for that tool in `AGENTS.md`, write a short hand-authored
     section there that points at the generated block in `CLAUDE.md` — do **not**
     copy the marker block itself into `AGENTS.md`.
   - Net result: thin `CLAUDE.md` = the pointer + `@AGENTS.md` + any
     marker-delimited generated blocks; everything hand-written lives in `AGENTS.md`.

6. **Create the files a picked module needs.** Some modules describe a workflow
   that needs files in the repo. List the missing ones, ask once, then create
   only those. This step must never overwrite an existing file: a repo that
   already has its own ADR template or index keeps it.

   | Module | Target file | From |
   | --- | --- | --- |
   | `adr-workflow` | `docs/adrs/template.md` | `assets/adr/template.md` |
   | `adr-workflow` | `docs/adrs/README.md` | `assets/adr/README.md` |
   | `adr-workflow` | `docs/adrs/0001-record-architecture-decisions.md` | `assets/adr/0001-record-architecture-decisions.md`, `{{DATE}}` replaced with today (YYYY-MM-DD) |
   | `adr-workflow` | `docs/diagrams/README.md` | `assets/diagrams/README.md` |
   | `adr-workflow` | `docs/diagrams/workflow.md` | `assets/diagrams/workflow.md` |
   | `ai-usage-record` | `docs/ai-usage.md` | `assets/ai-usage.md` |
   | `ai-usage-record` | `.gitignore` | add the line `ai-logs/` if it is not there |
   | `path-rules` | `.claude/rules/README.md` | `assets/path-rules/README.md` |
   | `path-rules` | `scripts/render-agent-rules.py` | `assets/path-rules/render-agent-rules.py` |
   | `path-rules` | `.claude/rules/rules-map.json` | `assets/path-rules/rules-map.json` |

   - **A repo that already has decision records keeps its own setup.** When
     `docs/adrs`, `docs/adr`, `doc/adr` or `docs/decisions` already holds any
     record, create none of the ADR files above: no template, no index, no
     ADR-0001, no `docs/diagrams/` files. A second template, an index that
     lists a record the repo does not have, or a second folder would be wrong.
     Say which folder you found; the module tells the agent to follow it.
   - Never write an index row or a link that names a file that does not exist.
   - Do not commit. Report the files and leave the commit to the user or the
     calling skill.

7. **Offer OpenSpecUI.** Only when `openspec-workflow` is included.
   OpenSpecUI (`openspecui` on npm) is a browser view of `openspec/`: specs,
   changes, proposals and tasks. The module tells the agent to send the user
   there to review each proposal, so recommend it here.
   - It needs an `openspec/` folder. With none, say to run `openspec init`
     first and skip the rest of this step.
   - Ask once with the **AskUserQuestion tool**: "Start OpenSpecUI now
     (Recommended)" or "Skip". Never start it without a yes.
   - On a yes, run `npx openspecui@latest --web` from the repo root in the
     background (in Claude Code, Bash with `run_in_background`), so it keeps
     serving after the turn. Wait for its `Server running at` line, then give
     that URL (by default <http://localhost:3100>) and ask the user to review
     the docs there.
   - Each OpenSpecUI release supports one OpenSpec CLI line (OpenSpecUI 17
     needs CLI 1.17.x). If it refuses the installed CLI, show its message and
     the install command it names. Do not change the CLI yourself.
   - On "Skip", give the command so the user can start it later.

8. **Report.** List the modules included, the process level, the resolved repo
   slug, the detected identity, the files created in step 6, whether
   OpenSpecUI is running and its URL, and anything
   preserved from existing files. Note that `AGENTS.md` is now the single source
   of truth and future edits go there.

## Refresh

When `AGENTS.md` already exists, sort its `##` sections into two piles before
composing:

- **Template-owned:** a section whose heading is one this skill writes or used
  to write. Today's headings are those in `assets/AGENTS.base.md` and
  `assets/modules/*.md`. Earlier versions also wrote
  `Workflow: idea → issue → spec → branch → PR` and `OpenSpec lifecycle`.
  These are regenerated from the current templates, not kept. Their rules now
  live in the base, `openspec-workflow` and `issue-first`, which is why step 2
  pre-selects those modules.
- **Hand-written:** every other section, and any paragraph the user added
  inside a template-owned section. These are carried over verbatim, after the
  modules, in their original order. If a hand-written section covers the same
  concern as a module, keep the hand-written one and skip the module (step 3).

Show the user both piles before writing: which sections are regenerated and
which are kept. Ask before dropping anything you are not sure about. After
writing, compare old and new and list any rule that is in the old file and not
in the new one; that list must be empty or approved.

## Notes

- **Why keep the thin `CLAUDE.md`.** Claude Code v2.1.277 and later reads
  `AGENTS.md` natively when a project has no `CLAUDE.md` or `CLAUDE.local.md`.
  In some cases the first session after an install or upgrade from v2.1.276 or
  earlier does not read it; older versions and a disabled built-in
  `AGENTS.md` plugin don't read it at all. A `CLAUDE.md` that imports
  `@AGENTS.md` covers those sessions and never loads `AGENTS.md` twice, so keep
  it. Source: <https://code.claude.com/docs/en/memory#agents-md>.
- This skill writes `AGENTS.md`, `CLAUDE.md`, and the module files listed in
  step 6. It does not create `openspec/` scaffolding, install MCP servers, edit
  `.claude/settings.json`, or change git config — it documents the workflow that
  assumes them. The one process it starts is OpenSpecUI (step 7), and only on
  a yes.
- **Rerun to add a module later.** A project that adopts OpenSpec or ADRs after
  its first setup reruns this skill; the refresh keeps existing sections and
  adds the new module in order.
- Keep the base lean and the divergence in modules. If a rule is becoming true
  for every project, promote it from a module into `assets/AGENTS.base.md` so new
  projects inherit it by default.
- Self-contained: every rule the generated `AGENTS.md` relies on is stated inline,
  not deferred to a personal global `~/.claude/CLAUDE.md` (installers won't have it).
- `scripts/test_templates.py` pins the structure of the templates:
  `python3 -m unittest discover -s skills/engineering/init-agents/scripts`.
