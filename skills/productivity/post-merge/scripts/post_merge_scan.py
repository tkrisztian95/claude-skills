#!/usr/bin/env python3
"""Read-only state scanner for the `post-merge` skill.

Prints one JSON object that says, for one pull request, what is left to clean
up after it merged. Every field is detected, never assumed:

  pr             number, url, title, state, merged_at, head, base, head_oid,
                 author, closing_issues (issues GitHub links as closed by it)
  merged         true only when gh reports state MERGED
  remote_branch  does the head branch still exist on the remote (git ls-remote)
  local_branch   does it exist locally; is every local commit in the PR head
                 (so deleting it loses nothing)
  worktree       the worktree that has the head branch checked out: its path,
                 whether it is the main worktree or the current directory, and
                 its uncommitted files
  base           where the base branch is checked out, how far it is behind
                 its remote, and whether a fast-forward is possible
  plugin         whether the repo is a Claude Code plugin marketplace, and
                 whether this machine has that marketplace and its plugins
  tickets        ticket keys (ABC-123) named in the title, branch or body
  post_merge_items  unticked "- [ ]" lines under the body's Test plan heading
                 that link no issue (#N), URL or ticket key
  warnings       every check that could not run, and why

It changes nothing: no fetch, no prune, no delete, no API mutation. Run
`git fetch --prune` first if you want ahead/behind against the newest remote.

Usage:
  python3 post_merge_scan.py scan [--pr N] [--repo OWNER/NAME] [--path DIR] [--remote NAME]

Standard library only. Exit 0 with JSON on stdout, also when checks degrade
(see "warnings"). Exit 1 with {"error": "...", "message": "..."} only when
the PR cannot be read at all.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys

NOT_TICKETS = {
    "UTF",
    "SHA",
    "ISO",
    "RFC",
    "HTTP",
    "TLS",
    "SSL",
    "AES",
    "RSA",
    "MD",
    "CVE",
    "GPT",
    "WCAG",
    "EUI",
    "ES",
    "PEP",
    "ECMA",
    "IEEE",
    "ANSI",
    "CWE",
    "GHSA",
}
TICKET_RE = re.compile(r"\b([A-Z][A-Z0-9]{1,9})-([1-9][0-9]{0,6})\b")
TEST_PLAN_HEADING = re.compile(r"^\s{0,3}(?:#{1,6}\s*|\*\*)test[ -]?plan\b", re.IGNORECASE)
SECTION_END = re.compile(r"^\s{0,3}(?:#{1,6}\s|(?:-{3,}|\*{3,}|_{3,})\s*$|\*\*[^*]+\*\*:?\s*$)")
FENCE = re.compile(r"^\s{0,3}(```|~~~)")
UNTICKED = re.compile(r"^\s*[-*+]\s+\[ \]\s+(.*\S)")
FOLLOW_UP_LINK = re.compile(r"(?<!\\)#\d+\b|https?://\S+")
PR_FIELDS = "number,url,title,state,mergedAt,headRefName,headRefOid,baseRefName,author,body,closingIssuesReferences"


class Fail(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def run(cmd: list[str], cwd: str | None = None) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, "", str(exc)
    return p.returncode, p.stdout, p.stderr


def git(path: str, *argv: str) -> tuple[int, str]:
    code, out, _ = run(["git", "-C", path, *argv])
    return code, out.strip()


def first_line(text: str) -> str:
    return next((ln.strip() for ln in (text or "").splitlines() if ln.strip()), "")


# ------------------------------------------------------------------ pure ---


def ticket_keys(*texts: str | None) -> list[str]:
    keys: list[str] = []
    for text in texts:
        for prefix, num in TICKET_RE.findall(text or ""):
            key = f"{prefix}-{num}"
            if prefix not in NOT_TICKETS and key not in keys:
                keys.append(key)
    return keys


def untracked_test_items(body: str | None) -> list[str]:
    """Unticked `- [ ]` items under a Test plan heading that link no follow-up.

    A follow-up link is a `#N` / `owner/repo#N` reference, a URL, or a ticket
    key (ABC-123) on the same line. Same rule as the `wrap` scanner.
    """
    items: list[str] = []
    in_plan = in_fence = False
    for line in (body or "").splitlines():
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if TEST_PLAN_HEADING.match(line):
            in_plan = True
            continue
        if in_plan and SECTION_END.match(line):
            in_plan = False
            continue
        if not in_plan:
            continue
        m = UNTICKED.match(line)
        if m and not FOLLOW_UP_LINK.search(line) and not ticket_keys(line):
            items.append(m.group(1))
    return items


def parse_worktrees(porcelain: str) -> list[dict]:
    """Parse `git worktree list --porcelain`. The first entry is the main worktree."""
    trees, cur = [], {}
    for line in porcelain.splitlines() + [""]:
        if not line:
            if cur:
                trees.append(cur)
            cur = {}
            continue
        key, _, val = line.partition(" ")
        if key == "worktree":
            cur["path"] = val
        elif key == "HEAD":
            cur["head"] = val
        elif key == "branch":
            cur["branch"] = val.removeprefix("refs/heads/")
        elif key in ("bare", "detached", "locked", "prunable"):
            cur[key] = val or True
    return trees


def claude_dir() -> str:
    return os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join("~", ".claude"))


def read_json(path: str):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def plugin_state(root: str, config_dir: str) -> dict:
    """Is the repo a plugin marketplace, and has this machine added and installed it?"""
    market = read_json(os.path.join(root, ".claude-plugin", "marketplace.json"))
    manifest = read_json(os.path.join(root, ".claude-plugin", "plugin.json"))
    res: dict = {
        "is_plugin": bool(manifest or market),
        "marketplace": None,
        "plugins": [],
        "version": (manifest or {}).get("version") if isinstance(manifest, dict) else None,
        "marketplace_added": False,
        "installed": [],
        "update_command": None,
    }
    if isinstance(market, dict):
        res["marketplace"] = market.get("name")
        res["plugins"] = [p.get("name") for p in market.get("plugins") or [] if isinstance(p, dict) and p.get("name")]
    if isinstance(manifest, dict) and manifest.get("name") and manifest["name"] not in res["plugins"]:
        res["plugins"].append(manifest["name"])
    name = res["marketplace"]
    if not name:
        return res
    known = read_json(os.path.join(config_dir, "plugins", "known_marketplaces.json"))
    res["marketplace_added"] = isinstance(known, dict) and name in known
    installed = read_json(os.path.join(config_dir, "plugins", "installed_plugins.json"))
    plugins = installed.get("plugins") if isinstance(installed, dict) else None
    if isinstance(plugins, dict):
        for key, entries in plugins.items():
            plugin, _, mkt = key.partition("@")
            if mkt != name:
                continue
            for e in entries if isinstance(entries, list) else [entries]:
                if isinstance(e, dict):
                    res["installed"].append(
                        {
                            "plugin": plugin,
                            "scope": e.get("scope"),
                            "version": e.get("version"),
                            "project": e.get("projectPath"),
                        }
                    )
    if res["marketplace_added"] or res["installed"]:
        res["update_command"] = f"/plugin marketplace update {name}"
    return res


# -------------------------------------------------------------------- gh ---


def gh_pr(pr: str | None, repo: str | None, cwd: str) -> dict:
    if not shutil.which("gh"):
        raise Fail("gh_missing", "the GitHub CLI `gh` is not on PATH; install it and run `gh auth login`")
    cmd = ["gh", "pr", "view"] + ([str(pr)] if pr else []) + (["--repo", repo] if repo else [])
    code, out, err = run(cmd + ["--json", PR_FIELDS], cwd=cwd)
    if code != 0:
        raise Fail("gh_failed", f"`{' '.join(cmd)}` failed: {first_line(err) or 'no output'}")
    try:
        return json.loads(out)
    except ValueError as exc:
        raise Fail("gh_failed", "`gh pr view` did not return JSON") from exc


# ------------------------------------------------------------------- git ---


def remote_branch(root: str, remote: str, head: str, warnings: list[str]) -> dict:
    code, out, err = run(["git", "-C", root, "ls-remote", "--exit-code", "--heads", remote, head])
    if code == 0:
        return {"name": f"{remote}/{head}", "exists": True}
    if code == 2:
        return {"name": f"{remote}/{head}", "exists": False}
    warnings.append(f"remote branch check failed: {first_line(err) or 'git ls-remote exit ' + str(code)}")
    return {"name": f"{remote}/{head}", "exists": None}


def local_branch(root: str, head: str, head_oid: str) -> dict:
    code, tip = git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{head}")
    if code != 0:
        return {"name": head, "exists": False}
    res = {"name": head, "exists": True, "tip": tip, "matches_pr_head": tip == head_oid}
    if tip == head_oid:
        res["contained_in_pr"] = True
    elif head_oid:
        c, _ = git(root, "merge-base", "--is-ancestor", tip, head_oid)
        res["contained_in_pr"] = c == 0
    else:
        res["contained_in_pr"] = False
    if not res["contained_in_pr"]:
        c, out = git(root, "rev-list", "--count", f"{head_oid}..{tip}") if head_oid else (1, "")
        res["commits_not_in_pr"] = int(out) if c == 0 and out.isdigit() else None
    return res


def dirty_files(path: str) -> list[str] | None:
    code, out = git(path, "status", "--porcelain")
    return None if code != 0 else [ln for ln in out.splitlines() if ln.strip()]


def worktree_state(trees: list[dict], head: str, cwd: str) -> dict | None:
    real_cwd = os.path.realpath(cwd)
    for i, t in enumerate(trees):
        if t.get("branch") != head:
            continue
        path = t["path"]
        dirty = dirty_files(path) if os.path.isdir(path) else None
        rp = os.path.realpath(path)
        res = {
            "path": path,
            "is_main": i == 0,
            "contains_cwd": real_cwd == rp or real_cwd.startswith(rp + os.sep),
            "locked": bool(t.get("locked")),
            "prunable": bool(t.get("prunable")),
            "dirty": (dirty or [])[:20],
            "dirty_count": None if dirty is None else len(dirty),
        }
        reasons = []
        if dirty is None:
            reasons.append("status unreadable")
        elif dirty:
            reasons.append(f"{len(dirty)} uncommitted or untracked file(s)")
        if res["is_main"]:
            reasons.append("main worktree: switch it to the base instead of removing it")
        if res["contains_cwd"]:
            reasons.append("this session runs inside it")
        if res["locked"]:
            reasons.append("locked")
        res["removal_safe"] = not reasons
        res["reasons"] = reasons
        return res
    return None


def base_state(root: str, trees: list[dict], remote: str, base: str) -> dict:
    res: dict = {"name": base, "remote_ref": f"{remote}/{base}"}
    code, _ = git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{base}")
    res["local_exists"] = code == 0
    code, _ = git(root, "rev-parse", "--verify", "--quiet", f"refs/remotes/{remote}/{base}")
    res["remote_ref_exists"] = code == 0
    where = next((t["path"] for t in trees if t.get("branch") == base), None)
    res["checked_out_in"] = where
    if where:
        dirty = dirty_files(where)
        res["checkout_dirty_count"] = None if dirty is None else len(dirty)
    if res["local_exists"] and res["remote_ref_exists"]:
        code, out = git(root, "rev-list", "--left-right", "--count", f"{base}...{remote}/{base}")
        if code == 0 and len(out.split()) == 2:
            ahead, behind = (int(x) for x in out.split())
            res.update(ahead=ahead, behind=behind, ff_possible=ahead == 0)
    return res


# ------------------------------------------------------------------ main ---


def scan(args: argparse.Namespace) -> dict:
    cwd = os.path.abspath(args.path or os.getcwd())
    pr = gh_pr(args.pr, args.repo, cwd)
    warnings: list[str] = []
    head, base, head_oid = pr.get("headRefName") or "", pr.get("baseRefName") or "", pr.get("headRefOid") or ""
    closing = [
        {
            "number": i.get("number"),
            "url": i.get("url"),
            "repo": (i.get("repository") or {}).get("nameWithOwner") if isinstance(i.get("repository"), dict) else None,
        }
        for i in pr.get("closingIssuesReferences") or []
        if isinstance(i, dict)
    ]
    result: dict = {
        "pr": {
            "number": pr.get("number"),
            "url": pr.get("url"),
            "title": pr.get("title"),
            "state": pr.get("state"),
            "merged_at": pr.get("mergedAt"),
            "head": head,
            "base": base,
            "head_oid": head_oid,
            "author": (pr.get("author") or {}).get("login"),
            "closing_issues": closing,
        },
        "merged": pr.get("state") == "MERGED",
        "tickets": ticket_keys(pr.get("title"), head, pr.get("body")),
        "post_merge_items": untracked_test_items(pr.get("body")),
        "warnings": warnings,
    }
    code, root = git(cwd, "rev-parse", "--show-toplevel")
    if code != 0:
        warnings.append(f"not in a git repository ({cwd}): local branch, worktree and base checks skipped")
        result["plugin"] = None
        return result
    result["repo_root"] = root
    result["plugin"] = plugin_state(root, claude_dir())
    remotes = git(root, "remote")[1].split()
    if args.remote not in remotes:
        warnings.append(f"remote '{args.remote}' not found (remotes: {', '.join(remotes) or 'none'})")
        result["remote_branch"] = {"name": f"{args.remote}/{head}", "exists": None}
    else:
        result["remote_branch"] = remote_branch(root, args.remote, head, warnings)
    code, porcelain = git(root, "worktree", "list", "--porcelain")
    trees = parse_worktrees(porcelain) if code == 0 else []
    if code != 0:
        warnings.append("git worktree list failed")
    result["local_branch"] = local_branch(root, head, head_oid)
    result["worktree"] = worktree_state(trees, head, cwd)
    result["base"] = base_state(root, trees, args.remote, base)
    code, fetch_head = git(root, "rev-parse", "--git-path", "FETCH_HEAD")
    if code == 0:
        fh = fetch_head if os.path.isabs(fetch_head) else os.path.join(root, fetch_head)
        if not os.path.exists(fh):
            warnings.append("never fetched: run `git fetch --prune` for an up-to-date base")
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan", help="report the post-merge state of one PR")
    s.add_argument("--pr", help="PR number or URL (default: the current branch's PR)")
    s.add_argument("--repo", help="OWNER/NAME (default: the repo of --path)")
    s.add_argument("--path", help="a directory inside the local clone (default: current)")
    s.add_argument("--remote", default="origin")
    args = ap.parse_args(argv)
    try:
        out = scan(args)
    except Fail as exc:
        print(json.dumps({"error": exc.code, "message": exc.message}))
        return 1
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
