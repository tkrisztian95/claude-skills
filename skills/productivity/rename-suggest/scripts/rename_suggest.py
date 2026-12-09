#!/usr/bin/env python3
"""Session names in one format, so parallel sessions stay easy to tell apart.

    python3 rename_suggest.py suggest --task "<2-5 words>" [--cwd DIR]
    python3 rename_suggest.py apply   --task "<2-5 words>" [--cwd DIR] [--session ID]
    python3 rename_suggest.py hook    (PostToolUse hook: reads the hook payload on stdin)

`suggest` prints JSON: the name, its parts, and the `/rename` line. `apply` also
writes the name to the session's transcript, the record `/rename` writes, so
`claude --resume`, `/recap` and the session list show it.

The failure it prevents: several Claude Code sessions run in parallel, each on
its own ticket or PR, and their names (an automatic title, or one set hours ago)
no longer say which is which or how far each got. `claude --resume`, `/recap`
and the session list then show a row of look-alike names.

When a milestone happens it asks Claude to end its reply with one line the user
can copy:

    /rename <Project> - <TICKET> <task> (<status>)

  Project   the repo name (the main checkout's folder, also from a worktree)
  TICKET    the ticket key from the branch name or PR title (ABC-123, or #42
            for a GitHub issue); left out when there is none
  task      2-5 words on what the session does; Claude writes it
  status    no PR | draft PR #N | PR #N in review | PR #N merged | PR #N closed

The hook adds context when a milestone happens. Milestones it watches:

  work start   `git checkout -b`, `git switch -c`, `git worktree add`, or the
               EnterWorktree tool: status `no PR`. Only when the session has no
               name yet, or its name does not follow the pattern.
  PR opened    `gh pr create`, `glab mr create`, an MCP create_pull_request:
               `draft PR #N` (with --draft / draft: true), else `PR #N in review`.
  PR ready     `gh pr ready`, an MCP update_pull_request with draft: false.
  PR merged    `gh pr merge`, `glab mr merge`, an MCP merge_pull_request.
  PR closed    `gh pr close`, `glab mr close`, an MCP update_pull_request with
               state: closed.

Claude Code cannot rename a session from a tool call, so this only adds context.
It stays quiet when the current name (the last `/rename`, read from the
transcript) already ends with the new status.

Off with TKRISZTIAN95_RENAME_SUGGEST=0. Never blocks: any error prints one line to
stderr and exits 1, which Claude Code shows as a non-blocking hook error.
"""

import json
import os
import re
import subprocess
import sys

ENV_VAR = "TKRISZTIAN95_RENAME_SUGGEST"

KEY_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9]{1,9})-([1-9][0-9]{0,6})(?![0-9])")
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
# Branch words that look like keys but are not: fix-12, issue-42, pr-7, v-2 ...
NOT_KEY_PREFIXES = {"FIX", "FEAT", "FEATURE", "ISSUE", "ISSUES", "PR", "MR", "V", "BUG", "HOTFIX", "CHORE", "WIP"}
GH_ISSUE_BRANCH_RE = re.compile(r"(?:^|[/_-])(?:issue|issues|gh)[-_/]?(\d{1,7})(?![0-9])", re.I)
PR_URL_RE = re.compile(r"https?://\S+?/(?:pull|merge_requests)/(\d+)")
STATUS_SUFFIX_RE = re.compile(r"\((?:no PR|draft PR #\d+|PR #\d+ (?:in review|merged|closed))\)\s*$")

HEREDOC_RE = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1[^\n]*\n.*?\n[ \t]*\2[ \t]*(?=\n|$)", re.S)
QUOTED_RE = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
HELD_RE = re.compile(r"\x00(\d+)\x00")
SEGMENT_RE = re.compile(r"&&|\|\||;|\||\n")
_ENV = r"^(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*"
_GIT = _ENV + r"git(?:\s+-C\s+\S+|\s+-c\s+\S+)*\s+"
BRANCH_RE = re.compile(_GIT + r"(?:checkout\s+-[bB]|switch\s+-[cC]|switch\s+--create)\s+(\S+)")
WORKTREE_RE = re.compile(_GIT + r"worktree\s+add\b(.*)$")
PR_CMD_RE = re.compile(_ENV + r"(gh\s+pr|glab\s+mr)\s+(create|ready|merge|close)\b(.*)$", re.S)
NOOP_FLAG_RE = re.compile(r"(?:^|\s)(?:--help|-h|--dry-run)(?=$|\s)")
UNDO_FLAG_RE = re.compile(r"(?:^|\s)(?:--undo|--disable-auto|--auto)(?=$|\s)")
NUMBER_ARG_RE = re.compile(r"(?:^|\s)#?(\d+)(?=$|\s)")


