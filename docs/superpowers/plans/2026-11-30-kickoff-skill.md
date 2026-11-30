# Kickoff Skill and Project Playbook Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a personal `kickoff` skill that starts a project in a fixed, gated order (charter, guidance, foundation ADRs, scaffold, first slice), with a playbook, and restructure `init-agents` so the ADR track, OpenSpec and issue-first are modules on a plan-first base.

**Architecture:** Everything is markdown that Claude Code loads: two `SKILL.md` files, template assets, and modules that `init-agents` splices into `AGENTS.md` at a marker. `init-agents` owns all guidance and ADR templates; `kickoff` owns the stage order, the charter and the playbook, and calls `init-agents`. Structural rules (which heading lives in which file, what the base must not contain) are pinned by two small Python `unittest` files.

**Tech Stack:** Markdown, Mermaid, Python 3 `unittest` (stdlib only), bash (`scripts/check-manifest.sh`), GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-11-30-kickoff-skill-design.md`. Source material to generalise: `/Users/toth/Git/personal/knime-string-transformer 3/` (`CLAUDE.md`, `docs/why-this-much-process.md`, `docs/ai-usage.md`, `docs/diagrams/workflow.md`, `docs/adrs/template.md`, `docs/adrs/README.md`, `docs/adrs/0001-record-architecture-decisions.md`, `docs/diagrams/README.md`, `.github/pull_request_template.md`). Read-only; never edit that repo.

## Global Constraints

- Work only in `/Users/toth/Git/personal/claude-skills-kickoff`, branch `feat/kickoff-skill`. Another session uses the main checkout.
- `git config user.email` must print `ktothdev@gmail.com` before every commit; stop if it does not.
- Never push, open a PR or merge. The user does that by naming it.
- Both skills stay in `skills/personal/`. Do not touch `README.md` (top level), `.claude-plugin/`, `hooks/`, `skills/engineering/`, `skills/productivity/`, or `scripts/*.py`. No version bump.
- Self-contained: no file points at `~/.claude/CLAUDE.md` or any personal config for a rule it relies on.
- No KNIME-specific content in any new or changed file: the strings `KNIME`, `knime`, `unit:`, `operations.json`, `openapi.json`, `mvnw`, `set-version.sh` must not appear.
- `SKILL.md` frontmatter: `name` equals the folder name; description plus `when_to_use` is at most 1536 characters.
- Every `SKILL.md` and module is written in plain, direct sentences; a rule is stated once, in the file that owns it.
- Commit messages follow Conventional Commits and end with `Co-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>`.
- `./scripts/check-manifest.sh` and `./scripts/check-shared-blocks.sh` pass at the end of every task.

## Review Focus

1. **Refresh of an `AGENTS.md` composed from the old base.** Expected: no rule is lost; `openspec-workflow` and `issue-first` are pre-selected because their content is already there. Pinned in Task 4 (SKILL text) and Task 8 (dry run).
2. **`init-agents` with no module picked.** Expected: `AGENTS.md` still describes a complete workflow with plan-first. Pinned by `test_base_is_complete_without_modules` in Task 1.
3. **`/kickoff` rerun on a half-done repo.** Expected: resumes at the first open stage, overwrites no existing file. Pinned in Task 5 (SKILL text, test for the "never overwrite" rule) and Task 8.
4. **`adr-workflow` picked in a repo that already has `docs/adrs/` with its own template.** Expected: existing files are kept, only missing ones are offered. Pinned in Task 2.
5. **`/kickoff` when `init-agents` is not installed.** Expected: stage 3 stops and says so; nothing is half-written. Pinned by `test_skill_states_init_agents_dependency` in Task 5.

## File Structure

```
skills/personal/init-agents/
  SKILL.md                                   # modify: modules, detection, order, file creation, refresh
  assets/AGENTS.base.md                      # modify: plan-first base, OpenSpec and issue steps removed
  assets/modules/adr-workflow.md             # create
  assets/modules/openspec-workflow.md        # create (content moved from base)
  assets/modules/issue-first.md              # create (content moved from base)
  assets/modules/ai-usage-record.md          # create
  assets/adr/template.md                     # create
  assets/adr/README.md                       # create
  assets/adr/0001-record-architecture-decisions.md   # create
  assets/diagrams/README.md                  # create
  assets/diagrams/workflow.md                # create
  assets/ai-usage.md                         # create
  scripts/test_templates.py                  # create
skills/personal/kickoff/
  SKILL.md                                   # create
  references/playbook.md                     # create
  assets/charter.md                          # create
  assets/pull_request_template.md            # create
  scripts/test_kickoff.py                    # create
skills/personal/README.md                    # modify: add kickoff
docs/usage.md                                # modify: diagram node, cheat sheet row
.github/workflows/validate.yml               # modify: two unittest lines
```

Shared names every task uses:

- Module order: `adr-workflow`, `openspec-workflow`, `issue-first`, `review-skills`, `gitnexus`, `data-structure-sync`, `playwright-visual`, `ui-ux-pro-max`, `ui-accessible-components`, `ideas-inbox`, `ai-usage-record`.
- Base markers: `<!-- PROCESS-LEVEL -->` (replaced by `**Process level:** full` or `**Process level:** light`, or removed with its line) and the existing `<!-- MODULES -->`.
- Base `##` headings, in order: `Orient before acting`, `Plan before changes`, `Commit style`, `Branches & identity`, `PR & review etiquette`, `Release`, `When the workflow fails`.
- Module top headings: `## Which workflow?` then `## ADR workflow` (adr-workflow); `## OpenSpec workflow` (openspec-workflow); `## Issue first` (issue-first); `## AI usage record` (ai-usage-record).
- Target-repo paths: `docs/task.md`, `docs/charter.md`, `.github/CODEOWNERS`, `docs/adrs/`, `docs/diagrams/`, `docs/ai-usage.md`, `ai-logs/`.

---

### Task 1: Plan-first base; OpenSpec and issue steps become modules

**Files:**
- Create: `skills/personal/init-agents/scripts/test_templates.py`
- Create: `skills/personal/init-agents/assets/modules/openspec-workflow.md`
- Create: `skills/personal/init-agents/assets/modules/issue-first.md`
- Modify: `skills/personal/init-agents/assets/AGENTS.base.md`
- Also commit: the spec and this plan (first commit of the branch).

**Interfaces:**
- Produces: the base markers and headings listed above; `ASSETS` path constant and helper `read(rel: str) -> str` in `test_templates.py` that later tasks extend.

- [ ] **Step 1: Commit the spec and plan**

```bash
git add docs/superpowers && git commit -m "docs: design and plan for the kickoff skill"
```

- [ ] **Step 2: Write the failing tests** in `skills/personal/init-agents/scripts/test_templates.py`

```python
import pathlib, re, unittest

ASSETS = pathlib.Path(__file__).resolve().parent.parent / "assets"
BANNED = ["KNIME", "knime", "unit:", "operations.json", "openapi.json", "mvnw", "set-version.sh"]

def read(rel): return (ASSETS / rel).read_text(encoding="utf-8")
def h2(text): return re.findall(r"^## (.+)$", text, flags=re.M)

class Base(unittest.TestCase):
    def test_base_headings_in_order(self):
        self.assertEqual(h2(read("AGENTS.base.md")), [
            "Orient before acting", "Plan before changes", "Commit style",
            "Branches & identity", "PR & review etiquette", "Release",
            "When the workflow fails"])
    def test_base_has_no_openspec_or_issue_step(self):
        base = read("AGENTS.base.md").lower()
        for word in ["openspec", "opsx", "tracks #", "closes #", "gh issue"]:
            self.assertNotIn(word, base)
    def test_base_markers(self):
        base = read("AGENTS.base.md")
        self.assertEqual(base.count("<!-- PROCESS-LEVEL -->"), 1)
        self.assertEqual(base.count("<!-- MODULES -->"), 1)
        self.assertTrue(base.rstrip().endswith("<!-- MODULES -->"))
    def test_base_is_complete_without_modules(self):
        base = read("AGENTS.base.md")
        for phrase in ["approves", "what changes, where, in what order",
                       "how a failure would be noticed", "draft",
                       "one per logical step", "docs/charter.md"]:
            self.assertIn(phrase, base)

class Moved(unittest.TestCase):
    def test_openspec_module(self):
        m = read("modules/openspec-workflow.md")
        self.assertEqual(h2(m)[0], "OpenSpec workflow")
        for phrase in ["/opsx:propose", "/opsx:apply", "/opsx:archive",
                       "openspec validate", "is that plan"]:
            self.assertIn(phrase, m)
    def test_issue_first_module(self):
        m = read("modules/issue-first.md")
        self.assertEqual(h2(m)[0], "Issue first")
        for phrase in ["{{OWNER_REPO}}", "Tracks #", "Closes #"]:
            self.assertIn(phrase, m)

class NoProjectSpecifics(unittest.TestCase):
    def test_banned_strings(self):
        for path in ASSETS.rglob("*.md"):
            text = path.read_text(encoding="utf-8")
            for word in BANNED:
                self.assertNotIn(word, text, f"{word} in {path}")

if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 3: Run to verify it fails**

Run: `python3 -m unittest discover -s skills/personal/init-agents/scripts -v`
Expected: FAIL (`test_base_headings_in_order`, missing module files).

- [ ] **Step 4: Create `assets/modules/openspec-workflow.md`**

Move, verbatim where possible, from the current base: the three `openspec/` bullets of "Orient before acting", steps 3 to 5 of "Workflow" without their issue lines, the whole "OpenSpec lifecycle" section with its best practices (drop the "Check issues" half of the first bullet, keep the archive half), the "Prefer the OpenSpec change slug" scope line, and the branch-slug rule. Top heading `## OpenSpec workflow`. Add one sentence near the top: "The OpenSpec proposal is that plan: `/opsx:propose` satisfies the plan-before-changes rule, and the user approves the proposal before `/opsx:apply`."

- [ ] **Step 5: Create `assets/modules/issue-first.md`**

Move from the current base: the issue-tracker bullet of "Orient", workflow steps 1 and 2, the `Tracks #<N>` and `Closes #<N>` rules, "One issue per change…", and the "Check issues" half of the best-practice bullet. Top heading `## Issue first`. Add: "When this section is present, the plan for a change may be written in the issue and approved there."

- [ ] **Step 6: Rewrite `assets/AGENTS.base.md`**

Keep the intro paragraph and the sections "Commit style", "Branches & identity", "PR & review etiquette" unchanged except for removing lines that moved. Then:
- Line 2 of the body, after the intro: `<!-- PROCESS-LEVEL -->` on its own line.
- `## Orient before acting`: read `docs/charter.md` when it exists (purpose, goals, owners); read the sections below that picked modules add; check open branches and PRs.
- `## Plan before changes`: every non-trivial change starts with a plan the user approves before any code, file or branch. The plan says what changes, where, in what order, and how a failure would be noticed. Typo-level fixes may skip it. Approval covers what was shown; a changed plan is approved again. Then the default flow: plan, approval, branch from `main`, small commits, draft PR, user merges.
- `Commit style`: add "Small commits, one per logical step: each commit builds and passes tests on its own; a message that needs 'and' is two commits."
- `PR & review etiquette`: add "Every PR opens as a draft; the user marks it ready."
- `## Release`: reword "after archiving" to "after a change merges"; drop "archived `proposal.md`".
- `## When the workflow fails`: when a step of this workflow goes wrong, propose a rule for this file that would have prevented it, on its own `docs/<slug>` branch with nothing else in the PR.
- Last line: `<!-- MODULES -->`.

- [ ] **Step 7: Run to verify it passes**

Run: `python3 -m unittest discover -s skills/personal/init-agents/scripts -v`
Expected: OK.

- [ ] **Step 8: Check nothing was lost**

Run: `git diff HEAD -- skills/personal/init-agents/assets/AGENTS.base.md | grep '^-' | grep -v '^---'`
Expected: every removed rule is present in the new base, `openspec-workflow.md` or `issue-first.md`. Read the list line by line and fix any gap.

- [ ] **Step 9: Commit**

```bash
git add skills/personal/init-agents && git commit -m "refactor(init-agents): plan-first base, OpenSpec and issue-first as modules"
```

### Task 2: ADR workflow module and ADR files

**Files:**
- Create: `skills/personal/init-agents/assets/modules/adr-workflow.md`, `assets/adr/template.md`, `assets/adr/README.md`, `assets/adr/0001-record-architecture-decisions.md`, `assets/diagrams/README.md`, `assets/diagrams/workflow.md`
- Modify: `skills/personal/init-agents/scripts/test_templates.py`

**Interfaces:**
- Consumes: `read`, `h2` from Task 1.
- Produces: the asset paths above; Task 4 maps them to `docs/adrs/template.md`, `docs/adrs/README.md`, `docs/adrs/0001-record-architecture-decisions.md`, `docs/diagrams/README.md`, `docs/diagrams/workflow.md`. Placeholder `{{DATE}}` in `0001-…md`, filled with today's date.

- [ ] **Step 1: Write the failing tests** (append a class)

```python
class Adr(unittest.TestCase):
    def test_module_headings(self):
        self.assertEqual(h2(read("modules/adr-workflow.md"))[:2],
                         ["Which workflow?", "ADR workflow"])
    def test_module_rules(self):
        m = read("modules/adr-workflow.md")
        for phrase in ["never self-accept", "Open questions", "docs/adr-NNNN-",
                       "docs(adr): propose ADR-NNNN", "status line",
                       "docs/diagrams/", "docs/charter.md", "approved plan"]:
            self.assertIn(phrase, m)
    def test_template_sections(self):
        self.assertEqual(h2(read("adr/template.md")), [
            "Context", "Decision", "Open questions",
            "Alternatives considered", "Consequences"])
    def test_adr_0001_is_accepted(self):
        a = read("adr/0001-record-architecture-decisions.md")
        self.assertIn("**Status:** Accepted", a)
        self.assertIn("{{DATE}}", a)
    def test_index_lists_only_0001(self):
        r = read("adr/README.md")
        self.assertEqual(len(re.findall(r"^\| \[\d{4}\]", r, flags=re.M)), 1)
    def test_workflow_diagram_is_mermaid(self):
        self.assertIn("```mermaid", read("diagrams/workflow.md"))
```

- [ ] **Step 2: Run to verify it fails.** Run: `python3 -m unittest discover -s skills/personal/init-agents/scripts -v`. Expected: FAIL, files missing.

- [ ] **Step 3: Write `assets/modules/adr-workflow.md`**

Generalise the "Which workflow?" paragraph and the "ADR workflow" section (steps Propose, Resolve open questions, Accept, Update diagrams, Implement) from the source `CLAUDE.md`. Changes from the source:
- Router: architectural decision (structure, contracts, technology, cross-cutting rules) goes to an ADR; everything else goes to the feature track, which is the OpenSpec workflow when that section is present, otherwise an approved plan.
- Propose step: Context links `docs/charter.md` (and `docs/task.md` when it exists) instead of "the brief". An ADR that conflicts with the charter stops until one of them changes.
- Keep: four-digit numbers never reused; `Status: Proposed` with date; hunt for open questions before proposing; never self-accept; body of an accepted ADR is never rewritten, only its status line and index row; diagrams and README updated in the accepting commit; "if implementation shows the ADR is wrong, stop and propose a new or amended ADR".
- Keep the commit subjects `docs(adr): propose ADR-NNNN <title>`, `docs(adr): resolve open questions in ADR-NNNN`, `docs: accept ADR-NNNN and update diagrams`, and the branch `docs/adr-NNNN-<slug>`; add "stacked PRs are allowed: a feature branch may start from its ADR branch".
- Drop: the "API or descriptor changes" bullet, "Never edit `docs/task.md`" stays as one line.
- On the light process level: an ADR is needed only for cross-cutting decisions. One sentence.

- [ ] **Step 4: Write the five asset files.** `adr/template.md` and `diagrams/README.md` from the source with an empty diagram table holding only `workflow.md`; `adr/README.md` from the source conventions and status values with an index of one row (0001); `adr/0001-…md` with a generic Context ("decisions made early need to be traceable later"), `**Date:** {{DATE}}`; `diagrams/workflow.md` with the source flowchart, the feature node labelled "Feature track: spec or approved plan", and the three-row artifact table reduced to ADR and Plan/Spec.

- [ ] **Step 5: Run to verify it passes.** Same command. Expected: OK, including `test_banned_strings`.

- [ ] **Step 6: Commit**

```bash
git add skills/personal/init-agents && git commit -m "feat(init-agents): ADR workflow module with ADR and diagram templates"
```

### Task 3: AI usage record module

**Files:**
- Create: `skills/personal/init-agents/assets/modules/ai-usage-record.md`, `skills/personal/init-agents/assets/ai-usage.md`
- Modify: `skills/personal/init-agents/scripts/test_templates.py`

**Interfaces:**
- Produces: asset `ai-usage.md`, written to `docs/ai-usage.md` by Task 4's SKILL text.

- [ ] **Step 1: Write the failing test**

```python
class AiUsage(unittest.TestCase):
    def test_module(self):
        m = read("modules/ai-usage-record.md")
        self.assertEqual(h2(m)[0], "AI usage record")
        for phrase in ["docs/ai-usage.md", "ai-logs/", "mv -n", "overrides"]:
            self.assertIn(phrase, m)
    def test_template_has_decisions_table(self):
        self.assertIn("| Topic | AI proposed | What I decided | Where |",
                      read("ai-usage.md"))
```

- [ ] **Step 2: Run to verify it fails.** Expected: FAIL, files missing.

- [ ] **Step 3: Write both files.** Module: update `docs/ai-usage.md` when a decision overrides the AI's recommendation (one table row: topic, what was proposed, what was decided, where it is recorded); before every commit move `/export` files (`YYYY-MM-DD-HHMMSS-<slug>.txt`) into gitignored `ai-logs/` with the source `find … -exec mv -n` command; never commit them; the `SessionStart` hook from the source `.claude/settings.json` shown as an optional snippet the user adds themselves. Template `ai-usage.md`: headings Workflow, Code review, Decisions I made or overrode (the table header above, no rows), What AI did not decide; each with a one-line prompt of what to write, no project content.

- [ ] **Step 4: Run to verify it passes.** Expected: OK.

- [ ] **Step 5: Commit**

```bash
git add skills/personal/init-agents && git commit -m "feat(init-agents): opt-in AI usage record module"
```

### Task 4: `init-agents` SKILL.md

**Files:**
- Modify: `skills/personal/init-agents/SKILL.md`
- Modify: `skills/personal/init-agents/scripts/test_templates.py`

**Interfaces:**
- Consumes: every module and asset from Tasks 1 to 3.
- Produces: the contract `kickoff` relies on: `init-agents` accepts "pre-select `adr-workflow`" and a process level (`full` or `light`) from the caller, and can be rerun to add `openspec-workflow`.

- [ ] **Step 1: Write the failing tests**

```python
SKILL = ASSETS.parent / "SKILL.md"
ORDER = ["adr-workflow", "openspec-workflow", "issue-first", "review-skills",
         "gitnexus", "data-structure-sync", "playwright-visual", "ui-ux-pro-max",
         "ui-accessible-components", "ideas-inbox", "ai-usage-record"]

class Skill(unittest.TestCase):
    def test_every_module_file_is_named_in_skill(self):
        text = SKILL.read_text(encoding="utf-8")
        files = sorted(p.stem for p in (ASSETS / "modules").glob("*.md"))
        self.assertEqual(files, sorted(ORDER))
        for name in ORDER:
            self.assertIn(f"`{name}`", text)
    def test_order_line(self):
        self.assertIn(", ".join(ORDER), SKILL.read_text(encoding="utf-8"))
    def test_description_fits_cap(self):
        text = SKILL.read_text(encoding="utf-8")
        fm = text.split("---")[1]
        desc = re.search(r"description: >-\n((?:  .*\n)+)", fm).group(1)
        self.assertLessEqual(len(" ".join(desc.split())), 1536)
    def test_file_creation_and_refresh_rules(self):
        text = SKILL.read_text(encoding="utf-8")
        for phrase in ["never overwrite", "docs/adrs/", "docs/ai-usage.md",
                       "<!-- PROCESS-LEVEL -->", "Process level"]:
            self.assertIn(phrase, text)
```

- [ ] **Step 2: Run to verify it fails.** Expected: FAIL on the order line and new phrases.

- [ ] **Step 3: Edit `SKILL.md`**
  - Description: replace "the OpenSpec idea→issue→propose→branch→apply→archive workflow" with "a plan-first base workflow" and add the modules "ADR workflow, OpenSpec, issue-first, AI usage record" to the list; keep it under the cap.
  - Step 2 detection signals: `docs/adrs/` → `adr-workflow`; `openspec/` → `openspec-workflow`; a GitHub remote → `issue-first`; `docs/ai-usage.md` → `ai-usage-record` (otherwise never pre-selected). Remove "OpenSpec workflow applies (it's the base; keep it)".
  - Refresh rule: an existing `AGENTS.md` that already contains `/opsx:` or `openspec/` pre-selects `openspec-workflow`; one that contains `Tracks #` or `Closes #` pre-selects `issue-first`.
  - Step 3: the full module list; a caller (such as `kickoff`) may pass pre-selections and a process level.
  - Step 4: the order line exactly `adr-workflow, openspec-workflow, issue-first, review-skills, gitnexus, data-structure-sync, playwright-visual, ui-ux-pro-max, ui-accessible-components, ideas-inbox, ai-usage-record`; replace `<!-- PROCESS-LEVEL -->` with `**Process level:** full` or `**Process level:** light` when the caller gave one or `docs/charter.md` states one, otherwise delete the marker line.
  - New step after composing: "Create the files a picked module needs." For `adr-workflow`: the five files under `docs/adrs/` and `docs/diagrams/`, `{{DATE}}` filled. For `ai-usage-record`: `docs/ai-usage.md` and an `ai-logs/` line in `.gitignore`. List the files, ask once, create only the missing ones, never overwrite an existing file.
  - Notes: replace "This skill only writes `AGENTS.md` / `CLAUDE.md`" with what it writes now; keep "does not create `openspec/` scaffolding, install MCP servers, or change git config".

- [ ] **Step 4: Run to verify it passes.** Run the unittest command and `./scripts/check-manifest.sh`. Expected: OK and no `FAIL:` line.

- [ ] **Step 5: Commit**

```bash
git add skills/personal/init-agents && git commit -m "feat(init-agents): pick ADR, OpenSpec, issue-first and AI-usage modules; create their files"
```

### Task 5: `kickoff` skill

**Files:**
- Create: `skills/personal/kickoff/SKILL.md`, `skills/personal/kickoff/assets/charter.md`, `skills/personal/kickoff/assets/pull_request_template.md`, `skills/personal/kickoff/scripts/test_kickoff.py`
- Modify: `docs/usage.md` (one cheat-sheet row, so `check-manifest.sh` passes; the diagram comes in Task 7)

**Interfaces:**
- Consumes: the `init-agents` caller contract from Task 4.
- Produces: stage names used by the playbook in Task 6: `Detect`, `Brief`, `Charter`, `Guidance`, `Foundation ADRs`, `Scaffold`, `First vertical slice`, `Feature track`, `Hand over` (numbered 0 to 8).

- [ ] **Step 1: Write the failing tests** in `skills/personal/kickoff/scripts/test_kickoff.py`

```python
import pathlib, re, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILL = (ROOT / "SKILL.md").read_text(encoding="utf-8") if (ROOT / "SKILL.md").exists() else ""
STAGES = ["Detect", "Brief", "Charter", "Guidance", "Foundation ADRs",
          "Scaffold", "First vertical slice", "Feature track", "Hand over"]

class Kickoff(unittest.TestCase):
    def test_frontmatter(self):
        self.assertTrue(SKILL.startswith("---\nname: kickoff\n"))
    def test_stage_headings_in_order(self):
        found = re.findall(r"^## Stage (\d)\. (.+)$", SKILL, flags=re.M)
        self.assertEqual(found, [(str(i), s) for i, s in enumerate(STAGES)])
    def test_every_stage_but_first_and_last_has_a_gate(self):
        parts = re.split(r"^## Stage \d\. .+$", SKILL, flags=re.M)[1:]
        for body in parts[1:8]:
            self.assertIn("**Gate:**", body)
    def test_guardrails(self):
        for phrase in ["Never self-accept", "one gate per turn",
                       "never overwrite", "git config user.email",
                       "accepted ADR", "docs/charter.md", ".github/CODEOWNERS"]:
            self.assertIn(phrase, SKILL)
    def test_skill_states_init_agents_dependency(self):
        self.assertRegex(SKILL, r"`init-agents`[^\n]*not installed|not installed[^\n]*`init-agents`")
    def test_charter_sections(self):
        c = (ROOT / "assets/charter.md").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^## (.+)$", c, flags=re.M), [
            "Purpose", "Goals", "Non-goals", "Success criteria",
            "Constraints", "Owners", "Process level", "Source"])
    def test_pr_template_sections(self):
        t = (ROOT / "assets/pull_request_template.md").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^## (.+)$", t, flags=re.M),
                         ["Summary", "Changes", "Screenshot", "Test plan"])
    def test_no_project_specifics(self):
        for p in ROOT.rglob("*.md"):
            for w in ["KNIME", "knime", "unit:", "mvnw"]:
                self.assertNotIn(w, p.read_text(encoding="utf-8"), f"{w} in {p}")

if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run to verify it fails.** Run: `python3 -m unittest discover -s skills/personal/kickoff/scripts -v`. Expected: FAIL.

- [ ] **Step 3: Write `assets/charter.md` and `assets/pull_request_template.md`.** Charter: the eight sections, each with a one-line prompt; Owners is a table `| Area or path | Owner (GitHub handle) | Decides | Reviews |` with a note that `.github/CODEOWNERS` is generated from it; Process level holds `full` or `light` with the two definitions from the spec. PR template: the source template without the label comment.

- [ ] **Step 4: Write `SKILL.md`**
  - Frontmatter `name: kickoff`; description: starts a new project the same way every time (charter, agent guidance, foundation ADRs, scaffold and CI, first vertical slice), one gate at a time; triggers "start a new project", "kick off", "kickoff", "new repo", "set up this project the way I work", "/kickoff". Under 1536 characters.
  - A short intro, a `## Guardrails` section, then one `## Stage N. <Name>` section per stage in the spec's table, each ending with a `**Gate:**` line (stages 1 to 7), then `## Notes` linking `references/playbook.md`.
  - Guardrails, stated inline: one gate per turn (summarise, say what is next, stop); no code for an architectural change without an accepted ADR; Never self-accept an ADR, and one with open questions is not accepted; flag claims from outside the charter and brief; verify `git config user.email` before the first commit and report it; never push, open a PR or merge without the user naming it; never overwrite an existing file without asking.
  - Stage 0: the signals for each stage (`docs/task.md`; `docs/charter.md`; `AGENTS.md` plus `docs/adrs/0001-*`; accepted ADRs beyond 0001; source folders and a CI workflow; a merged or open first-slice branch; `openspec/`), report done and open stages, resume at the first open one.
  - Stage 2: interview one question at a time, write `docs/charter.md` from `assets/charter.md`, generate `.github/CODEOWNERS` from Owners (skip the file when the only owner is the user on a personal repo, and say so), README stub, `.github/pull_request_template.md`, ask the process level.
  - Stage 3: invoke `init-agents` with `adr-workflow` pre-selected and the process level; if `init-agents` is not installed, stop and say so.
  - Stage 4: propose the decision list from the charter, user edits it, then one ADR per turn through the ADR workflow in `AGENTS.md`.
  - Stages 5 and 6: go back to stage 4 when a decision has no ADR. Stage 6 is the first branch and draft PR.
  - Stage 7: skipped on `light`; otherwise an ADR for the choice, `openspec init` only when the `openspec` CLI is present (else give the install command and stop), constraints from accepted ADRs into `openspec/config.yaml`, rerun `init-agents` to add `openspec-workflow`.
  - Git during kickoff: the spec's paragraph (stages 2 to 5 on `main`, one commit per step; branches from stage 2 when the repo has branch protection or other contributors).

- [ ] **Step 5: Add the cheat-sheet row** to `docs/usage.md` after the `init-agents` row: `| "start a new project", "kick off", "/kickoff" | `kickoff` (personal, not shipped) | projects that start differently every time, code before decisions | `init-agents` |` (match the column count of the neighbouring rows).

- [ ] **Step 6: Run to verify it passes.** Run the kickoff unittest and `./scripts/check-manifest.sh`. Expected: OK, no `FAIL:`.

- [ ] **Step 7: Commit**

```bash
git add skills/personal/kickoff docs/usage.md && git commit -m "feat(kickoff): gated project kickoff skill with charter template"
```

### Task 6: Playbook

**Files:**
- Create: `skills/personal/kickoff/references/playbook.md`
- Modify: `skills/personal/kickoff/scripts/test_kickoff.py`

**Interfaces:**
- Consumes: stage names from Task 5.

- [ ] **Step 1: Write the failing test**

```python
class Playbook(unittest.TestCase):
    def test_sections(self):
        p = (ROOT / "references/playbook.md").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^## (.+)$", p, flags=re.M), [
            "Starting a project", "Two tracks and the router", "ADR rules",
            "Git and pull requests", "Working with an AI",
            "When the process fails, it becomes a rule", "What to scale down"])
        self.assertEqual(p.count("```mermaid"), 1)
        for stage in STAGES[1:8]:
            self.assertIn(stage, p)
```

- [ ] **Step 2: Run to verify it fails.** Expected: FAIL, file missing.

- [ ] **Step 3: Write the playbook.** Prose for a human reader, 150 to 250 lines, the seven sections in the spec's order, one Mermaid flowchart (charter → guidance → foundation ADRs → scaffold → first slice → router → ADR or feature track → PR → user merges). Each section gives the rule and the reason for it, drawn from the source `docs/why-this-much-process.md` and `docs/ai-usage.md`: the charter comes before ADRs so every decision has something to be checked against; open questions stop the AI from filling gaps silently; decisions are recorded where they override the AI; review happens in the PR diff; the last section keeps the review gate (decisions written before code, every change visible in a diff) and names what light drops.

- [ ] **Step 4: Run to verify it passes.** Expected: OK.

- [ ] **Step 5: Commit**

```bash
git add skills/personal/kickoff && git commit -m "docs(kickoff): project playbook"
```

### Task 7: Repo docs and CI

**Files:**
- Modify: `docs/usage.md` (entry diagram near line 63, `init-agents` cheat-sheet row near line 351)
- Modify: `skills/personal/README.md`
- Modify: `.github/workflows/validate.yml` (after the `discover -s scripts` step near line 68)

- [ ] **Step 1: `docs/usage.md`.** Add to the work entry diagram: `Q -->|"new project"| kickoff["/kickoff<br/>personal, not shipped"]` and `kickoff --> initagents`; add `kickoff` to the `class … personal` line. Update the `init-agents` row's "prevents" text if it mentions OpenSpec. Add one sentence under the diagram linking `../skills/personal/kickoff/references/playbook.md`.
- [ ] **Step 2: `skills/personal/README.md`.** Add a `kickoff` bullet in the style of the `ship-stack` one, and an `init-agents` bullet if it is still missing.
- [ ] **Step 3: `validate.yml`.** Add two steps in the style of the neighbours: `python3 -m unittest discover -s skills/personal/init-agents/scripts -v` and `python3 -m unittest discover -s skills/personal/kickoff/scripts -v`.
- [ ] **Step 4: Verify.**

Run: `./scripts/check-manifest.sh && ./scripts/check-shared-blocks.sh && ./scripts/check-version-bump.sh; python3 -m unittest discover -s skills/personal/init-agents/scripts && python3 -m unittest discover -s skills/personal/kickoff/scripts`
Expected: no `FAIL:` line, both suites OK. If `check-version-bump.sh` needs arguments or a base ref, run it the way `validate.yml` does; it must not ask for a bump.

- [ ] **Step 5: Commit**

```bash
git add docs/usage.md skills/personal/README.md .github/workflows/validate.yml && git commit -m "docs: add kickoff to the usage guide and run the template tests in CI"
```

### Task 8: Dry runs in scratch repos

**Files:** none in the repo. Scratch repos go under the session scratchpad directory, never in `~/Git`.

Each run uses a fresh non-interactive session so the skill text is what is tested: `claude --plugin-dir /Users/toth/Git/personal/claude-skills-kickoff -p "<prompt>"` after `./scripts/link-skills.sh` is confirmed to link `kickoff` and `init-agents` from this worktree (if the links point at the main checkout, compose by hand from this worktree's files instead and say so in the report).

- [ ] **Step 1: Compose with no module.** In an empty `git init` repo, follow `init-agents` with no module picked. Expected: `AGENTS.md` has the seven base headings, no `<!--` marker left, a complete plan-first workflow.
- [ ] **Step 2: Compose with `adr-workflow` + `openspec-workflow` + `issue-first`.** Expected: sections in module order, `docs/adrs/` and `docs/diagrams/` created with five files, `{{DATE}}` and `{{OWNER_REPO}}` filled or a clear placeholder.
- [ ] **Step 3: Refresh an old `AGENTS.md`.** Compose one from `git show origin/main:skills/personal/init-agents/assets/AGENTS.base.md`, then refresh it. Expected: `openspec-workflow` and `issue-first` pre-selected; diff the old and new files and confirm no rule is lost.
- [ ] **Step 4: Kickoff through stage 3, then rerun.** Give a three-line project description as the interview answers. Expected: `docs/charter.md` with eight sections, `.github/CODEOWNERS` matching Owners (or the stated skip), `AGENTS.md` with `**Process level:**`; the rerun reports stages 1 to 3 done, resumes at stage 4, changes no file (`git status` clean).
- [ ] **Step 5: Fix what the runs show.** Each fix is its own commit on this branch with its unit test updated first when the fix changes a pinned phrase.
- [ ] **Step 6: Report** the four outcomes with the commands run, and stop. Do not push or open a PR.
