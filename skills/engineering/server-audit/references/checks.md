# Checks, severity, and fix recipes

Walk every area below against the collector output. Each area lists what's
good, what's a finding, and how to fix it safely. The collector section names
are in `code`.

## Contents

- Severity
- 1. Network exposure — `network: *`, `firewall`
- 2. SSH — `ssh`
- 3. Accounts and privilege — `accounts and privilege`
- 4. Brute-force protection and logins — `brute-force protection and login activity`
- 5. Updates — `updates`, `system`
- 6. Services — `services`
- 7. Containers — `containers`
- 8. Kernel hardening — `kernel hardening (sysctl)`
- 9. File permissions — `file permissions`
- 10. Remote access and VPN — `remote access and VPN`
- 11. Logging, time, auditing — `time, logging and auditing`
- 12. Beyond the collector (ask, don't assume)

## Severity

Grade by **exposure × impact**, not by the setting alone.

1. **Exposure tier** — decide this first, from `network: addresses and routes`,
   firewall rules, tunnels, and the user's answer in scope:
   - **Internet** — public IPv4, port forwards, a global IPv6 address with
     permissive host-firewall rules (unless the user has *verified* the upstream
     firewall blocks inbound), or a tunnel (`cloudflared`, `ngrok`,
     `rpi-connect`, Tailscale Funnel).
   - **LAN / VPN** — reachable only from the local network or a VPN.
   - **Local** — bound to `127.0.0.1` / `::1` / a Unix socket.
2. **Severity**
   - **Critical** — internet-reachable and directly exploitable or
     credential-guessable: password SSH open to the internet, an admin UI or
     database with default credentials exposed, a known-exploited service.
   - **High** — a root-equivalent path or a broad exposure that's one mistake
     away from Critical: firewall rules open to "Anywhere" on a host with a
     global IPv6 address, passwordless sudo plus internet exposure, `docker.sock`
     in an internet-facing container, a security-update channel that never runs.
   - **Medium** — defence-in-depth gaps that matter once something else fails:
     hardcoded weak secrets on internal-only services, EOL images, unneeded
     network services, SSH settings looser than needed, pending reboot for a
     kernel update.
   - **Low** — hygiene: X11 forwarding, sysctl tweaks, file modes on low-value
     files, logging gaps.
3. **Detectability bumps it up.** A failure you'd never notice (no fail2ban,
   no persistent journal, no alerts) is worth more than the same failure with
   a loud signal.

A **Needs check** finding is headed with its *potential* severity, written
`[High · needs check]`, and says plainly which external test settles it. Only
that finding carries the presumed tier: grade every other finding at the
verified tier and add "rises to <X> if #N is confirmed" where the difference
matters.

## 1. Network exposure — `network: *`, `firewall`

**Look for**
- Sockets on `0.0.0.0` / `*` / `[::]` that don't need to be. Cross-check with
  the firewall: listening + allowed = exposed.
- A **global IPv6 address** (`2xxx:`/`3xxx:`). Home routers often filter inbound
  IPv6, but not always, and it's invisible from inside. Every ufw rule shown as
  `Anywhere (v6)` is reachable from the whole IPv6 internet if the router lets
  it through.
- ufw/firewalld inactive, or default incoming policy `allow`.
- Rules allowing `Anywhere` where a LAN CIDR or `in on tailscale0` would do.
- DNS (53) open to Anywhere on a resolver (open resolver → abused for
  amplification). Check the resolver's own mode too (Pi-hole
  `listeningMode = "LOCAL"`, `allow-query` in BIND).
