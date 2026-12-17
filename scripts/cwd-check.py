#!/usr/bin/env python3
"""Catch work on a repo other than the one this session runs in.

The failure it prevents: a session started in one repo is used to work on a
ticket, PR or branch of another repo. Claude Code files the transcript and the
per-project memory by the working folder, so that work lands under the wrong
project, and `/recap`, session retros and memory miss it.

It runs as two hooks.

UserPromptSubmit (adds context, never blocks). It asks Claude to warn the user
once, in one line, and to suggest starting the session in the right place, when
the prompt names:

  a repo    a GitHub PR, issue or repo URL (https://github.com/OWNER/REPO/...) or
            a cross-ref (OWNER/REPO#N) whose OWNER/REPO matches none of the cwd's
            GitHub remotes. Each foreign repo is warned about once per session.
  a ticket  a key (ABC-123) whose prefix belongs to another bucket. Opt-in: give
            the buckets in ~/.claude/focus/config.json (the `focus` skill's file,
            or $CLAUDE_FOCUS_DIR) a `tickets` list, for example
            {"name": "work", "paths": ["~/code/work"], "tickets": ["ABC"]}. A key
            cannot tell two repos of one bucket apart; the command check does.

PreToolUse on Bash (blocks once). A command that starts work in another repo is
stopped before it runs: `git checkout -b`, `git switch -c`, `git worktree add`
(not --detach, which only reads) or `git commit`, after a `cd` or with
`git -C`. Claude must tell the user and ask: hand the work to a session in that
repo, or go on here. The same command passes once the user has typed a message or
answered a question dialog after the stop; then that repo is not stopped again in
this session. In a headless run (nobody has typed anything) the second try passes.

No warning and no stop when the session's folder is not a git repo. The command
check also leaves alone: another worktree or clone of the same repo, a repo inside
the session's own folder, a repo without a remote (a scratch repo), and a folder
the command text does not give away (`cd "$(mktemp -d)"`).

State: one JSON file per session in $CWD_CHECK_DIR (default
~/.claude/cwd-check), pruned after 14 days.

On by default; TKRISZTIAN95_CWD_CHECK=0 turns both off. Exit codes: 0 pass; 2 stop
(reason on stderr); 1 an error, which never blocks: it prints "cwd check:
<reason>, check is OFF for this call" to stderr, and Claude Code shows that as a
non-blocking hook error.
"""

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time

ENV_VAR = "TKRISZTIAN95_CWD_CHECK"
KEEP_SECONDS = 14 * 86400
HERE = os.path.dirname(os.path.abspath(__file__))
RENAME_SCRIPT = os.path.join(HERE, "..", "skills", "productivity", "rename-suggest", "scripts", "rename_suggest.py")
CONSENT_SCRIPT = os.path.join(HERE, "consent-gate.py")

NAME = r"[A-Za-z0-9_.-]+"
# github.com/<first>/... where <first> is a site page, not an owner.
NOT_OWNERS = {
    "orgs",
    "settings",
    "notifications",
    "marketplace",
    "apps",
    "features",
    "about",
    "topics",
    "sponsors",
    "users",
    "login",
    "logout",
    "search",
    "explore",
    "pulls",
    "issues",
    "enterprise",
    "collections",
    "trending",
    "new",
    "organizations",
    "codespaces",
    "copilot",
    "security",
    "pricing",
    "readme",
    "site",
    "customer-stories",
    "team",
    "events",
    "stars",
    "watching",
    "dashboard",
}
URL_RE = re.compile(r"https?://(?:www\.)?github\.com/(" + NAME + r")/(" + NAME + r")", re.I)
XREF_RE = re.compile(r"(?<![\w./@:-])(" + NAME + r")/(" + NAME + r")#\d+\b")
TICKET_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9]{1,9})-[1-9][0-9]{0,6}(?![0-9])")
COMMIT_RE = re.compile(r"^(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*git(?:\s+-C\s+\S+|\s+-c\s+\S+)*\s+commit(?=\s|$)")
REMOTE_RE = re.compile(r"github\.com[:/]+(" + NAME + r")/(" + NAME + r")/?\s*$", re.I)


