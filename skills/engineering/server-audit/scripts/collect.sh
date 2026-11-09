#!/usr/bin/env bash
# Read-only security fact collector for the server-audit skill.
#
# Prints one "### <section>" block per area for Claude to analyse. It never
# changes system state: every command only reads. Commands that need root run
# via `sudo -n` when passwordless sudo is available (or directly when already
# root); otherwise they print "[skipped: needs root]" so the gap shows up in
# the report instead of silently passing.
#
# Secrets are never printed. Compose/.env scanning reports the key name, the
# kind of value (literal / variable / file reference), its length and weakness
# flags — never the value itself. Login/enrollment URLs (e.g. Tailscale's
# "Log in at:") are filtered too: whoever opens one can claim the node.
#
# Usage:
#   bash collect.sh                         # local host
#   sudo bash collect.sh                    # full coverage when sudo needs a password
#   ssh host 'bash -s' < collect.sh         # remote host
#   bash collect.sh --no-sudo               # never call sudo
#   bash collect.sh --compose-dir DIR       # extra dir to scan for compose/.env (repeatable)
#   bash collect.sh --public-ip             # also ask ifconfig.me for the public IPs (external call)

set -u
export LC_ALL=C
export PATH="$PATH:/usr/local/sbin:/usr/sbin:/sbin"

EXTRA_COMPOSE_DIRS=()
NO_SUDO=0
PUBLIC_IP=0
while [ $# -gt 0 ]; do
  case "$1" in
    --compose-dir) EXTRA_COMPOSE_DIRS+=("$2"); shift 2 ;;
    --no-sudo) NO_SUDO=1; shift ;;
    --public-ip) PUBLIC_IP=1; shift ;;
    -h|--help) sed -n '2,21p' "$0" 2>/dev/null; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [ "$(id -u)" -eq 0 ]; then
  SUDO=""; ROOT=1; ROOT_HOW="running as root"
elif [ "$NO_SUDO" -eq 0 ] && command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
  SUDO="sudo -n"; ROOT=1; ROOT_HOW="passwordless sudo"
else
  SUDO=""; ROOT=0; ROOT_HOW="none (root-only checks skipped)"
fi

have() { command -v "$1" >/dev/null 2>&1; }
section() { printf '\n### %s\n' "$1"; }
sub() { printf -- '-- %s\n' "$1"; }
# Unit state without the "inactive" + fallback double print of `is-active || echo`.
svc_state() { local st; st=$(systemctl is-active "$1" 2>/dev/null); echo "${st:-unknown}"; }
# Run a command as root when we can; otherwise say it was skipped.
asroot() {
  if [ "$ROOT" -eq 1 ]; then $SUDO "$@"; else echo "[skipped: needs root] $*"; return 99; fi
}
# Same, for a shell snippet (pipes, globs, redirects).
asroot_sh() {
  if [ "$ROOT" -eq 1 ]; then $SUDO bash -c "$1"; else echo "[skipped: needs root] $1"; return 99; fi
}

# ---------------------------------------------------------------------------
section "meta"
echo "collected_at: $(date '+%Y-%m-%d %H:%M:%S %Z')"
echo "hostname: $(hostname 2>/dev/null || cat /etc/hostname)"
echo "collector_user: $(id -un)"
echo "root_access: $ROOT_HOW"

# ---------------------------------------------------------------------------
section "system"
grep -E '^(PRETTY_NAME|ID|VERSION_CODENAME)=' /etc/os-release 2>/dev/null
echo "kernel_running: $(uname -r) ($(uname -m))"
running=$(uname -r)
newest_same_flavour=$(for d in /lib/modules/*-"${running##*-}"; do [ -e "$d" ] && printf '%s\n' "${d##*/}"; done | sort -V | tail -1)
echo "kernel_newest_installed_same_flavour: $newest_same_flavour"
[ -r /proc/device-tree/model ] && echo "hardware_model: $(tr -d '\0' < /proc/device-tree/model)"
echo "uptime: $(uptime -p 2>/dev/null || uptime)"
if [ -e /var/run/reboot-required ]; then
  echo "reboot_required: yes ($(tr '\n' ' ' < /var/run/reboot-required.pkgs 2>/dev/null))"
else
  echo "reboot_required: no (per /var/run/reboot-required)"