- Docker **published ports on `0.0.0.0`** bypass ufw entirely (see §7).
- **Host daemons behind a reverse proxy that still listen on `0.0.0.0`** (e.g.
  Pi-hole's web UI on `0.0.0.0:8081` while Caddy proxies `127.0.0.1:8081`).
  Only the firewall stops LAN clients bypassing the proxy (and its TLS/IP
  rules). Fix: bind the daemon to `127.0.0.1` in its own config.
- A global IPv6 address flagged **EUI-64** (`…xxff:fexx…`, MAC-derived) never
  changes, so it's easy to find and track. Worth noting alongside an IPv6
  exposure finding. NetworkManager: `nmcli c mod <conn> ipv6.addr-gen-mode
  stable-privacy ipv6.ip6-privacy 2` (changes the address; update any DNS
  records or allow-lists that use it).
- Local-only admin APIs without auth (e.g. Caddy's `127.0.0.1:2019`, the Docker
  socket): any local process can reconfigure them. Low on a single-user host;
  mention it if NOPASSWD sudo or agent processes are in play.

**Good:** default deny incoming, rules scoped to LAN/VPN, admin services bound to
localhost behind a reverse proxy.

**Needs check (external):** "From a phone on mobile data (Wi-Fi off), run an
IPv6 port scan against `<global v6>`, and an IPv4 scan against the public IP.
Anything open that isn't meant to be public is a finding." Also ask about router
port forwards / UPnP.

**Fix: scope ufw rules** (keep a session open)
```bash
sudo ufw allow from <LAN-CIDR> to any port 22 proto tcp
sudo ufw allow in on tailscale0            # if Tailscale is the remote path
# then remove the broad rules:
sudo ufw status numbered
sudo ufw delete <N>                        # repeat; numbers shift after each delete
```
Add the narrow rule **before** deleting the broad one. On a remote host, arm a
rollback first: `sudo systemd-run --on-active=5min --unit=audit-rollback ufw disable`.

## 2. SSH — `ssh`

**Severity:** password/keyboard-interactive auth or root password login → per
exposure tier (High/Critical when internet-facing). Key-only auth with merely
loose extras (`permitrootlogin prohibit-password` with no root keys,
`maxauthtries 6`, X11 forwarding) → Low.

**Look for** (from `sshd -T`, i.e. effective values)
- `passwordauthentication yes` or `kbdinteractiveauthentication yes` → High if
  internet-exposed, Medium otherwise.
- `permitrootlogin yes`, or `without-password`/`prohibit-password` when root has
  no reason to log in (check root's authorized_keys count).
- `permitemptypasswords yes` → Critical.
- `maxauthtries` > 4, `x11forwarding yes` on a headless server,
  `allowagentforwarding`/`allowtcpforwarding` if unused, no `allowusers`.
- Unknown or old key types (`ssh-rsa`, `ssh-dss`) in authorized_keys; more keys
  than the user can account for (ask them).

**Good:** key-only auth, root login off, fail2ban/sshguard watching it.

**Fix: hardening drop-in.** sshd uses the **first** value it reads for most
keywords, and Debian's `sshd_config` includes `sshd_config.d/*.conf` at the top
in lexical order. So a `99-…` file loses *for any keyword an earlier drop-in
also sets* (e.g. `50-cloud-init.conf` often sets `PasswordAuthentication`).
Check what the existing drop-ins set, prefer a low number, and always verify
the effective values with `sshd -T`:
```bash
sudo tee /etc/ssh/sshd_config.d/10-hardening.conf >/dev/null <<'EOF'
PermitRootLogin no
PasswordAuthentication no
KbdInteractiveAuthentication no
X11Forwarding no
MaxAuthTries 3
AllowUsers <user>
EOF
sudo sshd -t && sudo systemctl reload ssh
sudo sshd -T | grep -Ei 'permitrootlogin|passwordauth|x11forwarding|maxauthtries|allowusers'
```
Test a **new** login before closing the existing session. `AllowUsers` locks out
every other account, so confirm the list with the user.

## 3. Accounts and privilege — `accounts and privilege`

**Look for**
- Extra uid-0 accounts → Critical.
- Login accounts with no password (`NP`) → Critical if SSH or console is
  reachable.
- **`NOPASSWD: ALL`** for the daily user → High when the host is internet-facing,
  Medium otherwise. Any process running as that user (cron jobs, agents, a
  compromised app) silently becomes root. Raspberry Pi OS ships this by default
  (`/etc/sudoers.d/010_pi-nopasswd`), and images set up with cloud-init add a
  **second** grant (`90-cloud-init-users`). List every file; fixing one leaves
  the other in force.
- Non-root members of `shadow` can read password hashes (RealVNC's `vnc` user
  is added there for password auth). Note it; it's expected if VNC is used.
- Membership in **`docker`, `lxd`, `libvirt`, `disk`**: root-equivalent without
  sudo. Mention it together with NOPASSWD, since removing one without the other
  changes little.
- The Raspberry Pi default user `pi` still present (especially with the old
  default password).

**Fix: require a sudo password** (make sure the user knows their password first:
`sudo -k; sudo true` must succeed with it):
```bash
sudo grep -rl NOPASSWD /etc/sudoers /etc/sudoers.d/   # usually more than one file
sudo visudo -f /etc/sudoers.d/<file>                  # repeat for EACH file: remove NOPASSWD or the line
sudo -k && sudo true                                  # confirm the password works before logging out
```
Trade-off to state: automation that relies on `sudo -n` (including AI agents)
will stop working until it's given narrower rules. cloud-init may rewrite
`90-cloud-init-users` on reprovision; on a long-lived Pi it's safe to edit, or
set `sudo: false` for the user in cloud-init's user-data.

## 4. Brute-force protection and logins — `brute-force protection and login activity`

**Look for**
- No fail2ban/crowdsec/sshguard on an internet-facing SSH → High.
- fail2ban on a journald-only system (no `/var/log/auth.log`) without
  `backend = systemd` → it silently sees nothing. Zero "Total failed" over a
  long uptime is a hint (or just a quiet LAN, so say which).
- Failed-login spikes, unfamiliar source IPs in successful logins → investigate
  first; this may be an incident, not a hardening item.

**Fix:** `sudo apt install fail2ban`, then `/etc/fail2ban/jail.local`:
```ini
[sshd]
enabled = true
backend = systemd
```
Also suggest jails for internet-facing web apps' login endpoints if exposed.

## 5. Updates — `updates`, `system`

**Look for**
- unattended-upgrades missing or `Unattended-Upgrade "0"` → High on any
  exposed host.
- **Repos not covered by the enabled origins.** Compare `apt sources` with the
  origin lines. Common gap: **Raspberry Pi OS** kernels and firmware come from
  `archive.raspberrypi.com`, which the default Debian origins skip, so the
  kernel never auto-updates. Third-party repos (Docker, Tailscale) are a
  judgement call; mention them, don't insist.
- `reboot_required: yes`, or `kernels_installed` contains a newer version than
  `kernel_running` → patched kernel isn't running yet (Medium; High if the
  update was a security fix and the host is exposed).
- Pending `-security` upgrades, `apt_lists_age_days` > 7.
- Raspberry Pi: `BOOTLOADER: update available` → Low/Medium (firmware fixes).
  Fix: `sudo rpi-eeprom-update -a` and reboot.
- **Software outside apt** (`software outside apt` section): Pi-hole
  (`pihole -up`), curl-installed tools (Ollama, k3s, …), `/opt`, snaps/flatpaks.
  unattended-upgrades never updates these. Behind on versions → Medium if the
  software is network-facing (Pi-hole serves DNS and a web UI), Low otherwise.

**Fix: add the Raspberry Pi origin.** Confirm the label first with
`apt-cache policy | grep -A1 raspberrypi.com` (look for `o=… l=…`), then add to
`Unattended-Upgrade::Origins-Pattern` in `/etc/apt/apt.conf.d/50unattended-upgrades`:
```
"origin=Raspberry Pi Foundation,codename=${distro_codename},label=Raspberry Pi Foundation";
```
Verify: `sudo unattended-upgrade --dry-run --debug 2>&1 | grep -i 'allowed origins'`.
Kernel updates then need a reboot to apply. Either enable
`Unattended-Upgrade::Automatic-Reboot "true"` with a `-Time`, or rely on an
existing scheduled reboot if the host has one (check root's crontab).

## 6. Services — `services`

**Look for** running services the host's role doesn't need. Typical on a
headless Pi or server, but **confirm with the user before calling any of them
unneeded**:

| Service | Usually needed when… | Risk if unneeded |
|---|---|---|
| `rpcbind`, `nfs-*` | it mounts or serves NFS | listens on 111 on all interfaces; info leak / amplification |
| `cups`, `cups-browsed` | it prints | cups-browsed has had remote-code-execution bugs (2024) |
| `avahi-daemon` | you use `host.local` names / mDNS discovery | LAN-only chatter; usually **keep** |
| `ModemManager` | a cellular modem is attached | probes serial devices; pointless otherwise |
| `bluetooth` | BT peripherals are used | extra radio attack surface |
| `lightdm`/`gdm3`/`sddm` | there's a monitor + desktop | a full desktop stack on a server |
| VNC (`wayvnc`, `x11vnc`, RealVNC), `rpi-connect` | remote desktop is used | remote access path that bypasses SSH hardening; `rpi-connect` is a *user* unit and relays through the internet. Installed-but-inactive is fine; consider purging if never used |
| `telnet`, `vsftpd`, `rsync` daemon, `snmpd` | rarely | cleartext protocols |

**Fix:** `sudo systemctl disable --now <unit>`, plus the units that would
re-activate it: `rpcbind.socket`; `cups.socket` and `cups.path` for cups. Headless: `sudo systemctl
set-default multi-user.target` (applies at next boot).

## 7. Containers — `containers`

**Look for**
- **Published ports on `0.0.0.0`/`::`**: Docker writes its own iptables rules,
  so ufw doesn't filter them. Fix in compose: `"127.0.0.1:8080:8080"` and put a
  reverse proxy in front, or use `DOCKER-USER` chain rules.
- **`docker.sock` mounted** (Portainer, Watchtower, Traefik): root on the host
  for whoever controls that container. Fine if local-only and needed; flag if
  its UI is reachable beyond localhost or it's unused.
- `privileged=true`, `net=host`, `cap_add` with `SYS_ADMIN`/`NET_ADMIN`: is it
  justified (a reverse proxy on host network usually is)?
- `user unset(image default…)` doesn't by itself mean root: many official images
  (mariadb, redis, postgres) drop privileges in the entrypoint. Check with
  `docker top <name>` before flagging.
- **Literal secrets in compose** flagged `short`, `common default`, `equals a
  non-secret value`, or reused: Medium if the service is internal-only, High+ if
  reachable. Worse if the file is **TRACKED in git** and the remote is public:
  then treat the secret as leaked and rotate it, don't just move it.
- `.env` with mode `664`/`644` on a multi-user box → `chmod 600`.
- Images built many months ago, `:latest` that's never pulled, or **EOL majors**
  (check the upstream's support page if unsure; e.g. Redis 6.x, MariaDB/MySQL
  versions past EOL, PostgreSQL < 13). Medium.

**Fix: rotate a hardcoded DB password.** Changing the env var alone does
**not** change an existing database's password (env vars only seed a fresh
data dir), and the app will lose its connection. Order:
1. Generate: `openssl rand -base64 24`.
2. Change it inside the DB first, e.g. MariaDB:
   `docker exec -it <db> mariadb -uroot -p -e "ALTER USER 'app'@'%' IDENTIFIED BY '<new>'; FLUSH PRIVILEGES;"`.
   Run `SELECT user,host FROM mysql.user;` first and change **every** row for
   each account (root usually has both `'root'@'%'` and `'root'@'localhost'`).
3. Put the new values in `.env` (gitignored, `chmod 600`) and reference them in
   compose as `${DB_PASSWORD}`. Healthchecks: a `${VAR}` there is still visible
   in `docker inspect`; for the official MariaDB image use
   `healthcheck.sh --connect --innodb_initialized` instead, which needs no
   password (data dirs created by older images need the healthcheck user that
   `MARIADB_AUTO_UPGRADE=1` creates on start).
4. Some apps copy the DB password into their own config on first install (e.g.
   Nextcloud `config.php` → `dbpassword`), and others regenerate config from env
   on every start. Check which applies before restarting, and update the app's
   config too if needed.
5. `docker compose up -d`, then check logs and the app.

**Fix: updates.** `docker compose pull && docker compose up -d && docker image
prune -f`. Major-version jumps (Redis 6→7, MariaDB 10→11) need the upstream
upgrade notes and a backup first. Say so, don't just bump the tag.

## 8. Kernel hardening — `kernel hardening (sysctl)`

Mostly Low. Worth noting:
- `kernel.kptr_restrict=0`, `kernel.dmesg_restrict=0` → leak kernel addresses
  to local users (set 1).
- `net.ipv4.conf.all.send_redirects=1` / `accept_redirects=1` on a non-router
  → set 0.
- `rp_filter`: the **effective** value per interface is max(`all`, interface).
  `all=0` with every interface at 1/2 is fine; flag only interfaces whose
  effective value is 0 (careful with multi-homed/VPN hosts; Tailscale and
  Docker work with 2/loose).
- `net.ipv4.ip_forward=1` is **expected** with Docker or a VPN subnet router;
  don't flag it on its own.
- `kernel.unprivileged_bpf_disabled` 1 or 2 and `randomize_va_space=2` are good.

Fix via a drop-in, `/etc/sysctl.d/90-hardening.conf`, then `sudo sysctl --system`.

## 9. File permissions — `file permissions`

- World-writable files under `/etc` or `/usr/local` → High (privilege
  escalation path).
- SUID/SGID binaries not owned by any package → investigate (could be
  legitimately hand-installed, could be a backdoor).
- Home directories more open than `750`.
- `/tmp`, `/dev/shm` without `nosuid,nodev` → Low; `noexec` is optional and can
  break installers.

## 10. Remote access and VPN — `remote access and VPN`

- Tailscale `BackendState` other than `Running` (e.g. `NeedsLogin`) while the
  user relies on it → the remote access path is silently down. Find the cause
  before advising: `journalctl -u tailscaled -n 50` (key expiry, the node being
  removed from the tailnet, or control-plane/registration errors). Fix:
  `sudo tailscale up`, and the user follows the login URL it prints. **Don't
  copy that URL into reports or logs**; it's a one-time credential. Suggest
  disabling key expiry for servers in the admin console.
- Tailscale SSH (`RunSSH: true`) bypasses sshd hardening and is governed by
  tailnet ACLs instead. Fine if intended; note it.
- `AdvertiseRoutes`/exit node: the host is a gateway; check that's intended.
- Active tunnels (`cloudflared`, `ngrok`, `rpi-connect`, Tailscale Funnel)
  expose services to the internet **regardless of the firewall**. Raise the
  exposure tier for whatever they publish.

## 11. Logging, time, auditing — `time, logging and auditing`

- Non-persistent journal → logs vanish on reboot (Low; Medium on an exposed
  host since there'd be no forensics).
- NTP not synchronised → TLS and log timestamps break (Low).
- No alerting for bans/failed logins: suggest it if the host already sends
  mail (msmtp/postfix) or has a notifier.
- If Lynis is installed, fold its `warning[]` entries into the findings and quote
  its hardening index in the report summary.

## 12. Beyond the collector (ask, don't assume)

- **Backups** of the data the host holds: not a hardening item, but ransomware
  and disk failure are the most likely bad day for a homelab. If there's no
  second copy of irreplaceable data, record it as a Medium finding.
- **Reverse-proxy rules**: read the Caddyfile/nginx config. Are admin UIs
  (Portainer, Pi-hole, router UIs) restricted by IP? Any plain-HTTP routes
  leaking credentials?
- **App-level auth**: default admin passwords on web UIs, 2FA where available.
