#!/usr/bin/env python3
"""Read-only loose-end scanner for the `wrap` skill.

Prints one JSON object per line (JSON Lines) for Claude to group and present.
Every record has a "kind":

  status     what was checked and what was skipped (gh missing, not a repo, ...)
  pr         an open PR you authored that has at least one flag
  pr_ticket  an open PR you authored whose title/branch names ticket keys
             (input for the ticket-drift check: a ticket still in the backlog
             while its PR is open)
  merged_pr  a PR you authored, merged recently, whose title/branch/body names
             ticket keys (input for the optional ticket-drift check), or whose
             test plan still has unticked items with no follow-up link
  worktree   a worktree of the current repo that has at least one flag
  branch     a local branch of the current repo that has at least one flag
  stash      one stash entry
  summary    counts, so "nothing to report" is distinguishable from "not run"

It never changes anything: no fetch (unless --fetch), no push, no prune, no
remove, no API mutation. `gh` problems degrade to a status record; the local
git scan still runs.

Usage:
  python3 wrap_scan.py                 # prs + local
  python3 wrap_scan.py prs [--here | --repo OWNER/NAME]
  python3 wrap_scan.py local [--path DIR] [--fetch]
Options (both subcommands accept all of them):
  --draft-days N    flag drafts older than N days (default 3)
  --stale-days N    flag open PRs idle for N days (default 14)
  --merged-days N   look back N days for merged PRs (default 7)
  --all             also emit open PRs / worktrees with no flags
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone

NOW = datetime.now(timezone.utc)

# Ticket-shaped keys (ABC-123) that are standards, hashes or CVEs, not tickets.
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

# Test-plan parsing for merged PRs: an unticked box left on a merged PR is a
# check nobody will run unless it links a follow-up issue or ticket.
TEST_PLAN_HEADING = re.compile(r"^\s{0,3}(?:#{1,6}\s*|\*\*)test[ -]?plan\b", re.IGNORECASE)
SECTION_END = re.compile(r"^\s{0,3}(?:#{1,6}\s|(?:-{3,}|\*{3,}|_{3,})\s*$|\*\*[^*]+\*\*:?\s*$)")
FENCE = re.compile(r"^\s{0,3}(```|~~~)")
UNTICKED = re.compile(r"^\s*[-*+]\s+\[ \]\s+(.*\S)")
FOLLOW_UP_LINK = re.compile(r"(?<!\\)#\d+\b|https?://\S+")


def emit(record: dict) -> None:
    print(json.dumps(record, ensure_ascii=False), flush=True)


def run(cmd: list[str], cwd: str | None = None) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, "", str(exc)
    return p.returncode, p.stdout, p.stderr


def first_line(text: str) -> str:
    return next((ln.strip() for ln in text.splitlines() if ln.strip()), "")


def days_since(iso: str | None) -> int | None:
    if not iso:
        return None
    try:
        then = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (NOW - then).days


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
    key (ABC-123) on the same line. Pure; unit-tested.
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
            text = m.group(1)
            items.append(text if len(text) <= 120 else text[:117] + "...")
    return items


# --------------------------------------------------------------------- gh ---


def gh_state() -> tuple[bool, str]:
    if not shutil.which("gh"):
        return False, "gh not installed"
    code, out, err = run(["gh", "auth", "status"])
    if code != 0:
        return False, "gh not authenticated (run `gh auth login`)"
    return True, "ok"


PR_FIELDS = """
  number title url isDraft createdAt updatedAt headRefName
  repository { nameWithOwner }
  mergeable mergeStateStatus reviewDecision
  commits(last: 1) { nodes { commit { statusCheckRollup { state } } } }
  reviewThreads(first: 100) { nodes { isResolved isOutdated } }
"""
MERGED_FIELDS = """
  number title url mergedAt headRefName body repository { nameWithOwner }