fi
echo "default_target: $(systemctl get-default 2>/dev/null)"

# ---------------------------------------------------------------------------
section "network: addresses and routes"
ip -brief addr 2>/dev/null
sub "global IPv6 addresses (reachable from the internet unless something upstream filters)"
ip -6 addr show scope global 2>/dev/null | awk '/inet6/ {
  note = ($2 ~ /ff:fe[0-9a-f]*:[0-9a-f]+\// && $0 !~ /temporary/) ? "  (EUI-64: derived from the MAC, never changes)" : ""
  if ($0 ~ /temporary/) note = "  (privacy/temporary)"
  print "  " $2 note
}'
echo "default_route_v4: $(ip -4 route show default 2>/dev/null | head -1)"
echo "default_route_v6: $(ip -6 route show default 2>/dev/null | head -1)"
if [ "$PUBLIC_IP" -eq 1 ] && have curl; then
  echo "public_ipv4: $(curl -4 -s -m5 https://ifconfig.me 2>/dev/null || echo unavailable)"
  echo "public_ipv6: $(curl -6 -s -m5 https://ifconfig.me 2>/dev/null || echo unavailable)"
fi

section "network: listening sockets"
if [ "$ROOT" -eq 1 ]; then
  $SUDO ss -tulpnH 2>/dev/null
else
  ss -tulnH 2>/dev/null
  echo "[note: process names need root]"
fi

# ---------------------------------------------------------------------------
section "firewall"
for t in ufw firewall-cmd nft iptables; do have "$t" && echo "tool_present: $t"; done
UFW_ACTIVE=0
if have ufw; then
  sub "ufw status verbose"
  out=$(asroot ufw status verbose 2>&1); echo "$out"
  echo "$out" | grep -q '^Status: active' && UFW_ACTIVE=1
fi
FWD_ACTIVE=0
if have firewall-cmd && systemctl is-active -q firewalld 2>/dev/null; then
  FWD_ACTIVE=1
  sub "firewalld"
  asroot firewall-cmd --list-all 2>&1
fi
if have nft; then
  sub "nft tables"
  asroot nft list tables 2>&1
  if [ "$UFW_ACTIVE" -eq 0 ] && [ "$FWD_ACTIVE" -eq 0 ]; then
    sub "nft ruleset (no ufw/firewalld active; first 200 lines)"
    asroot_sh 'nft list ruleset 2>&1 | head -200'
  fi
fi

# ---------------------------------------------------------------------------
section "ssh"
if have sshd; then
  sub "effective sshd settings (sshd -T)"
  asroot_sh "sshd -T 2>/dev/null | grep -Ei '^(port|listenaddress|permitrootlogin|passwordauthentication|kbdinteractiveauthentication|pubkeyauthentication|permitemptypasswords|authenticationmethods|x11forwarding|allowtcpforwarding|allowagentforwarding|permittunnel|maxauthtries|maxsessions|logingracetime|allowusers|allowgroups|denyusers|denygroups|clientaliveinterval|clientalivecountmax|usepam) '"
  sub "sshd_config.d drop-ins (first value wins: earlier files override later ones)"
  ls -1 /etc/ssh/sshd_config.d/ 2>/dev/null || asroot ls -1 /etc/ssh/sshd_config.d/ 2>&1
else
  echo "sshd: not installed"
fi
st=$(svc_state ssh); [ "$st" = unknown ] && st=$(svc_state sshd); echo "ssh_service: $st"

sub "authorized_keys per login account (counts and key types only)"
KEYS_AWK='!/^[[:space:]]*(#|$)/ { n++; for (i = 1; i <= NF; i++) if ($i ~ /^(ssh-|ecdsa-|sk-)/) { t[$i]++; break } }
  END { printf "%d key(s)", n; for (k in t) printf "  %s x%d", k, t[k]; print "" }'
while IFS=: read -r name _ _ _ _ home shell; do
  case "$shell" in */nologin|*/false|*/sync|"") continue ;; esac
  f="$home/.ssh/authorized_keys"
  if [ -r "$f" ]; then
    printf '  %s: %s' "$name" "$(awk "$KEYS_AWK" "$f")"; echo
  elif [ "$ROOT" -eq 1 ] && $SUDO test -f "$f"; then
    printf '  %s: %s' "$name" "$($SUDO awk "$KEYS_AWK" "$f")"; echo
  elif [ "$ROOT" -eq 1 ]; then
    echo "  $name: no authorized_keys"
  else
    echo "  $name: [unreadable: needs root]"
  fi
