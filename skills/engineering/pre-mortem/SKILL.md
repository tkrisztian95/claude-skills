---
name: pre-mortem
description: >-
  Run a pre-mortem before you ship a software release: imagine the release has
  already gone wrong in production, brainstorm the failure scenarios, and for
  each one work out what caused it, what could prevent or mitigate it, and
  whether the fix is worth doing before you ship. Use it when the intent is a
  risk review before a release: someone asks "what could go wrong", "what might
  break", "are we ready to ship", "pre-mortem", "release risk review", or
  "pre-release checklist", or is planning a risky release, rollout, or
  migration — a feature, a service, an API change, a library/SDK version, a data
  migration, an infra change, an integration — and wants its failure modes
  surfaced first. Reach for it even when the word "pre-mortem" is never said, as
  long as that is the intent. Not for executing a deploy or release command
  ("run vercel deploy", "push to prod", "cut the tag"), and not for debugging
  something that has already broken or a live incident.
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
with the user, don't dump a wall of text. **Step 2 is the multi-phase project
analysis** — the engine of a grounded pre-mortem — and runs in three passes
(Map → Deep-dive → Synthesize). Steps 4–5 produce the artifact. This skill is
**project-agnostic**: it carries no assumptions about your stack, repos, or
release process — step 1 configures all of that for the release at hand. The
illustrative examples throughout (a checkout service, a plugin/SDK, an iframe
host) are just examples; replace them with the project in front of you.

### 1. Set up — frame the release and map its surface

A short, interactive setup phase, run at the start of **every** pre-mortem (the
skill doesn't persist a project config — confirm the specifics each time, since
repos, dependents, and rollout change between releases). Ask the user (or infer
from the repo / diff) just enough to ground the analysis:

**Frame the release**
- What is shipping, what version, what actually changes?
- **What are you most worried about shipping this?** Ask it plainly — the user's
  own concerns are usually the highest-signal scenarios. Seed the analysis with them.
- Who and what does it affect — which users, which services, which data?
- What's the blast radius and rollout plan — everyone at once, a canary, a flag,
  one tenant? Can it be rolled back, and how fast, and by what mechanism?
- **What do you *not* control?** Name the host platform, the deploy mechanism,
  the backend dependencies, the stored-data shape — the parts your tests don't
  cover. These become the report's *critical constraints*, and they're where the
  riskiest scenarios live. (e.g. "the host platform owns the iframe and editor",
  "a single deploy artifact, no canary", "backend rate limits surface as spinners".)
- **What's out of scope?** A ground rule keeps the analysis actionable — e.g.
  "technical risks we can act on, not global infra outages". State it so you
  don't spend the session on failures nobody can do anything about.

**Map the repos and integrations** — so step 2 can ground scenarios in real code:
- The **release repo** — where the shipping change lives.
- Any **integration surface it publishes** — a shared SDK/adapter package, a
  public API, a schema — and the **dependents** that consume it (other apps,
  plugins, services). Cross-surface contract breaks are a top source of release
  failures, so name these even when they live in other repos. These are the
  **related projects**: list them in the report and *read them* in step 2 (see
  "read related projects" in Phase A/B), don't just name them.
- Record each repo as a **GitHub link** (`[owner/name](<repo-url>)`), not a bare
  name — the release repo and every related project. Ask the user for the GitHub
  org / repo URLs if you don't already know them; don't bake in or guess an
  organisation. The report's Repo / Related projects fields render these as links.
- The **telemetry/observability** in place (or absent) — how you'd find out a
  failure happened.
- Which of these you can read locally vs. which the user must point you at.

**Ask whether there's a Jira epic** for this release/launch. If one exists,
capture its key and link and put it in the report's **Jira epic** field — and
read it: the epic and its child issues are a ready-made source of in-flight risks,
known limitations, and scope. (The `jira` skill can fetch the epic and its
children; use it when available.) If there's no epic, record "none" and move on.

Keep it short — one or two exchanges, not a spec. Capture a one- or two-sentence
**context** (what the system is, what it talks to) so the report reads standalone.
These answers map to the Context / Critical constraints / Scope / Jira epic /
Related projects fields in the template; the repo map drives the investigation in
step 2.

### 2. Analyse the project — a multi-phase investigation

This is the engine of a grounded pre-mortem. Don't brainstorm risk in the
abstract; walk the real project in three passes, each feeding the next. Stay
interactive throughout — surface findings and ask the questions that change a
verdict as you go, not all up front. The three phases build on each other, so
run them in order; a small release may spend a minute on each, a big multi-repo
one much longer.

