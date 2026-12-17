#!/usr/bin/env python3
"""Read-only session finder and digester for the `recap` skill.

Reads the local Claude Code transcripts (~/.claude/projects/<folder>/<id>.jsonl)
and the live-session registry (~/.claude/sessions/*.json). Prints JSON Lines,
one record per line, each with a "kind":

  status    what was scanned and what was skipped (and why)
  session   one session: id, title, cwd, branches, start/end, state
            (running / idle / ended), first and last prompt, last reply,
            Claude Code's own latest "while you were away" summary, the last
            result:/needs input:/failed: marker, PRs, outward actions,
            commits and deferral phrases ("later", "follow-up", "TODO", ...)
  turn      (show only) one user prompt, the tools Claude ran for it, and the
            last thing Claude said before the next prompt
  elided    (show only) how many turns were left out to stay under --max-chars
  candidate (show only) one of several sessions that match the query
  quote     (quote only) one session that holds the quoted text: who said it
            ("user", "claude" or "thinking"), when, how much of it, a snippet
  summary   counts, so "nothing found" is distinguishable from "not run"

Usage:
  recap_scan.py list [--since today|yesterday|24h|3d|2026-12-01]
                     [--scope bucket|repo|all] [--path DIR] [--limit N]
  recap_scan.py show <current | session-id prefix | words you remember about it>
                     [--since 14d] [--scope ...] [--max-chars 20000]
                     [--also "other wording" ...] [--exact]
  recap_scan.py quote <text someone said, about 5-30 words>
                     [--since 14d] [--scope ...] [--limit 10]

Finding the session for show: "current", an id prefix, or words that all appear
in exactly one session's title, first prompt or branches pick it directly.
Otherwise the words (and every --also wording) are ranked with BM25 over each
session's title, branches, folder, prompts and summary; the top hit is shown
only when it clearly leads, else the ranked candidates are listed with scores.
--exact (or RECAP_SEARCH=exact) keeps only the exact rule.

Finding a quote: show never reads Claude's replies, so quote does. It looks for
the text in every prompt (pastes included), reply and thinking block, ignoring
case, punctuation and line wraps. It compares runs of 5 words, so a quote that
was edited or cut still matches; coverage is the share of its runs found.

Scope (default: bucket, for quote: all): "repo" keeps sessions whose cwd is inside the current
repo (its worktrees included); "bucket" widens that to the folder holding the
repo, so sibling repos count and other top folders (work vs personal) do not;
"all" keeps every session.

It never writes anything and never sends anything anywhere. Standard library
only. Transcript text is clipped; the output stays on this machine.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import bm25  # a copy of scripts/lib/bm25.py, kept identical by scripts/check-shared-files.sh

NOW = datetime.now(timezone.utc)

PASTE = re.compile(r"<pasted_content[^>]*>(.*?)</pasted_content[^>]*>", re.DOTALL)
TAG_NOISE = re.compile(
    r"<(system-reminder|local-command-stdout|local-command-stderr|command-message|command-args|task-notification)>.*?</\1>",
    re.DOTALL,
)
COMMAND_NAME = re.compile(r"<command-name>(.*?)</command-name>", re.DOTALL)
COMMAND_ARGS = re.compile(r"<command-args>(.*?)</command-args>", re.DOTALL)
PR_URL = re.compile(r"https://github\.com/[^/\s]+/[^/\s]+/pull/\d+")
MARKER = re.compile(r"^\s*(result|needs input|failed):\s*(.+)$", re.IGNORECASE | re.MULTILINE)
DEFERRAL = re.compile(
    r"\b(later|follow[- ]?up|TODO|out of scope|separate PR|next session|tomorrow|remind me|"
    r"not (?:done|yet)|still (?:open|needed|pending)|you(?:'ll| will) need to|run (?:this|it) yourself)\b",
    re.IGNORECASE,
)
# Tool calls that reach outside the machine (pushes, PRs, comments, tickets, messages).
OUTWARD_BASH = re.compile(
    r"\bgit\s+push\b[^\n;&|]*"
    r"|\bgh\s+(?:pr\s+(?:create|merge|review|comment|ready|close|edit)|issue\s+(?:create|comment|close|edit)"
    r"|release\s+create|api\b[^\n]*-X\s*(?:POST|PATCH|PUT|DELETE))",
    re.IGNORECASE,
)
OUTWARD_MCP = re.compile(
    r"^mcp__.*__(save|create|update|delete|send|post|merge|submit|resolve|publish|share|mark)", re.IGNORECASE
)
COMMIT_MSG = re.compile(
    r"""\bgit\s+(?:-C\s+\S+\s+)?commit\b[^\n]*?-m\s+(?:"([^"]+)"|'([^']+)'|\$\(cat\s+<<'?EOF'?\s*\n([^\n]+))"""
)
GIT_COMMIT = re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?commit\b")
EDIT_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}