done < /etc/passwd

# ---------------------------------------------------------------------------
section "accounts and privilege"
sub "accounts with a login shell"
awk -F: '$7 !~ /(nologin|false|sync)$/ { print "  " $1 " uid=" $3 " shell=" $7 }' /etc/passwd
sub "uid 0 accounts"
awk -F: '$3 == 0 { print "  " $1 }' /etc/passwd
sub "password status of login accounts (P=set, L=locked, NP=none)"
while IFS=: read -r name _ _ _ _ _ shell; do
  case "$shell" in */nologin|*/false|*/sync|"") continue ;; esac
  printf '  %s\n' "$(asroot passwd -S "$name" 2>&1 | awk '{print $1, $2, $3}')"
done < /etc/passwd
echo "raspberry_pi_default_user_pi: $(getent passwd pi >/dev/null && echo present || echo absent)"
sub "members of privileged groups (docker/lxd/disk are root-equivalent)"
for g in sudo wheel admin docker lxd libvirt disk shadow adm; do
  line=$(getent group "$g") && echo "  $line"
done
sub "NOPASSWD sudo rules (file: rule; there may be more than one file)"
asroot_sh "out=\$(grep -rHsE '^[^#]*NOPASSWD' /etc/sudoers /etc/sudoers.d/); echo \"\${out:-none}\" | sed 's/^/  /'"
echo "collector_user_passwordless_sudo: $([ "$ROOT_HOW" = "passwordless sudo" ] && echo yes || echo 'no/unknown')"

# ---------------------------------------------------------------------------
section "brute-force protection and login activity"
for s in fail2ban crowdsec sshguard; do
  echo "$s: $(svc_state "$s")"
done
if have fail2ban-client && systemctl is-active -q fail2ban 2>/dev/null; then
  jails=$(asroot fail2ban-client status 2>/dev/null | sed -n 's/.*Jail list:[[:space:]]*//p' | tr ',' ' ')
  echo "fail2ban_jails: ${jails:-none or unreadable}"
  for j in $jails; do
    printf '  %s: %s\n' "$j" "$(asroot fail2ban-client status "$j" 2>/dev/null | grep -E 'Total failed|Total banned|Currently banned' | tr -s ' \t|`-' ' ' | tr '\n' ';')"
  done
  sub "fail2ban backend / bantime overrides"
  asroot_sh "out=\$(grep -rhsE '^[[:space:]]*(backend|bantime|maxretry|findtime|ignoreip)[[:space:]]*=' /etc/fail2ban/jail.local /etc/fail2ban/jail.d/); echo \"\${out:-defaults only}\" | sed 's/^[[:space:]]*/  /'"
fi
sub "SSH auth failures, last 7 days (count, then top sources)"
asroot_sh "journalctl -u ssh -u sshd --since '-7 days' -q --no-pager 2>/dev/null | grep -cE 'Failed password|Invalid user|authentication failure|maximum authentication attempts'"
asroot_sh "journalctl -u ssh -u sshd --since '-7 days' -q --no-pager 2>/dev/null | grep -E 'Failed password|Invalid user' | grep -oE 'from [0-9a-fA-F.:]+' | sort | uniq -c | sort -rn | head -5"
sub "successful SSH logins, last 7 days (count user method source)"
asroot_sh "journalctl -u ssh -u sshd --since '-7 days' -q --no-pager 2>/dev/null | grep -E 'Accepted ' | awk '{for (i = 1; i <= NF; i++) if (\$i == \"Accepted\") print \$(i+3), \$(i+1), \$(i+5)}' | sort | uniq -c | sort -rn | head -10"

