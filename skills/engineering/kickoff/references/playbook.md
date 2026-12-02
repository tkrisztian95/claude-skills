# Project playbook

How I start a project and run it, and why each part is there. The `kickoff`
skill drives the first part; the `AGENTS.md` that `init-agents` writes carries
the rest as rules an agent follows. This page is for a person: read it to
understand the process, or to decide what to drop on a small project.

The process rests on one idea. Writing code is cheap, especially with an AI
agent doing most of it. What is expensive is code that drifts from what was
decided, or that quietly settles a question nobody saw. So decisions are
written down and accepted before the code that depends on them, and every
change is visible in a diff before it merges.

```mermaid
flowchart TB
    charter["Charter<br/>purpose, goals, owners"] --> guidance["Guidance<br/>AGENTS.md, ADR skeleton"]
    guidance --> adrs["Foundation ADRs<br/>one at a time, each accepted"]
    adrs --> scaffold["Scaffold and CI"]
    scaffold --> slice["First vertical slice"]
    slice --> router{"Architectural<br/>decision needed?"}
    router -- yes --> adr["ADR<br/>propose → resolve open questions → accept"]
    adr --> feature
    router -- no --> feature["Feature track<br/>spec or approved plan"]
    feature --> pr["Branch → small commits → draft PR"]
    pr --> merge{"I say merge"}
    merge --> router
```

## Starting a project

A project starts in this order. Each step ends with a decision that is mine,
and the next step does not begin until I have made it.

1. **Brief** (only when there is one). An outside brief, such as a take-home
   task or a client specification, is saved word for word as `docs/task.md`
   and never edited. Everything later can be checked against the original
   wording, not against someone's summary of it.
2. **Charter.** One page, `docs/charter.md`: purpose, goals, non-goals, success
   criteria, constraints, owners, and how much process the project gets. It
   comes before any architecture decision because a decision needs something
   to be judged against. "Should this be two services?" has no answer until
   the goals and the constraints are written down. The owners section becomes
   `.github/CODEOWNERS`, so who decides and who reviews is settled before the
   first pull request, not during it.
3. **Guidance.** `AGENTS.md` and the ADR skeleton, written by `init-agents`.
   The rules are in the repo before the agent writes anything else, so the
   same rules apply from the first decision on.
4. **Foundation ADRs.** The decisions that must exist before code: runtime and
   framework, module layout, the core domain contract, the error model, the
   external API, the UI approach. One ADR at a time, each accepted by me. The
   list is short on purpose: only what must be decided now. Decisions that can
   wait are named and left.
5. **Scaffold** and CI. Starter projects that match the accepted ADRs and
   nothing more, plus a pipeline that builds and verifies them. From here on a
   broken build is noticed by a machine.
6. **First vertical slice.** One thin path through every layer, end to end,
   with tests. It is the first proof that the decisions fit together. If they
   do not, this is the cheapest moment to find out.
7. **Feature track.** Once the architecture stands, the remaining work is
   features. On the full process level they go through written specs; on the
   light level, through approved plans.

Code comes at step 5, not step 1. In the hours before that, the output is a
handful of short documents. They are what makes it possible to review the code
afterwards against something other than a feeling.

## Two tracks and the router

Every piece of work is one of two kinds, and each kind has its own track.

- **An architectural decision** changes structure, a contract between parts, a
  technology, or a rule that cuts across the codebase. It goes through an ADR.
- **A feature or behaviour change** works within the decisions already
  accepted. It goes through the feature track: a written spec when the project
  uses OpenSpec, otherwise a plan that I approve before anything changes.

A feature that needs a new architectural decision stops, runs the ADR track
for that decision, and then continues.

The two artifacts answer different questions. An ADR answers "why is the
architecture like this?" and is fixed once accepted. A spec or plan answers
"what are we about to build, and how?" and is done when the change merges.
Mixing them dilutes both: either every feature becomes an ADR, or decisions
hide inside feature plans.

One rule holds on both tracks and on every process level: **nothing
non-trivial changes without a plan I approved first.** The plan says what
changes, where, in what order, and how a failure would be noticed. A project
without OpenSpec still plans; the agent shows the plan in an approval dialog
(or in the issue) and waits for my yes. With OpenSpec the proposal files are
the plan, and I review them in OpenSpecUI, a browser view of `openspec/`.

## ADR rules

