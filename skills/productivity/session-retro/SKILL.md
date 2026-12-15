---
name: session-retro
description: >-
  Run a retrospective on your own recent Claude Code sessions (default: the last
  10 days). Reads the local transcripts in ~/.claude/projects, extracts what you
  typed, how fast you approved, which outward actions (reviews, comments,
  merges, tickets, messages) ran on implicit consent, "how could we …" and
  "what now?" questions Claude answered by acting instead of planning, your decisions,
  interrupts, denials and compactions. Then it scores your interactions 1–5 on
  an 8-dimension rubric with evidence, finds what slipped (open PRs, stale
  follow-ups, unverified merges), lists learnings, and proposes concrete fixes
  (memory notes, CLAUDE.md rules, hooks, skills). It tracks scores over time, so
  each retro shows the trend since the last one. Report stays local. Use when the
  user says "retro", "retrospective", "review my sessions", "review my
  conversations", "how am I using Claude", "rate my interactions", "what slipped
  this week", "weekly review", "what did I forget", or "where are my gaps".
argument-hint: "[days=10] [project-regex]"
---

# Session retro

A retrospective on how the user works with Claude, built from their own local
transcripts. The output is a scored, evidence-backed report and a short list of
fixes the user can approve.

**Privacy.** Transcripts hold colleague names, customer data and sometimes
secrets. The report and the extracted corpus stay on this machine. Never
publish, upload, paste into a ticket, or send any of it to a service unless the
user asks for that exact thing. Never quote a secret: name its type and where it
appeared.

## 1. Extract

Parse the arguments: the first number is the window in days (default 10). Any
other word is a regex on the project folder name.

```bash
RETRO_DIR="${SESSION_RETRO_DIR:-$HOME/.claude/retros}"
WORK="$(mktemp -d)"
python3 -I "${CLAUDE_SKILL_DIR}/scripts/extract.py" --days <N> --out-dir "$WORK" --retro-dir "$RETRO_DIR" --cluster \
  --tz "$(readlink /etc/localtime 2>/dev/null | sed 's#.*/zoneinfo/##' || echo UTC)" \
  [--project '<regex>']
```

<!-- shared:relay-warnings -->
The user sees only what you write, not this script's stderr or text a hook
injects. Repeat every warning and error the script prints, word for word. Do
not summarize one away.
<!-- /shared:relay-warnings -->

The script is read-only and uses only the standard library. It writes:

- `stats.json`: the window-wide numbers. Read it in full. `base_merges`
  counts commands that merged the base into a feature branch (`git merge
  [origin/]main`, `git pull <remote> main` without `--rebase` or `--ff-only`)
  instead of rebasing onto it, with examples.
- `quiz` in `stats.json`: results from the `pr-quiz` log
  (`$RETRO_DIR/quiz.jsonl`), if it exists:
  - pass rate, skips, answer seconds and the category missed most;
  - every hard-mode skip with its reason;
  - every soft-mode skip with no reason (`none given`, or none logged);
  - `gated_actions`: `gh pr ready` and approving `gh pr review` commands with
    no quiz pass for that PR before them.
- `corpus.jsonl`: one line per session. It holds each message the user typed,
  with `reply_s` (seconds after Claude's last message), `prev_words` (length of
  that message), `answered_ask`, and `outward_high` / `outward_low` (actions
  Claude took next). `queued: true` marks a message typed while Claude was
  still working. A message that asks "how could/should we …" or "what now / what's next" has
  `how_q: true`, `q_kind` (`how` or `next`)
  and `acted_before_plan`: the files, branches, worktrees and outward actions
  Claude made before it showed a plan or asked. The corpus also holds
  AskUserQuestion answers, denials, interrupts, compactions, PR links and
  skills used.
- `clusters.json` (from `--cluster`): groups of similar messages the user
  typed in 2 or more sessions, most sessions first. Each group has
  `messages`, `sessions`, its top `words` and up to 5 `examples` (session
  title, `ts`, text). Messages with fewer than 3 distinct words are left out.
  The grouping is by shared words (TF-IDF cosine), so a group can mix two
  asks that share vocabulary: check the examples before you count it.

