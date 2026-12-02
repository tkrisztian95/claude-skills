---
name: recap
description: >-
  Recap one Claude Code session so you know what it was about and where it
  stopped: the goal, what got done (commits, PRs, pushes), what is still open
  (deferred "later" items, an unanswered question, a needs-input marker), the
  next step, and the exact command to resume it. Works on the current session
  or any past one, found by id, title words or "yesterday", from the local
  transcripts; it also tells you whether that session is still running.
  Read-only: it changes nothing. Use when the user says "/recap", "recap",
  "recap this session", "what was this session about", "what was I doing",
  "where did I leave off", "catch me up", "summarize this session",
  "summarize yesterday's session", "I forgot what that session was about",
  "which session was doing X", or "I want to resume yesterday's work". For the
  end-of-day sweep across all of today's sessions, PRs and branches, use
  `wrap`.
argument-hint: "[current | <session id> | <title words> | yesterday | today]"
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/recap_scan.py *)
---

# Recap: what was this session, and where did it stop?

You come back to a session (or open a fresh one) and no longer remember what it
was for. `recap` reads the session's transcript and tells you in one screen:
what it was about, what got done, what is still open, and how to pick it up.

`recap` is about **one session**. `wrap` is the end-of-day sweep: it lists
today's sessions and closes loops across PRs, branches and tickets. `recap`
changes nothing. When the recap shows something to close, point at `wrap`.

## Ground rules

- **Read-only.** The scanner only reads `~/.claude/projects/*/*.jsonl` and
  `~/.claude/sessions/*.json`. Do not resume, push, commit or edit anything as
  part of a recap.
- **Private.** Transcripts hold other people's names, customer data and
  sometimes secrets. The recap stays in this terminal. Never publish it, post
  it, put it in a ticket or send it anywhere unless the user asks for that
  exact thing. Never quote a secret: name its type ("an API token") instead.
- **Evidence over memory.** Say only what the transcript or this conversation
  shows. If a step's outcome is not in the transcript, say "not shown", not
  "done".

<!-- shared:relay-warnings -->
The user sees only what you write, not this script's stderr or text a hook
injects. Repeat every warning and error the script prints, word for word. Do
not summarize one away.
<!-- /shared:relay-warnings -->

## 1. Pick the session

| The user said | Do |
|---|---|
| `/recap` or "recap this session", and this conversation has real work in it | Recap **this** session from your own context. Run `show current` too when the context was compacted, so the early turns are not lost. |
| `/recap` as the first message of a fresh session, or "today" / "yesterday" | Run `list` (step 2) and ask which session to recap. If exactly one session other than this one matches, recap that one. |
| An id, an id prefix, or words from the title ("login redirect") | Run `show <query>` (step 3). |

## 2. List sessions

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/recap_scan.py list --since today
```

Keep this exact form: it matches the skill's `allowed-tools` rule, so it runs
without a permission prompt.

Options: `--since today|yesterday|24h|3d|2026-12-01` (default `today`; "today"
starts at local midnight, so early in the morning use `yesterday` or `24h`),
`--scope bucket|repo|all` (default `bucket`: sessions in the folder that holds
this repo, so sibling repos count and other top folders do not), `--limit N`.

The output is JSON Lines. `session` records carry `id`, `title`, `cwd`,
`branches`, `start`/`end` (UTC), `state` (`running`, `idle` or `ended`),
`current` (this session), `first_prompt`, `last_prompt`, `last_reply`,
`away_summary` (Claude Code's own "while you were away" recap, when it wrote
one), `marker` (the last `result:` / `needs input:` / `failed:` line),
`prs`, `commits`, `outward`, `deferrals`, `ends_with_question` and `resume`.
Don't paste the JSON at the user.

Show the list newest first, one line each, local times:

```
Sessions since today 00:00 (bucket ~/code)
 1. 14:05–15:40  ended    "Fix login redirect"  repo@fix/login — needs input: confirm the push
 2. 09:10–now    running  "Docs cleanup"        docs@main
 3. 08:30–09:00  ended    "Bump deps"           api@chore/deps — result: PR o/api#41 opened
Which one should I recap?
```

`ended` with a `needs input:` marker, an `ends_with_question` reply or open
deferrals is **pending**: say so in its line.

## 3. Read one session

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/recap_scan.py show <query>
```

`<query>` is `current`, an id or id prefix, or words that all appear in the
title, first prompt or branch name. `--since` defaults to `14d` here; widen it
for older sessions. Several matches print `candidate` records instead: show
them and ask which one. None: say so, and offer `--since 30d` or
`--scope all`.

A match prints the `session` record, then `turn` records (each prompt, the
tools run for it, outward actions, commits, and the last reply before the next
prompt). Long sessions keep the first two turns (the goal) and the most recent
ones; an `elided` record says how many turns in the middle were left out.
Say that in the recap.

## 4. Write the recap

Keep it to one screen. Local times. Quote a few words where it helps the user
recognise a moment.

```
Recap — "Fix login redirect" (a1b2c3d4), repo@fix/login, ended 15:40

About     Login redirected to / instead of the page you came from.
Done      Found the bug in the auth callback; fix + test committed
          ("fix: keep return URL"); draft PR o/repo#57 opened.
Open      - You were asked to confirm a force-push; no answer.
          - "docs update is a follow-up for later": no ticket.
Next      Answer the force-push question, then mark #57 ready.
Resume    cd ~/code/repo && claude --resume a1b2c3d4-…
```

- **About** comes from the first prompts and the title; **Done** from commits,
  PRs, outward actions and replies; **Open** from the marker,
  `ends_with_question`, deferrals and the last reply. The `away_summary` is a
  good cross-check, not a source to copy.
- **Running or idle session:** don't give a resume command. Two processes on
  one transcript conflict. Say it is still open and where (its `cwd`).
- **This session:** skip the resume line.
- If the transcript was compacted (`compactions` > 0) or turns were elided,
  add one line: "Partial: N turns not read."

Then stop. Recap proposes nothing and runs nothing. If the **Open** list has
loose ends, add one line: "To close these, run `/wrap`."
