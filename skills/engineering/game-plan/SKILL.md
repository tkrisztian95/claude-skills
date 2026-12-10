---
name: game-plan
description: >-
  Break an end goal or a big task into small steps that each ship to main on
  their own, keep main releasable, and can be worked through one at a time.
  Starts from the target (a design, a screenshot, a spec, "feature A"), finds
  the tickets that already cover parts of it and checks them against the code,
  splits the problem on what gates each part (a sign-off, another team, a host
  fix, nothing), sweeps the neighbours that could break, and orders the steps so
  the ungated ones ship first, each behind the flag pattern the repo already
  uses. Raises the sharp questions itself (was this asked for before, is
  "done" really done, what about the neighbours) and asks the decisions (gate,
  rollout, scope, which gaps to file, which release) in question dialogs.
  Adds a side track for gaps outside the goal, a failure plan per step,
  numbered decisions, ticket drafts with relations (created only on an explicit
  yes), a lane map of the path and one handoff per ticket. Writes a plan file
  that `focus` imports to track the execution. Plans only; changes nothing
  until approved. Use for "break this down", "how do we get there
  incrementally", "what to build when", "organize these tickets", "plan the
  path to ship X", "slice this feature", "we can't do this yet, what first",
  or a design screenshot with a question about how to get there.
argument-hint: "<goal, ticket key or design reference>"
---

# Game plan

A big goal ships as a row of small steps. Each step stands on its own: it
merges to main, main stays releasable, and the next step builds on it. This
skill finds the steps, puts them in order and writes them down so they can be
worked through one session at a time.

## Rules

- **Plan first.** Stages 0 to 6 read and propose; they create, change and post
  nothing. Writes to a tracker, an artifact or a file the user shares happen
  only in stages 7 and 8, after an explicit yes that names the action.
- **Every step leaves main releasable.** A step is additive, or hidden behind a
  switch that is off in production. A step that cannot ship alone is not a
  step: merge it with its neighbour or split it again.
- **Use the gate the repo already has.** Find the existing feature-switch
  pattern (a constant off in production, a URL or query parameter for dev
  builds, a dev-environment toggle, a remote flag service) and reuse it. Do not
  invent a config flag, a new flag service or an API change when the existing
  pattern does the job. If there is none, propose the smallest one and ask.
- **Check before you trust.** Ticket text, memory and old notes go stale. Read
  the code on the default branch, the merged PRs and any spec or design doc
  before you say a part is done, missing or blocked. Cite `path:line` and the
  commit you read.
- **Out of scope goes on the side track.** A gap you find that the goal does
  not need becomes a separate ticket, related to the goal, never folded into a
  step. Fold it in only when a step cannot work without it, and say so.
- **One ticket per session.** The plan is its own piece of work. Each step is
  built in a fresh session from its handoff.

## Two ways in

- **Fresh session:** `/game-plan <goal>`. Run every stage.
- **Goal already in context:** list in one short block what this session has
  already established (tickets found, code read, decisions made) and reuse
  it. Still re-check ticket and PR states in stage 1, because they change
  while you work.

## Driving questions

A good plan comes from a few sharp questions asked at the right stage. Ask
them yourself; do not wait for the user to think of them. There are two kinds.

**Probes: you answer them from the code and the tracker,** and show the
answer with its evidence. Ask the user only when the evidence runs out.

| Stage | Probe | What a good answer shows |
|---|---|---|
| 1 | Was this asked for before? | An earlier ticket, its follow-ups and notes, found in every project, not only the current one |
| 1 | Is "done" really done? | Each Done or In Review ticket checked against its spec or design doc: a part the spec calls a placeholder or a stand-in is not done |
| 1 | Which PR actually ships which ticket? | Read from each PR's diff and paths, not its title. A PR that names one ticket can carry another's scope |
| 2 | What can ship with nobody's sign-off? | The ungated parts, named, so they go first |
| 3 | What about the neighbours? | Hosts, plugins, lookups, stored data, other services: what each does with the change, and how loudly it fails |
| 3 | What identifies "the same thing" across sessions or hosts? | The key the feature stores or matches on (document id, user, tenant), and where it is empty, unstable or shared |

**Decisions: the user answers them.** Ask them in a question dialog when the
tool is available (up to four per dialog, your recommendation first and
marked "(Recommended)", one line on what each option costs), else as a
numbered list with your default. Ask each at its stage, not all up front,
and only the ones the plan needs.

| Stage | Decision | Typical options |
|---|---|---|
| 0 | What is the end state, in one sentence? | Only when the goal is vague |
| 4 | How is each step gated? | The switch pattern the repo already has (name it, `path:line`) · a new one, only if none fits |
| 4 | How does it roll out? | One switch for everyone, with a hard skip for unsafe neighbours · an allowlist per host, tenant or platform |
| 4 | Which variants are in scope? | All modes, platforms or review types · only the one in the reference design |
| 5 | Which side-track gaps get a ticket? | Multi-select, one option per gap; an unpicked gap is recorded as "not needed" |
| 7 | Which project or release does each new ticket go in? | The goal's release · the backlog project where its related tickets live |
| 8 | Show the path as a map? | A private artifact · a local HTML file · no map |

An answer can change the path. Redo the stage it affects before you go on,
and say what changed.

## Stage 0. Target

