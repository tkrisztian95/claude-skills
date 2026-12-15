#!/usr/bin/env python3
"""Extract a compact retro corpus and stats from local Claude Code transcripts.

Reads ~/.claude/projects/<project>/<session>.jsonl and writes, into --out-dir:

  corpus.jsonl   one line per session: the messages the user typed (pastes
                 collapsed; "queued" marks one typed while Claude worked), AskUserQuestion answers, permission denials,
                 interrupts, compactions, PR links, skills used, and outward
                 actions Claude took right after each message. Messages that
                 ask "how could/should we ..." also list what Claude built or
                 sent before the user approved a plan. Commands that merged
                 the base branch into a feature branch are listed too.
  stats.json     window-wide numbers the rubric scores against, including the
                 pr-quiz log (quiz.jsonl in the retro dir) when it exists.
  clusters.json  with --cluster: groups of similar messages the user typed in
                 2 or more sessions (repeated asks, rituals, recurring
                 corrections), most sessions first, with their top words and
                 a few examples.

Only the user's own messages are kept in full. Claude's replies are reduced to
word counts and tool names, so the corpus stays small enough to read.

Usage:
  extract.py [--days 10] [--since 2026-11-01] [--out-dir DIR]
             [--projects-root ~/.claude/projects] [--exclude REGEX]
             [--project REGEX] [--tz Europe/Berlin] [--retro-dir DIR]
             [--cluster] [--cluster-threshold 0.5]

Standard library only. Read-only on the transcripts.
"""

import argparse
import glob
import json
import os
import re
import shlex
import statistics
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python < 3.9
    ZoneInfo = None

# python3 -I leaves this script's folder off sys.path; bm25.py sits next to it.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bm25  # noqa: E402  a copy of scripts/lib/bm25.py, kept identical by scripts/check-shared-files.sh

PASTE = re.compile(r"<pasted_content[^>]*>(.*?)</pasted_content[^>]*>", re.DOTALL)
TAG_NOISE = re.compile(r"<(system-reminder|local-command-stdout|command-message|command-args)>.*?</\1>", re.DOTALL)
COMMAND_NAME = re.compile(r"<command-name>(.*?)</command-name>", re.DOTALL)
COMMAND_ARGS = re.compile(r"<command-args>(.*?)</command-args>", re.DOTALL)

