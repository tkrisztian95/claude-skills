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
  (memory notes, CLAUDE.md rules, hooks, skills). It also scores every skill
  you use: how often it loads on its own versus being typed, friction after it
  loads (interrupts, denials, corrections), prompts that should have loaded it
  and did not, and installed skills you never use, each with a verdict (keep,
  fix description, fix steps, check trigger, unused, too few uses). It tracks
  scores over time, so each retro shows the trend since the last one. Report
  stays local. Use when the user says
  "retro", "retrospective", "review my sessions", "review my conversations",
  "how am I using Claude", "rate my interactions", "what slipped this week",
  "weekly review", "what did I forget", "where are my gaps", "retro on my skill
  usage", "which skills work", "which skills do I never use", "evaluate my
  skills" or "skill scorecard".
argument-hint: "[days=10] [project-regex] [skills]"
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

Parse the arguments: the first number is the window in days (default 10). The
word `skills` asks for the skill scorecard only (see "Skills only" below). Any
other word is a regex on the project folder name.

The second script scores the skills. Skills are used less often than
messages are typed, so its window is at least 30 days. Run both in one shell
call:

```bash
RETRO_DIR="${SESSION_RETRO_DIR:-$HOME/.claude/retros}"
WORK="$(mktemp -d)"
echo "WORK=$WORK RETRO_DIR=$RETRO_DIR"
python3 -I "${CLAUDE_SKILL_DIR}/scripts/extract.py" --days <N> --out-dir "$WORK" --retro-dir "$RETRO_DIR" --cluster \
  --tz "$(readlink /etc/localtime 2>/dev/null | sed 's#.*/zoneinfo/##' || echo UTC)" \
  [--project '<regex>']
python3 -I "${CLAUDE_SKILL_DIR}/scripts/skill_scorecard.py" --days <max(N, 30)> --out "$WORK/skills.json" \
  [--skip-session <this session's id, if you know it>] [--project '<regex>']
```

Shell variables do not carry over to your next shell call. In later steps,
use the `WORK=` and `RETRO_DIR=` paths this prints, written out.

<!-- shared:relay-warnings -->
The user sees only what you write, not this script's stderr or text a hook
injects. Repeat every warning and error the script prints, word for word. Do
not summarize one away.
<!-- /shared:relay-warnings -->

This holds for the scorecard's `warning:` lines too.

The scripts are read-only and use only the standard library. They write:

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
- `skills.json` (from `skill_scorecard.py`): the skill scorecard. Its catalog
  is every installed skill (`~/.claude/plugins/installed_plugins.json` and
  `~/.claude/skills`).
  - `skills`: one record per skill used in the window, most used first.
    - `started`: how each use began. `slash` means you typed it. `named`
      means Claude loaded it because your message named it. `auto` means the
      description alone made Claude load it. `chained` means another skill
      handed over to it.
    - `outcomes` and `friction_pct`: a use is `rough` when an interrupt, a
      tool call you denied, or a correction in your next 2 messages followed
      it. Classifier denials are counted apart: they are policy, not friction.
    - `markers`: `result:` / `failed:` / `needs input:` lines after it.
    - `triggers`: your messages that held every word of one of its quoted
      trigger phrases. `hit_used` means it loaded. `missed` means nothing
      loaded. `competed` means another skill loaded instead (see
      `competed_with`). `in_context` means it had already loaded earlier in
      the session. `phrases` names the phrases that matched, most hits first.
    - `verdict` and `why`, plus `examples` of rough uses with your reaction.
  - `unused`: installed skills with no use in the window, from plugins you
    used and from `~/.claude/skills`. A skill whose triggers missed 2 or more
    times gets `fix description` instead of `unused`.
  - `plugins`: per plugin, its skills, how many you used, and total uses. A
    plugin with 0 used costs context in every session for nothing.
  - `status`: what was scanned, the catalog size, slash commands that are not
    skills, and warnings.

  The verdicts are proposals from fixed thresholds. Check each one against its
  examples before you report it:
  - A missed trigger can be a phrase too generic to mean the skill ("follow-up",
    "check again"). Then the fix is to drop or sharpen that phrase.
  - A rough use can be an interrupt about something else.
  - Some skills are meant to be typed by hand. A `check trigger` verdict on one
    of those is fine.

