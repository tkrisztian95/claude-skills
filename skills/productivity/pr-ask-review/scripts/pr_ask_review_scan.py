#!/usr/bin/env python3
"""Read-only PR collector for the `pr-ask-review` skill.

Finds the pull requests that belong in one pr-ask-review message: the PRs of
this session (or of named sessions, PRs or a focus topic), the PRs of related
sessions, and the rest of every stack they sit in. Then reads each PR with
`gh` and orders stacks bottom-up. Prints JSON Lines, one record per line:

  status    what was scanned and what was skipped (and why)
  session   a seed session or a related one: id, title, cwd, branches, end,
            state, why it is related, and the PRs it linked or mentioned
  pr        one PR: ref, url, title, state, draft, base, head, size (files,
            additions, deletions, size_label tiny/small/medium/big), review
            decision, requested reviewers, reviewers so far, tickets, a short
            summary from its body, where it came from (sources), its place in
            a stack, the OpenSpec changes it touches with their task counts,
            and attention: "draft" (GitHub does not notify reviewers),
            "no_reviewers" (nobody requested and nobody reviewed yet) and
            "spec_not_archived" (an OpenSpec change has all tasks done but is
            not moved to openspec/changes/archive/)
  stack     one chain of PRs where each PR's base is the head of the one below
  summary   counts, so "nothing found" is distinguishable from "not run",
            and the refs of open PRs that are drafts, have no reviewers or
            carry a finished OpenSpec change that is not archived

Usage:
  pr_ask_review_scan.py collect [--session current|<id or prefix>]...
                                 [--pr <owner/repo#N | PR URL>]...
                                 [--topic <focus topic slug>]
                                 [--related] [--since 14d]
                                 [--scope bucket|repo|all] [--no-gh]

With no --session, --pr or --topic, the seed is the current session
(CLAUDE_CODE_SESSION_ID). --related adds sessions in scope, ended within
--since, that share a PR, a non-default branch, a ticket key or a focus topic
with the seeds.

Sources: ~/.claude/projects/*/*.jsonl (transcripts), ~/.claude/sessions/*.json
(live sessions), ~/.claude/focus/ (topics, when the focus skill is used) and
`gh pr view` / `gh pr list`. It never writes and never posts anything.
Standard library only.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone

NOW = datetime.now(timezone.utc)

PR_URL = re.compile(r"https://github\.com/([^/\s]+/[^/\s]+)/pull/(\d+)")
PR_REF = re.compile(r"^([^/\s#]+/[^/\s#]+)#(\d+)$")
TICKET_RE = re.compile(r"\b([A-Z][A-Z0-9]{1,9})-([1-9][0-9]{0,6})\b")
NOT_TICKETS = {"UTF", "ISO", "SHA", "HTTP", "TLS", "SSL", "RFC", "CVE", "GPT", "AES", "RSA", "UTC", "ADR", "PR"}
DEFAULT_BRANCHES = {"main", "master", "develop", "dev", "trunk", "HEAD"}
PR_FIELDS = (
    "number,title,url,state,isDraft,baseRefName,headRefName,additions,deletions,"
    "changedFiles,reviewDecision,reviewRequests,latestReviews,author,body,mergedAt,headRefOid,files"
)
OPENSPEC_CHANGE = re.compile(r"^((?:.*/)?openspec/changes/)([^/]+)/")
TASK_BOX = re.compile(r"^\s*[-*]\s+\[([ xX])\]")
SUMMARY_HEADING = re.compile(r"^\s{0,3}(?:#{1,6}\s*|\*\*)(summary|what|why|context|overview)\b", re.IGNORECASE)
ANY_HEADING = re.compile(r"^\s{0,3}(?:#{1,6}\s|\*\*[^*]+\*\*:?\s*$)")


# ---------------------------------------------------------------- helpers


def emit(rec: dict) -> None:
    print(json.dumps(rec, ensure_ascii=False), flush=True)


def clip(s: str, n: int) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n].rstrip() + " …"


def parse_ts(ts):
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None


def parse_since(value: str, now: datetime | None = None) -> datetime:
    """today / yesterday (local midnight), Nh / Nd, or an ISO date or time."""
    now = now or NOW
    local = now.astimezone()
    v = value.strip().lower()
    if v in ("today", "yesterday"):
        midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
        return midnight - timedelta(days=1) if v == "yesterday" else midnight
    m = re.fullmatch(r"(\d+)\s*([hd])", v)
    if m:
        n = int(m.group(1))
        return now - (timedelta(hours=n) if m.group(2) == "h" else timedelta(days=n))
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=local.tzinfo)


def ticket_keys(*texts: str | None) -> list[str]:
    keys: list[str] = []
    for text in texts:
        for prefix, num in TICKET_RE.findall((text or "").upper()):
            key = f"{prefix}-{num}"
            if prefix not in NOT_TICKETS and key not in keys:
                keys.append(key)
    return keys


def pr_ref(value: str) -> str | None:
    """owner/repo#N from a ref or a PR URL."""
    value = value.strip()
    m = PR_URL.search(value)
    if m:
        return f"{m.group(1)}#{m.group(2)}"
    m = PR_REF.match(value)
    return f"{m.group(1)}#{m.group(2)}" if m else None


