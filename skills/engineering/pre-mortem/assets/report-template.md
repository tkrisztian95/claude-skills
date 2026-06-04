# Pre-Mortem: <release / change name> <version>

**Date:** <YYYY-MM-DD>
**Facilitator:** <name>
**Release scope:** <what's shipping, what actually changes, blast radius — e.g. "all users", "10% canary", "behind flag X", "one tenant">
**Rollout & rollback:** <how it ships and how fast it can be reverted — e.g. "rolling deploy, flag-gated, rollback < 5 min; migration is one-way">

> Framing: assume it's a week after release and it went badly. The scenarios
> below are the failures we imagined, reasoned backward to causes, and triaged.

## Scenario summary

| # | Scenario (what's observed in prod) | Category | L | I | D | Risk | Verdict |
|---|------------------------------------|----------|---|---|---|------|---------|
| 1 | <"half of checkout requests 500, unnoticed for an hour"> | Performance | 4 | 5 | 4 | 80 | Blocker |
| 2 | <…> | Data & state | 3 | 5 | 3 | 45 | Fast-follow |
| 3 | <…> | … | | | | | Accept |

L = Likelihood, I = Impact, D = Detectability gap (higher = more silent), each 1–5.
Risk = L × I × D. Verdict ∈ {Blocker, Fast-follow, Accept}. See scoring reference.

## Scenario details

### 1. <scenario title — the observable failure>

**What caused it.** <root cause, traced past the first symptom — name the actual
mechanism. List multiple causes if one symptom has several triggers.>

**What can be done.**
- *Prevent:* <stop the cause>
- *Mitigate:* <soften the blow when it happens anyway>
- *Detect:* <how we'll find out fast>

**Is it worth doing?** <verdict + reasoning, referencing the scores. e.g.
"Blocker: silent for an hour (D4), affects every checkout under load (L4, I5),
and the fix is a timeout + 5xx-rate alert — cheap insurance against an outage
we'd otherwise learn about from Twitter.">

---

### 2. <scenario title>

**What caused it.** <…>

**What can be done.**
- *Prevent:* <…>
- *Mitigate:* <…>
- *Detect:* <…>

**Is it worth doing?** <…>

---

<repeat per analysed scenario>

## Scenarios parked (not analysed this round)

<scenarios raised in brainstorming but not taken deep, so they're not lost. One
line each with a rough gut-feel rating, to revisit next round or next release.>

## Release decision

**Must fix before ship (blockers):**
- <scenario # — one-line action + owner>

**Fast-follow (ship with a tracked ticket):**
- <scenario # — ticket link + owner>

**Accepted risks (deliberate, eyes open):**
- <scenario # — why we're living with it>

**Overall:** <go / no-go / go-once-blockers-clear, in one sentence.>