"""
SEARCH_QUERY = """
query($q: String!, $after: String) {
  search(query: $q, type: ISSUE, first: 25, after: $after) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes { ... on PullRequest { %s } }
  }
}
"""


def gh_search(q: str, fields: str, limit: int) -> tuple[list[dict], int, str | None]:
    """Page through a GraphQL PR search. Returns (nodes, total, error)."""
    nodes: list[dict] = []
    total = 0
    after = None
    while len(nodes) < limit:
        cmd = ["gh", "api", "graphql", "-f", "query=" + SEARCH_QUERY % fields, "-f", "q=" + q]
        if after:
            cmd += ["-f", "after=" + after]
        code, out, err = run(cmd)
        if code != 0:
            return nodes, total, first_line(err) or "gh api graphql failed"
        try:
            search = json.loads(out)["data"]["search"]
        except (ValueError, KeyError, TypeError):
            return nodes, total, "unexpected GraphQL response"
        total = search.get("issueCount", 0)
        nodes += [n for n in search.get("nodes", []) if n]
        page = search.get("pageInfo") or {}
        if not page.get("hasNextPage"):
            break
        after = page.get("endCursor")
    return nodes[:limit], total, None


def pr_flags(pr: dict, draft_days: int, stale_days: int) -> dict:
    """Turn one GraphQL PullRequest node into a pr record (pure; unit-tested)."""
    age = days_since(pr.get("createdAt"))
    idle = days_since(pr.get("updatedAt"))
    commits = (pr.get("commits") or {}).get("nodes") or []
    rollup = ((commits[0].get("commit") or {}).get("statusCheckRollup") or {}) if commits else {}
    checks = rollup.get("state")  # SUCCESS / FAILURE / ERROR / PENDING / EXPECTED / None
    threads = (pr.get("reviewThreads") or {}).get("nodes") or []
    unresolved = sum(1 for t in threads if not t.get("isResolved"))
    draft = bool(pr.get("isDraft"))
    review = pr.get("reviewDecision")
    mergeable = pr.get("mergeable")
    merge_state = pr.get("mergeStateStatus")

    flags = []
    if draft and age is not None and age > draft_days:
        flags.append("draft_stale")
    if idle is not None and idle >= stale_days:
        flags.append("stale")
    if mergeable == "CONFLICTING":
        flags.append("conflicting")
    if checks in ("FAILURE", "ERROR"):
        flags.append("checks_failing")
    if unresolved:
        flags.append("unresolved_threads")
    if review == "CHANGES_REQUESTED":
        flags.append("changes_requested")
    if review == "APPROVED" and not draft:
        flags.append("approved_unmerged")
    if merge_state == "BEHIND":
        flags.append("behind_base")

    return {
        "kind": "pr",
        "repo": (pr.get("repository") or {}).get("nameWithOwner"),
        "number": pr.get("number"),
        "title": pr.get("title"),
        "url": pr.get("url"),
        "head": pr.get("headRefName"),
        "draft": draft,
        "age_days": age,
        "idle_days": idle,
        "mergeable": mergeable,
        "merge_state": merge_state,
        "review": review,
        "checks": checks,
        "unresolved_threads": unresolved,
        "flags": flags,
    }


def pr_ticket_record(pr: dict) -> dict | None:
    """A pr_ticket record for an open PR that names ticket keys, or None (pure; unit-tested).

    Branch names are often lower case (feat/abc-12-x), so the branch is upper-cased first. A
    branch word that only looks like a key (FIX-2) is dropped later: the tracker doesn't know it."""
    keys = ticket_keys(pr.get("title"), (pr.get("headRefName") or "").upper())
    if not keys:
        return None
    return {
        "kind": "pr_ticket",
        "repo": (pr.get("repository") or {}).get("nameWithOwner"),
        "number": pr.get("number"),
        "url": pr.get("url"),
        "draft": bool(pr.get("isDraft")),
        "tickets": keys,
    }