# Tool calls that act outside the machine. "high" ones reach other people under
# the user's name (reviews, comments, merges, tickets, messages, deploys);
# "low" ones change only the user's own things (pushes, PR edits, artifacts).
OUTWARD_HIGH_BASH = re.compile(
    r"\bgh\s+(pr\s+(merge|review|comment|create|ready|close)|issue\s+(create|comment|close)"
    r"|release\s+create|api\b[^\n]*-X\s*(POST|PATCH|PUT|DELETE))"
    r"|\bacli\b[^\n]*\b(create|edit|transition|comment)\b"
    r"|\b(vercel|npm)\s+(deploy|publish)\b|\bcurl\b[^\n]*-X\s*(POST|PATCH|PUT|DELETE)",
    re.IGNORECASE,
)
OUTWARD_LOW_BASH = re.compile(r"\bgit\s+push\b|\bgh\s+(pr|issue)\s+edit\b", re.IGNORECASE)
OUTWARD_MCP = re.compile(
    r"^mcp__.*__(save|create|update|delete|send|post|merge|submit|resolve|publish|share|mark)", re.IGNORECASE
)
OUTWARD_LOW_TOOLS = {"Artifact"}
# Words that count as an explicit go-ahead for an outward action.
EXPLICIT = re.compile(
    r"\b(post|send|approve|merge|push|publish|create|open|comment|reply|resolve|submit|cancel|close|"
    r"delete|transition|move|mark|ship|deploy|release|file|raise|update|add|link)\b",
    re.IGNORECASE,
)
# A question about approach: "how could we ...", "how should I ...". The user
# wants a plan, not a build. Anything Claude builds or sends before the user
# answers is acting on a question.
HOW_Q = re.compile(r"\bhow\s+(could|should|would|can|do|might)\s+(we|i|you|this|that|it)\b", re.IGNORECASE)
# A question about next steps: "what now?", "what's next?", "merged, what now?".
# The user wants the list of options, not for Claude to start on them.
NEXT_Q = re.compile(
    r"\bwhat(?:'s|\s+is|\s+are)?\s+(?:now|next)\b|\bnow\s+what\b"
    r"|\bwhat\s+(?:should|do|can)\s+(?:i|we)\s+do\s+(?:now|next)\b|\bnext\s+steps?\s*\?",
    re.IGNORECASE,
)
# The same message also says to go ahead, so acting at once is fine.
GO_AHEAD = re.compile(r"\b(go ahead|do it|just do|proceed|ship it|start (building|on it))\b", re.IGNORECASE)
# Tools that change files or branches on the user's machine.
BUILD_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit", "EnterWorktree"}
BUILD_BASH = re.compile(
    r"\bgit\s+(?:-C\s+\S+\s+)?(?:worktree\s+(?:add|remove)|checkout\s+-[bB]|switch\s+-[cC]|pull|merge|rebase"
    r"|reset\s+--hard|branch\s+-[dD]|stash\s+(?:drop|pop|clear))\b"
    r"|\bclaude\s+plugin\s+(?:install|update|uninstall|marketplace\s+(?:add|update|remove))\b"
)
# Writes that are part of showing a plan, not building: plan files and scratch.
PLAN_PATHS = re.compile(r"/\.claude/plans/|/scratchpad/|^/(private/)?tmp/")
# Tools that put a plan or a question in front of the user.
PLAN_GATES = {"ExitPlanMode", "AskUserQuestion"}
# A reply that pushes back on acting too early.
CAUGHT = re.compile(
    r"\b(plan|i asked|asked (you )?how|instead of|stop|wait|hold on|"
    r"don'?t (start|build|do|create|implement))\b",
    re.IGNORECASE,
)
# Merging the base into a feature branch instead of rebasing onto it:
# `git merge [origin/]main` or `git pull <remote> main` without --rebase or
# --ff-only. A bare `git pull` is left out: on a feature branch it usually
# pulls the branch's own remote copy, not the base.
BASE_NAMES = r"(?:main|master|develop|trunk)"
BASE_MERGE = re.compile(
    r"\bgit\s+(?:-C\s+\S+\s+)?(?:"
    r"merge\s+(?:--no-ff\s+|--no-edit\s+|--ff\s+)*(?:[\w-]+/)?" + BASE_NAMES + r"\b"
    r"|pull\s+(?![^\n;&|]*(?:--rebase|--ff-only|(?<!\S)-r\b))(?:[^\n;&|]*\s)?[\w-]+\s+" + BASE_NAMES + r"\b)"
)
# The command switched to the base first, so the merge updates the base itself.
SWITCH_TO_BASE = re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?(?:switch|checkout)\s+" + BASE_NAMES + r"\b")
# Marking a PR ready or approving one: the steps the pr-quiz gate guards.
QUIZ_GATED = re.compile(r"\bgh\s+pr\s+(?:ready|review)\b")
PR_URL = re.compile(r"github\.com/([^/\s]+/[^/\s]+)/pull/(\d+)")
GH_VALUE_FLAGS = {"-R", "--repo", "-b", "--body", "-F", "--body-file"}
# Session branch names that are not feature branches ("HEAD" is detached).
NOT_FEATURE = {"", "HEAD", "main", "master", "develop", "trunk"}


def base_merge(cmd, branch):
    """Return the matched command when it merges the base into a feature branch, else None."""
    if (branch or "") in NOT_FEATURE:
        return None
    m = BASE_MERGE.search(cmd or "")
    if not m or SWITCH_TO_BASE.search(cmd[: m.start()]):
        return None
    return m.group(0)


