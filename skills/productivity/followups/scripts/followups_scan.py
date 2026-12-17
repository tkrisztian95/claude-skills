#!/usr/bin/env python3
"""Read-only scanner for the `followups` skill: post-merge checks that are due.

A post-merge check is a test-plan item that can only be verified after a PR
merged or deployed. `open-pr`, `post-merge` and `wrap` track each one in a
ticket with the `post-merge-check` label and an optional trigger:

    - [ ] Verify the dashboard in prod (verify after: deploy) — from o/r#41
    - [ ] Check error rate (verify after: merge + 3d)
    - [ ] Re-run the import (verify after: 2027-01-15)

This scanner finds them again and says which are due. It never writes.

Subcommands:
  scan     JSON Lines: status, check, digest, summary records (see below)
  digest   markdown body for the weekly digest issue, from a fresh scan
  hook     SessionStart hint: reads a per-repo cache, refreshes it in the
           background when old, prints a hint only when checks are due
  refresh  rebuild the per-repo cache (what `hook` runs in the background)

Records printed by `scan` (one JSON object per line, each has a "kind"):
  status   what was checked and what was skipped (gh missing, search failed)
  check    one post-merge check: source (issue | merged_pr), repo, number,
           url, title, text, trigger, due_at, state (due | waiting |
           all_ticked), stale, days_overdue, pr (the PR it came from)
  digest   the open digest issue the weekly routine keeps up to date, with
           its age; `stale: true` means the routine stopped running
  summary  counts, so "nothing due" is distinguishable from "not run"

Usage:
  python3 followups_scan.py scan [--here | --repo OWNER/NAME] [options]
  python3 followups_scan.py digest [--here | --repo OWNER/NAME] [options]
  python3 followups_scan.py hook session-start
  python3 followups_scan.py refresh --repo OWNER/NAME
Options:
  --label NAME        label that marks a tracked check (default post-merge-check)
  --stale-days N      a due check untouched N days is stale (default 14)
  --merged-days N     also sweep PRs merged in the last N days for unticked,
                      untracked test-plan items; 0 = no date limit (default 0)
  --limit N           at most N issues and N merged PRs (default 200)
  --digest-days N     digest issue older than N days is stale (default 8)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

NOW = datetime.now(timezone.utc)
LABEL = "post-merge-check"
DIGEST_LABEL = "post-merge-digest"
CACHE_TTL_SECONDS = 6 * 3600

# ------------------------------------------------------------ parsing ---

TEST_PLAN_HEADING = re.compile(r"^\s{0,3}(?:#{1,6}\s*|\*\*)test[ -]?plan\b", re.IGNORECASE)
SECTION_END = re.compile(r"^\s{0,3}(?:#{1,6}\s|(?:-{3,}|\*{3,}|_{3,})\s*$|\*\*[^*]+\*\*:?\s*$)")
FENCE = re.compile(r"^\s{0,3}(```|~~~)")
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
UNTICKED = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\[ \]\s+(.*\S)")
TICKED = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\[[xX]\]\s+")
FOLLOW_UP_LINK = re.compile(r"(?<!\\)#\d+\b|https?://\S+")
NOT_TICKETS = {"UTF", "SHA", "ISO", "RFC", "HTTP", "TLS", "SSL", "MD", "CVE", "PEP", "CWE", "GHSA", "ES"}
TICKET_RE = re.compile(r"\b([A-Z][A-Z0-9]{1,9})-([1-9][0-9]{0,6})\b")

# "verify after: <trigger>", in parentheses or not, case ignored.
TRIGGER_RE = re.compile(r"verify\s+after\s*:\s*([^)\]—;\n]+)", re.IGNORECASE)
DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\b")
MERGE_PLUS_RE = re.compile(r"^merge\s*\+\s*(\d{1,3})\s*d(?:ays?)?\b", re.IGNORECASE)
DAYS_AFTER_MERGE_RE = re.compile(r"^(\d{1,3})\s*d(?:ays?)?\s+after\s+merge\b", re.IGNORECASE)
DEPLOY_RE = re.compile(r"^(?:deploy(?:ment)?|release|rollout|roll-out|go[- ]live|merge)\b", re.IGNORECASE)

# PR references: full URL, owner/repo#N, or a bare #N (same repo).
PR_URL_RE = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")
PR_REF_RE = re.compile(r"(?<![\w/&\\])([\w.-]+/[\w.-]+)?#(\d+)\b")


def ticket_keys(text: str | None) -> list[str]:
    return [f"{p}-{n}" for p, n in TICKET_RE.findall(text or "") if p not in NOT_TICKETS]


def short(text: str, n: int = 140) -> str:
    text = text.strip()
    return text if len(text) <= n else text[: n - 3] + "..."


def strip_noise(body: str | None) -> list[str]:
    """Lines of a markdown body outside code fences and HTML comments."""
    lines: list[str] = []
    in_fence = False
    for line in HTML_COMMENT.sub("", body or "").splitlines():
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if not in_fence:
            lines.append(line)
    return lines


def untracked_test_items(body: str | None) -> list[str]:
    """Unticked boxes under a Test plan heading that link no issue, URL or ticket key (pure)."""
    items: list[str] = []
    in_plan = False
    for line in strip_noise(body):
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
            items.append(short(m.group(1)))
    return items


def checkboxes(text: str | None) -> tuple[list[str], int]:
    """(unticked item texts, ticked count) for every checkbox in a body (pure)."""
    unticked: list[str] = []
    ticked = 0
    for line in strip_noise(text):
        m = UNTICKED.match(line)
        if m:
            unticked.append(m.group(1).strip())
        elif TICKED.match(line):
            ticked += 1
    return unticked, ticked


def parse_trigger(text: str | None) -> dict:
    """Read a `verify after: ...` trigger from an item (pure).

    Returns {"type": "date", "date": "YYYY-MM-DD"}, {"type": "merge_plus", "days": N},
    {"type": "deploy", "raw": ...}, {"type": "unknown", "raw": ...} or {"type": "none"}.
    """
    m = TRIGGER_RE.search(text or "")
    if not m:
        return {"type": "none"}
    raw = m.group(1).strip().strip("`*_ ").rstrip(".,")
    d = DATE_RE.match(raw)
    if d:
        try:
            datetime.strptime(d.group(1), "%Y-%m-%d")
        except ValueError:
            return {"type": "unknown", "raw": raw}
        return {"type": "date", "date": d.group(1)}
    p = MERGE_PLUS_RE.match(raw) or DAYS_AFTER_MERGE_RE.match(raw)
    if p:
        return {"type": "merge_plus", "days": int(p.group(1))}
    if DEPLOY_RE.match(raw):
        return {"type": "deploy", "raw": raw}
    return {"type": "unknown", "raw": raw}


def pr_refs(text: str | None, default_repo: str | None) -> list[tuple[str, int]]:
    """PR-or-issue references in text, as (owner/repo, number), in order, deduplicated (pure)."""
    refs: list[tuple[str, int]] = []
    text = text or ""
    for repo, num in PR_URL_RE.findall(text):
        refs.append((repo, int(num)))
    for repo, num in PR_REF_RE.findall(PR_URL_RE.sub(" ", text)):
        repo = repo or default_repo
        if repo:
            refs.append((repo, int(num)))
    seen: set[tuple[str, int]] = set()
    out = []
    for r in refs:
        if r not in seen:
            seen.add(r)
            out.append(r)
    return out


def parse_iso(iso: str | None) -> datetime | None:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def classify(trigger: dict, merged_at: str | None, pr_state: str | None, now: datetime, stale_days: int) -> dict:
    """Decide when a check is due (pure; unit-tested).

    merged_at / pr_state describe the PR the check came from, when known
    (pr_state: MERGED, OPEN, CLOSED or None when unknown).
    """
    merged = parse_iso(merged_at)
    due: datetime | None
    note = None
    kind = trigger["type"]
    if kind == "date":
        due = datetime.strptime(trigger["date"], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    elif kind in ("merge_plus", "deploy", "none"):
        if pr_state == "OPEN":
            return {"state": "waiting", "due_at": None, "stale": False, "days_overdue": 0, "note": "PR not merged yet"}
        if pr_state == "CLOSED":
            return {
                "state": "due",
                "due_at": None,
                "stale": False,
                "days_overdue": 0,
                "note": "PR closed without merge: drop the check or move it",
            }
        due = merged or None
        if kind == "merge_plus":
            if merged:
                due = merged + timedelta(days=trigger["days"])
            else:
                note = "merge date unknown: counted as due"
        if kind == "deploy":
            note = "confirm it is deployed first"
    else:  # unknown trigger text
        due = None
        note = f"trigger not understood: {trigger.get('raw')!r}; counted as due"

    if due is not None and due > now:
        return {"state": "waiting", "due_at": due.date().isoformat(), "stale": False, "days_overdue": 0, "note": note}
    overdue = (now - due).days if due else 0
    return {
        "state": "due",
        "due_at": due.date().isoformat() if due else None,
        "stale": overdue >= stale_days,
        "days_overdue": overdue,
        "note": note,
    }


# ----------------------------------------------------------------- io ---


def emit(record: dict) -> None:
    print(json.dumps(record, ensure_ascii=False), flush=True)


def run(cmd: list[str], cwd: str | None = None, timeout: int = 60) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, "", str(exc)
    return p.returncode, p.stdout, p.stderr


def first_line(text: str) -> str:
    return next((ln.strip() for ln in text.splitlines() if ln.strip()), "")


def gh_state() -> tuple[bool, str]:
    if not shutil.which("gh"):
        return False, "gh not installed"
    code, _, _ = run(["gh", "auth", "status"])
    if code != 0:
        return False, "gh not authenticated (run `gh auth login`)"
    return True, "ok"


ISSUE_FIELDS = """
  ... on Issue {
    number title url createdAt updatedAt body
    repository { nameWithOwner }
    comments(last: 30) { nodes { body } }
  }