def scan_prs(args: argparse.Namespace, gh_ok: bool, gh_reason: str) -> dict:
    counts = {
        "open_prs": 0,
        "flagged_prs": 0,
        "open_with_tickets": 0,
        "merged_prs": 0,
        "merged_with_tickets": 0,
        "merged_with_untracked_test_items": 0,
    }
    if not gh_ok:
        emit({"kind": "status", "check": "prs", "ok": False, "reason": gh_reason})
        return counts

    scope = "author:@me archived:false"
    if args.here:
        code, out, err = run(["gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"])
        if code != 0:
            emit(
                {
                    "kind": "status",
                    "check": "prs",
                    "ok": False,
                    "reason": "--here: cannot resolve current repo: " + first_line(err),
                }
            )
            return counts
        args.repo = out.strip()
    if args.repo:
        scope += " repo:" + args.repo

    nodes, total, error = gh_search("is:pr is:open " + scope, PR_FIELDS, args.limit)
    emit(
        {
            "kind": "status",
            "check": "prs",
            "ok": error is None,
            "scope": args.repo or "all repos",
            "open_total": total,
            "fetched": len(nodes),
            **({"reason": error} if error else {}),
        }
    )
    counts["open_prs"] = len(nodes)
    for node in nodes:
        rec = pr_flags(node, args.draft_days, args.stale_days)
        if rec["flags"]:
            counts["flagged_prs"] += 1
        if rec["flags"] or args.all:
            emit(rec)
        tickets = pr_ticket_record(node)
        if tickets:
            counts["open_with_tickets"] += 1
            emit(tickets)

    since = datetime.fromtimestamp(NOW.timestamp() - args.merged_days * 86400, timezone.utc)
    merged, _, error = gh_search(
        f"is:pr is:merged merged:>={since.date().isoformat()} " + scope, MERGED_FIELDS, args.limit
    )
    if error:
        emit({"kind": "status", "check": "merged_prs", "ok": False, "reason": error})
    counts["merged_prs"] = len(merged)
    for node in merged:
        keys = ticket_keys(node.get("title"), node.get("headRefName"), node.get("body"))
        untracked = untracked_test_items(node.get("body"))
        if not keys and not untracked:
            continue
        if keys:
            counts["merged_with_tickets"] += 1
        if untracked:
            counts["merged_with_untracked_test_items"] += 1
        emit(
            {
                "kind": "merged_pr",
                "repo": (node.get("repository") or {}).get("nameWithOwner"),
                "number": node.get("number"),
                "title": node.get("title"),
                "url": node.get("url"),
                "merged_at": node.get("mergedAt"),
                "tickets": keys,
                "untracked_test_items": untracked,
                "flags": ["test_items_no_followup"] if untracked else [],
            }
        )
    return counts


# -------------------------------------------------------------------- git ---


def git(path: str, *argv: str) -> tuple[int, str]:
    code, out, _ = run(["git", "-C", path, *argv])
    return code, out


def count(path: str, *argv: str) -> int:
    code, out = git(path, "rev-list", "--count", *argv)
    return int(out.strip()) if code == 0 and out.strip().isdigit() else 0


def hours_since_mtime(file: str) -> float | None:
    try:
        return round((time.time() - os.path.getmtime(file)) / 3600, 1)
    except OSError:
        return None


def parse_worktrees(porcelain: str) -> list[dict]:
    """Parse `git worktree list --porcelain` (pure; unit-tested)."""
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


def pr_map(root: str, gh_ok: bool) -> tuple[dict[str, dict], str | None]:
    if not gh_ok:
        return {}, "gh unavailable"
    code, out, err = run(
        [
            "gh",
            "pr",
            "list",
            "--state",
            "all",
            "--limit",
            "300",
            "--json",
            "number,state,headRefName,headRefOid,url,isDraft",
        ],
        cwd=root,
    )
    if code != 0:
        return {}, first_line(err) or "gh pr list failed"
    prs: dict[str, dict] = {}
    for pr in json.loads(out or "[]"):  # newest first; keep the newest per branch
        prs.setdefault(pr["headRefName"], pr)
    return prs, None


def pr_ref(pr: dict | None) -> dict | None:
    if not pr:
        return None
    return {"number": pr["number"], "state": pr["state"], "url": pr["url"], "draft": pr.get("isDraft")}


def contained_in_pr(root: str, oid: str, pr: dict | None) -> bool:
    """True when `oid` is the PR head or an ancestor of it (nothing local-only)."""
    if not pr or not pr.get("headRefOid"):
        return False
    if oid == pr["headRefOid"]:
        return True
    code, _ = git(root, "merge-base", "--is-ancestor", oid, pr["headRefOid"])
    return code == 0