def quiz_gated(cmd):
    """Return [{action, repo, pr}] for each `gh pr ready` / `gh pr review --approve` in a command.

    repo is None when the command does not name one; pr is None when the PR is
    picked by branch or by the current checkout.
    """
    found = []
    for part in re.split(r"&&|\|\||;|\n", cmd or ""):
        if not QUIZ_GATED.search(part):
            continue
        try:
            tokens = shlex.split(part)
        except ValueError:
            tokens = part.split()
        for i in range(len(tokens) - 2):
            if tokens[i] == "gh" and tokens[i + 1] == "pr" and tokens[i + 2] in ("ready", "review"):
                break
        else:
            continue
        action, rest = tokens[i + 2], tokens[i + 3 :]
        if action == "ready" and "--undo" in rest:
            continue
        if action == "review" and not ({"--approve", "-a"} & set(rest)):
            continue
        repo = pr = None
        j = 0
        while j < len(rest):
            t = rest[j]
            if t in ("-R", "--repo") and j + 1 < len(rest):
                repo = rest[j + 1]
            if t in GH_VALUE_FLAGS:
                j += 2
                continue
            if t.startswith("--repo="):
                repo = t.split("=", 1)[1]
            elif not t.startswith("-") and pr is None:
                m = PR_URL.search(t)
                if m:
                    repo, pr = m.group(1), int(m.group(2))
                elif t.isdigit():
                    pr = int(t)
            j += 1
        found.append(dict(action="approve" if action == "review" else "ready", repo=repo, pr=pr))
    return found


def read_quiz_log(retro_dir):
    """Return the pr-quiz log entries (quiz.jsonl), skipping broken lines."""
    path = os.path.join(os.path.expanduser(retro_dir), "quiz.jsonl")
    entries = []
    if not os.path.isfile(path):
        return entries
    with open(path, errors="replace") as fh:
        for line in fh:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if isinstance(o, dict) and parse_ts(str(o.get("ts", ""))):
                entries.append(o)
    return entries


QUIZ_CATEGORIES = ("behaviour", "scope-risk", "decisions", "verification")


def quiz_stats(entries, gated, cutoff) -> "dict[str, Any]":
    """Window stats from the pr-quiz log, plus ready/approve actions with no quiz pass before them.

    gated: [{ts, action, repo, pr, title}] from the transcripts.
    """
    win = [e for e in entries if (parse_ts(str(e.get("ts"))) or cutoff) >= cutoff]
    results = Counter(e.get("result") for e in win)
    graded = results["pass"] + results["fail"]
    secs = [
        e["answer_seconds"]
        for e in win
        if isinstance(e.get("answer_seconds"), (int, float)) and not isinstance(e.get("answer_seconds"), bool)
    ]
    missed = Counter(c for e in win for c in (e.get("missed") or []) if isinstance(c, str))
    # A fail that names no missed category, or names one that does not exist,
    # means the quiz skill logged a broken round.
    broken = [
        e
        for e in win
        if e.get("result") == "fail"
        and (not e.get("missed") or any(c not in QUIZ_CATEGORIES for c in e.get("missed") or []))
    ]
    hard_skips = [
        dict(
            ts=e.get("ts"),
            repo=e.get("repo"),
            pr=e.get("pr"),
            kind=e.get("kind"),
            reason=e.get("reason")
            or ("(no reason, allow_skip_in_hard=true)" if e.get("allow_skip_in_hard") is True else "(no reason)"),
        )
        for e in win
        if e.get("result") == "skip" and e.get("mode") == "hard"
    ]
    # A soft-mode skip should carry the user's one-line reason. "none given"
    # means they declined; an empty reason is an older entry or a skipped ask.
    soft_skips_no_reason = [
        dict(
            ts=e.get("ts"),
            repo=e.get("repo"),
            pr=e.get("pr"),
            kind=e.get("kind"),
            reason=(e.get("reason") or "").strip() or "(no reason)",
        )
        for e in win
        if e.get("result") == "skip"
        and e.get("mode") == "soft"
        and (e.get("reason") or "").strip().lower() in ("", "none given")
    ]

    def passed_before(g):
        t = parse_ts(g["ts"])
        for e in entries:
            if e.get("result") != "pass" or str(e.get("pr")) != str(g["pr"]):
                continue
            if g["repo"] and str(e.get("repo", "")).lower() != g["repo"].lower():
                continue
            et = parse_ts(str(e.get("ts")))
            if t is None or (et is not None and et <= t):
                return True
        return False

    keyed = [g for g in gated if g["pr"] is not None]
    no_pass = [g for g in keyed if not passed_before(g)]
    return dict(
        logged=len(win),
        passes=results["pass"],
        fails=results["fail"],
        skips=results["skip"],
        pass_rate_pct=pct(results["pass"], graded),
        skip_pct=pct(results["skip"], len(win)),
        by_kind=dict(Counter(e.get("kind") or "author" for e in win)),
        by_mode=dict(Counter(e.get("mode") for e in win)),
        answer_seconds=dict(
            mean=round(statistics.mean(secs), 1) if secs else None, median=statistics.median(secs) if secs else None
        ),
        missed=dict(missed.most_common()),
        most_missed=missed.most_common(1)[0][0] if missed else None,
        too_easy=graded >= 10 and results["fail"] == 0,
        broken_entries=len(broken),
        hard_skips=hard_skips,
        soft_skips_no_reason=soft_skips_no_reason,
        gated_actions=dict(
            count=len(gated),
            with_pr=len(keyed),
            without_quiz_pass=len(no_pass),
            no_pr_named=len(gated) - len(keyed),
            examples=[
                dict(
                    ts=g["ts"],
                    action=g["action"],
                    repo=g["repo"],
                    pr=g["pr"],
                    title=g["title"],
                    matched_by="repo+pr" if g["repo"] else "pr",
                )
                for g in no_pass[:15]
            ],
        ),
    )


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text") or "" for c in content if isinstance(c, dict) and c.get("type") == "text")
    return ""


