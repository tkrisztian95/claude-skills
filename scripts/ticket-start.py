#!/usr/bin/env python3
"""PostToolUse hook: move a ticket out of the backlog once work on it starts.

The failure it prevents: a ticket is created in a session, work on it starts in
that same session (a branch, a worktree, a commit, a PR), and the ticket stays
in Backlog / Todo / Triage until someone notices. Trackers that move a ticket
on PR open only do so when the repo is connected to them; until then, or
without one, the ticket looks untouched while it is being built.

What it watches (any tracker, any MCP server name):

  ticket created   an MCP tool whose name says issue/ticket/work item and
                   create/save/new/add, called without an id (Linear save_issue,
                   Atlassian createJiraIssue, GitHub create_issue, ...), or a CLI:
                   `acli jira workitem create`, `jira issue create`,
                   `gh issue create`, `glab issue create`, `linear issue create`.
                   The key (ABC-123, or owner/repo#N for GitHub) and state are
                   read from the tool's response.
  ticket moved     an update/save/transition tool call on that key with a state,
                   status or transition, or `acli jira workitem transition`,
                   `jira issue move`, `linear issue update|start`.
  work started     `git checkout -b`, `git switch -c`, `git worktree add`,
                   `git commit`, `gh pr create`, `glab mr create`, the
                   EnterWorktree tool, or an MCP create_pull_request.

When work starts and a ticket created in this session is still unstarted, it
adds context telling Claude to read the ticket's live state and, if it is still
unstarted, move it to the started state without asking and say so in one line.
Each ticket is nudged once. The work event must name the key (branch, commit
message, PR title, worktree name), or there must be exactly one unstarted
ticket and the event names no other key; then the hint asks Claude to judge.

State: one JSON file per session in $TICKET_START_DIR (default
~/.claude/ticket-start), pruned after 14 days. consent-gate.py reads it to let
the nudged start move through (see start_move_allowed).

Off with TKRISZTIAN95_TICKET_START=0. Never blocks: any error prints one line to
stderr and exits 1, which Claude Code shows as a non-blocking hook error.
"""

import json
import os
import re
import sys
import tempfile
import time

ENV_VAR = "TKRISZTIAN95_TICKET_START"
KEEP_SECONDS = 14 * 86400

KEY_RE = re.compile(r"\b([A-Z][A-Z0-9]{1,9})-([1-9][0-9]{0,6})\b")
# Ticket-shaped words that are standards, hashes or CVEs, not tickets.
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
# Any ticket-shaped word, any case: branch names are often lower case (feat/abc-12-x). Used only to
# tell "this work names some other ticket", so a false hit just skips the conditional hint.
ANY_KEY_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z][A-Za-z0-9]{1,9}-[1-9][0-9]{0,6}(?![0-9])")
GH_ISSUE_URL_RE = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)")
# Jira /browse/KEY, Linear /issue/KEY/, YouTrack /issue/KEY, and similar.
TRACKER_URL_RE = re.compile(r"https?://\S+?/(?:browse|issues?|tickets?)/([A-Z][A-Z0-9]{1,9}-[1-9][0-9]{0,6})\b")

# State names that mean "not started yet", across trackers (Linear state types included).
UNSTARTED_RE = re.compile(
    r"^\s*(backlog|triage|to ?-?do|open|new|unstarted|icebox|ready|planned|up next|not started|"
    r"selected for development|requested|proposed)\s*$",
    re.I,
)
# State names a start move must never set: finishing or dropping a ticket is not "starting" it.
FINISHED_RE = re.compile(
    r"\b(done|closed?|complete[d]?|resolved|cancell?ed|canceled|won'?t|duplicate|"
    r"released|shipped|archived?)\b",
    re.I,
)

ID_FIELDS = (
    "id",
    "issueId",
    "issue_id",
    "issueIdOrKey",
    "issueKey",
    "issue_key",
    "key",
    "identifier",
    "issue_number",
    "issueNumber",
)
STATE_FIELDS = (
    "state",
    "status",
    "stateId",
    "statusId",
    "state_id",
    "status_id",
    "transition",
    "transitionId",
    "transition_id",
    "stateName",
    "statusName",
)
# Fields a start move may carry besides the id and the state: who owns it, and where the tracker lives.
START_MOVE_FIELDS = (
    set(ID_FIELDS)
    | set(STATE_FIELDS)
    | {
        "assignee",
        "assigneeId",
        "assignee_id",
        "assignees",
        "cloudId",
        "cloud_id",
        "owner",
        "repo",
        "team",
        "teamId",
        "workspace",
        "site",
    }
)

ISSUE_WORDS = ("issue", "ticket", "workitem", "story", "bug")
CREATE_WORDS = ("create", "save", "new", "add", "file", "open")
MOVE_WORDS = ("update", "save", "edit", "transition", "move", "set", "start")