def remote_counterpart(root: str, name: str, upstream: str) -> str | None:
    """The remote branch this local branch pushes to, if one exists."""
    if upstream and upstream.split("/", 1)[-1] == name:
        return upstream
    code, out = git(root, "for-each-ref", "--format=%(refname:short)", f"refs/remotes/*/{name}")
    refs = [r for r in out.split() if r]
    return refs[0] if code == 0 and refs else None


def scan_local(args: argparse.Namespace, gh_ok: bool) -> dict:
    counts = {"worktrees": 0, "flagged_worktrees": 0, "flagged_branches": 0, "stashes": 0}
    start = args.path or os.getcwd()
    code, out = git(start, "rev-parse", "--show-toplevel")
    if code != 0:
        emit({"kind": "status", "check": "local", "ok": False, "reason": f"not a git repo: {start}"})
        return counts
    root = out.strip()

    if args.fetch:
        fcode, _, ferr = run(["git", "-C", root, "fetch", "--all", "--quiet"])
        if fcode != 0:
            emit({"kind": "status", "check": "fetch", "ok": False, "reason": first_line(ferr)})

    _, common = git(root, "rev-parse", "--git-common-dir")
    common = os.path.join(root, common.strip())  # no-op when git already printed an absolute path
    _, default = git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    default = default.strip()  # e.g. origin/main; empty when origin/HEAD is unset
    default_local = default.split("/", 1)[-1] if default else ""
    prs, pr_error = pr_map(root, gh_ok)
    emit(
        {
            "kind": "status",
            "check": "local",
            "ok": True,
            "repo_root": root,
            "default_branch": default or None,
            "last_fetch_hours": hours_since_mtime(os.path.join(common, "FETCH_HEAD")),
            "pr_lookup": "ok" if pr_error is None else "skipped: " + pr_error,
        }
    )

    # Branches first: worktree records reuse their numbers.
    _, refs = git(
        root,
        "for-each-ref",
        "refs/heads",
        "--format=%(refname:short)%09%(objectname)%09%(upstream:short)%09%(upstream:track)",
    )
    branches: dict[str, dict] = {}
    for line in refs.splitlines():
        name, oid, upstream, track = (line.split("\t") + ["", "", ""])[:4]
        remote = remote_counterpart(root, name, upstream)
        if remote:
            ahead = count(root, f"{remote}..{name}")
            behind = count(root, f"{name}..{remote}")
        else:
            ahead = count(root, name, "--not", "--remotes")
            behind = 0
        pr = prs.get(name)
        in_pr = contained_in_pr(root, oid, pr)
        new_commits = count(root, f"{default}..{name}") if default and name != default_local else None

        flags = []
        if ahead and not in_pr:
            flags.append("unpushed" if remote else "never_pushed")
        if behind:
            flags.append("behind_remote")
        if track == "[gone]":
            flags.append("upstream_gone")
        if pr and pr["state"] in ("MERGED", "CLOSED"):
            flags.append("pr_" + pr["state"].lower())
        if not pr and new_commits == 0 and name != default_local:
            # Without a PR lookup we can't tell "never started" from "merged".
            flags.append("no_commits_no_pr" if pr_error is None else "no_commits_beyond_default")
        branches[name] = {
            "kind": "branch",
            "name": name,
            "remote": remote,
            "upstream": upstream or None,
            "ahead": ahead,
            "behind": behind,
            "commits_beyond_default": new_commits,
            "pr": pr_ref(pr),
            "flags": flags,
            "_oid": oid,
            "_in_pr": in_pr,
        }

    trees = parse_worktrees(git(root, "worktree", "list", "--porcelain")[1])
    counts["worktrees"] = len(trees)
    checked_out = set()
    for i, tree in enumerate(trees):
        if tree.get("bare"):
            continue
        is_main = i == 0
        name = tree.get("branch")
        checked_out.add(name)
        br = branches.get(name or "", {})
        rec = {
            "kind": "worktree",
            "path": tree["path"],
            "main": is_main,
            "branch": name,
            "detached": bool(tree.get("detached")),
            "locked": bool(tree.get("locked")),
            "pr": br.get("pr"),
            "flags": [],
        }
        if tree.get("prunable"):
            rec["flags"].append("prunable")
            rec["removal"] = {
                "candidate": True,
                "safe": True,
                "reasons": ["directory is gone; `git worktree prune` only drops metadata"],
            }
            counts["flagged_worktrees"] += 1
            emit(rec)
            continue

        path = tree["path"]
        _, st = git(path, "status", "--porcelain=v1")
        lines = [ln for ln in st.splitlines() if ln]
        untracked = sum(1 for ln in lines if ln.startswith("??"))
        changed = len(lines) - untracked
        _, gitdir = git(path, "rev-parse", "--absolute-git-dir")
        gitdir = gitdir.strip()
        in_progress = [
            op
            for op in ("rebase-merge", "rebase-apply", "MERGE_HEAD", "CHERRY_PICK_HEAD")
            if os.path.exists(os.path.join(gitdir, op))
        ]
        rec.update(
            {
                "changed": changed,
                "untracked": untracked,
                "index_age_hours": hours_since_mtime(os.path.join(gitdir, "index")),
            }
        )
        if changed:
            rec["flags"].append("uncommitted")
        if untracked:
            rec["flags"].append("untracked")
        if in_progress:
            rec["flags"].append("operation_in_progress")
            rec["in_progress"] = in_progress
        if rec["detached"]:
            rec["flags"].append("detached")
        rec["flags"] += br.get("flags", [])

        pr_state = (br.get("pr") or {}).get("state")
        if not is_main and pr_state in ("MERGED", "CLOSED"):
            reasons = []
            if changed:
                reasons.append(f"{changed} uncommitted change(s)")
            if untracked:
                reasons.append(f"{untracked} untracked file(s)")
            if in_progress:
                reasons.append("operation in progress: " + ", ".join(in_progress))
            if rec["locked"]:
                reasons.append("worktree is locked")
            if br.get("ahead") and not br.get("_in_pr"):
                reasons.append(f"{br['ahead']} commit(s) not on any remote or in the PR head")
            rec["removal"] = {"candidate": True, "safe": not reasons, "reasons": reasons}

        if rec["flags"]:
            counts["flagged_worktrees"] += 1
        if rec["flags"] or args.all:
            emit(rec)

    for name, br in branches.items():
        if name in checked_out or not br["flags"]:
            continue
        counts["flagged_branches"] += 1
        if br["pr"] and br["pr"]["state"] in ("MERGED", "CLOSED"):
            br["deletion_safe"] = not (br["ahead"] and not br["_in_pr"])
        emit({k: v for k, v in br.items() if not k.startswith("_")})

    _, stashes = git(root, "stash", "list", "--format=%gd%x09%cr%x09%s")
    for line in stashes.splitlines():
        ref, age, subject = (line.split("\t") + ["", ""])[:3]
        counts["stashes"] += 1
        emit({"kind": "stash", "ref": ref, "age": age, "subject": subject})
    return counts


# ------------------------------------------------------------------- main ---


def main(argv: list[str]) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--draft-days", type=int, default=3)
    common.add_argument("--stale-days", type=int, default=14)
    common.add_argument("--merged-days", type=int, default=7)
    common.add_argument("--limit", type=int, default=200, help="max PRs per search")
    common.add_argument("--here", action="store_true", help="only PRs in the current repo")
    common.add_argument("--repo", help="only PRs in OWNER/NAME")
    common.add_argument("--path", help="repo to scan locally (default: cwd)")
    common.add_argument("--fetch", action="store_true", help="git fetch --all first (updates remote refs)")
    common.add_argument("--all", action="store_true", help="also emit items with no flags")
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], parents=[common])
    parser.add_argument("what", nargs="?", choices=["prs", "local", "all"], default="all")
    args = parser.parse_args(argv)

    gh_ok, gh_reason = gh_state()
    summary = {"kind": "summary", "gh": gh_reason}
    if args.what in ("prs", "all"):
        summary.update(scan_prs(args, gh_ok, gh_reason))
    if args.what in ("local", "all"):
        summary.update(scan_local(args, gh_ok))
    emit(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