def clip(s, n):
    return s if len(s) <= n else s[:n] + f" …[+{len(s) - n} chars]"


def parse_ts(ts):
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


def words(s):
    return len(s.split())


def outward(tool):
    """Return (tier, label) for a tool call that acts outside the machine, else None."""
    name = tool.get("name", "")
    inp = tool.get("input") or {}
    if name == "Bash":
        cmd = str(inp.get("command", ""))
        m = OUTWARD_HIGH_BASH.search(cmd)
        if m:
            return "high", f"Bash:{m.group(0)[:40]}"
        m = OUTWARD_LOW_BASH.search(cmd)
        return ("low", f"Bash:{m.group(0)[:40]}") if m else None
    if name in OUTWARD_LOW_TOOLS:
        return None if inp.get("action") in ("read", "list", "quickstart", "open") else ("low", name)
    return ("high", name) if OUTWARD_MCP.match(name) else None


def build(tool):
    """Return a label for a tool call that changes files or branches, else None."""
    name = tool.get("name", "")
    inp = tool.get("input") or {}
    if name in BUILD_TOOLS:
        path = str(inp.get("file_path") or inp.get("notebook_path") or "")
        return None if PLAN_PATHS.search(path) else name
    if name == "Bash":
        m = BUILD_BASH.search(str(inp.get("command", "")))
        return f"Bash:{m.group(0)}" if m else None
    return None


def command_text(raw):
    """Render a slash-command message as the user typed it: "/name args"."""
    m = COMMAND_NAME.search(raw)
    if not m:
        return None
    a = COMMAND_ARGS.search(raw)
    args = a.group(1).strip() if a else ""
    return (m.group(1).strip() + " " + args).strip()


