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

## 3. Compatibility, versioning & integration

- A backend change ships before/after the client and breaks the contract for
  anyone on the old version (you can't force every client to update instantly).
- An API change is breaking for an existing consumer you forgot about.
- A shared library/SDK bump pulls in a breaking transitive change; a dependent
  pins an old version and silently misses a fix, or auto-updates into a break.
- Old and new versions run simultaneously during a rolling deploy and disagree
  about a contract (message shape, enum value, flag semantics).
- **Host-platform integration**: the platform you embed into (iframe host, app
  SDK, plugin API, editor model) changes underneath you — a new sandbox policy,
  a changed DOM/document shape, a deprecated SDK method — and breaks extraction,
  messaging (postMessage/IPC), or rendering. You don't control their release.
- The handshake between two of *your* components breaks: plugin ↔ sidebar, app ↔
  worker, client ↔ adapter — a version skew, a renamed event, a dropped field.

## 4. Delivery, rollout & rollback

- The deploy pipeline itself fails partway, leaving a mix of old and new.
- **Packaging/distribution**: the wrong artifact is built or uploaded; a manual
  upload step (workflow_dispatch, marketplace submit) is skipped or done from the
  wrong branch; an unchunked/oversized bundle blows a size or load-time limit; the
  build embeds a secret or a dev endpoint.
- A config / env var / secret is missing, wrong, or not propagated to all
  environments; works in staging, breaks in prod.
- The feature flag defaults the wrong way, or the kill switch doesn't actually
  disable the feature.
- **Rollback**: no safe rollback, or rollback re-introduces the bug it was meant
  to fix, or rollback is blocked because a migration already ran, or rollback
  requires a full rebuild/re-upload and isn't rehearsed, or a CDN/host caches the
  bad bundle so the rollback doesn't actually reach users.
- Canary/staged rollout isn't wired up (single app definition, no per-customer
  pinning), so a bad change hits 100% of installs at once.

## 5. Performance & scale

- Works fine at test volume, falls over under real load (N+1 query, missing
  index, unbounded memory, hot lock).
- A new synchronous call in a hot path adds latency or a new failure dependency.
- Resource limits hit at scale (connection pool exhaustion, rate limits, disk,
  memory, file handles).
- A change amplifies traffic to a downstream service (retry storm, thundering
  herd on cache miss).

## 6. Dependencies, third parties & supply chain

- A downstream service or vendor you call is down, slow, or rate-limited and the
  new code has no timeout, retry budget, or degraded mode.
- A partial failure leaves the system in a half-applied state.
- A third-party change (API deprecation, quota cut, cert expiry) lands around the
  same time and gets blamed on / interacts with your release.
- **Supply-chain attack**: a dependency (or a transitive one) is compromised,
  typosquatted, or ships a malicious `postinstall`; a new/bumped package pulls in
  hostile code or a known CVE. The release is the moment that code first runs in
  prod or in users' browsers.
- The build/publish pipeline is the attack surface: a leaked npm/registry token
  publishes a poisoned version, a compromised CI step injects code, or a secret
  gets baked into the published bundle.
- Integrity gaps: unpinned versions or a stale/ignored lockfile mean you can't
  prove what actually shipped; no provenance/signature on the artifact.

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
- No telemetry at all (no error/usage beacon) on the surface that's launching, so
  you can't even tell whether a failure is widespread or a one-off.

## 10. Environment & cross-platform

The release runs in environments you don't fully control or test in.

- Works in one browser/OS/host build but not another (Safari vs Chrome, desktop
  vs web client, an older host version still in the field).
- Third-party storage partitioning / cookie policy (Safari ITP, Chrome changes)
  breaks auth, silent token refresh, or persisted state in an embedded/iframe
  context.
- Network reality: proxy, firewall, VPN, content blocker, or offline/flaky
  connection breaks loading or long requests.
- Stale cache at any layer — CDN, host platform, or the user's machine — serves an
  old bundle/asset after you ship, so the fix or feature never reaches them.
- Locale, timezone, input method, or screen size the author never exercised.

## 11. Feature set & functional gaps

The feature ships but doesn't do what users expect across the real input range.

- A supported input type is handled wrong or not at all (e.g. one content format
  works, another is mangled) while the happy path looks fine in the demo.
- A capability users will reasonably expect is silently missing, so they assume
  it's broken rather than out of scope.
- An edge of the feature set (empty, huge, nested, locked, read-only, concurrent
  edits) produces a confusing result instead of a clear "not supported".
- Known limitations aren't surfaced in-product, so each one becomes a support
  ticket. (Capture these as `Accept` / by-design rows — see the SKILL.)

## 12. Accessibility

Often skipped under launch pressure, and a real source of blocked users + risk.

- Keyboard-only users can't reach or operate a control (no focus, focus trap,
  invisible focus order); the feature is unusable without a mouse.
- Screen readers get no label/role/state (unlabeled buttons, missing ARIA, status
  changes not announced), so the flow is opaque to assistive tech.
- Insufficient colour contrast, text that doesn't scale/zoom, or meaning conveyed
  by colour alone.
- A new modal/overlay/highlight breaks focus management or hides content behind
  another layer.

## 13. Audit, compliance & licensing

- No audit trail for a sensitive action (who did what, when), or the action isn't
  logged in a way that survives the incident.
- Data residency / retention / privacy obligations (GDPR, etc.) are violated by
  where data flows or how long it's kept.
- A dependency's licence is incompatible with how you ship it, or attribution/
  licence notices are missing from the released bundle.
- A regulated/contractual control (SOC2, customer DPA) is silently broken by the
  change.

## 14. Marketplace & distribution review

For anything published through an app store / marketplace (plugins, add-ins,
extensions) where a third party gates the release.

- The submission is rejected or held in review past the launch date (policy
  violation, requested permissions too broad, metadata/screenshots wrong).
- A required manifest field, permission scope, or version-approval step is missing
  or misconfigured, so the listing won't update.
- Review latency is itself the risk: you can't hotfix on your own schedule because
  every update re-enters a review queue.
- The marketplace's own policy or API changes (new requirements, deprecated
  capability) block or break the listing.

---

When a scenario doesn't fit any category above, that's a signal — add it anyway
and note the new category. The catalog is a starting prompt, not a ceiling.
