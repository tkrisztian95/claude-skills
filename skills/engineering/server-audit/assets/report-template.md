# Security audit — <hostname>

**Audited:** <YYYY-MM-DD HH:MM TZ> · **Host:** <OS, kernel, hardware model> ·
**Exposure:** <Internet / LAN + VPN / LAN-only, plus "presumed, needs check: …" when it hinges on something unverified>  
**Root access during audit:** <passwordless sudo / ran as root / none: N checks skipped>  
**Previous audit:** <link to previous report, or "none">

> Read-only audit; nothing was changed on the host. This file describes the
> host's weak spots, so don't commit it to a public repo.

## Summary

<2–4 sentences: overall posture, the top 1–3 risks, and the suggested order of
work. If Lynis ran, quote its hardening index here.>

| # | Severity | Finding | Evidence | Status |
|---|----------|---------|----------|--------|
| 1 | Critical | <short stable title> | Confirmed | Open |
| 2 | High · needs check | <title> | Needs check | New |
| 3 | Medium | <title> | Confirmed | Still open |

<Status: Open (first audit) / New / Still open / Regressed / Fixed, optionally
"split from <old title>" / "merged into #N". Number in display order,
Critical → Low.>

## Already good

- <one bullet per thing that's correctly configured; keep it short>

## Changes since <previous date>

<Only on re-runs. Fixed: …, New: …, Regressed: …, Still open: N findings.
**Corrections:** facts the previous report got wrong. Omit this section on the
first audit.>

## Findings

### 1. [Critical] <title>

- [ ] <one-line action, e.g. "Restrict ufw rules to LAN + tailscale0">

**Evidence (<Confirmed | Needs check>):** <the collector line(s) or command
output, secrets redacted>

**Why it matters:** <1–2 sentences, specific to this host and its exposure.>

**Fix:**
```bash
<exact commands / config>
```
**Verify:** <command that proves it worked>. **Risk:** <lockout / breakage
notes, e.g. "keep an SSH session open">.

### 2. [High] <title>

<same shape>

## Not checked

- <areas skipped for lack of root, or that need an external test, with how to
  check them>

## Suggested order

1. <finding #, one line why first>
2. …
