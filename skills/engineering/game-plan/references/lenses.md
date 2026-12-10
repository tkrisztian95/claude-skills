# Lenses

Each lens is a way to look at the goal that can change the plan. Each comes
with a few questions. First answer them from the code, the tracker and the
docs, with evidence. Ask the user only what is still open, and only the
questions whose answer would change a work item.

Every answer leads to one or more **effects** on the plan:

| Effect | What changes |
|---|---|
| **split** | A step becomes two or more steps |
| **gate** | An external gate goes on the path before a step |
| **blocker** | A "blocked by" relation, to a step or to another team's ticket |
| **reorder** | Steps change places, often so ungated work goes first |
| **new ticket** | A step or side-track ticket that did not exist |
| **cut** | A part moves out of this release, to a later project, or is dropped |
| **guard** | A step gets a skip, check or kill switch it did not have |
| **reuse** | An existing ticket or seam is extended instead of a new one |

## 1. History

What already exists for this goal.

- Was this asked for before, under another name, in another project or team?
  → **reuse**, or a **blocker** on the old ticket.
- Are the tickets marked done really done? Check them against the spec or
  design doc. A part the spec calls a placeholder is not done.
  → **new ticket** or reopen.
- Which PR actually ships which ticket? Read the diff, not the title.
  → drift fixes, **reuse**.

## 2. Gatekeeping

Who has to say yes before a part ships.

- Does any part need a sign-off: security, privacy, legal, compliance,
  product, design, an architecture review, an app store?
  → **gate** before that part, **split** it from the parts that need none,
  **reorder** so ungated parts ship first.
- Who gives the sign-off, and when? Is there a ticket to track it?
  → **new ticket** for the gate, or a **blocker** on the existing one.
- Does a part need a review by another team or code owner?
  → **blocker**, and time for it on the path.

## 3. Rollout

How the change reaches users, and how it is taken back.

- Which switch pattern does the repo already use (a constant, a URL
  parameter, a dev toggle, a remote flag)? Can every step hide behind it?
  → **guard**. A step that cannot hide behind it gets **split** into an
  additive part and a part behind the switch.
- One switch for everyone, or an allowlist per platform, host, tenant or
  user group? A percentage, a beta group?
  → per-target **new tickets** to turn it on, or a **guard** that skips the
  unsafe targets.
- Can it be turned off without a deploy? Is any step irreversible (a data
  migration, a public API, a sent email)?
  → an irreversible step gets its own **split** and a pre-mortem.

## 4. Technical constraints

What the platform, the contract or the data allows.

- Which platforms, hosts or clients behave differently (capabilities,
  sandboxes, missing APIs, offline, size limits)?
  → **split** per platform, **guard** for the weak ones, **new ticket** for
  a host fix.
- Does a shared contract change (API, schema, SDK, adapter, event format)?
  Do consumers ship on their own release cycle?
  → **split** the contract change into its own PR ahead of the consumers,
  **blocker** on the release.
- Is there a performance, quota, storage or cost limit the change can hit?
  → **guard**, or a **new ticket** for the limit.
- What identifies "the same thing" (document, user, tenant, device)? Where is
  that key empty, unstable or shared?
  → **new ticket** for the identity fix, **blocker** on the steps that store
  or match on it.

## 5. Product constraints

What the product needs, and when.

- Which variants are in scope: modes, platforms, plans, languages, review
  types? Only the one in the reference design?
  → **split** per variant, or **cut**.
- Which release or deadline is this for? What is a must-have for it, and what
  can follow?
  → **cut** line: steps before it go in the release project, the rest in a
  backlog project.
- Must it match a reference (another app, a design) exactly, or behaviour
  only?
  → **split** a design pass from the behaviour.

## 6. Dependencies

What must exist first, and who owns it.

- Does a step need work from another team, repo or service?
  → **blocker** on their ticket, or a **new ticket** in their tracker.
- Does it need design assets, copy, translations, content, or data that does
  not exist yet?
  → **gate** or **blocker**.
- Does an older ticket or a parallel project touch the same code?
  → **reorder**, or a "related" relation so the owners see each other.

## 7. Data

What is stored, for how long, and what happens to old data.

- Does the change store new data? Where, keyed on what, for how long?
- Does it need clearing on sign-out, account switch or a reset?
- Does old data need migrating, or can it be dropped?
  → **split** the storage step from the step that reads it, **new ticket**
  for a migration, **gate** when stored content needs a privacy sign-off.

## 8. Size

Whether each step is small enough.

- Can each step merge as one PR that one reviewer reads in one sitting?
- Does a step change two repos, a contract and its consumer, or ship two
  user-visible things?
  → **split** until each step has one gate, one repo and one thing a user or
  developer can see.