def norm(owner, repo):
    repo = re.sub(r"\.git$", "", repo)
    return f"{owner}/{repo}"


def named_repos(prompt):
    """OWNER/REPO named in the prompt, in order, without duplicates (case-insensitive)."""
    found = []
    for m in list(URL_RE.finditer(prompt)) + list(XREF_RE.finditer(prompt)):
        owner, repo = m.group(1), m.group(2)
        if owner.lower() in NOT_OWNERS or repo in (".", ".."):
            continue
        name = norm(owner, repo.rstrip("."))
        if name.lower() not in (f.lower() for f in found):
            found.append(name)
    return found


def remotes(cwd):
    """GitHub OWNER/REPO of every remote of the git repo at cwd; [] when it is not one."""
    try:
        proc = subprocess.run(["git", "-C", cwd, "remote", "-v"], capture_output=True, text=True, timeout=5)
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return []
    if proc.returncode != 0:
        return []
    out = []
    for line in proc.stdout.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        m = REMOTE_RE.search(parts[1])
        if m:
            name = norm(m.group(1), m.group(2))
            if name not in out:
                out.append(name)
    return out


def origin(cwd, names):
    try:
        proc = subprocess.run(
            ["git", "-C", cwd, "remote", "get-url", "origin"], capture_output=True, text=True, timeout=5
        )
        m = REMOTE_RE.search(proc.stdout.strip()) if proc.returncode == 0 else None
        if m:
            return norm(m.group(1), m.group(2))
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        pass
    return names[0]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def git(cwd, *args):
    try:
        proc = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return proc.stdout.strip() if proc.returncode == 0 else ""


# --- tickets of another bucket ------------------------------------------------------