"""
MERGED_FIELDS = """
  ... on PullRequest { number title url mergedAt body repository { nameWithOwner } }
"""
SEARCH_QUERY = """
query($q: String!, $after: String) {
  search(query: $q, type: ISSUE, first: 25, after: $after) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes { %s }
  }
}
"""


def gh_search(q: str, fields: str, limit: int) -> tuple[list[dict], int, str | None]:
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


PR_STATE_QUERY = """
query($owner: String!, $name: String!, $n: Int!) {
  repository(owner: $owner, name: $name) {
    issueOrPullRequest(number: $n) {
      __typename
      ... on PullRequest { state mergedAt }
    }
  }
}
"""


class PrLookup:
    """Cached (state, mergedAt) for PR references; an issue reference returns (None, None)."""

    def __init__(self) -> None:
        self.cache: dict[tuple[str, int], tuple[str | None, str | None]] = {}

    def get(self, repo: str, number: int) -> tuple[str | None, str | None]:
        key = (repo, number)
        if key in self.cache:
            return self.cache[key]
        owner, _, name = repo.partition("/")
        code, out, _ = run(
            [
                "gh",
                "api",
                "graphql",
                "-f",
                "query=" + PR_STATE_QUERY,
                "-f",
                "owner=" + owner,
                "-f",
                "name=" + name,
                "-F",
                f"n={number}",
            ]
        )
        result: tuple[str | None, str | None] = (None, None)
        if code == 0:
            try:
                node = json.loads(out)["data"]["repository"]["issueOrPullRequest"] or {}
                if node.get("__typename") == "PullRequest":
                    result = (node.get("state"), node.get("mergedAt"))
            except (ValueError, KeyError, TypeError):
                pass
        self.cache[key] = result
        return result


def find_pr(texts: list[str], repo: str | None, self_ref: tuple[str, int] | None, lookup: PrLookup) -> dict | None:
    """The first reference in texts that is a PR (not the issue itself)."""
    for text in texts:
        for ref in pr_refs(text, repo):
            if ref == self_ref:
                continue
            state, merged_at = lookup.get(*ref)
            if state:
                return {"repo": ref[0], "number": ref[1], "state": state, "merged_at": merged_at}
    return None


# --------------------------------------------------------------- scan ---


def issue_checks(issue: dict, lookup: PrLookup | None, stale_days: int, now: datetime) -> list[dict]:
    """Turn one labeled open issue into check records (pure when lookup is None)."""
    repo = (issue.get("repository") or {}).get("nameWithOwner")
    number = issue.get("number")
    body = issue.get("body") or ""
    comments = [c.get("body") or "" for c in ((issue.get("comments") or {}).get("nodes") or []) if c]
    items: list[str] = []
    ticked = 0
    for text in [body, *comments]:
        u, t = checkboxes(text)
        items += u
        ticked += t
    base = {
        "kind": "check",
        "source": "issue",
        "repo": repo,
        "number": number,
        "url": issue.get("url"),
        "title": issue.get("title"),
        "updated_at": issue.get("updatedAt"),
    }
    if not items and ticked:
        return [
            {
                **base,
                "text": "every checkbox is ticked but the issue is open",
                "trigger": {"type": "none"},
                "state": "all_ticked",
                "due_at": None,
                "stale": False,
                "days_overdue": 0,
                "note": "close it if the checks passed",
                "pr": None,
            }
        ]
    if not items:
        items = [issue.get("title") or ""]
    issue_trigger = parse_trigger(body)
    self_ref = (repo, number) if repo and number else None
    records = []
    for text in items:
        trigger = parse_trigger(text)
        if trigger["type"] == "none":
            trigger = issue_trigger
        pr = find_pr([text, body], repo, self_ref, lookup) if lookup else None
        verdict = classify(trigger, (pr or {}).get("merged_at"), (pr or {}).get("state"), now, stale_days)
        if not pr and trigger["type"] in ("merge_plus", "deploy", "none"):
            # No PR found: count from when the check was filed.
            created = parse_iso(issue.get("createdAt"))
            if trigger["type"] == "merge_plus" and created:
                verdict = classify(
                    {"type": "date", "date": (created + timedelta(days=trigger["days"])).date().isoformat()},
                    None,
                    None,
                    now,
                    stale_days,
                )
            elif created:
                verdict = classify({"type": "date", "date": created.date().isoformat()}, None, None, now, stale_days)
        records.append({**base, "text": short(text), "trigger": trigger, **verdict, "pr": pr})
    return records


def merged_pr_checks(pr: dict, stale_days: int, now: datetime) -> list[dict]:
    """Unticked, untracked test-plan items of one merged PR as check records (pure)."""
    repo = (pr.get("repository") or {}).get("nameWithOwner")
    records = []
    for text in untracked_test_items(pr.get("body")):
        trigger = parse_trigger(text)
        verdict = classify(trigger, pr.get("mergedAt"), "MERGED", now, stale_days)
        records.append(
            {
                "kind": "check",
                "source": "merged_pr",
                "repo": repo,
                "number": pr.get("number"),
                "url": pr.get("url"),
                "title": pr.get("title"),
                "text": text,
                "trigger": trigger,
                **verdict,
                "untracked": True,
                "pr": {"repo": repo, "number": pr.get("number"), "state": "MERGED", "merged_at": pr.get("mergedAt")},
            }
        )
    return records


def digest_record(issue: dict, digest_days: int, now: datetime) -> dict:
    updated = parse_iso(issue.get("updatedAt"))
    age = (now - updated).days if updated else None
    return {
        "kind": "digest",
        "repo": (issue.get("repository") or {}).get("nameWithOwner"),
        "number": issue.get("number"),
        "url": issue.get("url"),
        "updated_at": issue.get("updatedAt"),
        "age_days": age,
        "stale": age is None or age > digest_days,
    }


def resolve_repo(args: argparse.Namespace) -> str | None:
    if getattr(args, "here", False) and not args.repo:
        code, out, err = run(["gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"])
        if code != 0:
            raise RuntimeError("--here: cannot resolve current repo: " + first_line(err))
        args.repo = out.strip()
    return args.repo


def collect(args: argparse.Namespace) -> list[dict]:
    """Run every check; return the records `scan` prints (status, check, digest, summary)."""
    out: list[dict] = []
    gh_ok, reason = gh_state()
    if not gh_ok:
        out.append({"kind": "status", "check": "github", "ok": False, "reason": reason})
        out.append({"kind": "summary", "ok": False, "due": 0, "stale": 0, "waiting": 0, "all_ticked": 0})
        return out
    try:
        repo = resolve_repo(args)
    except RuntimeError as exc:
        out.append({"kind": "status", "check": "github", "ok": False, "reason": str(exc)})
        out.append({"kind": "summary", "ok": False, "due": 0, "stale": 0, "waiting": 0, "all_ticked": 0})
        return out
    scope = f"repo:{repo}" if repo else "involves:@me archived:false"
    lookup = PrLookup()
    checks: list[dict] = []
    ok = True

    issues, total, error = gh_search(f'is:issue is:open label:"{args.label}" {scope}', ISSUE_FIELDS, args.limit)
    out.append(
        {
            "kind": "status",
            "check": "labeled_issues",
            "ok": error is None,
            "scope": repo or "issues involving you, all repos",
            "label": args.label,
            "open_total": total,
            "fetched": len(issues),
            **({"reason": error} if error else {}),
        }
    )
    ok = ok and error is None
    for issue in issues:
        checks += issue_checks(issue, lookup, args.stale_days, NOW)

    pr_scope = f"repo:{repo}" if repo else "author:@me archived:false"
    q = f"is:pr is:merged {pr_scope}"
    if args.merged_days:
        q += f" merged:>={(NOW - timedelta(days=args.merged_days)).date().isoformat()}"
    prs, _, error = gh_search(q + " sort:updated-desc", MERGED_FIELDS, args.limit)
    out.append(
        {
            "kind": "status",
            "check": "merged_prs",
            "ok": error is None,
            "scope": repo or "your PRs, all repos",
            "merged_days": args.merged_days or "no limit",
            "fetched": len(prs),
            **({"reason": error} if error else {}),
        }
    )
    ok = ok and error is None
    for pr in prs:
        checks += merged_pr_checks(pr, args.stale_days, NOW)

    digests, _, error = gh_search(
        f'is:issue is:open label:"{DIGEST_LABEL}" involves:@me archived:false', ISSUE_FIELDS, 5
    )
    if error:
        out.append({"kind": "status", "check": "digest", "ok": False, "reason": error})
    elif not digests:
        out.append(
            {
                "kind": "status",
                "check": "digest",
                "ok": True,
                "reason": "no open digest issue: the weekly routine is not set up (optional)",
            }
        )
    for d in digests:
        out.append(digest_record(d, args.digest_days, NOW))

    order = {"due": 0, "all_ticked": 1, "waiting": 2}
    checks.sort(key=lambda c: (order.get(c["state"], 3), -c.get("days_overdue", 0), c.get("due_at") or ""))
    out += checks
    out.append(
        {
            "kind": "summary",
            "ok": ok,
            "due": sum(1 for c in checks if c["state"] == "due"),
            "stale": sum(1 for c in checks if c["state"] == "due" and c["stale"]),
            "waiting": sum(1 for c in checks if c["state"] == "waiting"),
            "all_ticked": sum(1 for c in checks if c["state"] == "all_ticked"),
            "untracked": sum(1 for c in checks if c.get("untracked")),
            "untracked_due": sum(1 for c in checks if c.get("untracked") and c["state"] == "due"),
            "untracked_stale": sum(1 for c in checks if c.get("untracked") and c["state"] == "due" and c["stale"]),
        }
    )
    return out


def render_digest(records: list[dict], now: datetime) -> str:
    """Markdown body for the digest issue (pure; unit-tested). No bare #N: links are full URLs."""
    checks = [r for r in records if r["kind"] == "check"]
    summary = next((r for r in records if r["kind"] == "summary"), {})
    failed = [r for r in records if r["kind"] == "status" and not r.get("ok")]
    lines = [
        f"Post-merge checks, updated {now.strftime('%Y-%m-%d %H:%M')} UTC.",
        "",
        "This issue is rewritten by the weekly `followups` routine. If this date is more than 8 days old, "
        "the routine stopped running.",
        "",
    ]
    if failed:
        lines += ["**Scan problems:**", ""]
        lines += [f"- {r['check']}: {r.get('reason')}" for r in failed]
        lines.append("")
    groups = [
        ("Due now", [c for c in checks if c["state"] == "due" and not c["stale"]]),
        ("Stale (due 14+ days, untouched)", [c for c in checks if c["state"] == "due" and c["stale"]]),
        ("All boxes ticked, issue still open", [c for c in checks if c["state"] == "all_ticked"]),
        ("Not due yet", [c for c in checks if c["state"] == "waiting"]),
    ]
    for title, items in groups:
        if not items:
            continue
        lines += [f"### {title} ({len(items)})", ""]
        for c in items:
            when = f"due {c['due_at']}" if c.get("due_at") else "due now"
            extra = " — untracked, only in the PR body" if c.get("untracked") else ""
            note = f" ({c['note']})" if c.get("note") else ""
            text = c["text"].replace("#", "\\#")
            lines.append(f"- [{c['repo']} {c['number']}]({c['url']}): {text} — {when}{note}{extra}")
        lines.append("")
    if not checks:
        lines += ["Nothing tracked. 🎉", ""]
    lines.append(
        f"Totals: {summary.get('due', 0)} due ({summary.get('stale', 0)} stale), "
        f"{summary.get('waiting', 0)} not due yet, {summary.get('all_ticked', 0)} ticked but open."
    )
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------- hook ---


