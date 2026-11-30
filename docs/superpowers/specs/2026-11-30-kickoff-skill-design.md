# Design: `kickoff` skill and project playbook

Date: 2026-11-30. Status: draft, waiting for approval.

## Intent and why

The KNIME take-home (`knime-string-transformer`) was started and run with a
process that worked: decisions written down and accepted before code, two
tracks for architecture and features, and small draft PRs merged only by the
user. That process lives only in that project's `CLAUDE.md` and docs. This
change makes it reusable, so the next project starts the same way with one
command, and the reasons behind the process are written down once.

Two deliverables:

1. A **playbook**: the written description of how a project starts and runs.
2. A **scaffolding skill**, `/kickoff`, that drives the first hours of a new
   project through the playbook, stopping at each gate.

## Goals

- `/kickoff` in an empty or near-empty repo takes it from a project charter
  to a first vertical slice, in a fixed order, with the user accepting each decision.
- The ADR track (propose, resolve open questions, accept, update diagrams) is
  available to any repo through `init-agents`, without running a kickoff.
- The playbook explains why each part of the process exists and what to scale
  down on a smaller or lower-risk project.

## Non-goals

- Choosing a stack or generating application code from templates. The stack
  comes out of the foundation ADRs; the scaffold is whatever those ADRs say.
- Shipping in the plugin. Both skills stay in `skills/personal/` for now.
- Carrying over KNIME-specific rules: the `unit:` / `area:` label table,
  release units and `release/<unit>-X.Y.Z` branches, contract-file
  regeneration commands, the submission zip.
- Installing tools (`openspec`, `gh`, MCP servers).

## Anti-goals

- A kickoff that writes code before an ADR is accepted.
- A kickoff that accepts its own ADRs, or runs several gates in one go.
- A second copy of the workflow rules that drifts from `init-agents`.

## Constraints

- Repo rules in `CLAUDE.md`: a skill is self-contained (no pointer to a
  personal `~/.claude/CLAUDE.md`), every skill is named in `docs/usage.md`,
  personal skills are not listed in the top-level `README.md` or
  `.claude-plugin/plugin.json`. `scripts/check-manifest.sh` must pass.
- `SKILL.md` frontmatter: `name` equals the folder name; description plus
  `when_to_use` fits 1536 characters.
- No version bump: nothing under `skills/engineering/`, `skills/productivity/`,
  `hooks/` or `.claude-plugin/` changes.
- `init-agents` keeps `AGENTS.md` as the single source of truth with a thin
  `CLAUDE.md`. The KNIME project put everything in `CLAUDE.md`; new projects
  follow `init-agents`.

## Approaches

- **A. Grow `init-agents` only.** Add an ADR module and template files; the
  playbook is a doc. One skill to maintain, but `init-agents` only writes
  guidance files, so nothing would drive the kickoff order.
- **B. New skill plus an ADR module in `init-agents`.** The new skill drives
  the kickoff with gates and calls `init-agents` for guidance files. Two
  skills to keep in step, but each has one job. **Picked by the user.**
- **C. One new skill that also writes `AGENTS.md`.** Dropped: it duplicates
  `init-agents`.

The user also decided the name: the kickoff command is not called
`init-agents`. The new skill is `kickoff` (my call for the exact word).

## What gets built

### 1. `skills/personal/kickoff/`

```
kickoff/
  SKILL.md
  references/playbook.md
  assets/
    charter.md                # project charter template (see below)
    pull_request_template.md  # Summary, Changes, Screenshot, Test plan
```

The ADR and diagram files are not here: `init-agents` owns them (section 3),
so there is one copy.

`SKILL.md` describes stages. Each stage ends at a gate: the skill summarises
what it did, says what comes next, and waits. It never runs two gates in one
turn.

