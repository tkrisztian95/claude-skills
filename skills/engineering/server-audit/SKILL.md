---
name: server-audit
description: >-
  Read-only security audit of a Linux host — a Raspberry Pi, homelab box, VPS
  or any Debian/Ubuntu-family server — that writes a timestamped, prioritised
  hardening report and only changes anything later, one approved fix at a time.
  Collects facts with a bundled read-only script (open ports, firewall, effective
  SSH config, sudo/docker privilege, fail2ban, unattended-upgrades coverage,
  pending reboots, running services, Docker containers and hardcoded compose
  secrets, sysctl, VPN/tunnels), weighs every finding by real exposure, and
  diffs against the previous report to show drift. Use whenever the user asks
  "how can I secure my Pi/server", "audit / harden / lock down this box", "is my
  server secure", "check open ports", "security review of my homelab", "what's
  exposed", "re-run the security audit", or "/server-audit" — even if they never
  say "audit", as long as the goal is the security posture of a host rather than
  reviewing code.
allowed-tools: Bash(bash ${CLAUDE_SKILL_DIR}/scripts/collect.sh *)
---

# Server Audit

Audit a Linux host's security posture, write a dated report, and help fix it
safely. The audit itself is **read-only**. Nothing on the host changes unless
the user explicitly asks for a specific fix, and then only one fix at a time,
with lockout safeguards.

This is about the **host** (network exposure, accounts, services, updates,
containers). For reviewing a code diff, use a code-review skill instead.

## Ground rules

- **Read-only until asked.** Collecting and reporting never modifies config,
  installs packages, restarts services, or runs `apt update`. Offering fixes is
  fine; applying them needs a clear "yes, do X" from the user.