#### Phase A — Map the architecture and flows

Using the repo map from step 1, build a quick working model of how the system
*actually* behaves: entry points, the published contract/surface and who consumes
it, the critical request and data flows, where state lives, and the deploy →
rollback path. You're hunting for the **seams** — the boundaries you don't fully
control (host platform, other teams' services, customer data, the pipeline
itself), because that's where releases break.

**Read the related projects, not just the release repo.** The contract risks live
in the gaps *between* repos — the published package and the dependents that
consume it. Read whatever is locally reachable across all of them: clone or locate
sibling repos on disk, check `node_modules`/lockfiles for the published version a
dependent actually pins, and read the consumer's call sites. For a related project
you can't reach, name it and ask the user to point you at a path, a branch, or to
describe its behaviour — don't guess at a contract you haven't seen. The output of
this phase is a shared mental model, not a document — a paragraph back to the user
is plenty.

#### Phase B — Deep-dive each risk area against the code

Now walk the full failure-mode catalog in `references/failure-modes.md` as a
checklist — but instead of *imagining* failures, *check* for them. Don't trade
technical depth for breadth: read the actual code/config (or drive the build) for
each area that applies and record what you find, tagging each finding with its
Evidence (Live / Code / Config / Forward-looking). Cover the areas the catalog
details, at least:

- **Common failures** — correctness/regressions, performance & scale under real load.
- **Delivery** — packaging, the build/upload step, wrong/oversized artifact, secrets baked in.
- **Integration** — the published contract and its consumers; host-platform SDK/editor
  changes; component↔component handshakes (plugin↔app, client↔adapter).
- **Environment** — browser/OS/host differences, storage partitioning, proxy/firewall,
  CDN/host/local cache serving a stale bundle.
- **Feature set** — supported input range, functional gaps, edges that confuse rather
  than degrade cleanly.
- **Supply-chain attack** — compromised/typosquatted/`postinstall` dependencies, a
  poisoned publish, leaked tokens, unpinned/ignored lockfiles, no provenance.
- **Rollback** — can you revert, how fast, is it rehearsed, does a cache or a migration block it.
- **Observability** — is there *any* signal a failure happened, or is the surface blind?
- **Accessibility** — keyboard, screen-reader labels/roles/state, contrast, focus management.
- **Audit & compliance** — audit trail for sensitive actions, data residency/retention, licences.
- **Marketplace review** — submission rejection/latency, manifest/permissions, third-party policy gates.
- Plus **data & state**, **auth & session**, **security & access**, **users & comms**.

