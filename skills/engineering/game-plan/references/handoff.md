# Handoff layout

A handoff lets a fresh session or a background agent start a step without the
planning session's context. Write it for a reader who knows nothing about the
conversation. Keep facts checkable: `path:line` at a named commit, ticket keys,
links.

There are two shapes. The user picks one in stage 9.

- **One shared handoff** (`handoff.md`): goal, path, decisions and working
  notes once, then a section per step that starts now. Good for background
  agents started from one session.
- **One handoff per step** (`handoff-<ticket>.md`): each file stands alone,
  with only what its step needs. Good for separate sessions. Shared facts
  (goal, path, decisions) are repeated briefly in each, or kept in a short
  `plan-notes.md` that every handoff links.

## Sections

Use these headings, in this order. Leave out a section that has nothing in
it; do not write "none".

1. **Goal.** One or two sentences, the map link and the plan file path.
2. **The path.** A table: step, ticket, what ships, blocked by, project.
   Mark which steps start now.
3. **Decisions made.** Each decision from the plan, with its date, and where
   it is written down (the ticket that holds it). A session must not reopen
   a decided point without the user.
4. **Where to start.** The steps with no open blocker, and the file-overlap
   table (step, branch name, files it touches), with the merge order or "any
   order".
5. **How to run it.** The approach the user chose, with the exact commands or
   start prompts to paste:
   - background agents: one command per step that creates the worktree and
     starts the agent (for example a `/worktree <slug> <task>` skill, or
     `git worktree add` plus the start prompt);
   - separate sessions: the worktree command and the start prompt per step.
   Say what the approach cannot do (an agent cannot ask the user; a
   permission gate may refuse its writes).
6. **Gates: where each must stop.** For every step:
   - what it must read first (`CLAUDE.md`, `AGENTS.md`, in-flight PRs,
     branches or specs for the same ticket);
   - what it must not do (move the ticket, open a PR, post, push) and who
     does it instead;
   - its first stop: a spec or proposal committed alone and waiting for
     approval, failing tests plus a short plan, or a draft PR;
   - the checks to run and report one by one.
7. **The step itself** (per step): the ticket and its criteria, the code to
   read (`path:line` at a commit), what must not regress, the switch to hide
   behind, the seam to leave for the next step, and the failure plan.
8. **After these land.** The next steps on the path and what each needs from
   the ones starting now.
9. **Loose ends.** Open points on this goal that no ticket holds yet.
10. **Working notes.** What the next session would otherwise learn the hard
    way: approval wording a permission gate accepts, a checkout shared with
    other sessions, the commit the code facts were read at.

## Start line

End the reply that writes the handoffs with the line or lines to paste, one
per session:

```
Read ~/.claude/game-plan/<slug>/handoff-ABC-101.md and start ABC-101
```