# ---------------------------------------------------------------- helpers


def emit(rec: dict) -> None:
    print(json.dumps(rec, ensure_ascii=False))


def clip(s: str, n: int) -> str:
    s = " ".join(s.split()) if "\n" not in s[:n] else s.strip()
    return s if len(s) <= n else s[:n].rstrip() + f" …[+{len(s) - n}]"


def clip_tail(s: str, n: int) -> str:
    """Keep the end of a reply: that is where the status and the open question are."""
    s = s.strip()
    return s if len(s) <= n else f"[{len(s) - n}+]… " + s[-n:].lstrip()


QUOTED = re.compile(r"^\s{0,3}(```|~~~).*?^\s{0,3}\1[^\n]*$|^\s*>.*$", re.DOTALL | re.MULTILINE)


def deferral_hits(text: str, ts, by: str) -> list[dict]:
    """ "later" / "follow-up" / "still open" phrases, outside code blocks and quotes."""
    plain = QUOTED.sub(" ", text)
    hits = []
    for dm in DEFERRAL.finditer(plain):
        a, b = max(0, dm.start() - 80), min(len(plain), dm.end() + 80)
        hits.append(dict(ts=ts, by=by, text=clip(plain[a:b], 200)))
    return hits


def asks(text: str | None) -> bool:
    """The reply ends by asking the user something (one of its last 3 lines is a question)."""
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    return any("?" in ln for ln in lines[-3:])


def text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text") or "" for c in content if isinstance(c, dict) and c.get("type") == "text")
    return ""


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


def human_text(content) -> str | None:
    """The text the user typed, with pastes collapsed and harness tags removed."""
    raw = text_of(content)
    m = COMMAND_NAME.search(raw)
    if m:
        a = COMMAND_ARGS.search(raw)
        raw = (m.group(1).strip() + " " + (a.group(1).strip() if a else "")).strip()
    own = PASTE.sub(lambda mm: f"[pasted {len(mm.group(1))} chars]", raw)
    own = TAG_NOISE.sub("", own).strip()
    return own or None


def tool_labels(tool: dict) -> tuple[str | None, str | None]:
    """(outward label, commit subject) for one tool_use block."""
    name = tool.get("name", "")
    inp = tool.get("input") or {}
    if name == "Bash":
        cmd = str(inp.get("command", ""))
        out = OUTWARD_BASH.search(cmd)
        commit = None
        if GIT_COMMIT.search(cmd):
            cm = COMMIT_MSG.search(cmd)
            commit = next((g for g in cm.groups() if g), "") if cm else ""
            commit = clip(commit.strip(), 100) or "(commit)"
        return (clip(out.group(0).strip(), 60) if out else None), commit
    if OUTWARD_MCP.match(name):
        return name, None
    return None, None


# ---------------------------------------------------------------- scope


def git_out(args: list[str], cwd: str) -> str | None:
    try:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def scope_root(scope: str, path: str) -> str | None:
    """The folder a session's cwd must be inside, or None for every session."""
    if scope == "all":
        return None
    path = os.path.realpath(path)
    common = git_out(["rev-parse", "--path-format=absolute", "--git-common-dir"], path)
    repo = os.path.dirname(os.path.realpath(common)) if common else path
    return repo if scope == "repo" else os.path.dirname(repo)


def in_scope(cwd: str | None, root: str | None) -> bool:
    if root is None:
        return True
    if not cwd:
        return False
    cwd = os.path.realpath(cwd)
    return cwd == root or cwd.startswith(root.rstrip("/") + "/")