A finding backed by evidence ("read the stream handler: a dropped connection ends
the stream as a success") is worth far more than a guess. Forward-looking gaps
are still legitimate — just label them honestly so a reader knows what's
confirmed and what's a hypothesis. **When the code can't tell you and you're not
sure, ask the user** — surface what's in/out of scope for them and ask what they
are actually worried about; their concerns are first-class scenario seeds.

#### Phase C — Synthesize findings into scenarios

Turn the Phase A/B findings into concrete, observable failure scenarios — "half
of checkout requests 500 and nobody notices for an hour", not "reliability risk".
Apply the pre-mortem lens: *it's a week after release and it went badly — given
what you found, what's the headline?*

Fold in two more sources so nothing slips through:

- **The user's seed**, if they brought a "what could go wrong" list — bullets
  under loose themes, no scoring, some duplicates (e.g. "client can't reach the
  service" / "connection error" / "window won't open" are often one failure seen
  three ways). That list *is* a breadth pass: ingest every item, dedup and merge
  overlaps, give each a short title, and tell the user what you merged or parked
  so nothing they raised silently vanishes.
- **The catalog**, for categories the code walk didn't surface — provoke a few
  scenarios you'd otherwise miss.

Give each scenario a short, stable **title** (its identity across re-runs) and
note the Evidence behind it for your own confidence; aim for breadth first: 8–15
candidates is healthy before you triage in step 3.

### 3. Pick the scenarios worth analysing

You rarely have time to fully analyse every scenario, and you shouldn't try —
most of the value is in a few. Rank by gut-feel **likelihood × impact** and take
the top few deep. If the user gave a time box ("we have 30 minutes"), respect
it: better to fully answer three scenarios than half-answer ten. State which
ones you're carrying forward and which you're parking, so nothing important
silently disappears.

Also capture **known limitations** — deliberate product behaviours users will hit
and ask about (a feature only works in one mode, some content can't be edited in
place, no result for certain inputs). They aren't bugs to fix, so they don't need the deep
four-field analysis, but they belong in the report's **Known Limitations** list,
each with the answer/workaround support should give. Surfacing them is cheap comms
insurance.

### 4. Analyse each scenario

For every scenario you carry forward, write **four fields** — the shape of each
scenario block in the report. All four get an answer *per item*, grounded in what
you read in step 2, not hand-waved:

1. **The issue** — what's observed in prod, told as if it already happened.
2. **The cause** — what broke and why.
3. **What can be done?** — prevent / mitigate / detect + first response.
4. **Worth doing?** — the verdict and its reasoning.

Severity is a single **High / Med / Low** the writer judges per scenario on its
likelihood, impact, and detectability (the harder a failure is to detect, the
worse it scores — silent failures rot). It's a judgement call, not a computed
number; `references/scoring.md` is the mental model behind the call, not a table
to print. The severity leads the scenario heading (`### [High] <title>`) and the
summary-table row.

**The issue.** The headline as if it already happened — what users or on-call
actually observe ("the sidebar won't open for anyone", "highlights land on the
wrong words"), not the internal cause. One or two sentences.

**The cause.** Trace the chain back to a root cause, not the first
symptom. "Checkout 500'd" → "a downstream call timed out" → "the new code calls
it synchronously in the request path with no timeout, and it got slow under
load." Name the actual mechanism. If several causes are plausible, list them —
pre-mortems often reveal that one symptom has multiple independent triggers.

**What can be done?** Reducing likelihood is the first lever, but a complete
answer also covers blast radius and detection, because they cost different
amounts and pay off differently. Keep the field readable — weave prevent /
mitigate / detect into a sentence or two rather than printing three sub-headings:

- **Prevent** — cut the likelihood: stop the cause from happening (add a timeout,
  gate behind a flag, add a migration dry-run, pin the dependency version).
- **Mitigate** — soften the blow when it happens anyway (degrade gracefully,
  serve a cached value, fail open/closed deliberately, make it reversible).
- **Detect & troubleshoot fast** — make sure you find out quickly *and* can act:
  an alert/metric/log, plus the **first-response** path (the observable symptom →
  where to look → the immediate lever, e.g. the kill switch or rollback). A
  pre-mortem should leave on-call able to triage fast, not just know a risk exists.

A strong answer usually combines them: prevent what you can cheaply, mitigate the
rest, and always have a way to detect and a first move. Be concrete — "alert on
checkout 5xx > 1% over 5 min, page on-call; first check the downstream latency
dashboard; lever = flip the `sync-checkout` flag off", not "improve monitoring".

**Worth doing?** This is where pre-mortems earn their keep — they're a
prioritisation tool, not a worry-generator. Weigh the fix against the risk using
the Likelihood × Impact × Detectability mental model in `references/scoring.md`
(the harder a failure is to detect, the more it's worth fixing, because silent
failures rot). Land on one of:

- **Do before launch** — high exposure, fix is cheap, or the failure is severe
  and silent. A release blocker.
- **Do soon / fast-follow** — real but survivable; ship with a known gap and a
  tracked ticket.
- **Accept** — low likelihood or low impact and the fix costs more than it's
  worth. Record *why*; an explicit, reasoned "we chose to live with this" is a
  legitimate and valuable pre-mortem outcome.
- **Done** — already handled (mitigation shipped, observability in place, WIP PR
  linked). Keep the scenario with this verdict for the audit trail rather than
  dropping it.

Always state the reasoning in the writer's voice, not just the verdict — and fold
in current status (implemented / WIP + PR link / accepted-and-why). "Worth it:
silent (users see stale balances, never an error), hits everyone after a deploy,
and the fix is a one-line cache-bust — do before launch."

### 5. Write the report

Produce a structured markdown report using the template in
`assets/report-template.md`. The format is **prose, told as a narrative** — the
scenarios are four-field blocks, not table rows. **Quick Context is the one
prose-heavy section**; everywhere else stay tight (a sentence or two per field).
Fill it in this order:

1. **Header** — title `# <release> — Launch Pre-Mortem`, then a **Repo** line (the
   release repo as a GitHub link, `[owner/name](<repo-url>)`) and the **Launch**
   date. Ask the user for the org/URL if you don't know it; don't guess an org.
2. **Purpose** — the standard pre-mortem framing paragraph + the **Ground rule**
   (the in/out-of-scope line from step 1, with a concrete example for this project).
3. **Quick Context** — a few short narrative paragraphs: what the system is, its
   parts, what it talks to, how it ships. Name the related repos inline as GitHub
   links. This makes the report read standalone.
4. **Critical Constraints** — the parts you don't control, one **bold-named**
   constraint per bullet with a sentence of explanation. This is where the
   riskiest scenarios live.
5. **Scenario Analysis** — open with the **slim summary table** (`# · Severity ·
   Scenario · Verdict`, ordered High → Med → Low and **numbered 1..N** in that
   order), then one **numbered four-field block per scenario** in the same order,
   heading `### 1. [High] <title>`. The number is display order (it matches the
   table row); the **heading title** is the scenario's stable identity for merges,
   not the number. Each block is **The issue / The cause / What can be done? /
   Worth doing?**. Link tickets/PRs inline.
6. **Known Limitations** — deliberate behaviours users will hit, each with the
   answer/workaround support should give. Not four-field blocks; a plain list.
7. **How to update this doc** — the merge footer from the template.

There is **no scoring table and no separate action-plan table** — severity is a
single `[High|Med|Low]` per scenario and the action lives inside "What can be
done?" / "Worth doing?". (If the user explicitly wants tracking, the verdict
column of the summary table carries it.)

**Filename: `PRE-MORTEM-<YYYY-MM-DD>.md`** — dated, date only, no time component.
Get the date from the shell (`date +%F`) rather than guessing. Save it in the repo
root or next to the release notes (honour a different name if the user asks).

**Re-running merges into the existing file; it does not overwrite or re-date it.**
If a `PRE-MORTEM-*.md` already exists for this release, read it first and reconcile
rather than regenerating from scratch or creating a second dated copy:

- **Update the existing file in place.** If the team treats the filename date as
  the run date, rename the file to today; otherwise leave the filename as-is.
- **Match scenarios by their heading text.** Same scenario → update its summary row
  and its four-field block in place (reconcile severity and verdict to current
  reality); a genuinely new failure mode → add a fresh block + row. Don't drop or
  silently rename existing scenarios.
- **Preserve prior scenarios.** Carry forward what was analysed before, especially
  Accepted risks and Known Limitations — nothing silently drops out between runs.
- **Retire, don't delete.** A scenario that no longer applies (fix shipped, the
  causing code is gone) flips its verdict to **Done** with a one-line reason
  (`fixed in <sha>`, `code path removed`). Keep the audit trail.