def split_ref(ref: str) -> tuple[str, int]:
    repo, num = ref.rsplit("#", 1)
    return repo, int(num)


def summary_of(body: str | None, n: int = 280) -> str | None:
    """The first paragraph under a Summary/What/Why heading, else the first paragraph."""
    lines = (body or "").replace("\r\n", "\n").split("\n")
    start = 0
    for i, ln in enumerate(lines):
        if SUMMARY_HEADING.match(ln):
            start = i + 1
            break
    para: list[str] = []
    for ln in lines[start:]:
        s = ln.strip()
        if ANY_HEADING.match(ln) or s.startswith(("<!--", "```", "|")):
            if para:
                break
            continue
        if not s:
            if para:
                break
            continue
        para.append(s.lstrip("-*+ ").strip())
    text = " ".join(para).strip()
    return clip(text, n) if text else None


def openspec_changes(paths) -> dict[str, str]:
    """Active OpenSpec change id -> its folder, for every path under openspec/changes/<id>/ (not archive/)."""
    out: dict[str, str] = {}
    for path in paths:
        m = OPENSPEC_CHANGE.match(path or "")
        if m and m.group(2) != "archive":
            out.setdefault(m.group(2), m.group(1) + m.group(2))
    return out


def tasks_progress(text: str | None) -> tuple[int, int]:
    """(ticked, total) Markdown checkboxes in an OpenSpec tasks.md."""
    boxes = [m.group(1) for m in map(TASK_BOX.match, (text or "").splitlines()) if m]
    return sum(1 for b in boxes if b != " "), len(boxes)


def run(cmd: list[str], cwd: str | None = None, timeout: int = 60) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)
    return p.returncode, p.stdout, p.stderr


def first_line(text: str) -> str:
    return next((ln.strip() for ln in text.splitlines() if ln.strip()), "")


# ---------------------------------------------------------------- scope


def scope_root(scope: str, path: str) -> str | None:
    if scope == "all":
        return None
    path = os.path.realpath(path)
    code, out, _ = run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=path, timeout=10)
    repo = os.path.dirname(os.path.realpath(out.strip())) if code == 0 and out.strip() else path
    return repo if scope == "repo" else os.path.dirname(repo)


def in_scope(cwd: str | None, root: str | None) -> bool:
    if root is None:
        return True
    if not cwd:
        return False
    cwd = os.path.realpath(cwd)
    return cwd == root or cwd.startswith(root.rstrip("/") + "/")