# ---------------------------------------------------------------------------
section "updates"
echo "unattended_upgrades_pkg: $(dpkg-query -W -f='${Status} ${Version}' unattended-upgrades 2>/dev/null || echo 'not installed')"
sub "/etc/apt/apt.conf.d/20auto-upgrades"
grep -v '^[[:space:]]*//' /etc/apt/apt.conf.d/20auto-upgrades 2>/dev/null || echo "  missing"
echo "apt-daily-upgrade.timer: $(systemctl is-enabled apt-daily-upgrade.timer 2>/dev/null)/$(systemctl is-active apt-daily-upgrade.timer 2>/dev/null)"
sub "unattended-upgrades origins actually enabled"
for f in /etc/apt/apt.conf.d/*; do
  awk -v f="$(basename "$f")" '
    /^[[:space:]]*\/\// { next }
    /Unattended-Upgrade::(Origins-Pattern|Allowed-Origins)[[:space:]]*\{/ { inb = 1; next }
    inb && /\};/ { inb = 0; next }
    inb && NF { gsub(/^[[:space:]]+/, ""); print "  " f ": " $0 }
    /Unattended-Upgrade::Automatic-Reboot/ { gsub(/^[[:space:]]+/, ""); print "  " f ": " $0 }
  ' "$f" 2>/dev/null
done
sub "apt sources (deb lines / URIs)"
grep -rhE '^[[:space:]]*(deb |URIs:|Suites:)' /etc/apt/sources.list /etc/apt/sources.list.d/ 2>/dev/null | sed 's/^[[:space:]]*/  /' | sort -u
sub "last real unattended-upgrades runs (dry runs excluded)"
echo "  apt-daily-upgrade.service: $(systemctl show apt-daily-upgrade.service -p ExecMainStartTimestamp -p Result --value 2>/dev/null | tr '\n' ' ')"
asroot_sh "out=\$(grep -h '^Log started' /var/log/unattended-upgrades/unattended-upgrades-dpkg.log 2>/dev/null | tail -3); echo \"\${out:-  no package installs logged}\" | sed 's/^/  real run that installed packages: /'"
newest=$(find /var/lib/apt/lists -maxdepth 1 -type f -printf '%T@\n' 2>/dev/null | sort -n | tail -1)
[ -n "$newest" ] && echo "apt_lists_age_days: $(( ( $(date +%s) - ${newest%.*} ) / 86400 ))"
sub "upgradable packages (as of last apt update)"
up=$(apt list --upgradable 2>/dev/null | tail -n +2)
echo "count: $(printf '%s' "$up" | grep -c . ) security: $(printf '%s' "$up" | grep -c -- '-security')"
printf '%s\n' "$up" | head -30 | sed 's/^/  /'
if have rpi-eeprom-update; then
  sub "Raspberry Pi bootloader EEPROM (status only)"
  asroot rpi-eeprom-update 2>&1 | head -8
fi

# ---------------------------------------------------------------------------
section "software outside apt (not covered by unattended-upgrades)"
have pihole && echo "pihole: $(pihole -v 2>/dev/null | tr '\n' ';')"
have ollama && echo "ollama: $(ollama --version 2>/dev/null | tail -1)"
have snap && echo "snaps: $(snap list 2>/dev/null | awk 'NR > 1 {print $1}' | tr '\n' ' ')"
have flatpak && echo "flatpaks: $(flatpak list --app --columns=application 2>/dev/null | tr '\n' ' ')"
echo "/usr/local/bin: $(ls /usr/local/bin 2>/dev/null | tr '\n' ' ')"
echo "/opt: $(ls /opt 2>/dev/null | tr '\n' ' ')"

# ---------------------------------------------------------------------------
section "scheduled jobs (secret-looking arguments masked)"
MASK='s/((pass(word)?|token|secret|api[_-]?key|key)[A-Za-z_]*[=: ]+)[^ ;&|]+/\1***/Ig'
sub "root crontab"
asroot_sh "crontab -l 2>/dev/null | grep -vE '^[[:space:]]*(#|$)' | sed -E '$MASK' | sed 's/^/  /'"
sub "other users' crontabs"
asroot_sh "for f in /var/spool/cron/crontabs/*; do [ -f \"\$f\" ] && [ \"\$(basename \$f)\" != root ] || continue; grep -vE '^[[:space:]]*(#|\$)' \"\$f\" | sed -E '$MASK' | sed \"s|^|  \$(basename \$f): |\"; done"
sub "/etc/cron.d"
for f in /etc/cron.d/*; do
  [ -e "$f" ] || continue
  case "${f##*/}" in ?placeholder) continue ;; esac
  printf '  %s\n' "${f##*/}"
