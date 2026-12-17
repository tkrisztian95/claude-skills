---
name: recap
description: >-
  Recap one Claude Code session so you know what it was about and where it
  stopped: the goal, what got done (commits, PRs, pushes), what is still open
  (deferred "later" items, an unanswered question, a needs-input marker), the
  next step, and the exact command to resume it. Works on the current session
  or any past one, found by id, "yesterday", a few remembered words (ranked
  search over titles, branches, prompts and summaries, so the words need not
  match the title exactly), or a quote (something you or Claude said in it),
  from the local transcripts; it also tells you
  whether that session is still running.
  Read-only: it changes nothing. Use when the user says "/recap", "recap",
  "recap this session", "what was this session about", "what was I doing",
  "where did I leave off", "catch me up", "summarize this session",
  "summarize yesterday's session", "I forgot what that session was about",
  "which session was doing X", "which session said this", "find the session with
  this text", pastes a piece of an old conversation, or "I want to resume yesterday's work". For the
  end-of-day sweep across all of today's sessions, PRs and branches, use
  `wrap`.
argument-hint: "[current | <session id> | <words about it> | <quote> | yesterday | today]"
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
| An id, an id prefix, or words about the session ("login redirect", "that ABC-123 one") | Run `show <query>` (step 3). |
| A quote: text somebody said in the session, or a pasted piece of its output | Run `quote <text>` (step 2b), then `show <id>` on the hit. |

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

## 2b. Find a session by a quote

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/recap_scan.py quote '<5 to 30 words of the quote>'
```

Use this, not `show`, when the user has the words themselves: `show` never
reads Claude's replies. `quote` reads every prompt (pastes included), reply and
thinking block, in every folder (`--scope all` is its default), over the last
14 days (`--since`). It leaves out tool output and the session that runs it.

Case, punctuation and line wraps are ignored. So put the text in single quotes
and drop every `'` from it ("I'm" becomes "I m"). Use the longest unbroken
sentence, not a whole screen of output.

Each `quote` record is one session: `by` (`user`, `claude` or `thinking`),
`ts`, `text` (a snippet), `coverage` (the share of the quote found, 1.0 is all
of it), plus `id`, `title`, `cwd`, `state` and `resume`. The oldest good match
comes first, because later sessions often paste text from the first one.

- One hit, or a first hit with `by: claude` or `thinking` whose later hits are
  all `by: user`: that is the source. Say which session it is, and go to step 3
  with its `id` when the user wants the recap. Add `--scope all` there when its
  `cwd` is in another top folder, and a wider `--since` when it is older.
- Otherwise show the top 3 (title, folder, time, snippet) and ask which one.
- No hit: say so, then try a shorter piece, `--since 30d`, or `show` with the
  words that stand out.

## 3. Read one session

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/recap_scan.py show <query>
```

`<query>` is `current`, an id or id prefix, or words the user remembers about
the session. `--since` defaults to `14d` here; widen it for older sessions.

How the session is found:

- `current`, an id prefix, or words that all appear in exactly one session's
  title, first prompt or branch pick that session directly.
- Otherwise the words are ranked (BM25) over every session's title, branches,
  folder, typed prompts and Claude Code's own summary. The top hit is shown on
  its own only when it is the only hit or scores at least 1.5 times the second.
- The `status` record with `check: "search"` says which rule ran (`method`:
  `current`, `id`, `all-words` or `bm25`), how many sessions scored (`hits`), and
  for `bm25` the `top` and `second` scores.

When the user's words are vague or use other words than the session would
("the flaky login thing"), add one or two other wordings with `--also`. Their
words are pooled with the query:

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/recap_scan.py show "flaky login" --also "login retry test" --also "auth e2e"
```

No clear lead prints ranked `candidate` records instead (`rank`, `score`, best
first). Show the top 3 with their title, folder and end time, say that none
was a clear match, and ask which one. Never recap a candidate the user did not
pick. No hit at all (`hits: 0`): say so, and offer `--since 30d`,
`--scope all` or other words.

`--exact` (or `RECAP_SEARCH=exact` in the environment) switches the ranking off
and keeps only the rule that every query word must appear. Use it when the user
asks for an exact match or when the ranked search misbehaves.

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