# --- parsing --------------------------------------------------------------------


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


def ticket_key(*texts):
    """First ticket key named in the texts, upper-cased (ABC-123), or #N for a GitHub issue branch."""
    for text in texts:
        for prefix, n in KEY_RE.findall(text or ""):
            p = prefix.upper()
            if p not in NOT_TICKETS and p not in NOT_KEY_PREFIXES and not p.isdigit():
                return f"{p}-{n}"
    for text in texts:
        m = GH_ISSUE_BRANCH_RE.search(text or "")
        if m:
            return f"#{m.group(1)}"
    return None


def response_text(resp):
    if isinstance(resp, str):
        return resp
    if isinstance(resp, dict):
        if "stdout" in resp:
            return str(resp.get("stdout") or "")
        return json.dumps(resp)
    if isinstance(resp, list):
        return "\n".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in resp)
    return ""


def response_obj(resp):
    """The first JSON object in an MCP response, or {}."""
    if isinstance(resp, dict) and "stdout" not in resp:
        return resp
    for block in resp if isinstance(resp, list) else [resp]:
        text = block.get("text") if isinstance(block, dict) else block
        if isinstance(text, str):
            try:
                obj = json.loads(text)
            except ValueError:
                continue
            if isinstance(obj, dict):
                return obj
    return {}


def pr_number(*texts):
    for text in texts:
        m = PR_URL_RE.search(text or "")
        if m:
            return m.group(1)
    return None


def mcp_tool(tool_name):
    if not tool_name.startswith("mcp__") or "__" not in tool_name[5:]:
        return None
    return re.sub(r"[^a-z]", "", tool_name.rsplit("__", 1)[1].lower())


# --- events -----------------------------------------------------------------------


def events(payload):
    """[(status, pr, title_text)] for one tool call. status is None for a work start ("no PR")."""
    name = payload.get("tool_name") or ""
    tin = payload.get("tool_input") or {}
    resp = payload.get("tool_response")
    out = []
    if name == "Bash":
        if isinstance(resp, dict) and resp.get("interrupted"):
            return out
        stdout = response_text(resp)
        for masked, full in command_segments(tin.get("command", "")):
            if NOOP_FLAG_RE.search(masked):
                continue
            m = BRANCH_RE.match(masked)
            if m:
                out.append(("no PR", None, m.group(1)))
                continue
            m = WORKTREE_RE.match(masked)
            if m:
                out.append(("no PR", None, full))
                continue
            m = PR_CMD_RE.match(masked)
            if not m:
                continue
            verb, rest = m.group(2), m.group(3)
            full_m = PR_CMD_RE.match(full)
            full_rest = full_m.group(3) if full_m else rest
            num = pr_number(stdout, full_rest) or (NUMBER_ARG_RE.search(rest) or [None, None])[1]
            if verb == "create":
                draft = re.search(r"(?:^|\s)(?:--draft|-d)(?=$|\s)", rest)
                out.append(("draft" if draft else "review", num, full_rest))
            elif verb == "ready":
                out.append(("draft" if UNDO_FLAG_RE.search(rest) else "review", num, ""))
            elif verb == "merge":
                if UNDO_FLAG_RE.search(rest) or re.search(r"(?:^|\s)--auto(?=$|\s)", rest):
                    continue  # auto-merge queued, not merged yet
                out.append(("merged", num, ""))
            elif verb == "close":
                out.append(("closed", num, ""))
        return out
    if name == "EnterWorktree":
        return [("no PR", None, json.dumps(tin))]
    tool = mcp_tool(name)
    if not tool:
        return out
    if isinstance(resp, dict) and resp.get("isError"):
        return out
    obj = response_obj(resp)
    num = tin.get("pullNumber") or tin.get("pull_number") or tin.get("number")
    num = str(num) if num else (str(obj.get("number")) if obj.get("number") else None)
    num = num or pr_number(response_text(resp))
    if tool == "createpullrequest":
        title = " ".join(str(tin.get(k) or "") for k in ("head", "title"))
        out.append(("draft" if tin.get("draft") else "review", num, title))
    elif tool == "mergepullrequest":
        out.append(("merged", num, ""))
    elif tool == "updatepullrequest":
        if str(tin.get("state") or "").lower() == "closed":
            out.append(("closed", num, ""))
        elif tin.get("draft") is False:
            out.append(("review", num, ""))
        elif tin.get("draft") is True:
            out.append(("draft", num, ""))
    return out


