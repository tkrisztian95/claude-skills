---
name: game-plan
description: >-
  Break an end goal or a big task into small steps that each ship to main on
  their own, keep main releasable, and can be worked through one at a time.
  Starts from the target (a design, a screenshot, a spec, "feature A"), checks
  the tickets that already cover parts of it against the code, splits the
  problem on what gates each part (a sign-off, another team, a host fix,
  nothing), sweeps the neighbours that could break, and orders the steps so the
  ungated ones ship first, behind the flag pattern the repo already uses.
  Guides you through lenses (history, gatekeeping, rollout, constraints,
  dependencies, data, size), answers what it can from the code and asks only
  the questions that change the work items. Adds a side track, a failure plan
  per step, ticket drafts with relations (created only on an explicit yes) and
  a lane map. Writes a plan file that `focus` imports, and asks whether to
  watch ticket, PR and gate statuses so the map stays up to date (a recurring
  `/game-plan watch <slug>` pass, in session or scheduled). Then asks how to
  start the work (background agents in worktrees, separate sessions, a mix, or
  one step at a time) and writes the handoffs, with the gates where each must
  stop. Plans only; changes nothing until approved. Use for "break this down",
  "how do we get there incrementally", "what to build when", "organize these
  tickets", "plan the path to ship X", "slice this feature", "we can't do this
  yet, what first", "keep the plan map up to date", or a design screenshot with
  a question about how to get there.
argument-hint: "<goal, ticket key or design reference> | watch <slug>"
---

# Game plan

A big goal ships as a row of small steps. Each step stands on its own: it
merges to main, main stays releasable, and the next step builds on it. This
skill finds the steps, puts them in order and writes them down so they can be
worked through one session at a time.

## Rules

- **Plan first.** Stages 0 to 6 read and propose; they create, change and post
  nothing. Writes to a tracker, an artifact or a file the user shares happen
  only in stages 7 to 9, after an explicit yes that names the action. A watch
  pass (see Watch) only reads the tracker; it writes the plan file and the map
  the user agreed to watch, and nothing else.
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
  built in a fresh session or agent from a handoff (stage 9), never from the
  planning session.
- **Name the planning session as the game plan.** Its name must stand out
  from the work sessions it hands off to:
  `<Project> - game plan <TICKET> <goal> (<plan status>)`, for example
  `shop-api - game plan ABC-300 checkout redesign (planning)`. The status is
  `planning`, then `plan published` once the map is out, `watching` while a
  watch pass runs, `done` when the plan ends. Suggest the line once per
  status change, at the end of a reply, as a `/rename` line the user can
  copy. If the `rename-suggest` skill is installed, build it with its
  `--kind plan` (and `apply` it when the user says yes); otherwise write the
  line by hand in that format.

## Two ways in

- **Fresh session:** `/game-plan <goal>`. Run every stage.
- **Goal already in context:** list in one short block what this session has
  already established (tickets found, code read, decisions made) and reuse
  it. Still re-check ticket and PR states in stage 1, because they change
  while you work.
- **Watch pass:** `/game-plan watch <slug>`. Skip the stages; run one pass of
  the Watch section on an existing plan.

## Lenses

A plan is only as good as the questions behind it. Look at the goal through
each lens and ask its questions yourself; do not wait for the user to think
of them. The full questions per lens, and what each answer does to the plan,
are in [references/lenses.md](references/lenses.md).

