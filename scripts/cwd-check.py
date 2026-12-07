#!/usr/bin/env python3
"""UserPromptSubmit hook: warn when a prompt is about a repo other than the one this session runs in.

The failure it prevents: a session started in one repo is used to work on a PR
or issue of another repo. Claude Code files the transcript and the per-project
memory by the working folder, so that work lands under the wrong project, and
`/recap`, session retros and memory miss it.

When the prompt names a GitHub PR, issue or repo URL
(https://github.com/OWNER/REPO/...) or a cross-ref (OWNER/REPO#N) whose
OWNER/REPO matches none of the cwd's GitHub remotes, it adds context asking
Claude to warn the user once, in one line, and to suggest starting the session
in a checkout of that repo or a worktree of it. Each foreign repo is warned
about once per session.

No warning when the cwd is not a git repo, has no GitHub remote, or when the
named repo matches any of its remotes (origin, or upstream in a fork).

State: one JSON file per session in $CWD_CHECK_DIR (default
~/.claude/cwd-check), pruned after 14 days.

On by default; TKRISZTIAN95_CWD_CHECK=0 turns it off. Never blocks: an error
prints "cwd check: <reason>, check is OFF for this call" to stderr and exits 1,
which Claude Code shows as a non-blocking hook error.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import time

ENV_VAR = "TKRISZTIAN95_CWD_CHECK"
KEEP_SECONDS = 14 * 86400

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


# --- state ------------------------------------------------------------------------


def state_path(session_id):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", session_id or "")
    folder = os.path.expanduser(os.environ.get("CWD_CHECK_DIR") or "~/.claude/cwd-check")
    return os.path.join(folder, safe + ".json") if safe else None


def load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) and isinstance(data.get("warned"), list) else {"warned": []}
    except FileNotFoundError:
        return {"warned": []}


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


# --- main ---------------------------------------------------------------------------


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


def main():
    if os.environ.get(ENV_VAR) == "0":
        return 0
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            return 0
        prompt = payload.get("prompt")
        if not isinstance(prompt, str):
            return 0
        named = named_repos(prompt)
        if not named:
            return 0
        cwd = payload.get("cwd") or os.getcwd()
        mine = remotes(cwd)
        if not mine:
            return 0  # not a git repo, or no GitHub remote
        own = {m.lower() for m in mine}
        foreign = [n for n in named if n.lower() not in own]
        if not foreign:
            return 0
        path = state_path(payload.get("session_id") or "")
        data = load(path) if path else {"warned": []}
        warned = {w.lower() for w in data["warned"] if isinstance(w, str)}
        new = [n for n in foreign if n.lower() not in warned]
        if not new:
            return 0
        if path:
            data["warned"] = list(data["warned"]) + new
            save(path, data)
        context = hint(new, origin(cwd, mine), cwd)
    except Exception as exc:  # noqa: BLE001 - a hint hook must never break the session
        sys.stderr.write(f"cwd check: {type(exc).__name__}: {exc}, check is OFF for this call\n")
        return 1
    print(
        json.dumps(
            {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": context}},
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