| Stage | What happens | Gate |
| --- | --- | --- |
| 0. Detect | Read the repo: commits, `docs/task.md`, `docs/charter.md`, `docs/adrs/`, `AGENTS.md`, `openspec/`, source folders, CI. Report which stages are done and resume at the first open one. | none |
| 1. Brief (optional) | When an outside brief exists (a take-home task, a client spec), save it as `docs/task.md`, verbatim, never edited afterwards. With no brief, skip. | user confirms the transcript |
| 2. Charter | Write `docs/charter.md` from the brief and an interview, one question at a time. Generate `.github/CODEOWNERS` from its Owners section. Add a `README.md` stub and the PR template. | user approves the charter, then first commit |
| 3. Guidance | Invoke `init-agents` with `adr-workflow` pre-selected. It writes `AGENTS.md`, the thin `CLAUDE.md`, and the `docs/adrs/` and `docs/diagrams/` skeleton with ADR-0001 as Accepted. | modules picked by the user |
| 4. Foundation ADRs | Read the charter and propose a list of the decisions that must exist before code (for example: runtime and framework, build and module layout, core domain contract, error model, external API, UI approach). The user edits the list. Then one ADR at a time through the ADR workflow. Each ADR's Context links the charter. | user accepts each ADR |
| 5. Scaffold | Starter projects that match the accepted ADRs, nothing more. Then CI that builds and verifies them. | user reviews |
| 6. First vertical slice | One thin end-to-end path through every layer the ADRs define. First branch and draft PR. | user reviews the PR |
| 7. Feature track | Offer OpenSpec for behaviour changes: an ADR recording the choice, `openspec init`, project constraints from accepted ADRs in `openspec/config.yaml`, then rerun `init-agents` to add the `openspec-workflow` module. Skipped on the light process level. | user accepts the ADR |
| 8. Hand over | State that kickoff is done and that work now follows the router in `AGENTS.md`. | none |

**The charter** (`docs/charter.md`) pins down the project before any
architecture decision. Requested by the user. Sections (my call for the exact
list):

- Purpose: what this is and who it is for, in a few sentences.
- Goals, non-goals, and success criteria.
- Constraints: deadline, budget, platform, compliance, anything fixed.
- Owners: who decides, who reviews, per area when there is more than one.
  `.github/CODEOWNERS` is generated from this and regenerated when it changes.
- Process level: full or light (see below).
- Source: a link to `docs/task.md` when a brief exists.

The charter is a living document. It changes on its own `docs/<slug>` branch,
never as a side effect of other work. An ADR that conflicts with the charter
stops until the charter is changed or the ADR is.

Rules the skill states inline:

- No code for an architectural change without an accepted ADR. Stage 5 and 6
  stop and go back to stage 4 when they need a decision that has no ADR.
- Never self-accept an ADR. An ADR with open questions is not accepted; list
  the questions with options and a recommendation and ask.
- Flag claims that come from outside the brief so the user can verify them.
- Verify `git config user.email` before the first commit and report it.
- Never push, never merge, without the user naming that action.

**Process level** (asked once in stage 2, recorded in the charter and as a
label line in `AGENTS.md`; it changes which modules are picked, not the text
of any module):

- *Full*: ADRs for every architectural decision, OpenSpec for every feature.
- *Light*: ADRs for cross-cutting decisions only; no `openspec-workflow`
  module; stage 7 is skipped. Features still get a plan approved before any
  change (the base rule in section 3).

**Git during kickoff** (my call, matches the KNIME history; not yet
confirmed by the user): stages 2 to 5 commit straight to `main`, one commit
per step (charter, guidance, each ADR proposal, each acceptance, scaffold,
CI). Nothing is pushed without the user naming it. From stage 6 on, one kind
of work per branch (`docs/adr-NNNN-<slug>`, `feat/<name>`, `docs/<slug>`),
with draft PRs when a GitHub remote exists and local branches when it does
not. On a repo that already has branch protection or other contributors,
kickoff uses branches from stage 2 and says so.

**Dependency on `init-agents`:** if it is not installed, stage 3 stops and
says so. The skill does not carry a second copy of the guidance templates.

### 2. `references/playbook.md`

Written for a human reader, in plain prose with one diagram. Sections:

1. Starting a project: the stage order above, why the charter comes before
   the ADRs, and why code comes last.
2. The two tracks and the router: architectural decision goes to an ADR,
   behaviour change within accepted ADRs goes to a spec, or to an approved
   plan when the project does not use OpenSpec. Nothing changes unplanned.
3. The ADR rules: open questions before acceptance, accepted bodies are
   never rewritten, amend or supersede through the status line, diagrams
   updated in the accepting commit.
4. Git and PRs: small commits, one kind of work per branch, draft PRs,
   stacked PRs allowed, screenshots as proof, merge only on instruction.
5. Working with an AI: the process is the control. Record decisions that
   override the AI's recommendation. Review code in the PR diff.
6. When the process fails, it becomes a rule: each failure turns into a line
   in `AGENTS.md`, on its own branch.
7. What to scale down, and what to keep (the review gate).

Source material: `CLAUDE.md`, `docs/why-this-much-process.md`,
`docs/ai-usage.md` and `docs/diagrams/workflow.md` in the KNIME project,
generalised, with no KNIME names or paths.

### 3. Changes to `skills/personal/init-agents/`

- **New module `assets/modules/adr-workflow.md`**: the "which workflow?"
  router, the ADR steps (propose, resolve open questions, accept, update
  diagrams, implement), the branch and commit names for ADR work, and the
  rule that a spec proposal lists the ADRs it relies on. Pre-selected when
  `docs/adrs/` exists. Placed first in the module order.
