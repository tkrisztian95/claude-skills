---
name: init-agents
description: >-
  Scaffold or refresh a project's agent guidance — a unified AGENTS.md (the
  OpenSpec idea→issue→propose→branch→apply→archive workflow, Conventional
  Commits, branch/identity rules, PR & review etiquette, never-merge and
  release guardrails) plus a thin CLAUDE.md pointer that imports it. Pick which
  stack modules to include (GitNexus, data-structure-doc sync, Playwright visual
  checks, ui-ux-pro-max, accessible component library, ideas inbox, review skills).
  Use when the
  user wants to set up AGENTS.md / CLAUDE.md for a new repo, consolidate or
  standardize their per-project agent guidance, "add the workflow to this
  project", "scaffold agent guidance", "init agents", or "/init-agents".
---

# /init-agents — scaffold a project's agent guidance

Write a project's `AGENTS.md` (single source of truth) and a thin `CLAUDE.md`
that imports it via `@AGENTS.md`. The base captures one consolidated personal
workflow; stack-specific concerns are opt-in modules so every project converges
on the same baseline and only diverges where the stack actually differs.

Templates live in this skill's `assets/`:

- `assets/AGENTS.base.md` — the base workflow, with an `<!-- MODULES -->` marker.
- `assets/CLAUDE.thin.md` — the thin pointer.
- `assets/modules/<name>.md` — opt-in sections appended at the marker.

## Steps

1. **Confirm the target.** Run from the repo root. Bail if there's no `.git`
   (offer `git init`). If `AGENTS.md` or `CLAUDE.md` already exist, read them and
   treat this as a **refresh**: preserve any content the templates don't cover
   (especially generated blocks like `<!-- gitnexus:start -->…<!-- gitnexus:end -->`
   in `CLAUDE.md`) and ask before overwriting hand-written sections.

2. **Detect context** (don't ask what you can infer):
   - Repo slug — `gh repo view --json nameWithOwner -q .nameWithOwner` (fallback:
     parse `git remote get-url origin`). Substitute into `{{OWNER_REPO}}`.
   - Git identity — `git config user.email` (report it; the base just says to
     verify before committing, no hardcoded address).
   - Stack signals to pre-select modules:
     - `openspec/` dir → OpenSpec workflow applies (it's the base; keep it).
     - `.gitnexus/` or a GitNexus index / MCP → **gitnexus** module.
     - `docs/data-structure.md` or a `src/lib/storage.ts` + `types.ts` → **data-structure-sync**.
     - `@playwright/*` or Playwright MCP → **playwright-visual**.
     - `next`/`react` deps → likely **ui-ux-pro-max** + **ui-accessible-components**.
     - `@radix-ui/*` or `components/ui` (shadcn) → **ui-accessible-components**.
     - `docs/ideas.md` → **ideas-inbox**.
     - `self-review` / `pr-review` skills installed, or any GitHub PR workflow →
       **review-skills** (stack-agnostic process module; pre-select by default).

3. **Pick modules.** Use the **AskUserQuestion tool** (multiSelect) to confirm
   which modules to include, pre-checking the detected ones. Available modules:
   `review-skills`, `gitnexus`, `data-structure-sync`, `playwright-visual`,
   `ui-ux-pro-max`, `ui-accessible-components`, `ideas-inbox`. The user can take
   all, none, or a
   subset — the goal is convergence, so lean toward including a module when the
   stack supports it.
   - **Don't inject a generic module when a bespoke equivalent already exists.**
     If the existing `AGENTS.md`/`CLAUDE.md` already has a richer project-specific
     section covering a module's concern (e.g. its own Accessible-Components
     conventions, its own GitNexus or data-model doc-sync section), **preserve the
     bespoke section and skip the generic module** — modules fill gaps, they never
     override richer existing content. On a mature repo most modules will be
     skipped this way; that's expected. Modules shine on clean/new repos.

4. **Compose `AGENTS.md`:**
   - Start from `assets/AGENTS.base.md`.
   - Replace `{{OWNER_REPO}}` with the detected slug (or a clear placeholder if
     there's no remote yet).
   - Replace the `<!-- MODULES -->` marker with the chosen `assets/modules/*.md`
     contents, in this order: review-skills, gitnexus, data-structure-sync,
     playwright-visual, ui-ux-pro-max, ui-accessible-components, ideas-inbox.
     Separate each with a
     blank line. Drop the marker if no modules are chosen.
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

6. **Report.** List the modules included, the resolved repo slug, the detected
   identity, and anything preserved from existing files. Note that `AGENTS.md` is
   now the single source of truth and future edits go there.

## Notes

- **Why keep the thin `CLAUDE.md`.** Claude Code v2.1.277 and later reads
  `AGENTS.md` natively when a project has no `CLAUDE.md` or `CLAUDE.local.md`.
  In some cases the first session after an install or upgrade from v2.1.276 or
  earlier does not read it; older versions and a disabled built-in
  `AGENTS.md` plugin don't read it at all. A `CLAUDE.md` that imports
  `@AGENTS.md` covers those sessions and never loads `AGENTS.md` twice, so keep
  it. Source: <https://code.claude.com/docs/en/memory#agents-md>.
- This skill only writes `AGENTS.md` / `CLAUDE.md`. It does not create
  `openspec/` scaffolding, install MCP servers, or change git config — it
  documents the workflow that assumes them.
- Keep the base lean and the divergence in modules. If a rule is becoming true
  for every project, promote it from a module into `assets/AGENTS.base.md` so new
  projects inherit it by default.
- Self-contained: every rule the generated `AGENTS.md` relies on is stated inline,
  not deferred to a personal global `~/.claude/CLAUDE.md` (installers won't have it).