def cache_dir() -> str:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "tkrisztian95-skills", "followups")


def cache_file(repo: str) -> str:
    return os.path.join(cache_dir(), hashlib.sha1(repo.encode()).hexdigest()[:16] + ".json")


def repo_from_remote(url: str) -> str | None:
    """owner/name from a GitHub remote URL (pure; unit-tested)."""
    m = re.search(r"github\.com[:/]([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", url.strip())
    return f"{m.group(1)}/{m.group(2)}" if m else None


def local_repo(cwd: str) -> str | None:
    code, out, _ = run(["git", "-C", cwd, "remote", "get-url", "origin"], timeout=5)
    return repo_from_remote(out) if code == 0 else None


def hint_text(data: dict, repo: str) -> str | None:
    """SessionStart hint from a cached summary, or None when nothing is due (pure; unit-tested)."""
    if not data.get("ok", True) and data.get("reason"):
        return (
            f"followups hook: {data['reason']}, post-merge checks for {repo} not checked. "
            "Tell the user in one line at the end of your first reply."
        )
    due, stale, ticked = data.get("due", 0), data.get("stale", 0), data.get("all_ticked", 0)
    untracked, untracked_stale = data.get("untracked_due", 0), data.get("untracked_stale", 0)
    tracked, tracked_stale = due - untracked, stale - untracked_stale
    if not (due or ticked):
        return None
    parts = []
    if tracked:
        parts.append(
            f"{tracked} tracked post-merge check{'s' if tracked != 1 else ''} due"
            + (f" ({tracked_stale} stale)" if tracked_stale else "")
        )
    if untracked:
        parts.append(
            f"{untracked} unticked test-plan box{'es' if untracked != 1 else ''} on merged PRs, never tracked"
            + (f" ({untracked_stale} older than the stale limit)" if untracked_stale else "")
        )
    if ticked:
        parts.append(f"{ticked} issue{'s' if ticked != 1 else ''} with every check ticked, still open")
    return (
        f"[followups] {repo}: " + "; ".join(parts) + ". "
        "End your first reply with one line telling the user, and suggest `/followups` to work through them. "
        "Mention it once; do not repeat it."
    )