HEREDOC_RE = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1[^\n]*\n.*?\n[ \t]*\2[ \t]*(?=\n|$)", re.S)
QUOTED_RE = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
HELD_RE = re.compile(r"\x00(\d+)\x00")
SEGMENT_RE = re.compile(r"&&|\|\||;|\||\n")
_ENV = r"^(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*"
_GIT = _ENV + r"git(?:\s+-C\s+\S+|\s+-c\s+\S+)*\s+"
WORK_PATTERNS = (
    ("branch", re.compile(_GIT + r"(?:checkout\s+-[bB]|switch\s+-[cC]|switch\s+--create)\s+(\S+)")),
    ("worktree", re.compile(_GIT + r"worktree\s+add\b(.*)$")),
    ("commit", re.compile(_GIT + r"commit\b")),
    ("PR", re.compile(_ENV + r"(?:gh\s+pr\s+create|glab\s+mr\s+create)\b")),
)
CLI_CREATE_RE = re.compile(
    _ENV + r"(?:acli\s+jira\s+workitem\s+create|jira\s+issue\s+create|"
    r"gh\s+issue\s+create|glab\s+issue\s+create|linear\s+issue\s+create)\b"
)
CLI_MOVE_RE = re.compile(
    _ENV + r"(?:acli\s+jira\s+workitem\s+transition|jira\s+issue\s+move|"
    r"linear\s+issue\s+(?:update|start))\b"
)
NOOP_FLAG_RE = re.compile(r"(?:^|\s)(?:--help|-h|--dry-run)(?=$|\s)")


# --- state ----------------------------------------------------------------------


def state_dir():
    return os.path.expanduser(os.environ.get("TICKET_START_DIR") or "~/.claude/ticket-start")


def state_path(session_id):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", session_id or "")
    return os.path.join(state_dir(), safe + ".json") if safe else None


def load_state(session_id):
    path = state_path(session_id)
    if not path:
        return {"tickets": {}}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) and isinstance(data.get("tickets"), dict) else {"tickets": {}}
    except FileNotFoundError:
        return {"tickets": {}}


def save_state(session_id, data):
    path = state_path(session_id)
    if not path:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)
    prune(os.path.dirname(path))


def prune(folder):
    cutoff = time.time() - KEEP_SECONDS
    for name in os.listdir(folder):
        p = os.path.join(folder, name)
        try:
            if name.endswith(".json") and os.path.getmtime(p) < cutoff:
                os.remove(p)
        except OSError:
            pass


# --- parsing --------------------------------------------------------------------


def norm(name):
    return re.sub(r"[^a-z]", "", name.lower())


def mcp_tool(tool_name):
    """The tool part of mcp__<server>__<tool>, or None."""
    if not tool_name.startswith("mcp__") or "__" not in tool_name[5:]:
        return None
    return tool_name.rsplit("__", 1)[1]


def is_issue_tool(tool):
    t = norm(tool)
    return any(w in t for w in ISSUE_WORDS) and "pullrequest" not in t and "comment" not in t


def ticket_keys(text):
    return [f"{p}-{n}" for p, n in KEY_RE.findall(text or "") if p not in NOT_TICKETS]


def input_id(tool_input):
    for f in ID_FIELDS:
        v = (tool_input or {}).get(f)
        if isinstance(v, (str, int)) and str(v).strip():
            return str(v).strip()
    return None


def state_value(tool_input):
    for f in STATE_FIELDS:
        v = (tool_input or {}).get(f)
        if isinstance(v, dict):
            v = v.get("name") or v.get("id")
        if isinstance(v, (str, int)) and str(v).strip():
            return str(v).strip()
    return None


def response_objects(resp):
    """Parsed JSON objects in a tool response (MCP text blocks hold JSON as text), plus the raw text."""
    objs, texts = [], []

    def add(x):
        if isinstance(x, str):
            texts.append(x)
            try:
                objs.append(json.loads(x))
            except ValueError:
                pass
        elif isinstance(x, list):
            for b in x:
                add(b.get("text", "") if isinstance(b, dict) and b.get("type") == "text" else b)
        elif isinstance(x, dict):
            if "stdout" in x:
                add(x.get("stdout") or "")
            elif "content" in x and len(x) <= 3:
                add(x["content"])
            else:
                objs.append(x)
                texts.append(json.dumps(x))

    add(resp)
    return objs, "\n".join(texts)


def find_field(obj, names, depth=0):
    """First value under any of `names`, searching dicts and lists breadth-first-ish."""
    if depth > 4:
        return None
    if isinstance(obj, dict):
        for n in names:
            if n in obj and obj[n] not in (None, "", [], {}):
                return obj[n]
        for v in obj.values():
            hit = find_field(v, names, depth + 1)
            if hit is not None:
                return hit
    elif isinstance(obj, list):
        for v in obj[:5]:
            hit = find_field(v, names, depth + 1)
            if hit is not None:
                return hit
    return None