done
sub "systemd timers"
systemctl list-timers --all --no-legend --no-pager 2>/dev/null | awk '{for (i = 1; i <= NF; i++) if ($i ~ /\.timer$/) {print "  " $i; break}}' | sort -u | tr '\n' ' '; echo

# ---------------------------------------------------------------------------
section "services"
sub "running services"
systemctl list-units --type=service --state=running --no-legend --no-pager 2>/dev/null | awk '{print $1}' | tr '\n' ' '; echo
sub "commonly unneeded or risky services (active/enabled)"
for s in rpcbind rpcbind.socket nfs-server nfs-blkmap cups cups-browsed avahi-daemon ModemManager bluetooth \
         telnet.socket inetd xinetd vsftpd proftpd smbd nmbd snmpd rsync lightdm gdm3 sddm \
         x11vnc vncserver-x11-serviced wayvnc rpi-connect apache2 nginx mysql mariadb postgresql \
         redis-server mosquitto cockpit.socket webmin; do
  st=$(systemctl is-active "$s" 2>/dev/null); en=$(systemctl is-enabled "$s" 2>/dev/null)
  if [ "$st" = active ] || [ "$en" = enabled ]; then echo "  $s: ${st:-?}/${en:-?}"; fi
done

# ---------------------------------------------------------------------------
section "containers"
DOCKER=""
if have docker; then
  if docker info >/dev/null 2>&1; then DOCKER="docker"
  elif [ "$ROOT" -eq 1 ] && $SUDO docker info >/dev/null 2>&1; then DOCKER="$SUDO docker"
  fi
fi
COMPOSE_DIRS=()
if [ -z "$DOCKER" ]; then
  echo "docker: $(have docker && echo 'present but not accessible' || echo 'not installed')"