def buckets():
    """[(name, [folders], {TICKET PREFIXES})] from the focus config, or [] when there is none."""
    root = os.path.expanduser(os.environ.get("CLAUDE_FOCUS_DIR") or "~/.claude/focus")
    try:
        with open(os.path.join(root, "config.json"), encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return []
    out = []
    for b in (data.get("buckets") or []) if isinstance(data, dict) else []:
        if isinstance(b, dict) and b.get("name"):
            paths = [os.path.realpath(os.path.expanduser(p)) for p in b.get("paths") or [] if isinstance(p, str)]
            keys = {t.strip().rstrip("-").upper() for t in b.get("tickets") or [] if isinstance(t, str) and t.strip()}
            out.append((str(b["name"]), paths, keys))
    return out


def foreign_tickets(prompt, cwd):
    """(key, its bucket, this folder's bucket) for the first ticket of another bucket, or None."""
    keys = [(m.group(0), m.group(1).upper()) for m in TICKET_RE.finditer(prompt)]
    rules = buckets() if keys else []
    if not any(prefixes for _, _, prefixes in rules):
        return None
    where = os.path.realpath(cwd)
    mine, mine_len = None, -1
    for rule in rules:
        for p in rule[1]:
            if (where == p or where.startswith(p.rstrip(os.sep) + os.sep)) and len(p) > mine_len:
                mine, mine_len = rule, len(p)
    if not mine:
        return None
    for key, prefix in keys:
        if prefix in mine[2]:
            continue
        for name, _, prefixes in rules:
            if name != mine[0] and prefix in prefixes:
                return key, name, mine[0]
    return None


def ticket_hint(key, theirs, mine, cwd):
    return (
        f"cwd check: the user's prompt names {key}, a ticket of the {theirs} bucket, but this session runs in {cwd}, "
        f"in the {mine} bucket. Warn the user in one line at the start of your reply, before you work on it: "
        "transcripts, per-project memory and session names are filed by the working folder, so this work would be "
        f"filed under the wrong project. Suggest a new session in the {theirs} repo the ticket belongs to. Reading "
        "the ticket to answer a question is fine here; before you build anything for it, get the user's answer."
    )


# --- state ------------------------------------------------------------------------


def state_path(session_id):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", session_id or "")
    folder = os.path.expanduser(os.environ.get("CWD_CHECK_DIR") or "~/.claude/cwd-check")
    return os.path.join(folder, safe + ".json") if safe else None


def load(path):
    """{"warned": [names already warned about], "stopped": {repo: transcript size at the stop, or null once passed}}"""
    data = None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        pass
    data = data if isinstance(data, dict) else {}
    warned, stopped = data.get("warned"), data.get("stopped")
    return {
        "warned": warned if isinstance(warned, list) else [],
        "stopped": stopped if isinstance(stopped, dict) else {},
    }


def save(path, data):
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    os.replace(tmp, path)
    cutoff = time.time() - KEEP_SECONDS
    for name in os.listdir(folder):
        p = os.path.join(folder, name)
        try:
            if name.endswith(".json") and os.path.getmtime(p) < cutoff:
                os.remove(p)
        except OSError:
            pass


# --- commands that start work in another repo -------------------------------------------


def slug(url):
    """OWNER/REPO (lower case) of a remote on a host, or None for a local path."""
    if url.startswith("file:") or not re.search(r"^[\w+.-]+://|^[^/]+:", url):
        return None
    m = re.search(r"[:/]([^/:\s]+/[^/\s]+?)(?:\.git)?/?$", url)
    return m.group(1).lower() if m else None


def remote_slugs(folder):
    urls = git(folder, "config", "--get-regexp", r"^remote\..*\.url$").splitlines()
    return [n for n in (slug(line.split(None, 1)[1]) for line in urls if " " in line) if n]


def is_other_repo(folder, home):
    """True when `folder` is in a repo with a remote that is not the session's repo, a clone of it or inside it."""
    top, home_top = git(folder, "rev-parse", "--show-toplevel"), git(home, "rev-parse", "--show-toplevel")
    common = ("rev-parse", "--path-format=absolute", "--git-common-dir")
    if not top or not home_top or git(folder, *common) == git(home, *common):
        return False
    if os.path.realpath(top).startswith(os.path.realpath(home_top) + os.sep):
        return False
    theirs = remote_slugs(folder)
    return bool(theirs) and not set(theirs) & set(remote_slugs(home))


def work_starts(command, cwd):
    """[(command text, folder)] of the steps that make a branch, a worktree or a commit."""
    rs = load_module("rename_suggest", RENAME_SCRIPT)
    out = []
    for masked, full, folder in rs.segments_in_folders(command, cwd):
        if not folder or not os.path.isdir(folder) or rs.NOOP_FLAG_RE.search(masked):
            continue
        tree = rs.WORKTREE_RE.match(masked)
        if tree and rs.detached_start(rs.WORKTREE_RE.match(full).group(1) if rs.WORKTREE_RE.match(full) else ""):
            continue  # a detached worktree only reads the code
        if tree or rs.BRANCH_RE.match(masked) or COMMIT_RE.match(masked):
            out.append((full, folder))
    return out


def user_spoke_since(transcript, size):
    """True when the user typed a message or answered a dialog after the transcript had `size` bytes, and also
    when there is no message from the user at all: then nobody is there to ask."""
    if not transcript or not os.path.isfile(transcript):
        return True
    cg = load_module("consent_gate", CONSENT_SCRIPT)
    path = cg.main_transcript(transcript)
    anyone, at = False, 0
    with open(path, "rb") as fh:
        for raw in fh:
            start, at = at, at + len(raw)
            if b'"user"' not in raw and b'"queued_command"' not in raw:
                continue
            try:
                entry = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(entry, dict):
                continue
            if cg.human_text(entry) is not None or any(cg.dialog_answers(entry).values()):
                anyone = True
                if start >= size:
                    return True
    return not anyone


def transcript_size(transcript):
    if not transcript or not os.path.isfile(transcript):
        return 0
    return os.path.getsize(load_module("consent_gate", CONSENT_SCRIPT).main_transcript(transcript))


def stop_text(step, folder, theirs, home, here):
    step = " ".join(step.split())
    step = step[:117] + "..." if len(step) > 120 else step
    return (
        f"cwd check: stopped `{step}`. It starts work in {theirs} ({folder}), but this session runs in {home}, a "
        f"checkout of {here}. Transcripts, per-project memory and session names are filed by the session's folder, "
        "so this work would be filed under the wrong project.\n"
        f"Tell the user now, in one line, and ask: hand this work to a session in {theirs}, or go on here? For the "
        "first, write a handoff (the `handoff` skill, if installed) and suggest the name "
        "`/rename CLOSE ME - <TICKET> <task> (now in <repo>)` for this session. For the second, run the same command "
        "again: it passes once the user has answered. Do not reach the same result with another command. If you are "
        "a subagent, stop and report this to your caller. If nobody can answer now, end your turn and say what you "
        "need.\n"
    )


def check_command(payload):
    """Exit code for a Bash call: 2 (reason on stderr) to stop it, else 0."""
    command = (payload.get("tool_input") or {}).get("command")
    if not isinstance(command, str):
        return 0
    cwd = payload.get("cwd") or os.getcwd()
    # The folder the session is filed under, also after a `cd` that stuck.
    home = os.environ.get("CLAUDE_PROJECT_DIR") or cwd
    path = state_path(payload.get("session_id") or "")
    for step, folder in work_starts(command, cwd):
        if not is_other_repo(folder, home):
            continue
        theirs = remote_slugs(folder)[0]
        data = load(path) if path else {"warned": [], "stopped": {}}
        stopped = data["stopped"]
        if theirs in stopped and stopped[theirs] is None:
            continue
        transcript = payload.get("transcript_path") or ""
        if theirs in stopped and user_spoke_since(transcript, stopped[theirs]):
            stopped[theirs] = None
            save(path, data)
            continue
        if not path:
            return 0  # without a session id the stop could never be lifted
        if theirs not in stopped:
            stopped[theirs] = transcript_size(transcript)
            save(path, data)
        here = (remote_slugs(home) or [os.path.basename(home)])[0]
        sys.stderr.write(stop_text(step, folder, theirs, home, here))
        return 2
    return 0


# --- prompts --------------------------------------------------------------------------


def hint(foreign, here, cwd):
    names = ", ".join(foreign)
    them = "that repo" if len(foreign) == 1 else "those repos"
    return (
        f"cwd check: the user's prompt names {names}, but this session runs in {cwd}, a checkout of {here}. "
        f"Warn the user once, in one line, before you work on it: transcripts and per-project memory are filed "
        f"by the working folder, so work on {them} from this session is filed under {here}. Suggest starting a "
        f"new session in a checkout of {names} (or a worktree of it). Then go on with the request unless the "
        "user wants to switch. Don't repeat the warning for the same repo in this session."
    )


def prompt_context(prompt, cwd, session_id):
    """What to tell Claude about a prompt that names another repo's work, or ""."""
    path = state_path(session_id)
    data = load(path) if path else {"warned": [], "stopped": {}}
    warned = {w.lower() for w in data["warned"] if isinstance(w, str)}
    named, mine = named_repos(prompt), []
    if named:
        mine = remotes(cwd)  # [] when it is not a git repo, or has no GitHub remote
    own = {m.lower() for m in mine}
    new = [n for n in named if mine and n.lower() not in own and n.lower() not in warned]
    texts = [hint(new, origin(cwd, mine), cwd)] if new else []
    ticket = None if new else foreign_tickets(prompt, cwd)  # one warning is enough
    if ticket:
        mark = f"tickets of {ticket[1]}"
        if mark.lower() not in warned:
            new, texts = [mark], [ticket_hint(*ticket, cwd)]
    if new and path:
        data["warned"] = list(data["warned"]) + new
        save(path, data)
    return "".join(texts)


# --- main ---------------------------------------------------------------------------


def main():
    if os.environ.get(ENV_VAR) == "0":
        return 0
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            return 0
        if payload.get("tool_name") == "Bash":
            return check_command(payload)
        prompt = payload.get("prompt")
        if not isinstance(prompt, str):
            return 0
        context = prompt_context(prompt, payload.get("cwd") or os.getcwd(), payload.get("session_id") or "")
    except Exception as exc:  # noqa: BLE001 - an internal error must never break the session
        sys.stderr.write(f"cwd check: {type(exc).__name__}: {exc}, check is OFF for this call\n")
        return 1
    if context:
        out = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": context}}
        print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