def live_sessions(sessions_dir: str) -> set[str]:
    live = set()
    for f in glob.glob(os.path.join(sessions_dir, "*.json")):
        try:
            with open(f) as fh:
                d = json.load(fh)
            pid = int(d["pid"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        try:
            os.kill(pid, 0)
        except PermissionError:
            pass  # alive, owned by another user
        except OSError:
            continue
        if d.get("sessionId"):
            live.add(d["sessionId"])
    return live


# ---------------------------------------------------------------- transcripts


def scan(path: str) -> dict:
    """PRs, branches and tickets of one transcript."""
    s: dict = dict(
        id=os.path.basename(path)[:-6],
        title=None,
        cwd=None,
        branches=[],
        start=None,
        end=None,
        first_prompt=None,
        linked=[],
        mentioned=[],
    )
    titles: dict = {}
    with open(path, errors="replace") as fh:
        for line in fh:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if not isinstance(o, dict) or o.get("isSidechain"):
                continue
            t = o.get("type")
            ts = o.get("timestamp")
            if ts and parse_ts(ts):
                s["start"] = s["start"] or ts
                s["end"] = ts
            if o.get("cwd"):
                s["cwd"] = o["cwd"]
            br = o.get("gitBranch")
            if br and br not in DEFAULT_BRANCHES and br not in s["branches"]:
                s["branches"].append(br)
            if t in ("custom-title", "agent-name", "ai-title"):
                val = o.get("customTitle") or o.get("agentName") or o.get("aiTitle") or o.get("title")
                if val:
                    titles[t] = val
            elif t == "pr-link":
                ref = pr_ref(o.get("prUrl") or o.get("url") or "")
                if not ref and o.get("prRepository") and o.get("prNumber"):
                    ref = f"{o['prRepository']}#{o['prNumber']}"
                if ref and ref not in s["linked"]:
                    s["linked"].append(ref)
            elif t == "assistant":
                msg = o.get("message")
                content = msg.get("content") if isinstance(msg, dict) else None
                if not isinstance(content, list):
                    continue
                for c in content:
                    if isinstance(c, dict) and c.get("type") == "text":
                        for m in PR_URL.finditer(c.get("text") or ""):
                            ref = f"{m.group(1)}#{m.group(2)}"
                            if ref not in s["mentioned"]:
                                s["mentioned"].append(ref)
            elif t == "user" and s["first_prompt"] is None:
                origin = o.get("origin")
                kind = origin.get("kind") if isinstance(origin, dict) else origin
                msg = o.get("message")
                if kind == "human" and not o.get("isMeta") and isinstance(msg, dict):
                    c = msg.get("content")
                    text = (
                        c
                        if isinstance(c, str)
                        else " ".join(
                            x.get("text") or "" for x in c or [] if isinstance(x, dict) and x.get("type") == "text"
                        )
                    )
                    text = re.sub(r"<([a-z-]+)>.*?</\1>", "", text, flags=re.DOTALL).strip()
                    if text:
                        s["first_prompt"] = clip(text, 200)
    s["title"] = titles.get("custom-title") or titles.get("agent-name") or titles.get("ai-title")
    s["mentioned"] = [r for r in s["mentioned"] if r not in s["linked"]]
    s["tickets"] = ticket_keys(s["title"], *s["branches"])
    return s


def transcripts(root: str, since: datetime | None) -> list[str]:
    cutoff = since.timestamp() if since else 0
    out = []
    for p in glob.glob(os.path.join(root, "*", "*.jsonl")):
        try:
            if os.path.getmtime(p) >= cutoff:
                out.append(p)
        except OSError:
            continue
    return sorted(out, key=os.path.getmtime, reverse=True)


def find_session(root: str, query: str) -> list[str]:
    q = query.strip().lower()
    return [p for p in glob.glob(os.path.join(root, "*", "*.jsonl")) if os.path.basename(p).lower().startswith(q)]


# ---------------------------------------------------------------- focus topics


def focus_topics(focus_dir: str) -> dict[str, dict]:
    """slug -> topic (with its bucket), across every bucket."""
    topics: dict[str, dict] = {}
    for f in glob.glob(os.path.join(focus_dir, "*", "topics.json")):
        try:
            with open(f) as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        t = d.get("topics") if isinstance(d, dict) else None
        if isinstance(t, dict):
            for slug, topic in t.items():
                if isinstance(topic, dict):
                    topics[slug] = dict(topic, slug=slug, bucket=os.path.basename(os.path.dirname(f)))
    return topics


def focus_session_topics(focus_dir: str) -> dict[str, str]:
    """session id -> topic slug, from the focus skill's per-session files."""
    out: dict[str, str] = {}
    for f in glob.glob(os.path.join(focus_dir, "*", "sessions", "*.json")):
        try:
            with open(f) as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and d.get("topic"):
            out[os.path.basename(f)[:-5]] = d["topic"]
    return out


# ---------------------------------------------------------------- gh


def gh_ready() -> tuple[bool, str]:
    if not shutil.which("gh"):
        return False, "gh not installed"
    code, _, _ = run(["gh", "auth", "status"], timeout=20)
    return (True, "ok") if code == 0 else (False, "gh not authenticated (run `gh auth login`)")


def reviewers_of(p: dict) -> list[str]:
    """Requested reviewers (users or teams) plus people who already reviewed, minus the author."""
    author = (p.get("author") or {}).get("login")
    names = [r.get("login") or r.get("slug") or r.get("name") for r in p.get("reviewRequests") or []]
    names += [(r.get("author") or {}).get("login") for r in p.get("latestReviews") or []]
    out: list[str] = []
    for n in names:
        if n and n != author and n not in out:
            out.append(n)
    return out


# Size buckets for the ask's wording ("Tiny one", "Small PR", "Medium PR",
# "Big PR"). tiny and small need both the file count and the changed lines to
# fit; big needs only one of them to reach its threshold.
TINY_FILES, TINY_LINES = 2, 50
SMALL_FILES, SMALL_LINES = 5, 300
BIG_FILES, BIG_LINES = 30, 1500


def size_label(files, additions, deletions) -> str | None:
    """tiny, small, medium or big from the changed files and lines; None when GitHub gave no counts."""
    if files is None or (additions is None and deletions is None):
        return None
    lines = (additions or 0) + (deletions or 0)
    if files <= TINY_FILES and lines <= TINY_LINES:
        return "tiny"
    if files <= SMALL_FILES and lines <= SMALL_LINES:
        return "small"
    if files >= BIG_FILES or lines >= BIG_LINES:
        return "big"
    return "medium"


def attention_of(p: dict) -> list[str]:
    """What keeps an open PR from reaching a reviewer: a draft, or nobody to review it."""
    if p.get("state") != "OPEN":
        return []
    flags = []
    if p.get("isDraft"):
        flags.append("draft")
    if not reviewers_of(p):
        flags.append("no_reviewers")
    return flags


def gh_file(repo: str, path: str, ref: str) -> tuple[str | None, str | None]:
    """A file's text at a commit; (None, None) when it does not exist there."""
    code, out, err = run(
        ["gh", "api", "-H", "Accept: application/vnd.github.raw", f"repos/{repo}/contents/{path}?ref={ref}"]
    )
    if code == 0:
        return out, None
    if "404" in err or "Not Found" in err:
        return None, None
    return None, first_line(err) or "gh api contents failed"


def gh_pr(ref: str) -> tuple[dict | None, str | None]:
    repo, num = split_ref(ref)
    code, out, err = run(["gh", "pr", "view", str(num), "--repo", repo, "--json", PR_FIELDS])
    if code != 0:
        return None, first_line(err) or "gh pr view failed"
    try:
        return json.loads(out), None
    except ValueError:
        return None, "gh pr view returned invalid JSON"


def gh_open_prs(repo: str) -> tuple[list[dict], str | None]:
    code, out, err = run(
        [
            "gh",
            "pr",
            "list",
            "--repo",
            repo,
            "--state",
            "open",
            "--limit",
            "300",
            "--json",
            "number,title,headRefName,baseRefName",
        ]
    )
    if code != 0:
        return [], first_line(err) or "gh pr list failed"
    try:
        return json.loads(out), None
    except ValueError:
        return [], "gh pr list returned invalid JSON"


# ---------------------------------------------------------------- stacks


def stack_closure(seeds: list[str], open_by_repo: dict[str, list[dict]]) -> list[str]:
    """Open PRs that sit in the same base/head chain as a seed PR, in either direction."""
    known = {}
    for repo, prs in open_by_repo.items():
        for p in prs:
            known[f"{repo}#{p['number']}"] = p
    found: list[str] = []
    todo = [r for r in seeds if r in known]
    seen = set(todo)
    while todo:
        ref = todo.pop()
        repo, _ = split_ref(ref)
        me = known[ref]
        for p in open_by_repo.get(repo, []):
            other = f"{repo}#{p['number']}"
            if other in seen:
                continue
            if p["baseRefName"] == me["headRefName"] or p["headRefName"] == me["baseRefName"]:
                seen.add(other)
                todo.append(other)
                if other not in seeds:
                    found.append(other)
    return found


def build_stacks(prs: dict[str, dict]) -> list[dict]:
    """Group PRs into chains (base of one = head of the one below), bottom first."""
    by_head: dict[tuple[str, str], str] = {}
    for ref, p in prs.items():
        if p.get("head"):
            by_head[(split_ref(ref)[0], p["head"])] = ref
    below: dict[str, str] = {}
    for ref, p in prs.items():
        under = by_head.get((split_ref(ref)[0], p.get("base") or ""))
        if under and under != ref:
            below[ref] = under
    above: dict[str, list[str]] = {}
    for ref, under in below.items():
        above.setdefault(under, []).append(ref)
    stacks = []
    roots = [r for r in prs if r not in below and r in above]
    for root in sorted(roots):
        order, frontier = [], [root]
        while frontier:  # breadth-first, so a fork keeps both branches in order
            ref = frontier.pop(0)
            if ref in order:
                continue
            order.append(ref)
            frontier += sorted(above.get(ref, []), key=lambda r: split_ref(r)[1])
        forked = any(len(v) > 1 for k, v in above.items() if k in order)
        stacks.append(
            dict(
                id=f"s{len(stacks) + 1}",
                repo=split_ref(root)[0],
                base=prs[root].get("base"),
                order=order,
                forked=forked,
            )
        )
    return stacks


# ---------------------------------------------------------------- collect


def cmd_collect(args) -> int:
    projects = os.path.expanduser(args.projects_root)
    focus_dir = os.path.expanduser(args.focus_dir)
    current = os.environ.get("CLAUDE_CODE_SESSION_ID")
    live = live_sessions(os.path.expanduser(args.sessions_dir))
    topics = focus_topics(focus_dir)
    sess_topic = focus_session_topics(focus_dir)
    since = parse_since(args.since)
    root = scope_root(args.scope, args.path)

    seeds: dict[str, dict] = {}  # session id -> scan
    pr_sources: dict[str, list[str]] = {}

    def add_pr(ref: str, source: str) -> None:
        src = pr_sources.setdefault(ref, [])
        if source not in src:
            src.append(source)

    sessions = list(args.session)
    if not sessions and not args.pr and not args.topic:
        sessions = ["current"]
    for q in sessions:
        if q == "current":
            if not current:
                emit(
                    dict(
                        kind="status",
                        check="current",
                        ok=False,
                        reason="CLAUDE_CODE_SESSION_ID is not set; name the session by id, or pass --pr",
                    )
                )
                continue
            q = current
        paths = find_session(projects, q)
        if len(paths) != 1:
            emit(
                dict(
                    kind="status",
                    check="session",
                    ok=False,
                    query=q,
                    reason=f"{len(paths)} transcripts match {q!r}; give a longer id prefix",
                )
            )
            continue
        s = scan(paths[0])
        seeds[s["id"]] = s
        for ref in s["linked"]:
            add_pr(ref, f"session:{s['id'][:8]}:linked")
        for ref in s["mentioned"]:
            add_pr(ref, f"session:{s['id'][:8]}:mentioned")

    for raw in args.pr:
        ref = pr_ref(raw)
        if ref:
            add_pr(ref, "named")
        else:
            emit(dict(kind="status", check="pr", ok=False, value=raw, reason="not owner/repo#N or a PR URL"))

    seed_topics = set()
    if args.topic:
        if args.topic in topics:
            seed_topics.add(args.topic)
        else:
            emit(
                dict(
                    kind="status",
                    check="topic",
                    ok=False,
                    value=args.topic,
                    reason="no focus topic with this slug",
                    known=sorted(topics)[:20],
                )
            )
    for sid in seeds:
        if sid in sess_topic:
            seed_topics.add(sess_topic[sid])
    for slug in seed_topics:
        for raw in topics.get(slug, {}).get("prs", []):
            ref = pr_ref(raw)
            if ref:
                add_pr(ref, f"topic:{slug}")

    ok, gh_reason = (False, "skipped (--no-gh)") if args.no_gh else gh_ready()
    prs: dict[str, dict] = {}

    def read_pr(ref: str) -> None:
        if ref in prs:
            return
        data, err = gh_pr(ref)
        if data is None:
            emit(dict(kind="status", check="gh-pr", ok=False, ref=ref, reason=err))
        else:
            prs[ref] = data

    open_by_repo: dict[str, list[dict]] = {}

    def open_prs(repo: str) -> dict[int, dict]:
        """number -> open PR of a repo, read once per repo."""
        if repo not in open_by_repo:
            lst, err = gh_open_prs(repo)
            if err:
                emit(dict(kind="status", check="gh-list", ok=False, repo=repo, reason=err))
            open_by_repo[repo] = lst
        return {p["number"]: p for p in open_by_repo[repo]}

    # Related sessions: share a linked PR, worked on a seed PR's branch, carry
    # one of its ticket keys, or sit on the same focus topic. With gh, the
    # branches and tickets come from the seed PRs, not from the branch a session
    # happened to sit on: a checkout's branch is shared by unrelated sessions.
    related: list[dict] = []
    if args.related:
        seed_prs = {r for r, src in pr_sources.items() if any(not x.endswith(":mentioned") for x in src)}
        if ok:
            seed_branches: set[str] = set()
            seed_tickets = {k for s in seeds.values() for k in ticket_keys(s["title"])}
            for ref in sorted(seed_prs):
                read_pr(ref)
                p = prs.get(ref) or {}
                if p.get("headRefName") and p["headRefName"] not in DEFAULT_BRANCHES:
                    seed_branches.add(p["headRefName"])
                seed_tickets.update(ticket_keys(p.get("title"), p.get("headRefName")))
        else:
            seed_branches = {b for s in seeds.values() for b in s["branches"]}
            seed_tickets = {k for s in seeds.values() for k in s["tickets"]}
        for path in transcripts(projects, since):
            sid = os.path.basename(path)[:-6]
            if sid in seeds:
                continue
            try:
                s = scan(path)
            except OSError:
                continue
            end = parse_ts(s["end"]) if s["end"] else None
            if end is None or end < since or not in_scope(s["cwd"], root):
                continue
            # Only open PRs are candidates; without gh every linked PR is.
            cands = []
            for ref in s["linked"]:
                if not ok:
                    cands.append((ref, {}))
                    continue
                repo, num = split_ref(ref)
                op = open_prs(repo).get(num)
                if op is not None:
                    cands.append((ref, op))
            heads = {c.get("headRefName") for _, c in cands} - {None}
            tickets = set(ticket_keys(s["title"]))
            for _, c in cands:
                tickets.update(ticket_keys(c.get("title"), c.get("headRefName")))
            if not ok:
                tickets.update(s["tickets"])
            why = []
            shared = sorted(set(s["linked"]) & seed_prs)
            if shared:
                why.append("shares PR " + ", ".join(shared))
            br = sorted((set(s["branches"]) | heads) & seed_branches)
            if br:
                why.append("same branch " + ", ".join(br))
            tk = sorted(tickets & seed_tickets)
            if tk:
                why.append("same ticket " + ", ".join(tk))
            if sess_topic.get(sid) in seed_topics:
                why.append(f"same topic {sess_topic[sid]}")
            if why:
                s["why"] = why
                s["open_linked"] = [r for r, _ in cands]
                related.append(s)
                for ref, _ in cands:
                    add_pr(ref, f"session:{sid[:8]}:linked")

    emit(
        dict(
            kind="status",
            check="scan",
            ok=True,
            since=since.isoformat(timespec="minutes"),
            scope=args.scope,
            scope_root=root,
            gh=gh_reason,
            seeds=len(seeds),
            related=len(related),
            topics=sorted(seed_topics),
        )
    )
    if not ok:
        emit(
            dict(kind="status", check="gh", ok=False, reason=f"{gh_reason}: PR titles, states and stacks are not read")
        )

    for s in list(seeds.values()) + related:
        emit(
            dict(
                kind="session",
                id=s["id"],
                seed=s["id"] in seeds,
                title=s["title"],
                cwd=s["cwd"],
                branches=s["branches"],
                tickets=s["tickets"],
                end=s["end"],
                state="running" if s["id"] in live else "ended",
                current=s["id"] == current,
                first_prompt=s["first_prompt"],
                why=s.get("why"),
                linked=s["linked"],
                open_linked=s.get("open_linked"),
                mentioned=s["mentioned"],
            )
        )

    if ok:
        for ref in list(pr_sources):
            read_pr(ref)
        # The rest of each stack: open PRs chained by base/head in the same repos.
        for repo in sorted({split_ref(r)[0] for r in prs}):
            open_prs(repo)
        for ref in stack_closure([r for r, p in prs.items() if p.get("state") == "OPEN"], open_by_repo):
            read_pr(ref)
            if ref in prs:
                add_pr(ref, "stack")

    rows: dict[str, dict] = {}
    for ref in pr_sources:
        p = prs.get(ref)
        if p is None:
            rows[ref] = dict(
                ref=ref, url=f"https://github.com/{split_ref(ref)[0]}/pull/{split_ref(ref)[1]}", read=False
            )
            continue
        reqs = [r.get("login") or r.get("name") or r.get("slug") for r in p.get("reviewRequests") or []]
        attention = attention_of(p)
        specs = []
        if p.get("state") == "OPEN" and p.get("headRefOid"):
            changes = openspec_changes(f.get("path") for f in p.get("files") or [])
            for change, folder in sorted(changes.items()):
                text, err = gh_file(split_ref(ref)[0], folder + "/tasks.md", p["headRefOid"])
                if err:
                    emit(dict(kind="status", check="gh-file", ok=False, ref=ref, path=folder + "/tasks.md", reason=err))
                if text is None:
                    continue
                done, total = tasks_progress(text)
                specs.append(dict(change=change, dir=folder, done=done, total=total))
            if any(sp["total"] and sp["done"] == sp["total"] for sp in specs):
                attention.append("spec_not_archived")
        rows[ref] = dict(
            ref=ref,
            url=p.get("url"),
            read=True,
            title=p.get("title"),
            state=p.get("state"),
            draft=p.get("isDraft"),
            base=p.get("baseRefName"),
            head=p.get("headRefName"),
            additions=p.get("additions"),
            deletions=p.get("deletions"),
            files=p.get("changedFiles"),
            size_label=size_label(p.get("changedFiles"), p.get("additions"), p.get("deletions")),
            review_decision=p.get("reviewDecision") or None,
            requested=[r for r in reqs if r],
            reviewers=reviewers_of(p),
            attention=attention,
            openspec=specs,
            author=(p.get("author") or {}).get("login"),
            tickets=ticket_keys(p.get("title"), p.get("headRefName")),
            summary=summary_of(p.get("body")),
        )
    for ref, row in rows.items():
        row["sources"] = pr_sources[ref]
        row["mentioned_only"] = all(x.endswith(":mentioned") for x in pr_sources[ref])

    stacks = build_stacks({r: v for r, v in rows.items() if v.get("read") and v.get("state") == "OPEN"})
    for st in stacks:
        for i, ref in enumerate(st["order"]):
            rows[ref].update(stack=st["id"], stack_pos=i + 1, stack_len=len(st["order"]))
    # Stacks first (bottom-up), then standalone PRs by repo and number.
    ordered = [r for st in stacks for r in st["order"]]
    ordered += sorted((r for r in rows if r not in ordered), key=lambda r: (split_ref(r)[0], split_ref(r)[1]))
    for st in stacks:
        emit(dict(kind="stack", **st))
    for ref in ordered:
        emit(dict(kind="pr", **rows[ref]))
    states = [rows[r].get("state") for r in rows]
    emit(
        dict(
            kind="summary",
            prs=len(rows),
            open=states.count("OPEN"),
            merged=states.count("MERGED"),
            closed=states.count("CLOSED"),
            unread=sum(1 for r in rows.values() if not r["read"]),
            stacks=len(stacks),
            related_sessions=len(related),
            drafts=[r for r in ordered if "draft" in (rows[r].get("attention") or [])],
            no_reviewers=[r for r in ordered if "no_reviewers" in (rows[r].get("attention") or [])],
            spec_not_archived=[r for r in ordered if "spec_not_archived" in (rows[r].get("attention") or [])],
        )
    )
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--session", action="append", default=[], help="current, or a session id / id prefix")
    c.add_argument("--pr", action="append", default=[], help="owner/repo#N or a PR URL")
    c.add_argument("--topic", help="a focus topic slug")
    c.add_argument("--related", action="store_true", help="add PRs of related sessions")
    c.add_argument("--since", default="14d")
    c.add_argument("--scope", choices=("bucket", "repo", "all"), default="bucket")
    c.add_argument("--path", default=os.getcwd())
    c.add_argument("--no-gh", action="store_true")
    c.add_argument("--projects-root", default="~/.claude/projects")
    c.add_argument("--sessions-dir", default="~/.claude/sessions")
    c.add_argument("--focus-dir", default="~/.claude/focus")
    args = ap.parse_args(argv)
    try:
        parse_since(args.since)
    except ValueError:
        emit(dict(kind="status", check="args", ok=False, reason=f"--since {args.since!r} is not understood"))
        return 2
    return cmd_collect(args)


if __name__ == "__main__":
    sys.exit(main())