else
  echo "docker_version: $($DOCKER version -f '{{.Server.Version}}' 2>/dev/null)"
  sub "/etc/docker/daemon.json"
  cat /etc/docker/daemon.json 2>/dev/null || echo "  none"
  sub "containers (name | image | image built | user | privileged | network | docker.sock | cap_add | published ports)"
  for c in $($DOCKER ps -q 2>/dev/null); do
    info=$($DOCKER inspect -f '{{.Name}}|{{.Config.Image}}|{{.Image}}|{{if .Config.User}}{{.Config.User}}{{else}}unset(image default; entrypoint may drop root){{end}}|privileged={{.HostConfig.Privileged}}|net={{.HostConfig.NetworkMode}}|{{range .Mounts}}{{if eq .Source "/var/run/docker.sock" "/run/docker.sock"}}SOCK{{end}}{{end}}|{{.HostConfig.CapAdd}}' "$c" 2>/dev/null)
    img_id=$(echo "$info" | cut -d'|' -f3)
    built=$($DOCKER image inspect -f '{{.Created}}' "$img_id" 2>/dev/null | cut -c1-10)
    ports=$($DOCKER port "$c" 2>/dev/null | tr '\n' ' ')
    echo "$info" | awk -F'|' -v b="$built" -v p="$ports" '{
      sock = ($7 ~ /SOCK/) ? "docker.sock MOUNTED" : "-"
      sub(/^\//, "", $1)
      print "  " $1 " | " $2 " | built " b " | user " $4 " | " $5 " | " $6 " | " sock " | cap_add " $8 " | " (p == "" ? "-" : p)
    }'
  done
  echo "[note: ports published on 0.0.0.0/:: bypass ufw/firewalld; Docker inserts its own iptables rules]"
  while IFS= read -r d; do [ -n "$d" ] && COMPOSE_DIRS+=("$d"); done < <(
    $DOCKER ps -q 2>/dev/null | xargs -r $DOCKER inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' 2>/dev/null | sort -u)
fi
COMPOSE_DIRS+=("${EXTRA_COMPOSE_DIRS[@]+"${EXTRA_COMPOSE_DIRS[@]}"}")

# Secret scan: key name + value kind only, never the value. The quote char is
# passed in as q because this program lives inside a single-quoted string.
SECRET_AWK='
function trim(s) {
  gsub("^[[:space:]\"" q "]+", "", s)
  gsub("[]\"," q "[:space:]]+$", "", s)
  return s
}
/^[[:space:]]*#/ { next }
{
  u = toupper($0)
  if (match(u, /[A-Z0-9_-]*(PASSWORD|PASSWD|_PASS|SECRET|TOKEN|API_?KEY|PRIVATE_?KEY|CREDENTIAL)[A-Z0-9_]*[[:space:]]*[:=]/)) {
    key = substr($0, RSTART, RLENGTH); sub(/[[:space:]]*[:=]$/, "", key); sub(/^-+/, "", key)
    val = substr($0, RSTART + RLENGTH); sub(/[[:space:]]+#.*$/, "", val)
    n++; K[n] = key; L[n] = NR; V[n] = trim(val)
  } else if (match($0, /[A-Za-z0-9_]+[[:space:]]*[:=][[:space:]]*[^[:space:]]/)) {
    # plain KEY=VALUE / KEY: VALUE, so a secret equal to a username or db name is caught
    val = substr($0, RSTART); sub(/^[A-Za-z0-9_]+[[:space:]]*[:=]/, "", val); sub(/[[:space:]]+#.*$/, "", val)
    plain[trim(val)] = 1
  }
}
END {
  for (i = 1; i <= n; i++) {
    v = V[i]; k = toupper(K[i])
    if (v == "") kind = "empty"
    else if (v ~ /^\$/) kind = "variable reference"
    else if (k ~ /_FILE$/ || v ~ /^\/run\/secrets\//) kind = "file reference"
    else {
      flags = ""
      if (length(v) < 12) flags = flags ", short"
      if (tolower(v) ~ /^(password|passw0rd|changeme|change_me|admin|root|secret|test|example|default|letmein|123456|12345678|qwerty|owncloud|nextcloud|postgres|mysql|mariadb|redis)$/) flags = flags ", common default"
      if (v in plain) flags = flags ", equals a non-secret value in this file (username/db name?)"
      seen = 0; for (j = 1; j <= n; j++) if (j != i && V[j] == v) seen++
      if (seen) flags = flags ", same value as " seen " other secret key(s)"
      kind = "LITERAL, " length(v) " chars" flags
    }
    printf "    line %d: %s -> %s\n", L[i], K[i], kind
  }
}'

sub "compose / .env files (permissions, git tracking, secret-looking keys — values never shown)"
if [ "${#COMPOSE_DIRS[@]}" -eq 0 ]; then
  echo "  no compose project directories found (pass --compose-dir DIR to add one)"
fi
for d in $(printf '%s\n' "${COMPOSE_DIRS[@]+"${COMPOSE_DIRS[@]}"}" | sort -u); do
  [ -d "$d" ] || { echo "  $d: not found"; continue; }
  remote=$(git -C "$d" remote get-url origin 2>/dev/null)
  echo "  dir: $d ${remote:+(git remote: $remote)}"
  for f in "$d"/docker-compose*.y*ml "$d"/compose*.y*ml "$d"/.env "$d"/*.env; do
    [ -f "$f" ] || continue
    tracked="untracked"
    if git -C "$d" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
      if git -C "$d" ls-files --error-unmatch "$f" >/dev/null 2>&1; then tracked="TRACKED in git"
      elif git -C "$d" check-ignore -q "$f" 2>/dev/null; then tracked="gitignored"; fi
    fi
    echo "  $(stat -c '%a %U:%G' "$f") $(basename "$f") [$tracked]"
    awk -v q="'" "$SECRET_AWK" "$f" 2>/dev/null
  done
done

# ---------------------------------------------------------------------------
section "kernel hardening (sysctl)"
for k in kernel.kptr_restrict kernel.dmesg_restrict kernel.unprivileged_bpf_disabled kernel.yama.ptrace_scope \
         kernel.randomize_va_space fs.protected_hardlinks fs.protected_symlinks fs.suid_dumpable \
         net.ipv4.ip_forward net.ipv4.tcp_syncookies net.ipv4.conf.all.rp_filter net.ipv4.conf.default.rp_filter \
         net.ipv4.conf.all.accept_redirects net.ipv4.conf.all.send_redirects net.ipv4.conf.all.accept_source_route \
         net.ipv4.conf.all.log_martians net.ipv6.conf.all.accept_redirects net.ipv6.conf.all.forwarding; do
  printf '  %s = %s\n' "$k" "$(sysctl -n "$k" 2>/dev/null || echo n/a)"
done
sub "rp_filter per physical/VPN interface (effective value = max(all, interface))"
for p in /sys/class/net/*; do
  [ -e "$p" ] || continue
  i=${p##*/}
  case "$i" in lo*|veth*|br-*|docker*) continue ;; esac
  printf '  %s = %s\n' "$i" "$(sysctl -n "net.ipv4.conf.$i.rp_filter" 2>/dev/null || echo n/a)"
done

# ---------------------------------------------------------------------------
section "file permissions"
sub "world-writable files under /etc and /usr/local (should be none)"
asroot_sh "find /etc /usr/local -xdev -type f -perm -0002 2>/dev/null | head -20; echo '  (end)'"
sub "SUID/SGID binaries not owned by any package"
asroot_sh 'find / -xdev \( -path /var/lib/docker -o -path /var/lib/containerd -o -path /snap -o -path /var/lib/containers \) -prune -o \( -perm -4000 -o -perm -2000 \) -type f -print 2>/dev/null | while read -r f; do dpkg -S "$f" >/dev/null 2>&1 || echo "  $f"; done; echo "  (end)"'
sub "home directory permissions"
for h in /home/* /root; do [ -d "$h" ] && stat -c '  %a %U %n' "$h" 2>/dev/null; done
sub "mount options for /tmp, /dev/shm, /home"
for m in /tmp /dev/shm /home; do
  out=$(findmnt -rno TARGET,OPTIONS "$m" 2>/dev/null)
  echo "  ${out:-$m: not a separate mount (inherits /)}"
done

# ---------------------------------------------------------------------------
section "remote access and VPN"
if have tailscale; then
  echo "tailscale_daemon: $(svc_state tailscaled)"
  echo "tailscale_backend_state: $(tailscale status --json 2>/dev/null | sed -n 's/.*"BackendState":[[:space:]]*"\([^"]*\)".*/\1/p' | head -1)  (Running = connected; NeedsLogin = logged out)"
  sub "tailscale prefs"
  tailscale debug prefs 2>/dev/null | grep -E '"(RunSSH|ShieldsUp|AdvertiseRoutes|ExitNodeID|AdvertiseTags|WantRunning)"' | sed 's/^[[:space:]]*/  /'
  sub "tailscale health (login URLs filtered)"
  tailscale status 2>&1 | grep -viE 'https?://' | grep -iE 'health|warn|expired|logged out|error' | head -5 | sed 's/^/  /'
else
  echo "tailscale: not installed"
fi
if have wg; then sub "wireguard interfaces"; asroot wg show interfaces 2>&1; fi
sub "tunnels / relays / remote desktop (reachable from outside regardless of the firewall)"
for s in cloudflared ngrok zerotier-one wayvnc vncserver-x11-serviced x11vnc; do
  echo "  $s: system=$(svc_state "$s")"
done
# rpi-connect runs as a *user* unit on Raspberry Pi OS
st=$(systemctl --user is-active rpi-connect 2>/dev/null); echo "  rpi-connect: user($(id -un))=${st:-unknown}"
sub "remote-access packages installed"
dpkg-query -W -f='${Package} ${Status}\n' rpi-connect rpi-connect-lite wayvnc realvnc-vnc-server x11vnc tigervnc-standalone-server anydesk teamviewer cloudflared 2>/dev/null | awk '/install ok installed/ {print "  " $1}'

# ---------------------------------------------------------------------------
section "time, logging and auditing"
echo "ntp_synchronized: $(timedatectl show -p NTPSynchronized --value 2>/dev/null)"
echo "journal_persistent: $([ -d /var/log/journal ] && echo yes || echo 'no (logs lost on reboot)')"
echo "auditd: $(svc_state auditd)"
if have lynis; then
  echo "lynis: installed ($(lynis show version 2>/dev/null))"
  asroot_sh "if [ -f /var/log/lynis-report.dat ]; then echo \"  last report: \$(grep -m1 '^report_datetime_end=' /var/log/lynis-report.dat | cut -d= -f2)\"; grep -E '^(hardening_index|warning\[\])=' /var/log/lynis-report.dat | sed 's/^/  /'; echo \"  suggestions: \$(grep -c '^suggestion\[\]=' /var/log/lynis-report.dat)\"; else echo '  no previous lynis report'; fi"
else
  echo "lynis: not installed"
fi

printf '\n### end\n'