def created_ticket(objs, text):
    """(key, state or None) of the ticket a create call made, or (None, None)."""
    key = None
    for o in objs:
        v = find_field(o, ("identifier", "key", "issueKey", "id"))
        if isinstance(v, str) and KEY_RE.fullmatch(v.strip()) and ticket_keys(v):
            key = ticket_keys(v)[0]
            break
    if not key:
        # A tracker URL names the ticket reliably; free text (a description) may name other tickets.
        url = TRACKER_URL_RE.search(text)
        gh = GH_ISSUE_URL_RE.search(text)
        keys = ticket_keys(text)
        if url and ticket_keys(url.group(1)):
            key = ticket_keys(url.group(1))[0]
        elif gh:
            key = f"{gh.group(1)}#{gh.group(2)}"
        elif keys:
            key = keys[0]
    if not key:
        return None, None
    state = None
    for o in objs:
        v = find_field(o, ("status", "state", "statusType", "statusCategory"))
        if isinstance(v, dict):
            v = v.get("name") or v.get("type")
        if isinstance(v, str):
            state = v
            break
    return key, state


def command_segments(cmd):
    """[(masked, full)] per command segment; heredoc bodies dropped, quoted strings masked in `masked`."""
    cmd = HEREDOC_RE.sub("<<heredoc", cmd or "")
    held = []

    def hold(m):
        held.append(m.group(0))
        return f"\x00{len(held) - 1}\x00"

    masked = QUOTED_RE.sub(hold, cmd)
    out = []
    for seg in SEGMENT_RE.split(masked):
        seg = seg.strip().lstrip("({ ").strip()
        if seg:
            out.append((seg, HELD_RE.sub(lambda m: held[int(m.group(1))], seg)))
    return out


def is_unstarted(state):
    return state is None or bool(UNSTARTED_RE.match(str(state)))


def key_in(key, text):
    """Does `text` (branch name, commit message, PR title, worktree name) name this ticket?"""
    if not text:
        return False
    if "#" in key:
        n = key.rsplit("#", 1)[1]
        return bool(re.search(rf"(?:#{n}(?!\d)|(?:^|[\s/'\"=]){n}-|issues?[-_/]?{n}(?!\d))", text, re.I))
    return bool(re.search(rf"(?<![A-Za-z0-9]){re.escape(key)}(?!\d)", text, re.I))


# --- events -----------------------------------------------------------------------


def events(payload):
    """[(kind, detail)] for one tool call. kinds: create (key, state), move (key, state), work (label, text)."""
    name = payload.get("tool_name") or ""
    tin = payload.get("tool_input") or {}
    resp = payload.get("tool_response")
    out = []
    if name == "Bash":
        if isinstance(resp, dict) and resp.get("interrupted"):
            return out
        for masked, full in command_segments(tin.get("command", "")):
            if NOOP_FLAG_RE.search(masked):
                continue
            if CLI_CREATE_RE.match(masked):
                objs, text = response_objects(resp)
                key, state = created_ticket(objs, text)
                if key:
                    out.append(("create", (key, state)))
                continue
            if CLI_MOVE_RE.match(masked):
                for key in ticket_keys(full):
                    out.append(("move", (key, None)))
                continue
            for label, rx in WORK_PATTERNS:
                if rx.match(masked):
                    out.append(("work", (label, full)))
                    break
        return out
    if name == "EnterWorktree":
        return [("work", ("worktree", json.dumps(tin)))]
    tool = mcp_tool(name)
    if not tool:
        return out
    t = norm(tool)
    if "createpullrequest" in t:
        return [("work", ("PR", json.dumps(tin)))]
    if not is_issue_tool(tool) or t.startswith(("get", "list", "search", "read", "find", "fetch", "view", "query")):
        return out
    ident = input_id(tin)
    if ident is None and any(t.startswith(w) or w in t for w in CREATE_WORDS):
        objs, text = response_objects(resp)
        if isinstance(resp, dict) and resp.get("isError"):
            return out
        key, state = created_ticket(objs, text)
        if key:
            out.append(("create", (key, state or state_value(tin))))
    elif ident is not None and any(w in t for w in MOVE_WORDS) and (state_value(tin) or "transition" in t):
        keys = ticket_keys(ident)
        out.append(("move", (keys[0] if keys else ident, state_value(tin))))
    return out


def same_key(a, b):
    return a.lower() == b.lower()