Skip the current session's own retro turns when you judge behaviour.

### Skills only

With the `skills` argument, skip the extractor, the rubric and the open-loop
check. The window is the number given, but at least 30 days. Run:

```bash
RETRO_DIR="${SESSION_RETRO_DIR:-$HOME/.claude/retros}"
mkdir -p "$RETRO_DIR"
WORK="$(mktemp -d)"
echo "WORK=$WORK RETRO_DIR=$RETRO_DIR"
python3 -I "${CLAUDE_SKILL_DIR}/scripts/skill_scorecard.py" --days <max(N, 30)> --out "$WORK/skills.json" \
  [--skip-session <this session's id, if you know it>] [--project '<regex>']
```

Then do step 2, and "Skill scorecard" in step 5. Write the report with only
that section and "Since last retro", save it and the scores file as step 5
says, and delete the `WORK` folder. Present as in step 6, without the rubric
scorecard, the slips and the focus dimension.

## 2. Load the history

List `$RETRO_DIR/*.scores.json`. For the rubric trend, read the newest file
that has `scores`: a skills-only run writes none. For the scorecard trend, read
the newest file with a `skills` block. Read the newest file's report too, for
the actions it proposed. You need these for the trends and for the "Since last
retro" section.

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
- **Skill scorecard:** follow the template's section. Give one row per skill
  with 3 or more uses, plus every skill whose verdict is not `keep` or `too few
  uses`. Give each verdict its evidence: the `why`, one example, and the
  matching phrase for a trigger verdict. Then list unused skills, and plugins
  with 0 used. Compare with the `skills` block of the last scores file, if it
  has one: name verdicts that changed and skills whose friction moved by 20
  points or more. Each `fix description`, `fix steps` or unused verdict you
  keep after checking can become a `skill` action:
  - sharpen or drop a trigger phrase;
  - fix the step where uses go rough;
  - move the skill out of the set you ship or install, or remove it;
  - uninstall a plugin you never use.

  Only the user decides. Removing a skill from a repo they own goes through
  that repo's normal flow.

Save the report as `$RETRO_DIR/<YYYY-MM-DD>.md`. Save the scores as
`$RETRO_DIR/<YYYY-MM-DD>.scores.json`:

```json
{"since": "...", "until": "...", "sessions": 0, "messages": 0,
 "scores": {"intent": 0, "consent": 0, "decisions": 0, "verification": 0,
            "loops": 0, "sessions": 0, "codify": 0, "data": 0},
 "overall": 0, "focus": "consent",
 "actions": [{"id": 1, "type": "hook", "summary": "..."}],
 "skills": {"plugin:skill": {"uses": 0, "friction_pct": 0, "missed": 0, "verdict": "keep"}}}
```

In a skills-only run, leave `scores` and `overall` out and write `"skills"`
and `"actions"` only.

Delete `$WORK` when you are done, because it holds a copy of the transcripts.

## 6. Present

In chat, show:

1. The scorecard table.
2. The skill scorecard: the 5 most used skills, every `fix steps` and `fix
   description` verdict, and the count of unused skills and unused plugins.
3. The top 3 slips.
4. The focus dimension.
5. The proposed actions as a numbered list.
6. The report path.

Then ask which actions to apply. Apply nothing until the user picks.
- **Memory notes and rule text:** write them once approved.
- **Hooks and skills:** draft them, then follow the user's normal
  branch-and-PR flow for wherever they live.

## Running it on a schedule

Suggest this only if the user asks. A weekly retro works well as a scheduled
local run, for example a Friday `/loop` or `cron` job. A cloud routine cannot
read the local transcripts.