One line for the goal, the reference it comes from (design, screenshot, spec,
ticket) and the limits already known ("the app does not keep state across a
reload"). If the goal is vague, ask one question to pin the end state, then go
on.

## Stage 1. Inventory

Find what exists before you propose anything new:

- Tracker search for the goal's terms, its known ticket keys, their follow-ups
  and related tickets, in every project, not only the current one. Use the
  tracker skill the user has (`linear`, `jira`, `gh issue`); read
  `.claude/linear.md` or `.claude/jira.md` for team and project when present.
- For each ticket: status, assignee, project, relations. Then check it against
  the code, the PRs and the spec. Flag drift (a merged PR on a Backlog ticket,
  a Done ticket whose spec calls the shipped part a placeholder, a stale
  blocker) in a table. Do not fix drift here; list it for stage 7.

## Stage 2. Parts

Split the goal into parts and put them in a table:

| Part | What the user gets | Ticket | Gated by |
|---|---|---|---|

The **Gated by** column is the key split. Typical gates: a sign-off (security,
legal, product), another team's work, a fix in a host, plugin or dependency, a
data migration, nothing. Parts gated by nothing ship first. Name the split in
one sentence ("the timestamp needs no sign-off; the stored findings do").

## Stage 3. Neighbours

List what the change touches outside its own code: consumers, hosts and
plugins, other services, stored data, SDKs, jobs. For each:

| Neighbour | What happens to it | How loudly it fails | Safe? |
|---|---|---|---|

A quiet, unsafe failure (wrong data, wrong target, no error) is the worst row.
It needs either a guard in a step or a side-track ticket. Read the neighbour's
code when you can and say when you could not.

## Stage 4. Path

Order the steps. For each step give:

- **What ships**: what a user or a developer gets after it merges.
- **Gate**: the switch it hides behind (stage rule above), or "additive".
- **Seam**: what it leaves for the next step (one reader function, an
  interface, a stored schema version) so the next step swaps one part instead
  of rewriting.
- **Blocked by**: the step or the external gate before it.

Put each external gate (a sign-off, another team) on the path as its own
point, before the step it holds back. Show the path in one line:
`step 1 → step 2 → step 3 → [sign-off] → step 4`.

Then ask the stage 4 decisions from "Driving questions" (gate, rollout,
variants) and any others this path depends on. Wait for the answers. They can
change the path; redo stage 4 if they do.

## Stage 5. Side track

Gaps from stages 1 and 3 that the goal does not need: one line each with why
it matters later and which step it would unblock. Ask which to file as one
multi-select question; an unpicked gap is recorded as "not needed".

## Stage 6. Failure

Assume each step will fail somewhere. Per step:

- How a failure would be noticed: logs, metrics, errors, analytics events,
  dashboards. "Silent" is an answer, and it needs a fix (a warning log, an
  outcome event).
- Which alert exists, or which must be created.
- The first move if it breaks: turn the switch off, revert, roll back data.

A step with no runtime surface says `n/a` and why.

## Stage 7. Tickets

Draft every new ticket and every change to an existing one:

- Title, team, project, labels, status.
- Body: **What**, **Why**, **Acceptance criteria**, then a collapsible agent
  notes section with `path:line` references, the commit they were read at,
  the gate to reuse and the seam to leave.
- Relations: blocked by, related to. Stale relations to remove.
- Drift fixes from stage 1 (status moves, missing PR links).

Show the drafts. For more than three writes, show one line per write (target,
first words) and wait for a "post". Create only after an explicit yes that
names the action. Create blockers first, so their keys exist for the
relations. Report each write from the tracker's response, not from the draft.

Ticket bodies follow these rules:

- In GitHub issues and PRs, `#N` links to issue N. Write "option 2", `\#2` or
  `` `#2` `` when you do not mean a reference.
- A comment posted under the user's account says it was written by Claude
  Code.

## Stage 8. Plan file, map and handoffs

1. **Plan file.** Write the path to
   `~/.claude/game-plan/<slug>/plan.json` in the format in
   [references/plan-format.md](references/plan-format.md), with the ticket
   keys from stage 7. This file is the source of truth for the path. Edit it
   on a replan.
2. **Map.** Offer a page that shows the plan: one lane per project, the
   tickets in it, solid arrows for "blocks", dashed for "related", the path in
   one line, the gates, and the side track. If the Artifact tool is
   available, build it as an artifact (private by default) after a yes to
   publish. Otherwise write a local HTML file. Put its URL in the plan file as
   `map_url`.
3. **Tracking.** If the `focus` skill is installed, offer to track the plan
   on a topic board: `/focus new <name>` (or the current topic), then
   `focus.py import-plan <slug> ~/.claude/game-plan/<slug>/plan.json`.
   The board then shows only the next unblocked step as "needs you", the
   gates as "waiting", and PRs as they land. Without `focus`, the plan file
   and the map are the record.
4. **Handoffs.** For the first step (and others on request) write
   `~/.claude/game-plan/<slug>/handoff-<ticket>.md`: the ticket and its
   criteria, the code to read (`path:line` at a commit), what must not
   regress, the gate and seam, and the failure plan. The user starts the step
   in a fresh session, in a worktree, from that file.

## Replan

When a step ships, a decision changes, or a gate opens or closes: re-read the
plan file, redo stages 1 and 4 for the steps not yet done, update the plan
file and the map, and import it again into `focus`. Items keep their status;
steps dropped from the plan are marked `moved`.

## Output shape

Keep the chat answer to the tables and the path line. Put long ticket bodies
in collapsible sections or the drafts block. End every stage that needs the
user with the decision or yes/no question on its own line.