- **ADR files owned here** (my call): `assets/adr/template.md`,
  `assets/adr/README.md`, `assets/adr/0001-record-architecture-decisions.md`,
  `assets/diagrams/README.md`, `assets/diagrams/workflow.md`. When
  `adr-workflow` is picked and `docs/adrs/` is missing, `init-agents` asks,
  then creates them. It never overwrites an existing file. This widens
  `init-agents` beyond `AGENTS.md` / `CLAUDE.md`; its notes say so.
- **New module `assets/modules/openspec-workflow.md`** (user decision): the
  "Orient before acting" OpenSpec bullets, the propose / apply / archive
  workflow, the "OpenSpec lifecycle" section, and the rule that the branch
  slug matches the change folder all move out of the base into this module.
  Pre-selected when `openspec/` exists.
- **New module `assets/modules/issue-first.md`**: the GitHub-issue step
  (capture idea, file issue, `Tracks #N`, `Closes #N`) moves out of the base.
  Pre-selected when the repo has a GitHub remote. The KNIME project ran
  without it.
- **New module `assets/modules/ai-usage-record.md`** (my call for the
  ownership): keep `docs/ai-usage.md` current when a decision overrides the
  AI's recommendation; move `/export` session logs into a gitignored
  `ai-logs/` before each commit. Opt-in, never pre-selected. When picked,
  `init-agents` creates `docs/ai-usage.md` from `assets/ai-usage.md` and adds
  the `ai-logs/` gitignore entry. The `SessionStart` hook that moves logs
  automatically is described as an optional snippet; nothing edits settings.
- **Base template `assets/AGENTS.base.md`** after the moves holds only what is
  true for every repo: orient (read the charter when one exists, then
  whatever the picked modules add), commit style, branches and identity, PR
  and review etiquette, release guardrail. Added: small commits, one per
  logical step; "when the workflow fails, propose a rule for this file on its
  own `docs/<slug>` branch"; and a `Process level` label line (omitted when
  `init-agents` runs without kickoff and no charter exists).
- **Plan before changes, in the base** (user decision): every non-trivial
  change starts with a plan the user approves before any code, file or
  branch. The plan says what changes, where, in what order, and how a
  failure would be noticed. Typo-level fixes may skip it. The base states
  this rule itself, so it holds with no module picked. When
  `openspec-workflow` is picked, the OpenSpec proposal is that plan and the
  module says so; without it, the plan is given in chat (or the issue, when
  `issue-first` is picked) and approved there.
- With neither `adr-workflow` nor `openspec-workflow` picked, the base still
  reads as a complete, smaller workflow: plan, approval, branch, small
  commits, draft PR, user merges.
- `SKILL.md`: list the new modules, their detection signals and their order
  (`adr-workflow`, `openspec-workflow`, `issue-first`, then the existing
  ones, `ai-usage-record` last).
- **Existing repos:** a refresh of an `AGENTS.md` written from the old base
  pre-selects `openspec-workflow` and `issue-first` when their content is
  already there, so a refresh does not drop rules.

### 4. Repo docs

- `docs/usage.md`: `kickoff` in the entry-point diagram ("new project") and
  the cheat sheet, marked personal, not shipped. Link to the playbook.
- `skills/personal/README.md`: add `kickoff`.

## Left to the builder

- Exact wording of `SKILL.md`, the modules and the playbook.
- The description text and trigger phrases for `kickoff` (for example "start
  a new project", "kick off", "set up a new repo the way I work").
- How stage 0 detects each stage, as long as a rerun never redoes a finished
  stage or overwrites a hand-edited file without asking.

## Verification

- `scripts/check-manifest.sh` passes.
- Dry run in a scratch repo: `/kickoff` with no brief, through the charter
  and stage 3, then a rerun to confirm it resumes at stage 4 and overwrites
  nothing. Check `.github/CODEOWNERS` matches the charter's Owners.
- Compose `AGENTS.md` with no module picked and read it: the plan-first rule
  is there and the workflow is complete.
- Refresh an `AGENTS.md` composed from the old base and diff it: no rule is
  lost.
- `/init-agents` in a scratch repo with a GitHub remote and with none, to
  confirm `issue-first` is pre-selected only in the first case, and that the
  composed `AGENTS.md` reads correctly with and without `adr-workflow`.

## Noticing a failure

No runtime surface: these are instruction files loaded by Claude Code. A
broken manifest or a skill missing from `docs/usage.md` fails
`scripts/check-manifest.sh` in CI. A skill that behaves wrongly shows up only
in use; the first move is to fix the wording on a branch and rerun the dry
run above. No alerts apply.
