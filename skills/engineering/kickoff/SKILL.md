---
name: kickoff
description: >-
  Start a new project (never a ticket or issue: that is `pickup`) the same way
  every time, one approved step at a time: write a one-page project charter
  (purpose, goals, non-goals, success criteria, constraints, owners) and
  CODEOWNERS, set up agent guidance
  (AGENTS.md via init-agents, with the ADR workflow), propose the foundation
  architecture decisions as ADRs and get each accepted, then scaffold the
  starter projects and CI, build the first vertical slice, and optionally adopt
  OpenSpec for features. No code before an accepted ADR; never accepts its own
  ADRs; stops at every gate; reruns resume where the repo left off. Use when
  the user says "start a new project", "kick off a project", "new repo",
  "bootstrap this project", "set up this project the way I work", "I have a
  take-home / brief, let's start", "write a project charter", or "/kickoff".
  For agent guidance alone on an existing repo use `init-agents`.
---

# /kickoff — start a project in order

**A ticket is not a project.** When the request names a ticket or issue to
build in an existing project ("kick off ABC-123"), stop here and use the
`pickup` skill instead.

Take a new or near-empty repo from an idea to a first working slice, in a fixed
order, with the user deciding at every step. The order is the point: the
project's purpose is written down before any architecture decision, and every
architecture decision is accepted before the code that depends on it.

The reasons behind each step, and what to scale down on a small project, are in
[`references/playbook.md`](references/playbook.md). Read it when the user asks
why, or wants to change the process.

This skill uses `init-agents` for `AGENTS.md` and the ADR templates. It does
not carry a second copy of them.

## Guardrails

These hold in every stage, in auto and bypass permission modes too.

- **Stop at every gate: one gate per turn.** Each stage ends with a gate.
  Summarise what you did, say what comes next, and stop. Never run two gates in
  one turn, and never treat "looks good" about one stage as approval of the
  next.
- **No code before a decision.** Do not write code for an architectural change
  that has no accepted ADR. If stage 5 or 6 needs a decision that has no ADR,
  go back to stage 4 for that one decision.
- **Never self-accept an ADR.** Only the user accepts. An ADR that still has
  open questions is not accepted: list the questions with options and a
  recommendation, and ask.
