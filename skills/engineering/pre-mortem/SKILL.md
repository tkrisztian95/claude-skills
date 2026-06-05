---
name: pre-mortem
description: >-
  Run a pre-mortem before you ship a software release: imagine the release has
  already gone wrong in production, brainstorm the failure scenarios, and for
  each one work out what caused it, what could prevent or mitigate it, and
  whether the fix is worth doing before you ship. Use this whenever someone is
  about to release, deploy, cut, launch, or roll out anything — a feature, a
  service, an API change, a library/SDK version, a data migration, an infra
  change, an integration — or asks "what could go wrong", "what might break",
  "are we ready to ship", "release risk review", "pre-mortem", or "pre-release
  checklist". Reach for it even when the word "pre-mortem" is never said, as long
  as the intent is to surface failure modes before a release rather than debug
  something that has already broken.
---

# Pre-Mortem

A pre-mortem flips the usual question. Instead of "what might go wrong?", you
assume the release **already failed** — it's a week later, production is on fire,
users are angry, the on-call channel is full — and you reason backward from that
imagined failure to its causes. This framing beats an ordinary risk review
because it gives the mind permission to name problems that optimism and
politeness usually suppress. The goal is not to predict the future perfectly; it
is to surface the handful of failure modes worth spending effort on *before*
they reach production.

This works for any release: a feature, an API or schema change, a library/SDK
version, a data migration, an infrastructure change, an integration, a config
flip. The riskiest releases are the ones touching things you don't fully control
— other teams' services, customer environments, stored data, the deploy
pipeline itself — because those are exactly the parts your tests don't cover.

## The method

Run the pre-mortem in five steps. Steps 1–3 are interactive — think out loud
with the user, don't dump a wall of text. Steps 4–5 produce the artifact.

### 1. Frame the release

Establish what is shipping and to whom. Ask the user (or infer from the repo /
diff) just enough to ground the analysis:

- What is shipping, what version, what actually changes?
- Who and what does it affect — which users, which services, which data?
- What's the blast radius and rollout plan — everyone at once, a canary, a flag,
  one tenant? Can it be rolled back, and how fast?

Keep this short — one or two exchanges. The point is to anchor scenarios in
*this* release, not to write a spec.

### 2. Imagine the failure, then brainstorm scenarios

Say it plainly: "It's a week after release and it went badly. What happened?"
Then generate concrete, observable failure scenarios — not abstract risk
categories. "Half of checkout requests start 500ing and nobody notices for an
hour" is a scenario. "Reliability risk" is not.

Don't start from a blank page. Walk the failure-mode catalog in
`references/failure-modes.md` — it's organized by the categories where releases
break (correctness, data & state, compatibility, rollout & deploy, performance &
scale, dependencies, security & access, users & comms, observability &
recovery). Use it as a checklist to provoke scenarios, but let the specifics of
*this* release lead. Aim for breadth first: 8–15 raw scenarios is healthy.

### 3. Pick the scenarios worth analysing

You rarely have time to fully analyse every scenario, and you shouldn't try —
most of the value is in a few. Rank by gut-feel **likelihood × impact** and take
the top few deep. If the user gave a time box ("we have 30 minutes"), respect
it: better to fully answer three scenarios than half-answer ten. State which
ones you're carrying forward and which you're parking, so nothing important
silently disappears.

### 4. Analyse each scenario

For every scenario you carry forward, answer the three questions. This is the
heart of the pre-mortem.

**What caused the issue?** Trace the chain back to a root cause, not the first
symptom. "Checkout 500'd" → "a downstream call timed out" → "the new code calls
it synchronously in the request path with no timeout, and it got slow under
load." Name the actual mechanism. If several causes are plausible, list them —
pre-mortems often reveal that one symptom has multiple independent triggers.

**What can be done about it?** Distinguish three kinds of response, because they
cost different amounts and pay off differently:

- **Prevent** — stop the cause from happening (add a timeout, gate behind a flag,
  add a migration dry-run, pin the dependency version).
- **Mitigate** — soften the blow when it happens anyway (degrade gracefully,
  serve a cached value, fail open/closed deliberately, make it reversible).
- **Detect** — make sure you find out fast (an alert, a metric, a log, a canary
  check), so a failure that slips through doesn't fester silently.

A strong answer usually combines them: prevent what you can cheaply, mitigate the
rest, and always have a way to detect. Be concrete — "add an alert on checkout
5xx rate > 1% over 5 min, paging on-call", not "improve monitoring".

**Is it worth doing?** This is where pre-mortems earn their keep — they're a
prioritisation tool, not a worry-generator. Weigh the fix against the risk using
`references/scoring.md`, which gives a lightweight Likelihood × Impact ×
Detectability model (the harder a failure is to detect, the more it's worth
fixing, because silent failures rot). Land on one of:

- **Do before release** — high exposure, fix is cheap, or the failure is severe
  and silent. A release blocker.
- **Do soon / fast-follow** — real but survivable; ship with a known gap and a
  tracked ticket.
- **Accept** — low likelihood or low impact and the fix costs more than it's
  worth. Record *why*; an explicit, reasoned "we chose to live with this" is a
  legitimate and valuable pre-mortem outcome.

Always state the reasoning, not just the verdict. "Worth it: silent (users see
stale balances, never an error), hits everyone after a deploy, and the fix is a
one-line cache-bust — do before release."

### 5. Write the report

Produce a structured markdown report using the template in
`assets/report-template.md`. Fill the scenario table, then one detailed block per
analysed scenario. End with the **release decision**: a clear list of blockers
versus fast-follows versus accepted risks, so whoever owns the release can act on
it in one read.

**Name the file with a timestamp** so repeated pre-mortems (a new one per release,
or a re-run after changes) don't overwrite each other and stay sortable. Get an
accurate timestamp from the shell rather than guessing — run `date +%Y-%m-%d-%H%M`
— and save to `PRE-MORTEM-<timestamp>.md` (e.g. `PRE-MORTEM-2026-06-05-1432.md`),
in the repo root or next to the release notes. Use the same `date` value to fill
the report's **Date** field. If the user asks for a fixed name, honour that
instead. Tell them the path you wrote.

## Keeping it honest

A few failure modes of pre-mortems themselves, worth guarding against:

- **Symptom-stopping.** If your cause is the first thing that went visibly wrong,
  push one level deeper. The fix attaches to the root, not the symptom.
- **Worry without triage.** A list of 20 scary scenarios with no worth-it verdict
  is noise. The verdict and its reasoning are the deliverable.
- **Comfortable scenarios only.** The valuable scenarios are often the ones that
  implicate a decision already made ("the schema we shipped last quarter"). Name
  them anyway — that's the whole point of the imagined-failure framing.
- **Ignoring detectability.** Teams over-index on preventing failures and
  under-invest in noticing them. A failure you'll hear about in an hour is far
  cheaper than the identical failure you discover from a churned customer.

## Reference files

- `references/failure-modes.md` — catalog of release failure modes by category,
  used to provoke scenarios in step 2. Read it before brainstorming.
- `references/scoring.md` — the Likelihood × Impact × Detectability worth-it
  model used in step 4. Read it when weighing whether a fix is worth doing.
- `assets/report-template.md` — the output template for step 5.