- **Never print secrets.** Report a hardcoded password as "`MYSQL_PASSWORD` is a
  literal, 8 chars, matches a common default", never its value. The same goes
  for login/enrollment URLs and tokens that tools print (e.g. Tailscale's "Log
  in at: https://…": whoever opens it can claim the node). The bundled
  collector already redacts; keep that discipline when you read files yourself,
  and prefer an app's status command/API over parsing a config that holds a
  secret (`grep -c` for "is it set?", never `cat`).
- **Exposure decides severity.** The same finding (say, SSH open to "Anywhere")
  is Critical on a box with a public IP and Low behind NAT on a home LAN. Work
  out exposure first and weight everything by it. When exposure hinges on
  something unverified (typically a global IPv6 address plus "Anywhere" rules
  behind a router you can't see), grade *that* finding at its potential
  severity, marked `needs check`, and grade the others at the **verified**
  tier, adding "rises to <X> if #N is confirmed" where it matters. Don't let
  one unverified assumption inflate the whole report.
- **Evidence over guesses.** Tag each finding *Confirmed* (seen in collector
  output or a command you ran) or *Needs check* (depends on something you can't
  see from inside, such as the router's IPv6 firewall or port forwards). Don't
  present a hunch as a fact.
- **The report is sensitive.** It's a map of the host's weak spots. Before
  saving it inside a git repo, check whether the repo is public:
  `gh repo view <owner/repo> --json visibility`, or without `gh`,
  `curl -s -o /dev/null -w '%{http_code}' https://github.com/<owner/repo>`
  (200 = public, 404 = private or missing). Either way, suggest a `.gitignore`
  entry (`SECURITY-AUDIT-*`) so a later `git add -A` doesn't sweep it in.
  Don't commit it unless the user asks.

## Workflow

### 1. Scope (one short exchange)

Establish, asking only what you can't infer:

- **Which host?** Default: the machine you're running on. For a remote host, the
  collector runs over SSH (step 2).
- **What is it for, and how is it reached?** Headless or desktop? LAN-only,
  VPN (Tailscale/WireGuard), port-forwarded, or a public VPS? Which services
  must keep working? This prevents "disable avahi" when it powers `host.local`.
- **Where does its config live?** If infra is managed in a repo (compose files,
  Caddyfile, Ansible), fixes go there, not hand-edited on the host. Check for a
  `CLAUDE.md`/README describing the host and read it.
- **Where to save the report?** Default
  `SECURITY-AUDIT-<hostname>-<YYYY-MM-DD-HHMM>.md` in the host's infra repo
  `docs/` folder (if there is one), else the current directory. See the
  sensitivity rule above.

### 2. Collect

Run the bundled collector. It's read-only, uses `sudo -n` only if passwordless
sudo already works, and prints `### <section>` blocks.

```bash
bash ${CLAUDE_SKILL_DIR}/scripts/collect.sh > <scratch>/audit-raw.txt 2>&1
```

Keep this exact form (`bash ${CLAUDE_SKILL_DIR}/scripts/collect.sh …`): the
skill's `allowed-tools` pre-approves it, so it runs without a permission
prompt. Only this local form is pre-approved. The SSH form below still
prompts, on purpose: a rule with a wildcard host would also match other
remote commands.

<!-- shared:relay-warnings -->
The user sees only what you write, not this script's stderr or text a hook
injects. Repeat every warning and error the script prints, word for word. Do
not summarize one away.
<!-- /shared:relay-warnings -->

- Pass `--compose-dir DIR` for compose projects that aren't running, and
  `--no-sudo` if the user doesn't want sudo used at all.
- **Sudo needs a password?** Root-only checks show `[skipped: needs root]`.
  Ask the user to run it themselves, writing to a private file (raw output is
  as sensitive as the report):
  `! (umask 077; sudo bash ${CLAUDE_SKILL_DIR}/scripts/collect.sh > ~/audit-raw.txt)`,
  then read that file. Otherwise proceed and list the skipped areas as
  *Not checked*.
- **Remote host:** `ssh <host> 'bash -s' < ${CLAUDE_SKILL_DIR}/scripts/collect.sh`
  (append `-- --no-sudo` etc. after `bash -s` for flags).
- `--public-ip` makes an external call to ifconfig.me; only use it if the user
  agrees.
- If `lynis` is installed, the collector reads its last report. Offer to run
  `sudo lynis audit system --quick` for broader coverage; it writes its own logs,
  so ask first.

Read the whole output, then follow up with targeted read-only commands. This
is where much of the value is. Usual follow-ups:

- **Reverse-proxy config** (Caddyfile, nginx sites, Traefik labels): which
  admin UIs (Portainer, Pi-hole, router UIs) are reachable, and is each one
  restricted by `remote_ip`/`allow`? Do backends bound to `0.0.0.0` let LAN
  clients bypass the proxy?
- **Every file granting NOPASSWD** (the collector lists them with filenames;
  there's often more than one, e.g. Raspberry Pi OS + cloud-init).
- **Why a kernel/reboot is pending**: `grep -B2 -A3 linux-image /var/log/apt/history.log | tail`.
- **VPN state details**: e.g. `tailscale status --json` → `BackendState`, and
  `journalctl -u tailscaled -n 50` when it isn't `Running`.
- **User-level units** (`systemctl --user list-units --type=service`) and the
  crontabs/timers the collector listed: anything that phones home or exposes a
  service.
- **Software outside apt** (Pi-hole, curl-installed tools, `/opt`, snaps): its
  own update command, since unattended-upgrades never touches it.
- A service's own config before calling it unneeded.

When done, delete the raw collector output from scratch space; it holds
the same weak-spot map as the report.

### 3. Analyse

Walk every area in `references/checks.md` against the collected facts. For each
problem, record:

- **Title** — short and stable (it's the finding's identity across re-runs).
- **Severity** — Critical / High / Medium / Low, weighted by exposure (see
  `references/checks.md` → "Severity"). An unverified-exposure finding is
  written `[High · needs check]`.
- **Evidence** — the line(s) from the collector, and *Confirmed* or *Needs check*.
- **Why it matters** — one or two sentences, concrete to this host.
- **Fix** — exact commands or config, plus how to verify and any lockout or
  breakage risk.

Also collect what's **already good**. It tells the reader the audit was
thorough and stops them from "fixing" things that are fine.

Things you can't verify from inside (router firewall, port forwards, cloud
security groups) become *Needs check* findings with a concrete external test,
e.g. "from a phone on mobile data, scan the global IPv6 address".

### 4. Compare with the previous report

Find the previous report: the newest `SECURITY-AUDIT-<hostname>-*.md` in the
save folder. If there's none, look for a hand-written one in another format
(`grep -ril -e 'security' -e 'hardening' docs/ 2>/dev/null` in the infra repo),
or ask the user. If one exists, read it and mark each finding:

- **New** — not in the previous report.
- **Still open** — unchanged.
- **Fixed** — no longer present (say what changed).
- **Regressed** — was fixed or absent, now back.

Match findings by title. When an earlier finding no longer maps one-to-one,
say so in its row: "split from <old title>" (one broad item becomes several
fixable ones) or "merged into #N". If the previous report got a fact wrong
(e.g. named one sudoers file when there are two), add it under
**Corrections** in the changes section rather than silently rewriting history.

Always write a **new file**; never overwrite or edit an earlier report (it's
the diff baseline, and an audit → fix → re-audit cycle on the same day is
normal; the `HHMM` in the filename keeps them apart).

### 5. Write the report

Use `assets/report-template.md`. Get the timestamp from the shell
(`date '+%Y-%m-%d %H:%M %Z'`), never guess. Order findings Critical → Low, each
with a checkbox so the user can work through it later. Keep prose tight; the
fix snippets carry the weight.

Then reply in chat with: the report path, a 3–5 line summary (the top risks and
the suggested order), and an offer to apply fixes. Don't paste the whole report
into chat.

### 6. Apply fixes (only when asked)

When the user asks to fix something:

1. **One finding at a time.** Show the exact change (commands or diff) and what
   could break, then wait for a go-ahead. Approval for one fix doesn't cover the
   next.
2. **Infra-as-code first.** If the config lives in a repo, edit it there and
   apply it the way that repo does (e.g. `docker compose up -d`). Don't commit
   or push unless asked.
3. **Lockout safety** for anything touching SSH, the firewall, or network:
   - Tell the user to keep their current session open until a fresh login works.
   - Validate before applying: `sshd -t`, `ufw --dry-run …`, `nft -c -f …`.
   - Reload, don't restart, sshd. Add the new allow rule *before* removing the
     broad one.
   - On a remote host with no console access, arm an automatic rollback first,
     e.g. `sudo systemd-run --on-active=5min --unit=audit-rollback ufw disable`,
     and cancel it (`sudo systemctl stop audit-rollback.timer`) once access is
     confirmed.
4. **Verify** each fix by re-running the relevant collector section or command,
   then tick its checkbox in the report and add a one-line note (`fixed
   2026-11-10: <what>`).

`references/checks.md` has fix recipes and their gotchas (SSH drop-in ordering,
Docker bypassing ufw, changing DB passwords without breaking the app, etc.).
Read the relevant recipe before proposing a change.

## Reference files

- `scripts/collect.sh` — the read-only collector. Flags: `--no-sudo`,
  `--compose-dir DIR`, `--public-ip`. Secrets are redacted to key, kind, length
  and weakness flags.
- `references/checks.md` — what to look for in each area, how to grade severity
  by exposure, and fix recipes with lockout and breakage notes. Read it before
  step 3.
- `assets/report-template.md` — the report layout for step 5.
