# Release Failure-Mode Catalog

Use this to provoke concrete scenarios during the pre-mortem brainstorm (step 2).
It's organised by **category** — the kinds of things that break when software
ships. Most release failures live at a boundary or in a thing your tests don't
exercise (real data, real load, the deploy itself, someone else's service),
which is exactly why they reach production.

Don't read this list to the user. Use it as a prompt for *yourself*: for each
category, ask "how would *this* release fail here?" and turn the relevant ones
into concrete, observable scenarios ("X happens, and Y person notices when Z").
Skip categories that don't apply.

## 1. Correctness & regressions

- The new code is wrong in an edge case that tests didn't cover (empty input,
  huge input, unusual locale/timezone, concurrency).
- A change fixes one thing and silently breaks an adjacent, untested path.
- A feature flag or config combination you didn't test produces broken behavior.
- Non-determinism: works in CI, fails intermittently in prod due to ordering,
  caching, or races.

## 2. Data & state

The highest-blast-radius category — data damage is often irreversible.

- A migration is slow, locks a table, or times out mid-run and leaves data
  half-migrated.
- A migration is irreversible and the rollback plan doesn't actually restore
  state.
- The new code writes data in a shape the old code (still running during rollout)
  can't read, or vice versa.
- Backfill touches more rows than expected, or corrupts/duplicates/drops records.
- Stale caches serve old data after the shape changed; users see wrong values
  with no error.

## 3. Compatibility & versioning

- A backend change ships before/after the client and breaks the contract for
  anyone on the old version (you can't force every client to update instantly).
- An API change is breaking for an existing consumer you forgot about.
- A shared library bump pulls in a breaking transitive change.
- Old and new versions run simultaneously during a rolling deploy and disagree
  about a contract (message shape, enum value, flag semantics).

## 4. Rollout & deployment

- The deploy pipeline itself fails partway, leaving a mix of old and new.
- A config / env var / secret is missing, wrong, or not propagated to all
  environments; works in staging, breaks in prod.
- The feature flag defaults the wrong way, or the kill switch doesn't actually
  disable the feature.
- No safe rollback, or rollback re-introduces the bug it was meant to fix, or
  rollback is blocked because a migration already ran.
- Canary/staged rollout isn't wired up, so a bad change hits 100% at once.

## 5. Performance & scale

- Works fine at test volume, falls over under real load (N+1 query, missing
  index, unbounded memory, hot lock).
- A new synchronous call in a hot path adds latency or a new failure dependency.
- Resource limits hit at scale (connection pool exhaustion, rate limits, disk,
  memory, file handles).
- A change amplifies traffic to a downstream service (retry storm, thundering
  herd on cache miss).

## 6. Dependencies & third parties

- A downstream service or vendor you call is down, slow, or rate-limited and the
  new code has no timeout, retry budget, or degraded mode.
- A partial failure leaves the system in a half-applied state.
- A third-party change (API deprecation, quota cut, cert expiry) lands around the
  same time and gets blamed on / interacts with your release.

## 7. Security & access

- The change widens access, leaks data across tenants/users, or exposes an
  endpoint that should be authenticated.
- A secret, token, or PII ends up in logs, error messages, or a response payload.
- Permission/role assumptions hold for the author's account but not for other
  roles, orgs, or least-privilege setups.
- New input is a new attack surface (injection, SSRF, deserialization) that
  wasn't threat-modelled.

## 8. Users & communication

- Users are confused by a changed workflow, moved button, or new default; support
  volume spikes.
- A breaking change ships with no migration guide, changelog, or advance notice.
- Documentation, in-app copy, or onboarding still describes the old behavior.
- The change is correct but unexpected, and the surprise itself is the incident.

## 9. Observability & recovery

How you find out, and how you dig out, when anything above happens.

- No metric/alert covers the new failure mode, so it's invisible until a user
  complains (or churns silently).
- No build/version identifier surfaced, so responders can't tell what's running.
- Errors are generic with no code/context, so triage is slow and users can't
  self-serve.
- No runbook, no kill switch, no rollback path rehearsed — recovery is invented
  live during the incident.

---

When a scenario doesn't fit any category above, that's a signal — add it anyway
and note the new category. The catalog is a starting prompt, not a ceiling.