Skip the current session's own retro turns when you judge behaviour.

## 2. Load the history

List `$RETRO_DIR/*.scores.json`. If there is one, read the newest. Read its
report too, for the actions it proposed. You need both for the trend and for
the "Since last retro" section.

## 3. Read the corpus

Read `${CLAUDE_SKILL_DIR}/references/rubric.md` first.

Then read `clusters.json`. A group that spans many sessions is something the
user asks again and again: a ritual to codify (a skill, a hook, a default), a
correction Claude keeps needing (a rule or memory note), or a missing guard.
Use the top groups as leads for the rubric's codify dimension and for
proposed actions, and confirm each one in the corpus before you cite it.

- **Up to about 300 messages:** read the corpus yourself. Print it compactly
  with `jq`: session title, then each message with `ts`, `reply_s`,
  `prev_words` and its outward actions.
- **More than that:** split the sessions into up to 4 shards by project, so
  each shard is roughly the same size. Give each shard to one subagent, all in
  one message so they run in parallel. Give each subagent the shard path and
  the rubric path. Ask it to return its findings **as text** (not files), per
  rubric dimension, with session title, timestamp and quote for each claim.
  Also ask it for open loops, repeated rituals, and moments where something
  slipped. Merge the results yourself.

## 4. Check open loops

For each PR URL in the corpus (cap at 40, newest first), run:

```bash
gh pr view <url> --json state,isDraft,mergeable,updatedAt,title,body
```

Flag PRs that are open and either draft, conflicting, or not updated for 3+
days. From the body, also flag (rubric dimension 4): unticked test-plan items
that can only be checked after merge or deploy and are not tracked in any ticket
(the originating one or a new issue), and a missing or empty monitoring and alerts section on a PR that
changes runtime behaviour. Also scan the corpus for "later", "follow-up", "next", "TODO" and
"remind me" with no ticket or PR after them. Also flag tasks Claude handed back
to the user ("you'll need to …", "run this yourself") that never came up again.
If `gh` is missing or not signed in, say so and skip the PR check.

## 5. Score and write the report

Follow `${CLAUDE_SKILL_DIR}/references/report-template.md`.

- Score each rubric dimension with its evidence. Compare each score with the
  last retro.
- **What slipped:** at most 7 items, ranked by impact. Each needs evidence and
  a root cause: the habit, or the missing guard.
- **Learnings:** what to keep, with an example each, and what to change.
- **Proposed actions:** at most 7. Each one is a concrete change of one type:
  `memory`, `rule`, `hook`, `skill` or `habit`. Prefer a guard (hook or rule)
  over a resolution to try harder. Point each action at the gap it fixes.
- **Since last retro:** for each earlier action, say whether it happened and
  whether its target score moved.

Save the report as `$RETRO_DIR/<YYYY-MM-DD>.md`. Save the scores as
`$RETRO_DIR/<YYYY-MM-DD>.scores.json`:

```json
{"since": "...", "until": "...", "sessions": 0, "messages": 0,
 "scores": {"intent": 0, "consent": 0, "decisions": 0, "verification": 0,
            "loops": 0, "sessions": 0, "codify": 0, "data": 0},
 "overall": 0, "focus": "consent",
 "actions": [{"id": 1, "type": "hook", "summary": "..."}]}
```

Delete `$WORK` when you are done, because it holds a copy of the transcripts.

## 6. Present

In chat, show:

1. The scorecard table.
2. The top 3 slips.
3. The focus dimension.
4. The proposed actions as a numbered list.
5. The report path.

Then ask which actions to apply. Apply nothing until the user picks.
- **Memory notes and rule text:** write them once approved.
- **Hooks and skills:** draft them, then follow the user's normal
  branch-and-PR flow for wherever they live.

## Running it on a schedule

Suggest this only if the user asks. A weekly retro works well as a scheduled
local run, for example a Friday `/loop` or `cron` job. A cloud routine cannot
read the local transcripts.