def cmd_refresh(args: argparse.Namespace) -> int:
    args.here = False
    records = collect(args)
    summary = next(r for r in records if r["kind"] == "summary")
    reason = next((r.get("reason") for r in records if r["kind"] == "status" and not r.get("ok")), None)
    data = {**summary, "reason": reason, "repo": args.repo, "checked_at": NOW.isoformat()}
    os.makedirs(cache_dir(), exist_ok=True)
    path = cache_file(args.repo)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, path)
    return 0


def cmd_hook(_args: argparse.Namespace) -> int:
    try:
        payload = json.loads(sys.stdin.read() or "{}") if not sys.stdin.isatty() else {}
    except ValueError:
        payload = {}
    cwd = payload.get("cwd") or os.getcwd()
    repo = local_repo(cwd)
    if not repo:
        return 0  # not a GitHub repo: nothing to say
    path = cache_file(repo)
    data = None
    age = None
    try:
        age = time.time() - os.path.getmtime(path)
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        pass
    if age is None or age > CACHE_TTL_SECONDS:
        # Refresh in the background; this session uses the old cache, the next one the new.
        try:
            subprocess.Popen(
                [sys.executable, os.path.abspath(__file__), "refresh", "--repo", repo],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as exc:
            print(f"followups hook: cannot start refresh ({exc}), hint is OFF", file=sys.stderr)
    if not data:
        return 0
    hint = hint_text(data, repo)
    if hint:
        print(
            json.dumps(
                {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": hint}},
                ensure_ascii=False,
            )
        )
    return 0


# --------------------------------------------------------------- main ---


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Find post-merge checks that are due (read-only).")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("scan", "digest", "refresh"):
        s = sub.add_parser(name)
        where = s.add_mutually_exclusive_group()
        where.add_argument("--here", action="store_true", help="only the current repo")
        where.add_argument("--repo", help="only OWNER/NAME")
        s.add_argument("--label", default=LABEL)
        s.add_argument("--stale-days", type=int, default=14)
        s.add_argument("--merged-days", type=int, default=0)
        s.add_argument("--limit", type=int, default=200)
        s.add_argument("--digest-days", type=int, default=8)
    h = sub.add_parser("hook")
    h.add_argument("event", choices=["session-start"])
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "hook":
        return cmd_hook(args)
    if args.cmd == "refresh":
        if not args.repo:
            print("refresh needs --repo OWNER/NAME", file=sys.stderr)
            return 2
        return cmd_refresh(args)
    records = collect(args)
    if args.cmd == "digest":
        sys.stdout.write(render_digest(records, NOW))
        return 0
    for r in records:
        emit(r)
    return 0


if __name__ == "__main__":
    sys.exit(main())
