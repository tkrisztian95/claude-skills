---
name: handoff
description: >-
  Hand unfinished work to an independent agent or a fresh session that cannot
  see this conversation. Writes one self-contained file per ticket or task to
  `~/.claude/handoffs/<repo>/<ticket>.md` (outside the repo, so `git add -A`
  never sweeps it in): worktree and branch, identity check, state, exact
  steps, decisions already made, what not to do now, finish checks and where
  to stop. Replies with only one kickoff line per handoff to paste into the
  agents view or a new session, never the handoff text. Flags files that two
  parallel handoffs both touch, and uncommitted work a new worktree cannot
  see. Use when the user says "handoff", "write a handoff", "give me 3
  handoffs", "hand this off", "split this across agents", "I'll kick these off
  from the agents view", "prep this for a background agent", "continue this
  in a fresh session", or before `/clear` on unfinished work. To break a goal
  into steps first, use `game-plan`.
argument-hint: "[ticket or task …]"
---

# Handoff: let an independent agent pick up the work

A handoff is a file that a stranger can act on. The reader is a background
agent or a new session. It has the repo and the file, and nothing else: not
this conversation, not the reasons behind a decision, not the user's mood about
an approach they rejected. Write for that reader.

## Ground rules

- **Files, not chat.** Write each handoff to a file. The reply is one kickoff
  line per handoff, nothing more. Do not paste the handoff text into the chat:
  the user starts agents from the line, and a long block in chat is noise.
- **Outside the repo.** Default path: `~/.claude/handoffs/<repo>/<ticket>.md`.
  `<repo>` is the repository folder name; `<ticket>` is the ticket key, or a
  short kebab-case slug when there is no ticket. `CLAUDE_HANDOFF_DIR` replaces
  `~/.claude/handoffs`. A path the user names wins over both.
- **The reader knows nothing.** No "as discussed", "the approach above",
  "the earlier fix", "this session". Use absolute paths, `path:line` at a
  named commit, ticket keys, links, exact commands and absolute dates.
- **The agent cannot ask.** A background agent cannot stop to ask the user.
  Every decision it needs is in the file. Where it would need the user, the
  file says so and tells it to stop with a `needs input:` line.
- **Gates carry over, permissions do not grow.** Write down where the agent
  must stop: before a push, a PR, a ticket move, a post, a merge. Copy the
  user's rules for this repo (draft PRs, rebase not merge, commit identity).
  Never grant the agent an action the user has not approved in this session.
- **No secrets.** No tokens, passwords, `.env` values or private URLs with
  credentials in a handoff file.
- **Local only.** Writing handoffs creates files under the handoff folder and,
  if needed, local worktrees (step 3). It pushes, posts and moves nothing.

## 1. Pick the handoffs

From the arguments or the conversation, list the units of work: one handoff
per ticket or independent task. Two tasks that must land in one commit or
PR are one handoff. When the split is unclear, show the list in one line per
handoff and ask before writing.

## 2. Gather the facts per handoff

Read them now; do not write from memory of the conversation.

- **Where:** repo (`gh repo view --json nameWithOwner` or the remote URL),
  worktree path and branch (`git worktree list`), base branch, ticket key or
  link, PR link if any (`gh pr view --json url,isDraft,state`).
- **State:** `git status --short`, staged files, last commit
  (`git log -1 --format='%h %s'`), whether the branch is pushed, files that
  must stay out of commits (a lockfile changed by an unrelated install, local
  config).
- **Decisions:** what the user decided, in their words where it matters, with
  the date. Approaches they rejected and why, so the agent does not rebuild
  them.
- **Not now:** follow-ups the user agreed to leave out, and what to do with
  each (for example: draft a ticket and show it to the user before creating
  it).
- **Checks:** the exact commands, their last result (exit code, failing test
  names), and known flaky or slow ones.
- **Identity:** when the repo has a required commit email, the expected
  `git config user.email`.
- **Rules to read:** `CLAUDE.md`, `AGENTS.md`, `CONTRIBUTING.md`, a spec or
  ADR the step depends on.

## 3. Check that the agent can see the work

- **Uncommitted work is invisible elsewhere.** Changes that exist only in
  this checkout do not exist in a new worktree. Either hand off in the same
  worktree, or commit them to the branch first. Committing changes the user's
  branch: ask before doing it, or make it step 1 of the handoff with the exact
  commit message.
- **Missing worktree.** When the work needs its own worktree and none exists,
  create it now: `git worktree add <path> -b <branch> origin/<base>` (local
  and reversible), or put that command as step 0 in the file. Say which in the
  reply.
- **Shared checkout.** Two handoffs must not run in the same worktree at the
  same time. Give each its own.

## 4. Check overlap between handoffs

When there is more than one handoff, list the files each one will touch. For
every file that two handoffs touch, write in both files which other handoff
touches it and the merge order (or "any order, expect a conflict in
`<file>`"). Show the overlap in the reply only when there is one.

## 5. Write each file

Use this layout. Leave out a section that has nothing in it; do not write
"none".

```markdown
# Handoff: <TICKET> <short task> (<YYYY-MM-DD>)

Worktree: <absolute path>
Branch: <branch> (base <base>)
Ticket: <key or link> · PR: <link, or "none yet">

cd into the worktree before anything else. Check that
`git config user.email` is <expected email>; stop if it is not.

## Read first
- <CLAUDE.md / AGENTS.md / spec / ticket>

## State
<what is committed, staged, pushed; what must stay out of every commit;
the last check results>

## Steps
1. <action>. Done when <check>.
   (Give the exact commit message when it is already decided.)
2. ...

## Decided: do not reopen
- <decision> (<date>, the user). Rejected: <alternative>, because <reason>.

## Not now
- <agreed follow-up> → <what to do with it, and who approves>

## Finish
- Run <checks>; report each one with its exit code.
- Expect conflicts with <other handoff> in <files>.
- Stop before <push / draft PR / ticket move>. Ask the user, or, when you
  cannot ask, end with a `needs input:` line that says what you need.
```

Steps are imperative and ordered. Each step has a done-check the agent can
run. Tests the step adds must be shown failing without the change and passing
with it, when the repo's rules ask for that.

If a file for the same ticket already exists, read it first. Replace it only
when its work has not started (no new commits on the branch since the file's
date); otherwise ask.

## 6. Read it as a stranger

Before replying, re-read each file and fix:

- words that point at the conversation: "above", "earlier", "as discussed",
  "this session", "the user's idea";
- relative dates ("today", "tomorrow", "Thursday"): make them absolute;
- paths that do not exist (`test -d <worktree>`), and a branch name that does
  not match the worktree;
- a step with no done-check;
- a decision with no reason, which the agent would reopen.

## 7. Reply

One line per handoff, ready to paste, and nothing else except an overlap or
a blocker that the user must know before starting:

```
Work in <worktree>: follow ~/.claude/handoffs/<repo>/<TICKET>.md
```

When a worktree was created in step 3, or a commit is still owed, say so in
one line under the kickoff lines.