| Lens | The question with the biggest impact | Typical effect on the plan |
|---|---|---|
| History | Was this asked for before, and is what is marked done really done? | reuse a ticket, reopen one, fix drift |
| Gatekeeping | Who must say yes before a part ships (security, privacy, legal, product, design, another team), and must it come before the build or can it be the last step? | a gate on the path, or a final "sign off and turn on" step; ungated parts first |
| Rollout | Which switch does the repo already use, is it its own first step, and does it turn on for everyone or per platform, tenant or group? | a switch step first; a guard per step; per-target tickets to turn it on |
| Technical constraints | Which platforms behave differently, and does a shared contract (API, schema, SDK) change? | split per platform; the contract change as its own PR ahead of its consumers |
| Product constraints | Which variants are in scope, what is a must-have for which release, and can new UI be built first as a display-only component? | split per variant; look split from wiring; a cut line between release and backlog |
| Dependencies | What must exist first (another team, repo, service, design, data), and who owns it? | blocked-by relations; tickets in another team's tracker |
| Data | What is stored, keyed on what, kept how long, and cleared by what (sign-out, user switch, switch off)? | the storage step split from the step that reads it; cleanup rules; a migration ticket |
| Size | Does each step merge as one PR that one reviewer reads in one sitting? | split until each step has one gate, one repo, one visible result |

How to run them:

1. **Answer first, ask second.** Answer each question from the code, the
   tracker and the docs, with `path:line` or a ticket key. Ask the user only
   what the evidence cannot settle.
2. **Ask only what changes a work item.** Skip a lens that changes nothing
   for this goal, and say so in one line. Ask the open questions with the
   biggest effect first.
3. **Ask in a question dialog** when the tool is available: up to four
   questions per dialog, your recommendation first and marked
   "(Recommended)", one line on what each option does to the plan. Without
   the tool, ask a numbered list with your default for each.
4. **Show the effect.** After the answers, list what changed in the plan:
   steps split, gates added, relations added, steps reordered or cut, new
   tickets. Then redo the stage that the change affects.

Lenses are asked where they fit: history in stage 1, gatekeeping and
dependencies in stage 2, technical constraints and data in stage 3, rollout,
product constraints and size in stage 4.

## Stage 0. Target