def status_text(status, num):
    n = f"#{num}" if num else "#N"
    return {
        "no PR": "no PR",
        "draft": f"draft PR {n}",
        "review": f"PR {n} in review",
        "merged": f"PR {n} merged",
        "closed": f"PR {n} closed",
    }[status]


# --- context ------------------------------------------------------------------------


def git(cwd, *args):
    try:
        r = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def project_name(cwd):
    """The main checkout's folder name, so a worktree reports its repo, not the worktree folder."""
    common = git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if common:
        common = common.rstrip("/")
        if os.path.basename(common) == ".git":
            return os.path.basename(os.path.dirname(common))
        return os.path.basename(common).removesuffix(".git")
    return os.path.basename(os.path.abspath(cwd or "."))


def current_name(transcript_path):
    """The last name the user set with /rename, or None. Automatic titles do not count."""
    if not transcript_path or not os.path.isfile(transcript_path):
        return None
    name = None
    with open(transcript_path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"custom-title"' not in line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if rec.get("type") == "custom-title" and rec.get("customTitle"):
                name = rec["customTitle"]
    return name


def hint(payload):
    evs = events(payload)
    if not evs:
        return ""
    status, num, text = evs[-1]
    cwd = payload.get("cwd") or os.getcwd()
    name = current_name(payload.get("transcript_path"))
    new_status = status_text(status, num)
    if status == "no PR" and name and STATUS_SUFFIX_RE.search(name):
        return ""  # a new branch in a session that already has a pattern name: leave it
    if name and name.rstrip().endswith(f"({new_status})"):
        return ""
    if status == "no PR":
        text = text or ""
        branch = text
    else:
        branch = git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
    key = ticket_key(branch, text)
    project = project_name(cwd)
    middle = f"{key} <task>" if key else "<task>"
    suggestion = f"/rename {project} - {middle} ({new_status})"
    have = f'The current name is "{name}".' if name else "The session has no name the user set."
    keep = ""
    if name:
        keep = (
            " If the current name already has a ticket key or task words, keep them and change only what is "
            "out of date."
        )
    return (
        f"[rename-suggest] This session's work changed state ({new_status}). {have} The user runs several "
        "sessions in parallel and finds them by name. At the end of your reply, add one line they can copy: "
        f"`{suggestion}`. Replace <task> with 2-5 words on what the session does, from the PR title, the "
        "ticket or the conversation."
        + (
            ""
            if key
            else " Add the ticket key before the task when the work has one (ABC-123, or #42 for a GitHub issue)."
        )
        + (" Replace #N with the PR number." if "#N" in new_status else "")
        + keep
        + " Suggest it once; do not repeat it if ignored. If the user answers yes or asks you to rename, run "
        f'`python3 {os.path.abspath(__file__)} apply --task "<task>"`, which writes the same name the way '
        "`/rename` does, and report the name it printed."
    )


def hook_main():
    if os.environ.get(ENV_VAR) == "0":
        return 0
    try:
        payload = json.load(sys.stdin)
        text = hint(payload)
    except Exception as exc:  # noqa: BLE001 - a hint hook must never break the session
        sys.stderr.write(f"rename-suggest hook: {type(exc).__name__}: {exc}, hint is OFF for this call\n")
        return 1
    if text:
        print(
            json.dumps(
                {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}, ensure_ascii=False
            )
        )
    return 0


# --- suggest / apply ------------------------------------------------------------------

TASK_MAX_WORDS = 6
UUID_RE = re.compile(r"^[0-9a-fA-F-]{8,64}$")


def gh_pr(cwd):
    """{number, state, isDraft, title, headRefName} of the current branch's PR, or None."""
    try:
        r = subprocess.run(
            ["gh", "pr", "view", "--json", "number,state,isDraft,title,headRefName"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    try:
        obj = json.loads(r.stdout)
    except ValueError:
        return None
    return obj if isinstance(obj, dict) and obj.get("number") else None


def pr_status(pr):
    if not pr:
        return "no PR"
    n = pr["number"]
    state = str(pr.get("state") or "").upper()
    if state == "MERGED":
        return status_text("merged", n)
    if state == "CLOSED":
        return status_text("closed", n)
    return status_text("draft" if pr.get("isDraft") else "review", n)


def clean_task(task, key):
    """2-6 plain words: no ticket key, no status, no conventional-commit prefix, one space between words."""
    t = STATUS_SUFFIX_RE.sub("", task or "")
    t = re.sub(r"^\s*[a-z]+(?:\([^)]*\))?!?:\s*", "", t)  # feat(x): ...
    if key:
        t = re.sub(rf"(?<![A-Za-z0-9]){re.escape(key)}(?![0-9])[\s:,-]*", "", t, flags=re.I)
    t = re.sub(r"[\s\-\u2013\u2014:|]+$", "", re.sub(r"^[\s\-\u2013\u2014:|]+", "", t))
    words = t.split()
    return " ".join(words[:TASK_MAX_WORDS])


def build(cwd, task, key=None, status=None):
    cwd = os.path.abspath(cwd or os.getcwd())
    branch = git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
    pr = gh_pr(cwd) if status is None else None
    status = status or pr_status(pr)
    key = key or ticket_key(branch, (pr or {}).get("title", ""))
    task = clean_task(task or (pr or {}).get("title", ""), key)
    project = project_name(cwd)
    middle = " ".join(x for x in (key, task) if x)
    name = f"{project} - {middle} ({status})" if middle else f"{project} ({status})"
    return {
        "name": name,
        "rename": f"/rename {name}",
        "project": project,
        "ticket": key,
        "task": task,
        "status": status,
        "branch": branch,
        "pr": (pr or {}).get("number"),
        "pr_title": (pr or {}).get("title"),
        "needs_task": not task,
    }


def transcript_for(session_id):
    if not session_id or not UUID_RE.match(session_id):
        return None
    root = os.path.expanduser(os.environ.get("CLAUDE_PROJECTS_DIR") or "~/.claude/projects")
    try:
        folders = os.listdir(root)
    except OSError:
        return None
    for folder in folders:
        p = os.path.join(root, folder, session_id + ".jsonl")
        if os.path.isfile(p):
            return p
    return None


def apply_name(name, session_id):
    path = transcript_for(session_id)
    if not path:
        raise SystemExit(
            f"rename-suggest: no transcript found for session {session_id!r}; use the /rename line instead"
        )
    rec = {"type": "custom-title", "customTitle": name, "sessionId": session_id}
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path


def main(argv=None):
    import argparse

    ap = argparse.ArgumentParser(description="Session names in one format: <Project> - <TICKET> <task> (<status>)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("hook", help="PostToolUse hook; reads the payload on stdin")
    for c in ("suggest", "apply"):
        p = sub.add_parser(c)
        p.add_argument("--task", default="", help="2-6 words on what the session does")
        p.add_argument("--ticket", default=None, help="ticket key, when the branch and PR title name none")
        p.add_argument("--status", default=None, help="override the status read from gh")
        p.add_argument("--cwd", default=None)
        if c == "apply":
            p.add_argument(
                "--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("CLAUDE_SESSION_ID")
            )
    args = ap.parse_args(argv)
    if args.cmd == "hook":
        return hook_main()
    out = build(args.cwd, args.task, args.ticket, args.status)
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("CLAUDE_SESSION_ID")
    if args.cmd == "apply":
        sid = args.session
    out["current"] = current_name(transcript_for(sid or ""))
    out["up_to_date"] = out["current"] == out["name"]
    if args.cmd == "apply":
        if out["needs_task"]:
            raise SystemExit('rename-suggest: no task words; pass --task "<2-5 words>"')
        if not args.session:
            raise SystemExit(
                "rename-suggest: no session id (CLAUDE_CODE_SESSION_ID is unset); use the /rename line instead"
            )
        out["previous"] = out["current"]
        out["applied_to"] = apply_name(out["name"], args.session)
        out["current"] = current_name(out["applied_to"])
        out["up_to_date"] = out["current"] == out["name"]
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