def scan(path, cutoff, tz):
    s: dict = dict(
        project=os.path.basename(os.path.dirname(path)),
        session=os.path.basename(path)[:-6],
        title=None,
        start=None,
        end=None,
        human=[],
        decisions=[],
        denials=[],
        interrupts=0,
        compactions=0,
        prs=set(),
        skills=set(),
        assistant_turns=0,
        tool_calls=0,
        base_merges=[],
        quiz_gated=[],
    )
    pending_auq = {}
    last_assistant_ts = None
    last_assistant_words = 0
    last_assistant_asked = False  # Claude's last text ended by asking about an outward step
    current = None  # last in-window human message, collects outward actions after it

    with open(path, errors="replace") as fh:
        for line in fh:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if not isinstance(o, dict):
                continue
            t = o.get("type")
            ts = o.get("timestamp")
            dt = parse_ts(ts) if ts else None
            if dt:
                s["start"] = s["start"] or ts
                s["end"] = ts
            if t == "ai-title":
                s["title"] = o.get("aiTitle") or o.get("title") or s["title"]
            elif t == "pr-link":
                s["prs"].add(o.get("prUrl") or o.get("url") or "")
            elif t == "system" and o.get("subtype") == "compact_boundary":
                if dt and dt >= cutoff:
                    s["compactions"] += 1
            elif t == "assistant":
                s["assistant_turns"] += 1
                msg = o.get("message")
                content = (msg.get("content") if isinstance(msg, dict) else None) or []
                if not isinstance(content, list):
                    content = []
                txt = text_of(content)
                if txt.strip():
                    last_assistant_ts = dt
                    last_assistant_words = words(txt)
                    tail = txt.strip()[-400:]
                    last_assistant_asked = "?" in tail and bool(EXPLICIT.search(tail))
                for c in content:
                    if not (isinstance(c, dict) and c.get("type") == "tool_use"):
                        continue
                    s["tool_calls"] += 1
                    if c.get("name") == "Bash" and dt and dt >= cutoff:
                        bm = base_merge(str((c.get("input") or {}).get("command", "")), o.get("gitBranch"))
                        if bm:
                            s["base_merges"].append(dict(ts=ts, branch=o.get("gitBranch"), cmd=bm[:80]))
                        for g in quiz_gated(str((c.get("input") or {}).get("command", ""))):
                            s["quiz_gated"].append(dict(ts=ts, **g))
                    if c.get("name") == "Skill":
                        s["skills"].add(str((c.get("input") or {}).get("skill")))
                    if c.get("name") == "AskUserQuestion":
                        qs = (c.get("input") or {}).get("questions") or []
                        pending_auq[c.get("id")] = {
                            q.get("question"): [
                                opt.get("label") for opt in q.get("options") or [] if isinstance(opt, dict)
                            ]
                            for q in qs
                            if isinstance(q, dict)
                        }
                    ow = outward(c)
                    if ow and current is not None:
                        current["outward_" + ow[0]].append(ow[1])
                    # How-question: log what Claude built or sent before it
                    # showed a plan (ExitPlanMode) or asked (AskUserQuestion).
                    if current is not None and current.get("how_q") and not current["gated"]:
                        if c.get("name") in PLAN_GATES:
                            current["gated"] = True
                            current["asked_first"] = not current["acted_before_plan"]
                        else:
                            act = build(c) or (ow and ow[1])
                            if act:
                                current["acted_before_plan"].append(act)
            # A message typed while Claude was still working is stored as a
            # queued_command attachment, not as a user entry.
            queued = False
            if t == "attachment":
                att = o.get("attachment")
                if not (isinstance(att, dict) and att.get("type") == "queued_command"):
                    continue
                queued, meta = True, att.get("isMeta")
                origin, content = att.get("origin"), att.get("prompt")
            elif t == "user":
                meta = o.get("isMeta")
                origin = o.get("origin")
                msg = o.get("message")
                content = msg.get("content") if isinstance(msg, dict) else None
            else:
                continue

            in_window = dt is not None and dt >= cutoff
            local = dt.astimezone(tz) if dt is not None else None
            kind = origin.get("kind") if isinstance(origin, dict) else origin

            if kind == "human" and not meta:
                raw = text_of(content)
                cmd = command_text(raw)
                if cmd:
                    s["skills"].add("cmd:" + cmd.split()[0])
                pastes = PASTE.findall(raw)
                own = PASTE.sub(lambda mm: f"[PASTE {len(mm.group(1))} chars]", cmd or raw)
                own = TAG_NOISE.sub("", own).strip()
                if in_window and own and dt is not None and local is not None:
                    reply_s = (dt - last_assistant_ts).total_seconds() if last_assistant_ts else None
                    current = dict(
                        ts=ts,
                        hour=local.hour,
                        weekday=local.strftime("%a"),
                        text=clip(own, 1500),
                        words=words(own),
                        paste_chars=sum(len(p) for p in pastes),
                        reply_s=round(reply_s) if reply_s is not None else None,
                        prev_words=last_assistant_words,
                        answered_ask=last_assistant_asked,
                        outward_high=[],
                        outward_low=[],
                    )
                    if queued:
                        current["queued"] = True
                    kind = "how" if HOW_Q.search(own) else "next" if NEXT_Q.search(own) else None
                    if kind:
                        current.update(
                            how_q=True,
                            q_kind=kind,
                            go_ahead=bool(GO_AHEAD.search(own)),
                            acted_before_plan=[],
                            asked_first=False,
                            gated=False,
                        )
                    s["human"].append(current)
                else:
                    current = None
                continue

            if queued or not (in_window and isinstance(content, list)):
                continue
            for c in content:
                if not isinstance(c, dict):
                    continue
                if c.get("type") == "text" and "[Request interrupted by user" in (c.get("text") or ""):
                    s["interrupts"] += 1
                if c.get("type") != "tool_result":
                    continue
                body = c.get("content")
                body = body if isinstance(body, str) else text_of(body)
                tur = o.get("toolUseResult")
                auq = pending_auq.get(c.get("tool_use_id"))
                if auq is not None and isinstance(tur, dict) and isinstance(tur.get("answers"), dict):
                    for q, a in tur["answers"].items():
                        labels = auq.get(q) or []
                        rec = next((lb for lb in labels if lb and "recommended" in lb.lower()), None)
                        s["decisions"].append(
                            dict(
                                ts=ts,
                                question=clip(q or "", 200),
                                answer=clip(str(a), 300),
                                took_recommended=bool(rec and str(a).strip() == rec.strip()),
                                had_recommended=bool(rec),
                            )
                        )
                elif "doesn't want to proceed" in body or "Permission for this action was denied" in body:
                    by = "classifier" if "Permission for this action was denied" in body else "user"
                    rm = re.search(r"Reason: (.*?)(?:\. If you have|$)", body, re.DOTALL)
                    um = re.search(r"the user said:\s*(.*)", body, re.DOTALL | re.IGNORECASE)
                    s["denials"].append(
                        dict(
                            ts=ts,
                            by=by,
                            reason=clip(rm.group(1).strip(), 200) if rm else None,
                            user_said=clip(um.group(1).strip(), 600) if um else None,
                        )
                    )

    if not s["human"]:
        return None
    # A queued message can also be logged as a plain user entry. Keep one.
    plain = {m["text"] for m in s["human"] if not m.get("queued")}
    s["human"] = [m for m in s["human"] if not (m.get("queued") and m["text"] in plain)]
    for m in s["human"]:
        m.pop("gated", None)
    s["prs"] = sorted(p for p in s["prs"] if p)
    s["skills"] = sorted(s["skills"])
    return s