One line for the goal, the reference it comes from (design, screenshot, spec,
ticket) and the limits already known ("the app does not keep state across a
reload"). If the goal is vague, ask one question to pin the end state, then go
on. If the session's name is not already a game plan name, end this reply
with the `(planning)` name line (see Rules).

## Stage 1. Inventory

Find what exists before you propose anything new:

- Tracker search for the goal's terms, its known ticket keys, their follow-ups
  and related tickets, in every project, not only the current one. Use the
  tracker skill the user has (`linear`, `jira`, `gh issue`); read
  `.claude/linear.md` or `.claude/jira.md` for team and project when present.
- For each ticket: status, assignee, project, relations. Then check it against
  the code, the PRs and the spec. Flag drift (a merged PR on a Backlog ticket,
  a Done ticket whose spec calls the shipped part a placeholder, a stale
  blocker, a Backlog ticket that a Claude Code session is working on) in a
  table. Do not fix drift here; list it for stage 7.
- Check which tickets are worked on in a Claude Code session (see **Session
  check** under Watch).
- Run the history lens.

## Stage 2. Parts

Split the goal into parts and put them in a table:

| Part | What the user gets | Ticket | Gated by |
|---|---|---|---|

The **Gated by** column is the key split. Typical gates: a sign-off (security,
legal, product), another team's work, a fix in a host, plugin or dependency, a
data migration, nothing. Parts gated by nothing ship first. Name the split in
one sentence ("the timestamp needs no sign-off; the stored content does").
The gatekeeping and dependencies lenses fill this column.

## Stage 3. Neighbours

List what the change touches outside its own code: consumers, hosts and
plugins, other services, stored data, SDKs, jobs. For each:

| Neighbour | What happens to it | How loudly it fails | Safe? |
|---|---|---|---|

A quiet, unsafe failure (wrong data, wrong target, no error) is the worst row.
It needs either a guard in a step or a side-track ticket. Read the neighbour's
code when you can and say when you could not. Run the technical-constraints
and data lenses here.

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

Then run the rollout, product-constraints and size lenses on the path. Ask
the open questions and wait for the answers. They can split, reorder or cut
steps; redo stage 4 if they do.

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

## Stage 8. Plan file, map and tracking

1. **Plan file.** Write the path to
   `~/.claude/game-plan/<slug>/plan.json` in the format in
   [references/plan-format.md](references/plan-format.md), with the ticket
   keys from stage 7. This file is the source of truth for the path. Edit it
   on a replan.
2. **Map.** Offer a page that shows the plan: one lane per project, the
   tickets in it, solid arrows for "blocks", dashed for "related", the path in
   one line, the gates, and the side track. If the Artifact tool is
   available, build it as an artifact (private by default) after a yes to
   publish. Otherwise write a local HTML file. Title it after the goal. Put
   its URL in the plan file as `map_url`, and keep the page source beside the
   plan file so a later republish has it. Then suggest the
   `(plan published)` name line (see Rules).
3. **Tracking.** If the `focus` skill is installed, offer to track the plan
   on a topic board: `/focus new <name>` (or the current topic), then
   `focus.py import-plan <slug> ~/.claude/game-plan/<slug>/plan.json`.
   The board then shows only the next unblocked step as "needs you", the
   gates as "waiting", and PRs as they land. Without `focus`, the plan file
   and the map are the record.
4. **Watch the statuses.** A map drawn once goes stale as tickets move and
   PRs merge. Skip this when no map was made. Otherwise ask, in one question
   dialog with your recommendation first, whether to keep it current:
   - **Watch in this session:** a recurring watch pass while this session
     stays open, for example `/loop 1h /game-plan watch <slug>` where the
     host has a loop command. Ends when the session closes.
   - **Scheduled task:** a recurring pass that runs without this session,
     for example the host's `schedule` command. Offer it only when the
     scheduled run can read the plan file and reach the tracker and the map;
     say which of them it cannot reach.
   - **By hand:** no recurring pass; the user runs `/game-plan watch <slug>`
     when they want the map refreshed.
   Ask the interval too (default 1 hour; a plan whose steps take days needs
   no more than a few passes a day). Record the choice as `watch` in the plan
   file. Start a loop or create a scheduled task only after a yes that names
   it, then run the first pass right away so the user sees what a pass does.
   When the watch runs in this session, suggest the `(watching)` name line.

## Stage 9. Start the work

The plan is done; the build starts elsewhere. Do not start it from the
planning session: a long planning session carries stale context, and the
user picks how the work runs. Spawn agents or create worktrees from here only
when the user says to start them now.

1. **What can start now.** List the steps with no open blocker. For two or
   more, add a file-overlap table (step, branch, files it touches) and say
   whether they can merge in any order. Steps that edit the same files are not
   parallel: order them, or move the shared edit into its own step.
2. **Ask the approach,** in one question dialog with your recommendation
   first:
   - **One session, background agents:** one worktree and one background
     agent per step. Fast to start, but an agent cannot ask the user anything
     and usually cannot post, so each one only gets to its first gate.
   - **Separate sessions:** one fresh session per step, each in its own
     worktree. Slower to start; each session can ask, get a spec approved and
     open its own PR. Matches "one ticket per session".
   - **Mix:** background agents to the first gate, then a session per
     worktree to carry each step through review.
   - **One at a time:** only the first step now; the rest after it merges.
3. **Ask the handoff shape:** one handoff for the whole start (shared
   decisions written once, a section per step), or one handoff per step (each
   session reads only its own). Recommend one per step for separate sessions,
   one shared handoff for background agents.
4. **Write the handoffs** to `~/.claude/handoffs/<repo>/` (or
   `$CLAUDE_HANDOFF_DIR/<repo>/`), outside the repo so `git add -A` never
   picks them up: `<ticket>.md` per step, in the repo that step changes, or
   `<slug>.md` for one shared handoff, or where the user keeps handoffs if
   they say so. Use the layout in
   [references/handoff.md](references/handoff.md). Each one carries the
   approach, the exact commands or start prompts for it, and the gates where
   each agent or session must stop. Create a missing worktree now, or make
   its `git worktree add` command the first step.
5. **Reply with the start lines only,** one per agent or session, and do not
   paste the handoff text into the chat:
   `Work in <worktree>: follow ~/.claude/handoffs/<repo>/ABC-101.md`.
   Add one line only for something the user must know before starting (a
   file overlap, a worktree you created). For a handoff later, outside a
   plan, the `handoff` skill writes the same files.

## Watch

One watch pass brings the plan file and the map up to date with the tracker
and with the Claude Code sessions on this machine.
It reads; it never moves a ticket, posts, or starts work.

1. **Read the plan file** `~/.claude/game-plan/<slug>/plan.json`. If it is
   missing, say so and stop.
2. **Fetch the statuses.** For each step: its ticket status and the PRs
   linked to it (open, draft, merged, closed). For each gate: the ticket or
   sign-off that holds it. Use the same tracker skill as stage 1. A read that
   fails is reported as "could not check", never guessed. Then run the
   session check (below) for every step that is not done.
3. **Compare** with the `status`, `prs` and `sessions` already in the file.
   When nothing changed, update `watch.last_checked`, publish nothing, and
   say "no change" in one line.
4. **Update** the changed steps and gates in the plan file, then the map:
   colour each ticket by status, mark merged PRs, mark the next unblocked
   step, and show "checked at <time>". For an artifact, read its live version
   first and republish on that version, keeping who it is shared with; for a
   local HTML file, rewrite it. If the republish conflicts (someone edited
   the page), re-read once and retry, else stop and report it.
5. **Report** one line per change: `ABC-102 In Progress → Done (PR merged)`.
   A step whose ticket is still in a not-started status (Backlog, Todo) while
   a session works on it is drift: `ABC-103 Backlog, but session "<title>"
   (running, <cwd>) works on it`. Suggest the ticket move; do not make it.
   If `focus` tracks the plan, say `/focus` refreshes the board.
6. **Flag a replan** when a change moves the path: a step shipped, a gate
   opened or closed, a ticket was cancelled, or a step is blocked longer than
   its neighbours. Say which, and suggest a replan. Do not replan inside a
   watch pass: a replan changes handoffs and tickets and needs the user.
7. **Stop watching** when every step is done or cancelled, when the plan
   file or the map is gone, or when the user says stop. Stop the loop or
   delete the scheduled task you created, clear `watch` in the plan file,
   and say so. When every step is done or cancelled, suggest the `(done)`
   name line for the planning session.

### Session check

A ticket can sit in Backlog while a session builds it. The tracker does not
know; the local transcripts do. Use the `recap` skill's scanner from the same
plugin. It reads only `~/.claude/projects` and `~/.claude/sessions` on this
machine. In the plugin it sits at
`${CLAUDE_SKILL_DIR}/../../productivity/recap/scripts/recap_scan.py`; where
skills are linked side by side, at `${CLAUDE_SKILL_DIR}/../recap/scripts/recap_scan.py`.
Use the first path that exists, with one `--match` per open step's ticket key:

```bash
python3 <recap_scan.py> list --since 30d --scope all --match ABC-102 --match ABC-103
```

For a GitHub issue, match `issues/<n>`, not the bare number. Repeat the
script's `status` warnings. Map each `session` record to the steps in its
`matched` field. A session that names three or more of the plan's keys is a
planning, watch or wrap session: leave it out. Of the rest, a session works on
a step when the key is in its `branches`, or it has `edits` or `commits`;
otherwise it only mentioned the ticket and is not drift. Store per step
`sessions: [{id, title, state, end}]` for the sessions that work on it. On the
map, mark a step with a `running` or `idle` working session as in progress,
whatever its ticket says. When the script is missing, say
"sessions not checked" once and go on. A scheduled watch in the cloud cannot
see local transcripts: say so once and skip the check there.

## Replan

When a step ships, a decision changes, or a gate opens or closes: re-read the
plan file, redo stages 1 and 4 for the steps not yet done, update the plan
file, the map and any handoff not yet started, and import it again into
`focus`. Items keep their status;
steps dropped from the plan are marked `moved`.

## Output shape

Keep the chat answer to the tables and the path line. Put long ticket bodies
in collapsible sections or the drafts block. End every stage that needs the
user with the decision or yes/no question on its own line.
