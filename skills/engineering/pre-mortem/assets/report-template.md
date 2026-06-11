# <release / change name> — Launch Pre-Mortem

**Repo:** <release repo as a GitHub link · short note — e.g. "[\<owner\>/\<repo\>](\<repo-url\>) (published in the X marketplace)"> · **Launch:** <target launch date — e.g. "Jun 23, 2026">

## Purpose

A pre-mortem is an exercise in identifying likely risks to a launch before they occur. We imagine it is one week after launch and something is on fire, then we work backwards to determine what broke, why, and whether it was worth preventing.

**Ground rule:** Keep it realistic. We focus on actionable technical risks (e.g. <a concrete example from this project — "character-offset drift or SSE stream failures">) rather than global infrastructure outages.

## Quick Context

<2–5 short paragraphs of narrative prose: what the system is, its parts, how they fit together, what it talks to, and how it ships — so the report reads standalone. Cover the moving pieces a reader needs to follow the scenarios: the host platform, the published/independently-deployed surfaces, the auth flow, the backend it calls, and any contract pinned at publish time. Name the related repos inline as GitHub links. This is the one prose-heavy section — the scenarios below stay tighter.>

## Critical Constraints

These are the parts we do **not** control — where the risk concentrates. <One bold-named constraint per bullet, each followed by a sentence or two of plain explanation. These are the seams the riskiest scenarios live on.>

- **<Backend dependency>.** <e.g. rate limits / slow models surface as unexplained errors or infinite spinners.>
- **<Host platform>.** <e.g. the host owns the editor + SDK; their changes can break us; sandboxed APIs; allowed-hosts/CSP.>
- **<Manual publishing / deploy mechanism>.** <e.g. single artifact, no canary or per-user pinning; rollback needs re-review and is slow.>
- **<Independently-deployed surface>.** <e.g. a sidebar/app deploys on its own cadence and can change the contract under the live release.>
- **<Network path>.** <e.g. corporate proxy / firewall / CDN-cache state we don't control sits between the user and our hosts.>

## Scenario Analysis: What Went Wrong?

Below are the imagined failure scenarios, told as if they already happened and rated **High / Med / Low**. Severity is judged by the writer per scenario on its likelihood, impact, and detectability.

### Summary

> A slim at-a-glance table — number, severity, the scenario, and a one-line
> verdict. Scenarios are **numbered** (display order, High → Med → Low); the `#`
> matches the scenario block heading below. The **heading text** is each
> scenario's identity for merges (don't rename or renumber on re-run — the number
> is display order, not an ID). Keep it to four columns; the analysis lives below.

| # | Severity | Scenario | Verdict |
|---|----------|----------|---------|
| 1 | High | <scenario, short> | <Do before launch — one-line reason> |
| 2 | Med | <scenario, short> | <Do soon — one-line reason> |
| 3 | Med | <scenario, short> | <Done — already handled> |
| 4 | Low | <scenario, short> | <Accept — one-line reason> |

<Verdict vocabulary, kept in the prose: "Do before launch" (blocker), "Do soon" / "fast-follow" (real but survivable), "Accept" (live with it, say why), "Done" (already in place — keep it for the audit trail). A deliberate product behaviour goes in **Known Limitations** below, not here.>

---

### 1. [High] <Scenario title — the headline, as if it already happened>

**The issue:** <what users/on-call observe in prod, one or two sentences.>

**The cause:** <root cause, past the first symptom — the actual mechanism. If several triggers are plausible, name them.>

**What can be done?** <prevent (cut the likelihood) · mitigate (soften the blow / make reversible) · detect + first response (the signal and the immediate lever). Be concrete and grounded in what you read; not "improve monitoring".>

**Worth doing?** <verdict + reasoning in the writer's voice — weigh likelihood, impact, detectability and the cost of the fix. State what's already implemented, WIP (link the PR), or accepted-and-why. This is the deliverable, not the worry.>

---

### 2. [Med] <Scenario title>

**The issue:** <…>

**The cause:** <…>

**What can be done?** <…>

**Worth doing?** <…>

---

<repeat one numbered block per scenario (3., 4., …), ordered by severity (High → Med → Low), the number matching the summary table row. Link related tickets/PRs inline in "What can be done?" or "Worth doing?" — no separate table.>

## Known Limitations

> Deliberate product behaviours users will hit and ask about — not bugs to fix.
> Surfacing them is cheap comms insurance: list each with the answer/workaround
> support should give. These do **not** get the four-field treatment.

- <e.g. only one plugin window can be open at a time — the host allows one.>
- <e.g. the tool only analyzes selected elements; nothing runs without a selection.>
- <e.g. a feature is unavailable outside the host's edit mode.>

---

> **How to update this doc.** This file is the single canonical pre-mortem for
> this release (`PRE-MORTEM-<YYYY-MM-DD>.md`). A re-run **merges into it** rather
> than starting over or creating a new dated copy:
>
> - **Find the existing file first** and update it in place; bump the date in the
>   header (and rename the file to today if the team treats the filename as the
>   run date).
> - **Match scenarios by their heading text, not their number** — the number is
>   display order and re-flows when severity changes or a scenario is added. Same
>   scenario → update its summary row and its four-field block in place (reconcile
>   severity and verdict to current reality); a genuinely new failure mode → add a
>   new block + row, then renumber 1..N in severity order. Don't drop or silently
>   rename existing scenarios.
> - **Preserve prior scenarios** — especially Accepted risks and Known Limitations;
>   they carry forward unless explicitly resolved.
> - **Retire, don't delete.** A scenario that no longer applies flips its verdict to
>   "Done" with a one-line reason (`fixed in <sha>`, `code path removed`) — keep the
>   audit trail rather than removing the row.