def pct(n, d):
    return round(100 * n / d, 1) if d else None


def quantile(xs, q):
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def build_stats(sessions, cutoff, args, quiz_log=None):
    msgs = [m for s in sessions for m in s["human"]]
    wc = [m["words"] for m in msgs]
    short = [m for m in msgs if m["words"] <= 3]
    replies = [m["reply_s"] for m in msgs if m["reply_s"] is not None and m["reply_s"] < 3600]
    # Read-speed check: a long Claude message answered with a short yes inside 30 s.
    skim = [
        m for m in msgs if m["prev_words"] >= 300 and m["reply_s"] is not None and m["reply_s"] < 30 and m["words"] <= 3
    ]
    # Consent check: a message that set off a high-impact outward action without
    # naming it, and without answering a question from Claude that named it.
    outward = [m for m in msgs if m["outward_high"]]
    implicit = [m for m in outward if not EXPLICIT.search(m["text"]) and not m["answered_ask"]]
    # How-question check: the user asked how to do something, and Claude built
    # or sent things before the user approved a plan. "caught" means the next
    # message pushed back; read it before scoring.
    how_q, acted = [], []
    for s in sessions:
        for i, m in enumerate(s["human"]):
            if not m.get("how_q"):
                continue
            how_q.append(m)
            if m["acted_before_plan"] and not m["go_ahead"]:
                nxt = s["human"][i + 1]["text"] if i + 1 < len(s["human"]) else ""
                acted.append((s, m, nxt))
    decisions = [d for s in sessions for d in s["decisions"]]
    with_rec = [d for d in decisions if d["had_recommended"]]
    denials = [d for s in sessions for d in s["denials"]]
    hours = Counter(m["hour"] for m in msgs)
    late = sum(v for h, v in hours.items() if h < 6)
    long_sessions = [s for s in sessions if len(s["human"]) >= 80 or s["compactions"] >= 3]
    multi_day = [s for s in sessions if s["start"] and s["end"] and s["start"][:10] != s["end"][:10]]
    goal_first = [s for s in sessions if s["human"] and s["human"][0]["words"] >= 25]

    return dict(
        window=dict(since=cutoff.isoformat(), until=datetime.now(timezone.utc).isoformat(), days=args.days, tz=args.tz),
        sessions=len(sessions),
        projects=Counter(s["project"] for s in sessions).most_common(),
        messages=len(msgs),
        words=dict(median=statistics.median(wc) if wc else None, p90=quantile(wc, 0.9)),
        short_messages=dict(
            count=len(short),
            pct=pct(len(short), len(msgs)),
            top=Counter(m["text"].lower().strip(" .!") for m in short).most_common(15),
        ),
        top_openers=Counter(" ".join(m["text"].lower().split()[:3]) for m in msgs).most_common(15),
        reply_seconds=dict(median=statistics.median(replies) if replies else None, p10=quantile(replies, 0.1)),
        skim_approvals=dict(
            count=len(skim),
            examples=[
                dict(ts=m["ts"], text=m["text"][:80], prev_words=m["prev_words"], reply_s=m["reply_s"])
                for m in skim[:10]
            ],
        ),
        outward=dict(
            messages_followed_by_high_impact=len(outward),
            implicit_consent=len(implicit),
            implicit_pct=pct(len(implicit), len(outward)),
            low_impact_messages=sum(1 for m in msgs if m["outward_low"]),
            examples=[dict(ts=m["ts"], text=m["text"][:80], actions=m["outward_high"][:4]) for m in implicit[:15]],
        ),
        how_questions=dict(
            count=len(how_q),
            acted_before_plan=len(acted),
            by_kind=dict(Counter(m.get("q_kind", "how") for m in how_q)),
            acted_pct=pct(len(acted), len(how_q)),
            asked_first=sum(1 for m in how_q if m["asked_first"]),
            go_ahead_in_same_message=sum(1 for m in how_q if m["go_ahead"]),
            caught_next_message=sum(1 for _, _, nxt in acted if CAUGHT.search(nxt)),
            examples=[
                dict(
                    ts=m["ts"],
                    title=s["title"],
                    kind=m.get("q_kind", "how"),
                    text=m["text"][:120],
                    actions=Counter(m["acted_before_plan"]).most_common(5),
                    next_text=nxt[:120],
                    caught=bool(CAUGHT.search(nxt)),
                )
                for s, m, nxt in acted[:15]
            ],
        ),
        decisions=dict(
            count=len(decisions),
            with_recommended=len(with_rec),
            took_recommended_pct=pct(sum(d["took_recommended"] for d in with_rec), len(with_rec)),
        ),
        denials=dict(
            user=sum(d["by"] == "user" for d in denials), classifier=sum(d["by"] == "classifier" for d in denials)
        ),
        interrupts=sum(s["interrupts"] for s in sessions),
        compactions=sum(s["compactions"] for s in sessions),
        long_sessions=[
            dict(
                session=s["session"],
                project=s["project"],
                title=s["title"],
                messages=len(s["human"]),
                compactions=s["compactions"],
            )
            for s in long_sessions
        ],
        multi_day_sessions=len(multi_day),
        goal_first_pct=pct(len(goal_first), len(sessions)),
        hours=dict(sorted(hours.items())),
        late_night_pct=pct(late, len(msgs)),
        prs_linked=sum(len(s["prs"]) for s in sessions),
        base_merges=dict(
            count=sum(len(s["base_merges"]) for s in sessions),
            sessions=sum(1 for s in sessions if s["base_merges"]),
            examples=[dict(title=s["title"], **b) for s in sessions for b in s["base_merges"]][:15],
        ),
        skills_used=Counter(k for s in sessions for k in s["skills"]).most_common(25),
        quiz=quiz_stats(
            quiz_log or [], [dict(title=s["title"], **g) for s in sessions for g in s["quiz_gated"]], cutoff
        ),
    )