Tell the user the path you wrote and whether you created or merged.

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
- **Dressing guesses as facts.** A verified scenario and a hunch are worth
  different amounts. Say which is which in the prose — "read the stream handler:
  a dropped connection ends the stream as a success" vs "forward-looking, not yet
  exercised". A guess marked as such is fine; a guess presented as confirmed
  quietly corrodes trust in the whole report.
- **Fantasy scenarios.** Stay realistic. A pre-mortem that spends its budget on
  cosmic-ray bit-flips and region-wide cloud outages is theatre. Favour failures
  that are plausible *for this release* and that someone can actually act on —
  the scope ground-rule from step 1 is your filter.
- **Guessing instead of asking.** When the code can't answer it and you're not
  sure, ask the user — including, plainly, "what are you most worried about
  shipping this?" Their concerns are often the highest-signal scenarios, and a
  short question beats a confident fabrication.

## Reference files

- `references/failure-modes.md` — catalog of release failure modes by category.
  In step 2 it's the **Phase B** deep-dive checklist (walk each area against the
  code) and a **Phase C** provocation for categories the code walk didn't surface.
  Read it before the deep-dive.
- `references/scoring.md` — the Likelihood × Impact × Detectability mental model
  behind the single `[High|Med|Low]` severity in step 4. Read it when weighing
  whether a fix is worth doing; it's the reasoning behind the call, not a table to
  print.
- `assets/report-template.md` — the canonical-report template for step 5: a single
  per-release doc (`PRE-MORTEM-<YYYY-MM-DD>.md`) in prose — Purpose, Quick Context,
  Critical Constraints, a slim `Severity · Scenario · Verdict` summary table, then
  one four-field block (**The issue / The cause / What can be done? / Worth
  doing?**) per scenario ordered High → Med → Low, and a Known Limitations list.
  Re-runs **merge** into it — read the "How to update this doc" footer in the
  template before editing an existing report.
