# Worth-It Scoring

A pre-mortem isn't useful until it tells you *what to do about it*. This is the
model for answering the third question — "is it worth doing?" — so the verdict is
reasoned rather than a gut feel that everyone in the room weights differently.

It's a deliberately lightweight take on FMEA (Failure Modes and Effects
Analysis). Don't turn it into a spreadsheet ritual; the numbers exist to force a
conversation and make the reasoning legible, not to be precise.

## The three factors

Rate each scenario on three axes, 1–5.

**Likelihood** — how probable is this failure for a real customer in the wild
(not in your test env)?

| Score | Meaning |
|-------|---------|
| 1 | Rare edge case; needs an unusual setup |
| 3 | Plausible; will hit some customers |
| 5 | Near-certain; most customers will hit it |

**Impact** — how bad is it for the customer when it happens?

| Score | Meaning |
|-------|---------|
| 1 | Cosmetic / minor annoyance |
| 3 | Workflow blocked, but recoverable; customer can work around it |
| 5 | Data loss, security exposure, or total inability to use the integration |

**Detectability gap** — how hard is it for *you* to find out it happened?
Counter-intuitively, a higher score is *worse* here: a silent failure you only
learn about from a churned customer is far more dangerous than a loud one that
pages you in minutes. This axis is the one teams routinely forget, and it's
often the deciding factor.

| Score | Meaning |
|-------|---------|
| 1 | Loud — telemetry/alerts surface it within minutes |
| 3 | You'd notice eventually via dashboards or a support ticket |
| 5 | Silent — customer experiences it, you have no signal at all |

## Putting it together

Compute a rough **risk score = Likelihood × Impact × Detectability** (1–125).
Use it to sort, not to decide by threshold alone — a 5×5×1 (loud, severe,
certain) and a 5×1×5 (silent, trivial, certain) both score 25 but call for very
different responses. The number gets the scenario onto the right shelf; judgment
picks the action.

Then weigh against **fix cost** — engineering effort, schedule risk, and any new
risk the fix itself introduces. The verdict is a trade between risk and cost:

- **Do before release (blocker)** — high risk *and* tractable fix, or any
  scenario with Impact 5 that is also silent (Detectability 5). Severe + silent
  is the worst quadrant: the customer is hurt and you won't even know. These
  almost always justify a fix or at least a detection hook before ship.
- **Do soon / fast-follow** — meaningful risk but the fix is costly or the
  failure is survivable and recoverable. Ship with a tracked ticket and, ideally,
  a detection hook so you'll know if it bites before you get to it.
- **Accept** — low likelihood or low impact, and the fix costs more than the
  exposure. Write down *why*, including the scores. A documented, deliberate
  acceptance is a real pre-mortem outcome — it means the team chose with eyes
  open instead of being surprised later.

## A useful shortcut

If you can't afford to fix a scenario before release, ask the cheaper question:
**can I at least detect it?** Adding a log line, an error beacon, or a health
check is usually an order of magnitude cheaper than the real fix, and it
converts a silent, slow-burning failure into a loud one you'll catch on day one.
Lowering the Detectability score is frequently the highest-leverage move a
pre-mortem produces.