def build_clusters(sessions, threshold=0.5, max_groups=40, examples=5):
    """Groups of similar typed messages that span 2 or more sessions, most sessions first.

    Messages with fewer than 3 distinct words ("yes", "ok, push") are left out: they say
    little on their own and stats.json already counts the short ones.
    """
    msgs = [(s, m) for s in sessions for m in s["human"] if len(set(bm25.tokenize(m["text"]))) >= 3]
    texts = [m["text"] for _, m in msgs]
    vectors = bm25.tfidf(texts)
    groups = []
    for idx in bm25.cluster(texts, threshold=threshold):
        sids = {msgs[i][0]["session"] for i in idx}
        if len(sids) < 2:
            continue
        weight = Counter()
        for i in idx:
            weight.update(vectors[i])
        groups.append(
            dict(
                messages=len(idx),
                sessions=len(sids),
                words=[t for t, _ in weight.most_common(5)],
                examples=[
                    dict(title=msgs[i][0].get("title"), ts=msgs[i][1]["ts"], text=clip(msgs[i][1]["text"], 160))
                    for i in idx[:examples]
                ],
            )
        )
    groups.sort(key=lambda g: (-g["sessions"], -g["messages"]))
    return dict(threshold=threshold, messages=len(msgs), groups=groups[:max_groups], groups_total=len(groups))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=10)
    ap.add_argument("--since", help="ISO date; overrides --days")
    ap.add_argument("--out-dir", default=".")
    ap.add_argument("--projects-root", default="~/.claude/projects")
    ap.add_argument(
        "--exclude",
        default=r"^-private-tmp|^-tmp",
        help="regex on the project folder name to skip (default: temp dirs)",
    )
    ap.add_argument("--project", help="regex on the project folder name to keep")
    ap.add_argument("--tz", default=os.environ.get("TZ") or "UTC", help="IANA zone for hour-of-day stats")
    ap.add_argument(
        "--retro-dir",
        default=os.environ.get("SESSION_RETRO_DIR") or "~/.claude/retros",
        help="where quiz.jsonl (the pr-quiz log) lives",
    )
    ap.add_argument(
        "--cluster", action="store_true", help="also write clusters.json (similar messages across sessions)"
    )
    ap.add_argument(
        "--cluster-threshold", type=float, default=0.5, help="cosine similarity a message needs to join a group"
    )
    args = ap.parse_args()

    if args.since:
        cutoff = parse_ts(args.since if "T" in args.since else args.since + "T00:00:00+00:00")
        if cutoff is None:
            sys.exit(f"bad --since: {args.since}")
        if cutoff.tzinfo is None:
            cutoff = cutoff.replace(tzinfo=timezone.utc)
    else:
        cutoff = datetime.now(timezone.utc) - timedelta(days=args.days)
    tz = timezone.utc
    if ZoneInfo and args.tz != "UTC":
        try:
            tz = ZoneInfo(args.tz)
        except (KeyError, ValueError, OSError):  # ZoneInfoNotFoundError is a KeyError
            print(f"unknown --tz {args.tz}; using UTC", file=sys.stderr)

    root = os.path.expanduser(args.projects_root)
    exclude = re.compile(args.exclude) if args.exclude else None
    keep = re.compile(args.project) if args.project else None
    sessions = []
    for path in sorted(glob.glob(os.path.join(root, "*", "*.jsonl"))):
        proj = os.path.basename(os.path.dirname(path))
        if (exclude and exclude.search(proj)) or (keep and not keep.search(proj)):
            continue
        if datetime.fromtimestamp(os.path.getmtime(path), timezone.utc) < cutoff:
            continue
        s = scan(path, cutoff, tz)
        if s:
            sessions.append(s)
    sessions.sort(key=lambda s: s["start"] or "")

    os.makedirs(args.out_dir, exist_ok=True)
    with open(os.path.join(args.out_dir, "corpus.jsonl"), "w") as fh:
        for s in sessions:
            fh.write(json.dumps(s) + "\n")
    stats = build_stats(sessions, cutoff, args, read_quiz_log(args.retro_dir))
    with open(os.path.join(args.out_dir, "stats.json"), "w") as fh:
        json.dump(stats, fh, indent=1)
    written = "corpus.jsonl, stats.json"
    if args.cluster:
        clusters = build_clusters(sessions, threshold=args.cluster_threshold)
        with open(os.path.join(args.out_dir, "clusters.json"), "w") as fh:
            json.dump(clusters, fh, indent=1)
        written += f", clusters.json ({clusters['groups_total']} groups across sessions)"
    print(
        f"{stats['sessions']} sessions, {stats['messages']} messages since {cutoff:%Y-%m-%d} "
        f"-> {args.out_dir}/{written}"
    )


if __name__ == "__main__":
    main()