- **Flag what you brought in.** When a claim comes from outside the charter or
  the brief (a library's behaviour, a version, a best practice), say so, so the
  user can verify it.
- **Check the git identity first.** Before the first commit, run
  `git config user.email`, report it, and stop if the user says it is wrong.
- **Never push, open a PR or merge unless the user names that action.**
- **Files already there win.** This skill must never overwrite an existing file
  without asking. A rerun changes nothing in a finished stage.

## Git during kickoff

- **Stages 2 to 5 commit straight to `main`**, one commit per step: the
  charter, the guidance, each ADR proposal, each acceptance, the scaffold, the
  CI workflow. Nothing is pushed until the user says so. Say this to the user
  at the stage 2 gate and get a yes. For these stages it overrides the branch
  rule in `AGENTS.md` (the ADR workflow there names this exception); the
  commit subjects stay the same.
- **From stage 6 on, one kind of work per branch**, each with a draft PR when a
  GitHub remote exists and a local branch when it does not.
- **Exception:** when the repo already has other contributors or a protected
  `main`, use a branch from stage 2 on, and say so.

## Stage 0. Detect

Read `docs/kickoff.md` and report each stage as done, skipped, declined or
open, then resume at the first open one. Never redo a stage that is not open.

- **Inside an open stage, resume at its first unfinished step.** Read what the
  stage already produced (the Foundation decisions list in `docs/kickoff.md`,
  the ADRs in `docs/adrs/` and their status, files on disk) and continue from
  there. Never restart a stage from its first step when part of it is done.
- **Check open branches and pull requests** (`git branch -a`, and
  `gh pr list` when there is a remote) before calling stage 6 or 7 open. Work
  for a stage may sit on an unmerged branch; if so, say which, and continue
  there instead of starting it again.

`docs/kickoff.md` is the record of the kickoff. It is created in stage 2 from
`assets/kickoff.md`. A stage's row is set when its gate is passed, in the same
commit as the stage's last file. It holds what the repo cannot show on its
own: the agreed list of foundation decisions, that the user called that list
complete, that a stage was skipped, that an offer was declined.

| State | Meaning |
| --- | --- |
| done | the gate was passed; the row names the commit subject, the ADRs or the PR |
| skipped | the stage does not apply (no outside brief; feature track on `light`) |
| declined | the user said no (no ADR track; no OpenSpec); do not offer it again |
| open | not finished |

When `docs/kickoff.md` is missing, the repo has not been kicked off with this
skill, or stopped before the charter. Use these signals to propose a state for
each stage, show them, and ask the user to confirm before writing the file:

| Stage | Looks done when |
| --- | --- |
| 1. Brief | `docs/task.md` exists |
| 2. Charter | `docs/charter.md` exists with no empty section |
| 3. Guidance | `AGENTS.md` has a `## ADR workflow` section and `docs/adrs/README.md` exists (or the user declined the ADR track). An `AGENTS.md` without that section leaves stage 3 open: run stage 3, which refreshes it |
| 4. Foundation ADRs | `docs/adrs/` holds an `Accepted` ADR after 0001 and none is `Proposed` |
| 5. Scaffold | a build file for the chosen stack (such as `package.json`, `pyproject.toml`, `pom.xml`, `go.mod`) and a CI workflow exist |
| 6. First vertical slice | tests exercise a path through the layers the ADRs name; ask when unsure |
| 7. Feature track | `openspec/` exists |

When the repo is not new (many commits, existing source code), say that kickoff
is for starting a project, name the stages that already look done, and ask
whether to continue from the first open one.

## Stage 1. Brief

Only when the project starts from an outside brief (a take-home task, a client
specification, a ticket).

- Save it as `docs/task.md`, verbatim. A PDF or pasted text is transcribed, not
  summarised. Never edit this file afterwards.
- With no outside brief, skip this stage and say so. The row in
  `docs/kickoff.md` (written in stage 2) reads `skipped`.

**Gate:** the user confirms the transcript is complete and correct.

## Stage 2. Charter

Pin down the project before any architecture decision.

1. Interview the user, one question at a time, for what the brief does not
   answer: purpose, goals, non-goals, success criteria, constraints, owners.
   Ask about the consequence of an answer when it has one ("the deadline is in
   three days: does that rule out the second service?").
2. Ask the process level once: `full` (an ADR for every architectural decision,
   a written spec for every feature) or `light` (ADRs for cross-cutting
   decisions only, features get an approved plan and no spec). Recommend
   `light` for a small or solo project and `full` when the decisions
   themselves will be reviewed.
3. Write `docs/charter.md` from `assets/charter.md`, with every section filled
   and no template comment left. Only what the user said goes in as theirs;
   mark anything you filled in as a proposal.
4. Generate `.github/CODEOWNERS` from the Owners table, one line per row. When
   the only owner is the user on their own personal repo, the table has one
   row (`*`, their handle, decides and reviews: the same person); skip the
   CODEOWNERS file and say so.
5. Add a `README.md` stub (name, the charter's purpose, a link to the charter)
   when there is none, and `.github/pull_request_template.md` from
   `assets/pull_request_template.md`.
6. Write `docs/kickoff.md` from `assets/kickoff.md`. Set the rows for stages 1
   and 2 only after the user approves the charter.

**Gate:** the user approves the charter, and agrees to the git rule above.
Then make one commit holding every file stages 1 and 2 created (the brief
included):
`docs: add project charter`. This is the first commit when the repo is empty.

## Stage 3. Guidance

Invoke the `init-agents` skill with `adr-workflow` pre-selected and the process
level from the charter. It writes `AGENTS.md`, the thin `CLAUDE.md`, and the
`docs/adrs/` and `docs/diagrams/` files with ADR-0001 as Accepted.

- If `init-agents` is not installed, stop and say so. Do not write the guidance
  by hand.
- If the installed `init-agents` is an older copy with no
  `assets/modules/adr-workflow.md`, stop and say that it must be updated
  first. Without that module there is no ADR skeleton and stage 4 cannot run.
- If the user deselects `adr-workflow`, say that stage 4 needs it and ask
  whether to continue without decision records. If so, record stage 3 as done
  with the note "no ADR track"; stage 4 becomes a list of decisions in the
  plan for stage 5 and its row reads `declined`.

**Gate:** the user picks the modules and reviews `AGENTS.md`. Then commit:
`docs: add agent guidance and ADR skeleton`.

## Stage 4. Foundation ADRs

Decide the architecture before any code.

1. Read the charter and propose the list of decisions that must exist before
   code can start. Typical candidates, to keep only when they apply: runtime
   and framework, build tool and module layout, the core domain contract, the
   error model, the external API, the UI approach, how it is tested. One line
   each, with why it must be decided now. Name the decisions that can wait.
2. The user edits the list. Write the agreed list into the Foundation
   decisions section of `docs/kickoff.md`, one line per decision, and commit
   it (`docs: record foundation decisions`). As each ADR is accepted, add its
   number to its line. On a rerun this list is the plan for the stage: do not
   propose a new one, and continue with the first decision that has no
   accepted ADR.
3. Take one decision per turn through the ADR workflow in `AGENTS.md`: propose
   with open questions, resolve them with the user, accept, update the
   diagrams. Each ADR's Context links the charter.
4. When the list is done, ask whether anything else must be decided before
   code.

On the `light` level the list holds cross-cutting decisions only.

**Gate:** the user accepts each ADR, and says the list is complete. Only then
set the stage 4 row to `done`, naming the accepted ADRs.

## Stage 5. Scaffold

- Give the plan first (which projects, which build tool and versions, which CI
  jobs, what is left out) in an approval dialog, and wait for approval, as
  `AGENTS.md` requires. The
  scaffold goes to `main`, so this is the user's chance to object before
  anything is committed.
- Create the starter projects the accepted ADRs describe, and nothing more: no
  feature code, no structure the ADRs do not name.
- Add a CI workflow that builds and verifies each of them.
- Update `README.md` with how to build and run, and the diagrams where the
  scaffold differs from a placeholder.
- Commit the scaffold and the CI workflow separately.

**Gate:** the user reviews the scaffold and confirms it builds.

## Stage 6. First vertical slice

One thin path through every layer the ADRs define, end to end, with tests. It
proves the decisions fit together before features pile on.

- Give the plan first (what the slice does, which layers it touches, what is
  left out) in an approval dialog, and wait for approval, as `AGENTS.md`
  requires.
- This is the first work on its own branch. When it is ready, ask the user to
  name the push and the draft PR; do neither before they do.
- If the slice shows an ADR is wrong, stop and propose a new or amended ADR.

**Gate:** the user reviews the PR. Merging is theirs.

## Stage 7. Feature track

Skip this stage on the `light` level: features follow the plan-first rule in
`AGENTS.md`. Its row reads `skipped`, set when the stage is reached, not
before. If the user says no to OpenSpec on the `full` level, the row reads
`declined` and a rerun does not offer it again.

On the `full` level, offer OpenSpec for behaviour changes:

1. Propose an ADR recording the choice (specs describe what the system does,
   ADRs why it is built this way). If `docs/adrs/` shows that ADR is already
   accepted, do not propose it again; continue with step 2.
2. After acceptance, check for the `openspec` CLI. If it is missing, give the
   install command (`npm install -g @fission-ai/openspec`) and stop; do not
   install it yourself.
3. Run `openspec init`, then put the constraints from the accepted ADRs into
   `openspec/config.yaml` (context, and per-artifact rules such as "the
   proposal lists the ADRs it relies on").
4. Invoke `init-agents` again to add the `openspec-workflow` module. It
   recommends OpenSpecUI and, on a yes, starts it so the user can review the
   specs in a browser.

**Gate:** the user accepts the ADR.

## Stage 8. Hand over

Say that kickoff is done. From here, work follows the router in `AGENTS.md`:
an architectural decision goes through an ADR, everything else starts with an
approved plan or spec. List what exists (charter, accepted ADRs, scaffold,
first slice) and what was deliberately left for later.

## Notes

- The playbook, [`references/playbook.md`](references/playbook.md), is the
  human-readable description of this way of working.
- This skill does not choose a stack, install tools, or generate application
  code from templates. The stack comes out of stage 4.
- `scripts/test_kickoff.py` pins the stage order and the templates:
  `python3 -m unittest discover -s skills/engineering/kickoff/scripts`.