def apply(payload, data):
    """Update `data` with this call's events; return the hint text, or ''."""
    tickets = data["tickets"]
    hints = []
    for kind, detail in events(payload):
        if kind == "create":
            key, state = detail
            if key in tickets:  # the same create seen again (a retry, a replayed call): keep what we know
                continue
            tickets[key] = {"state": state, "created": time.time(), "moved": not is_unstarted(state), "nudged": False}
        elif kind == "move":
            key, state = detail
            for k, t in tickets.items():
                if same_key(k, key) or k.endswith("#" + key.lstrip("#")):
                    t["moved"] = not (state and is_unstarted(state))
                    t["state"] = state or t.get("state")
        elif kind == "work":
            label, text = detail
            pending = {k: t for k, t in tickets.items() if not t["moved"] and not t["nudged"]}
            if not pending:
                continue
            named = [k for k in pending if key_in(k, text)]
            if named:
                for k in named:
                    pending[k]["nudged"] = True
                    hints.append(strong_hint(k, pending[k], label))
            elif len(pending) == 1 and not any(key_in(k, text) for k in tickets) and not ANY_KEY_RE.search(text):
                ((k, t),) = pending.items()
                t["nudged"] = True
                hints.append(weak_hint(k, t, label))
    return "\n".join(hints)


def state_words(t):
    return f"\u201c{t['state']}\u201d" if t.get("state") else "its default (not started) state"


DO_IT = (
    "Read its current state first. If it is still not started, move it to the tracker's started state "
    "(In Progress, or the closest equivalent; for a tracker with no states, such as a plain GitHub issue, "
    "assign it to the user), and assign it to the user if it has no assignee. Do not ask first: the user "
    "wants this done automatically. Then say it in one line in your reply, for example "
    '"Moved {key} to In Progress (work started)." Leave it as is if it has already moved, its project '
    "is read-only, or the user said to leave it."
)


def strong_hint(key, t, label):
    return (
        f"[ticket-start] Work on {key} just started ({label}), but {key} was created in this session in "
        f"{state_words(t)} and has not been moved since. " + DO_IT.format(key=key)
    )


def weak_hint(key, t, label):
    return (
        f"[ticket-start] Work just started ({label}). {key}, created in this session, is the only ticket "
        f"still in {state_words(t)}. If this work is for {key}: "
        + DO_IT.format(key=key)
        + " If this work is not for it, ignore this."
    )


# --- consent-gate hook-in ------------------------------------------------------------


def start_move_allowed(payload):
    """True when this PreToolUse call only moves a ticket this hook nudged (and has not seen moved) to a
    not-finished state, optionally assigning it. consent-gate.py lets exactly these calls through, so the
    automatic start move is not blocked for want of the user naming it."""
    tickets = load_state(payload.get("session_id") or "")["tickets"]
    nudged = [k for k, t in tickets.items() if t.get("nudged") and not t.get("moved")]
    if not nudged:
        return False
    name = payload.get("tool_name") or ""
    tin = payload.get("tool_input") or {}

    def is_nudged(k):
        return any(same_key(k, n) for n in nudged)

    if name == "Bash":
        segs = command_segments(tin.get("command", ""))
        if not segs:
            return False
        for masked, full in segs:
            m = re.match(
                _ENV + r"(acli\s+jira\s+workitem\s+(transition|assign)|jira\s+issue\s+(move|assign))\b", masked
            )
            if not m:
                return False
            keys = ticket_keys(full)
            if not keys or not all(is_nudged(k) for k in keys) or FINISHED_RE.search(full):
                return False
        return True
    tool = mcp_tool(name)
    if not tool or not is_issue_tool(tool):
        return False
    t = norm(tool)
    if not any(w in t for w in MOVE_WORDS + ("assign",)) or "delete" in t or "comment" in t:
        return False
    ident = input_id(tin)
    if not ident or not is_nudged((ticket_keys(ident) or [ident])[0]):
        return False
    if set(tin) - START_MOVE_FIELDS:
        return False
    state = state_value(tin)
    return not (state and FINISHED_RE.search(state))


# --- main -----------------------------------------------------------------------------


def main():
    if os.environ.get(ENV_VAR) == "0":
        return 0
    try:
        payload = json.load(sys.stdin)
        sid = payload.get("session_id") or ""
        path = state_path(sid)
        evs = events(payload)
        if not evs or not path:
            return 0
        if not os.path.exists(path) and not any(k == "create" for k, _ in evs):
            return 0  # nothing tracked in this session, and this call creates nothing
        data = load_state(sid)
        hint = apply(payload, data)
        save_state(sid, data)
    except Exception as exc:  # noqa: BLE001 - a hint hook must never break the session
        sys.stderr.write(f"ticket-start hook: {type(exc).__name__}: {exc}, hint is OFF for this call\n")
        return 1
    if hint:
        print(
            json.dumps(
                {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": hint}}, ensure_ascii=False
            )
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