- **Open questions come before acceptance.** A proposed ADR lists every gap,
  edge case and unsettled choice it could find, each with options and a
  recommendation. I answer them, the answers are folded into the decision, and
  only then is it accepted. This is the single most useful rule in the
  process: it turns the places where an agent would have guessed into
  questions I get to answer. "What is the output type?" and "what if a step
  fails?" asked before acceptance are worth more than any amount of review
  after.
- **The agent never accepts its own ADR.** It proposes, summarises the decision
  and the alternatives that lost, flags claims that come from outside the
  charter, and waits.
- **An accepted ADR is never rewritten.** To change a decision, write a new
  ADR. The old one keeps its body; only its status line says it was amended or
  superseded. The history of why things are the way they are stays readable.
- **Accepting updates the diagrams.** The diagrams and the README change in the
  same commit as the acceptance, so the docs never describe a decision that
  was replaced. Where the code does not match yet, the diagram says so.
- **If the code proves the ADR wrong, stop.** Propose a new or amended ADR
  instead of quietly building something else.
- **An ADR that conflicts with the charter stops** until one of them changes.

## Git and pull requests

- **Small commits, one per logical step.** Each builds and passes tests on its
  own. If the message needs "and", it is two commits. A reviewer can follow
  the work in the order it was done.
- **One kind of work per branch and pull request.** An ADR, a feature, and a
  change to the working agreements each get their own. A pull request then
  asks for one decision: accept this ADR, or merge this feature.
- **Every pull request opens as a draft.** I mark it ready. An agent's "done"
  is a claim until I have looked.
- **Stacked pull requests are allowed.** A feature may branch from its ADR
  branch instead of waiting for the ADR to merge.
- **Screenshots are proof.** A change that affects what the user sees attaches
  screenshots of the branch running: before and after for a change, one per
  scenario for something new.
- **Merge only on my instruction.** Green CI, an approving review and "looks
  good" are not that instruction.
- **During kickoff, the charter, the ADRs and the scaffold go straight to
  `main`.** There is nothing to protect yet and each step is already approved
  one at a time. Branches and pull requests start with the first slice.

## Working with an AI

With an agent writing most of the code, the process is the control.

- **Decisions stay with me.** The agent recommends; I decide the scope, accept
  the ADRs, approve the plans, and merge. Taking a recommendation as proposed
  is still my decision, because I read it before accepting it.
- **Record where I overrode the agent.** When I choose differently from the
  recommendation, or set a direction it had not proposed, that goes into
  `docs/ai-usage.md`: what was proposed, what I decided, where it is recorded.
  It is the honest answer to "what did the AI do and what did you do?".
- **Review the code in the pull request diff, not in the chat.** The chat shows
  prompts and decisions. The diff shows what will actually merge.
- **Make changes show up in diffs.** Generated contracts, catalogs and schemas
  are committed, and the build fails when they are stale, so a change to an
  interface cannot merge unseen.
- **Check claims against the code.** When the agent says "adding this needed no
  change over there", ask it to show that. Now and then, ask it to compare the
  code against the ADRs and report drift; fix drift on its own branch.
- **Keep the raw sessions.** Session exports go into a gitignored `ai-logs/`
  folder. They are the record of how the work was steered.

## When the process fails, it becomes a rule

The process is not designed up front and then obeyed. It grows from failures.
Each time the workflow goes wrong (an ADR accepted with questions still open,
implementation started before the proposal was committed, two kinds of work in
one pull request, a pull request opened as ready) the fix is not only to
correct that instance. The fix is a new line in `AGENTS.md` that would have
prevented it, on its own branch, with nothing else in the pull request.

Two things follow. The rules stay short, because each one exists for a failure
that actually happened. And the rules file is itself reviewed: a change to how
the agent works is a decision like any other.

## What to scale down

This is more process than a small project needs. How much to use follows the
risk, not the habit. The process level in the charter is the dial.

On the **light** level:

- ADRs for cross-cutting decisions only. A decision that stays inside one
  module goes in the plan for the change.
- No written spec per feature. A plan, approved in the chat or the issue, is
  enough.
- No AI usage record, unless someone will ask how the project was built.

Leave for later, until there is a real need: independent release units,
committed contract files, a second test layer.

**What stays on every level** is the review gate:

- the purpose of the project written down before the architecture;
- decisions written down before the code that depends on them;
- a plan approved before any change;
- every change visible in a diff, merged only by me.

Drop those and the rest is ceremony.
