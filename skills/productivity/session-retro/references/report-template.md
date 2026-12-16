# Retro — {since} to {until}

{sessions} sessions · {messages} messages · {projects} projects

## Scorecard

| Dimension | Score | vs last | Evidence (one line) |
| --- | --- | --- | --- |
| Intent clarity | 3 | ↑ from 2 | 7 of 29 sessions opened with a goal and done-criteria |
| … | | | |
| **Overall** | **3.0** | | Focus next period: **{dimension}** |

## What slipped

Ranked by impact. Each item gives what happened, the evidence (session title,
date and a short quote), and why it slipped.

1. **{gap}.** {what happened}. Evidence: {session, date, quote}. Root cause:
   {habit or missing guard}.

## PR quiz

Only when `quiz.logged` is above 0 or `pr-quiz` is installed. One line of
numbers: pass rate, skips, mean answer seconds, the category missed most, and
ready or approve commands with no quiz pass. Then every hard-mode skip, one line
each, with its reason word for word:

- {date} {repo} PR {n}: "{reason}"

Then every soft-mode skip with no reason (`quiz.soft_skips_no_reason`), one
line each:

- {date} {repo} PR {n}: {none given | no reason}

## Skill scorecard

From `skills.json` ({since} to {until}, {uses} uses of {n} skills). Verdicts are
checked against their examples. One row per skill with 3 or more uses, plus
every skill whose verdict is not `keep` or `too few uses`:

| Skill | Uses | Started (typed / named / auto / chained) | Rough | Triggers (loaded / missed) | Verdict | Why (evidence) |
| --- | --- | --- | --- | --- | --- | --- |
| open-pr | 78 | 2 / 2 / 66 / 8 | 0% | 36 / 36 | keep | 50% of matching messages loaded it |
| wrap | 3 | 3 / 0 / 0 / 0 | 0% | 0 / 24 | fix description | phrase "follow-up" matched 25 messages that were not wrap-ups: too generic |

**Unused** (installed, no use in the window): {skills, grouped by plugin}.

**Plugins you never used:** {plugin (n skills)}, … They cost context in every
session.

**Changed since last retro:** {verdict changes; friction moves of 20+ points}.

## Open loops

Things started in the window that are not closed. One line each, with a link
where one exists.

- {PR, ticket, follow-up or handoff} — {state}, last touched {date}

## Learnings

**Keep doing:** what worked, with one example each.

**Change:** the habit to change, and what to do instead.

## Proposed actions

Each action names its type and the exact change. Nothing here is applied until
the user approves it.

| Type | Change | Where | Fixes |
| --- | --- | --- | --- |
| memory | "…" | `~/.claude/projects/…/memory/` | gap 2 |
| rule | "…" | `~/.claude/CLAUDE.md` or repo `CLAUDE.md` | gap 1 |
| hook | PreToolUse on … that … | `settings.json` | gap 1 |
| skill | new or changed skill: … | skills repo | ritual "…" |
| habit | … | the user | gap 3 |

## Since last retro

For each action proposed last time: was it done, and did the target score move?