# ---------------------------------------------------------------- registry


def live_sessions(sessions_dir: str) -> dict[str, dict]:
    """sessionId -> registry entry, for processes that are still alive."""
    live = {}
    for f in glob.glob(os.path.join(sessions_dir, "*.json")):
        try:
            with open(f) as fh:
                d = json.load(fh)
            pid = int(d["pid"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            continue
        except PermissionError:
            pass
        except OSError:
            continue
        if d.get("sessionId"):
            live[d["sessionId"]] = d
    return live


# ---------------------------------------------------------------- transcript


def scan(path: str, timeline: bool = False) -> dict | None:
    """Digest one transcript. Returns None when it holds no typed prompt."""
    s: dict = dict(
        id=os.path.basename(path)[:-6],
        folder=os.path.basename(os.path.dirname(path)),
        titles={},
        cwd=None,
        branches=[],
        start=None,
        end=None,
        prompts=0,
        first_prompt=None,
        last_prompt=None,
        last_reply=None,
        away_summary=None,
        marker=None,
        prs=[],
        outward=[],
        commits=[],
        edits=0,
        deferrals=[],
        compactions=0,
        unparsed=0,
        turns=[],
    )
    turn: dict | None = None

    def finish(t: dict | None) -> None:
        # Only the last reply of a turn counts: earlier texts are progress notes.
        if t is not None and t["reply"]:
            s["deferrals"] += deferral_hits(t["reply"], t.get("reply_ts"), "claude")

    def new_turn(ts, text) -> dict:
        return {"ts": ts, "prompt": text, "tools": {}, "outward": [], "commits": [], "reply": None}

    with open(path, errors="replace") as fh:
        for line in fh:
            try:
                o = json.loads(line)
            except ValueError:
                s["unparsed"] += 1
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
            if br and br != "HEAD" and br not in s["branches"]:
                s["branches"].append(br)

            if t in ("custom-title", "agent-name", "ai-title"):
                val = o.get("customTitle") or o.get("agentName") or o.get("aiTitle") or o.get("title")
                if val:
                    s["titles"][t] = val
            elif t == "pr-link":
                url = o.get("prUrl") or o.get("url")
                if url and url not in s["prs"]:
                    s["prs"].append(url)
            elif t == "system":
                sub = o.get("subtype")
                if sub == "away_summary" and isinstance(o.get("content"), str):
                    s["away_summary"] = dict(
                        ts=ts, text=clip(o["content"].replace("(turn off recaps in /config)", ""), 600)
                    )
                elif sub == "compact_boundary":
                    s["compactions"] += 1
            elif t == "assistant":
                msg = o.get("message")
                content = msg.get("content") if isinstance(msg, dict) else None
                if not isinstance(content, list):
                    continue
                txt = text_of(content).strip()
                if txt:
                    s["last_reply"] = txt
                    if turn is not None:
                        turn["reply"], turn["reply_ts"] = txt, ts
                    for mk in MARKER.finditer(txt):
                        s["marker"] = dict(ts=ts, kind=mk.group(1).lower(), text=clip(mk.group(2), 300))
                    for url in PR_URL.findall(txt):
                        if url not in s["prs"]:
                            s["prs"].append(url)
                for c in content:
                    if not (isinstance(c, dict) and c.get("type") == "tool_use"):
                        continue
                    name = c.get("name") or "?"
                    if name in EDIT_TOOLS:
                        s["edits"] += 1
                    out, commit = tool_labels(c)
                    if out:
                        s["outward"].append(out)
                    if commit:
                        s["commits"].append(commit)
                    if turn is not None:
                        turn["tools"][name] = turn["tools"].get(name, 0) + 1
                        if out:
                            turn["outward"].append(out)
                        if commit:
                            turn["commits"].append(commit)
                continue

            # A prompt typed while Claude worked is stored as a queued_command attachment.
            if t == "attachment":
                att = o.get("attachment")
                if not (isinstance(att, dict) and att.get("type") == "queued_command") or att.get("isMeta"):
                    continue
                content = att.get("prompt")
            elif t == "user":
                origin = o.get("origin")
                kind = origin.get("kind") if isinstance(origin, dict) else origin
                msg = o.get("message")
                if kind != "human" or o.get("isMeta") or not isinstance(msg, dict):
                    continue
                content = msg.get("content")
            else:
                continue
            text = human_text(content)
            if not text:
                continue
            if turn is not None and turn["prompt"] == text:
                continue  # a queued prompt is often logged twice
            s["prompts"] += 1
            s["first_prompt"] = s["first_prompt"] or clip(text, 300)
            s["last_prompt"] = dict(ts=ts, text=clip(text, 300))
            s["deferrals"] += deferral_hits(text, ts, "user")
            finish(turn)
            turn = new_turn(ts, text)
            if timeline:
                s["turns"].append(turn)

    finish(turn)
    if not s["prompts"]:
        return None
    t = s.pop("titles")
    s["title"] = t.get("custom-title") or t.get("agent-name") or t.get("ai-title")
    s["deferrals"] = s["deferrals"][-8:]
    s["outward"] = s["outward"][-15:]
    s["commits"] = s["commits"][-15:]
    s["ends_with_question"] = asks(s["last_reply"])
    s["last_reply"] = clip_tail(s["last_reply"], 600) if s["last_reply"] else None
    return s


def find_transcripts(root: str, since: datetime) -> list[str]:
    cutoff = since.timestamp()
    paths = []
    for p in glob.glob(os.path.join(root, "*", "*.jsonl")):
        try:
            if os.path.getmtime(p) >= cutoff:
                paths.append(p)
        except OSError:
            continue
    return sorted(paths, key=os.path.getmtime, reverse=True)


def decorate(s: dict, live: dict, current: str | None) -> dict:
    reg = live.get(s["id"])
    if reg:
        s["state"] = "running" if reg.get("status") == "busy" else "idle"
        s["title"] = s["title"] or reg.get("name")
        s["kind_of_session"] = reg.get("kind")
    else:
        s["state"] = "ended"
    s["current"] = s["id"] == current
    s["resume"] = f"cd {json.dumps(s['cwd'] or '.')} && claude --resume {s['id']}"
    return s


def collect(args) -> tuple[list[dict], dict]:
    since = parse_since(args.since)
    root = scope_root(args.scope, args.path)
    live = live_sessions(os.path.expanduser(args.sessions_dir))
    current = os.environ.get("CLAUDE_CODE_SESSION_ID")
    found, skipped, unparsed = [], 0, 0
    for p in find_transcripts(os.path.expanduser(args.projects_root), since):
        try:
            s = scan(p, timeline=args.cmd == "show")
        except OSError as e:
            emit(dict(kind="status", check="read", ok=False, path=p, reason=str(e)))
            continue
        if s is None:
            skipped += 1
            continue
        unparsed += s.pop("unparsed")
        end = parse_ts(s["end"]) if s["end"] else None
        if end is None or end < since or not in_scope(s["cwd"], root):
            continue
        found.append(decorate(s, live, current))
    info = dict(
        since=since.isoformat(timespec="minutes"),
        scope=args.scope,
        scope_root=root,
        registry=bool(live),
        current_known=bool(current),
        no_prompt=skipped,
        unparsed_lines=unparsed,
    )
    return found, info


# ---------------------------------------------------------------- commands


def cmd_list(args) -> int:
    found, info = collect(args)
    emit(dict(kind="status", check="scan", ok=True, **info))
    if info["unparsed_lines"]:
        emit(
            dict(
                kind="status",
                check="parse",
                ok=False,
                reason=f"{info['unparsed_lines']} transcript lines were not valid JSON and were skipped",
            )
        )
    if not info["registry"]:
        emit(
            dict(
                kind="status",
                check="registry",
                ok=False,
                reason="no live-session registry found; every session shows as ended",
            )
        )
    for s in found[: args.limit]:
        s.pop("turns", None)
        emit(dict(kind="session", **s))
    states = {k: sum(1 for s in found if s["state"] == k) for k in ("running", "idle", "ended")}
    emit(dict(kind="summary", sessions=len(found), shown=min(len(found), args.limit), **states))
    return 0


def matches(s: dict, query: str, current: str | None) -> bool:
    """The exact rule: current, an id prefix, or every query word in the title, first prompt or branches."""
    q = query.strip().lower()
    if q == "current":
        return bool(current) and s["id"] == current
    if re.fullmatch(r"[0-9a-f-]{4,36}", q) and s["id"].startswith(q):
        return True
    hay = " ".join(x for x in (s.get("title"), s.get("first_prompt"), " ".join(s["branches"])) if x).lower()
    return all(w in hay for w in q.split())


# Field weights for the ranked search: a word in the title says more than one deep in a prompt.
WEIGHTS = {"title": 3.0, "branches": 2.0, "project": 1.5, "first": 1.5, "summary": 1.0, "prompts": 1.0}
# The top hit is shown on its own only when it scores this many times the second one.
LEAD = 1.5


def search_fields(s: dict) -> dict[str, str]:
    """The text of one session that the ranked search reads, by field."""
    parts = [p for p in (s.get("cwd") or "").split("/") if p]
    summary = " ".join(x for x in ((s.get("away_summary") or {}).get("text"), (s.get("marker") or {}).get("text")) if x)
    return dict(
        title=s.get("title") or "",
        branches=" ".join(s.get("branches") or []),
        project=" ".join(parts[-2:]),
        first=s.get("first_prompt") or "",
        summary=summary,
        prompts=clip(" ".join(t["prompt"] for t in s.get("turns") or []), 4000),
    )


def pick(found: list[dict], query: str, current: str | None, variants: list[str], exact: bool = False) -> dict:
    """Find the session a query names.

    Returns {method, shown, ranked, top, second}: shown is the one session to recap, or None
    when the caller should list ranked (best first, as (session, score or None) pairs).
    current and an id prefix pick directly. The session running the search (current) is left out
    of everything else, since its own prompt holds the query. A query whose words all appear in
    exactly one other session keeps the exact rule. Otherwise BM25 ranks the other sessions (the
    query and its variants pooled) and the top hit is shown only when it is the only hit or scores
    at least LEAD times the second. When BM25 finds no whole word but the all-words rule matched
    several sessions, those are listed unranked.
    """
    q = query.strip().lower()

    def listed(method, hits):
        return dict(method=method, shown=hits[0] if len(hits) == 1 else None, ranked=[(s, None) for s in hits])

    if q == "current":
        return listed("current", [s for s in found if current and s["id"] == current])
    if re.fullmatch(r"[0-9a-f-]{4,36}", q):
        ids = [s for s in found if s["id"].startswith(q)]
        if ids:
            return listed("id", ids)
    # The session running /recap holds the query in its own prompt: it is never the answer.
    pool = [s for s in found if not (current and s["id"] == current)]
    strict = [s for s in pool if matches(s, query, current)]
    if exact or len(strict) == 1:
        return listed("all-words", strict)
    idx = bm25.Index([search_fields(s) for s in pool], WEIGHTS)
    ranked = [(pool[i], round(score, 2)) for i, score in idx.search([query, *variants])]
    if not ranked and strict:
        # Words inside other words ("auth" in "authentication") match the all-words rule but no whole word.
        return listed("all-words", strict)
    top = ranked[0][1] if ranked else 0.0
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    clear = bool(ranked) and (len(ranked) == 1 or top >= LEAD * second)
    return dict(method="bm25", shown=ranked[0][0] if clear else None, ranked=ranked, top=top, second=second)


def cmd_show(args) -> int:
    found, info = collect(args)
    current = os.environ.get("CLAUDE_CODE_SESSION_ID")
    emit(dict(kind="status", check="scan", ok=True, **info))
    if args.query.strip().lower() == "current" and not current:
        emit(
            dict(
                kind="status",
                check="current",
                ok=False,
                reason="CLAUDE_CODE_SESSION_ID is not set; name the session by id or title instead",
            )
        )
        return 0
    res = pick(found, args.query, current, args.also, exact=args.exact)
    ranked = res["ranked"]
    emit(
        dict(
            kind="status",
            check="search",
            ok=bool(ranked),
            method=res["method"],
            hits=len(ranked),
            **({k: res[k] for k in ("top", "second")} if res["method"] == "bm25" else {}),
        )
    )
    if res["shown"] is None:
        for rank, (s, score) in enumerate(ranked[:10], 1):
            emit(
                dict(
                    kind="candidate",
                    rank=rank,
                    score=score,
                    id=s["id"],
                    title=s["title"],
                    cwd=s["cwd"],
                    end=s["end"],
                    state=s["state"],
                    first_prompt=clip(s["first_prompt"] or "", 120),
                )
            )
        emit(dict(kind="summary", matches=len(ranked), shown=0))
        return 0
    s = res["shown"]
    turns = s.pop("turns")
    emit(dict(kind="session", **s))
    rows = []
    for t in turns:
        rows.append(
            dict(
                kind="turn",
                ts=t["ts"],
                prompt=clip(t["prompt"], 600),
                tools=t["tools"],
                outward=t["outward"][:8],
                commits=t["commits"][:8],
                reply=clip_tail(t["reply"], 700) if t["reply"] else None,
            )
        )
    # Keep the first two turns (the goal) and as many recent ones as fit.
    sizes = [len(json.dumps(r, ensure_ascii=False)) for r in rows]
    budget = args.max_chars - sum(sizes[:2])
    keep_tail = []
    for i in range(len(rows) - 1, 1, -1):
        if sizes[i] > budget:
            break
        budget -= sizes[i]
        keep_tail.insert(0, i)
    head = rows[:2]
    for r in head:
        emit(r)
    elided = (keep_tail[0] if keep_tail else len(rows)) - len(head)
    if elided > 0:
        emit(dict(kind="elided", turns=elided, reason=f"--max-chars {args.max_chars}"))
    for i in keep_tail:
        emit(rows[i])
    emit(dict(kind="summary", matches=1, turns=len(rows), shown=len(head) + len(keep_tail)))
    return 0


# quote: compare runs of this many words, and drop sessions that hold less than this share of them.
RUN = 5
MIN_COVERAGE = 0.3
WORD = re.compile(r"\w+")
# A transcript line without one of these holds nothing anyone said (tool results, file snapshots).
SPOKEN = ('"text"', '"thinking"', '"human"', '"queued_command"')


def spoken(o: dict) -> list[tuple[str, str]]:
    """(by, text) for everything the user or Claude said in one transcript record."""
    t = o.get("type")
    msg = o.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    if t == "assistant" and isinstance(content, list):
        blocks = [c for c in content if isinstance(c, dict)]
        said = [("claude", c.get("text")) for c in blocks if c.get("type") == "text"]
        said += [("thinking", c.get("thinking")) for c in blocks if c.get("type") == "thinking"]
        return [(by, x) for by, x in said if x]
    if t == "user":
        origin = o.get("origin")
        kind = origin.get("kind") if isinstance(origin, dict) else origin
        if kind != "human" or o.get("isMeta"):
            return []
    elif t == "attachment":
        att = o.get("attachment")
        if not (isinstance(att, dict) and att.get("type") == "queued_command") or att.get("isMeta"):
            return []
        content = att.get("prompt")
    else:
        return []
    text = TAG_NOISE.sub("", text_of(content)).strip()
    return [("user", text)] if text else []


def word_runs(words: list[str], n: int) -> list[tuple[str, ...]]:
    return [tuple(words[i : i + n]) for i in range(len(words) - n + 1)]


def find_quote(path: str, wanted: set, n: int) -> dict | None:
    """Where one transcript says the quote: the block with most of it, and the share over all blocks."""
    seen: set = set()
    best, best_runs = None, 0
    with open(path, errors="replace") as fh:
        for line in fh:
            if not any(k in line for k in SPOKEN):
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if not isinstance(o, dict) or o.get("isSidechain"):
                continue
            for by, text in spoken(o):
                spans = list(WORD.finditer(text))
                runs = word_runs([m.group(0).lower() for m in spans], n)
                at = [i for i, r in enumerate(runs) if r in wanted]
                if not at:
                    continue
                found = {runs[i] for i in at}
                seen |= found
                if len(found) > best_runs:
                    best_runs = len(found)
                    start = max(0, spans[at[0]].start() - 80)
                    best = dict(by=by, ts=o.get("timestamp"), text=clip(" ".join(text[start:].split()), 400))
    if best is None:
        return None
    return dict(best, coverage=round(len(seen) / len(wanted), 2))


def cmd_quote(args) -> int:
    words = [w.lower() for w in WORD.findall(args.text)]
    if not words:
        emit(dict(kind="status", check="quote", ok=False, reason="the quote holds no words"))
        return 2
    n = min(RUN, len(words))
    wanted = set(word_runs(words, n))
    since = parse_since(args.since)
    root = scope_root(args.scope, args.path)
    live = live_sessions(os.path.expanduser(args.sessions_dir))
    current = os.environ.get("CLAUDE_CODE_SESSION_ID")
    hits, read = [], 0
    for p in find_transcripts(os.path.expanduser(args.projects_root), since):
        # The session running the search holds the quote in its own prompt: it is never the answer.
        if current and os.path.basename(p) == current + ".jsonl":
            continue
        try:
            hit = find_quote(p, wanted, n)
            read += 1
            if hit is None or hit["coverage"] < MIN_COVERAGE:
                continue
            s = scan(p)
        except OSError as e:
            emit(dict(kind="status", check="read", ok=False, path=p, reason=str(e)))
            continue
        # scan() gives None for a session with no typed prompt (a scheduled run); the quote still counts.
        s = decorate(s or dict(id=os.path.basename(p)[:-6], title=None, cwd=None), live, current)
        if in_scope(s["cwd"], root):
            hits.append(dict(hit, **{k: s[k] for k in ("id", "title", "cwd", "state", "resume")}))
    # Later sessions often quote the first one, so the oldest good match comes first and weak ones last.
    good = max((h["coverage"] for h in hits), default=0) / 2
    hits.sort(key=lambda h: (0, 0, h["ts"] or "") if h["coverage"] >= good else (1, -h["coverage"], h["ts"] or ""))
    emit(
        dict(
            kind="status",
            check="quote",
            ok=bool(hits),
            hits=len(hits),
            words=len(words),
            since=since.isoformat(timespec="minutes"),
            scope=args.scope,
            transcripts=read,
            current_known=bool(current),
        )
    )
    for rank, h in enumerate(hits[: args.limit], 1):
        emit(dict(kind="quote", rank=rank, **h))
    emit(dict(kind="summary", matches=len(hits), shown=min(len(hits), args.limit)))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--scope", choices=("bucket", "repo", "all"), help="default: bucket; all for quote")
    common.add_argument("--path", default=os.getcwd(), help="folder that sets the scope (default: cwd)")
    common.add_argument("--projects-root", default="~/.claude/projects")
    common.add_argument("--sessions-dir", default="~/.claude/sessions")
    lp = sub.add_parser("list", parents=[common])
    lp.add_argument("--since", default="today")
    lp.add_argument("--limit", type=int, default=30)
    sp = sub.add_parser("show", parents=[common])
    sp.add_argument("query")
    sp.add_argument("--since", default="14d")
    sp.add_argument("--max-chars", type=int, default=20000)
    sp.add_argument(
        "--also", action="append", default=[], metavar="WORDS", help="another wording of the query (repeatable)"
    )
    sp.add_argument(
        "--exact",
        action="store_true",
        default=os.environ.get("RECAP_SEARCH") == "exact",
        help="only the exact rule: every query word must appear (also RECAP_SEARCH=exact)",
    )
    qp = sub.add_parser("quote", parents=[common])
    qp.add_argument("text")
    qp.add_argument("--since", default="14d")
    qp.add_argument("--limit", type=int, default=10)
    args = ap.parse_args(argv)
    # Not set_defaults(): the subcommands share the --scope option, so it would change all of them.
    args.scope = args.scope or ("all" if args.cmd == "quote" else "bucket")
    try:
        parse_since(args.since)
    except ValueError:
        emit(dict(kind="status", check="args", ok=False, reason=f"--since {args.since!r} is not understood"))
        return 2
    return {"list": cmd_list, "show": cmd_show, "quote": cmd_quote}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
