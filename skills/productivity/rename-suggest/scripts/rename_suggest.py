#!/usr/bin/env python3
"""Session names in one format, so parallel sessions stay easy to tell apart.

    python3 rename_suggest.py suggest --task "<2-6 words>" [--phase P] [--kind K] [--pr N] [--cwd DIR]
    python3 rename_suggest.py apply   --task "<2-6 words>" [--phase P] [--kind K] [--pr N] [--cwd DIR] [--session ID]
    python3 rename_suggest.py hook    (PostToolUse and UserPromptSubmit hook: reads the payload on stdin)

`suggest` prints JSON: the name, its parts, and the `/rename` line. `apply` also
writes the name to the session's transcript, the record `/rename` writes, so
`claude --resume`, `/recap` and the session list show it.

The failure it prevents: several Claude Code sessions run in parallel, each on
its own ticket or PR, and their names (an automatic title, or one set hours ago)
no longer say which is which or how far each got. `claude --resume`, `/recap`
and the session list then show a row of look-alike names.

When a milestone happens it asks Claude to end its reply with one line the user
can copy. One format per kind of session:

  work         /rename [bucket] <Project> - <TICKET> <task> (<phase>, <status>, after <earlier PRs>)
  review       /rename [bucket] <Project> - review <TICKET> <task> (<review status>)
  investigate  /rename [bucket] <Project> - <TICKET> <task> (investigating | done)
  plan         /rename [bucket] <Project> - game plan <TICKET> <task> (<plan status>)
  obsolete     /rename OBSOLETE - <TICKET> <task> (now in <repo>)

  [bucket]  work, personal, ...: the bucket whose folder holds the repo, from the
            `buckets` rules in ~/.claude/focus/config.json (the `focus` skill's
            file, or $CLAUDE_FOCUS_DIR). Optional: shown only with
            TKRISZTIAN95_RENAME_BUCKET=1 or full ([personal]) or short ([p], the
            shortest prefix no other bucket shares), or --bucket, and when a
            rule matches
  Project   the repo name (the main checkout's folder, also from a worktree)
  TICKET    the ticket key from the branch name or PR title (ABC-123, or #42
            for a GitHub issue); left out when there is none
  task      2-6 words on what the session does; Claude writes it
  phase     what a work session does now: planning | implementing | testing |
            debugging | self-review | fixing review | fixing CI | rebasing (any
            1-3 words). Left out when the PR is merged or closed, or the session
            only waits
  status    no PR | draft PR #N | PR #N in review | PR #N merged | PR #N closed
  after     the session's earlier PRs, when it went on after them: `draft PR #45,
            after #42`. The newest PR leads. Read from the current name, or --after
  review status
            <author>'s PR #N | commented on <author>'s PR #N | changes requested
            on <author>'s PR #N | approved <author>'s PR #N | <author>'s PR #N
            merged | <author>'s PR #N closed; without a known author
            `reviewing PR #N`, `approved PR #N` ...
  plan status
            planning | plan published | watching | done

`work` is your own branch and PR. `review` is someone else's PR: the status is
your review of it, not a PR of yours. `investigate` is a session with no PR
planned (debugging, a question, a spike). `plan` is a planning session (the
`game-plan` skill): it breaks a goal into steps, maybe publishes a map as an
artifact, and builds nothing itself; the `game plan` words make it stand out
from the work sessions it hands off to. `obsolete` is a session to leave: its work
was started in the wrong place or handed to another session. The word comes first,
in capitals and without a project, so the row stands out in a list and in a title
that is cut off; `--to` names the repo the work went to. `--kind auto` (the default) picks
`review` when the PR's author is not the signed-in `gh` user, `plan` when the
session already has a plan name and the branch has no PR, else `work`.

The hook adds context when a milestone happens. Milestones it watches:

  work start   `git checkout -b`, `git switch -c`, `git worktree add`, or the
               EnterWorktree tool: status `no PR`. Only when the session has no
               name yet, or its name does not follow the pattern. When the new
               branch starts from (or tracks) another branch that has an open PR,
               for example `git worktree add -b rebase-pr-9 <dir> origin/feat-x`
               to rebase PR #9, the status is that PR's (`draft PR #9`), not
               `no PR`: the session works on an existing PR. When that PR is
               someone else's, it is a `review` name. When the PR in the name is
               merged or closed, the branch is a follow-up: `no PR, after #42`.
  PR looked at `git worktree add --detach <dir> <sha>` (how the review skills read
               a PR's code) is never a work start. When the commit belongs to
               someone else's open PR: a `review` name with `<author>'s PR #N`.
               Otherwise (your own PR, a base commit, no PR) it stays quiet.
  PR opened    `gh pr create`, `glab mr create`, an MCP create_pull_request:
               `draft PR #N` (with --draft / draft: true), else `PR #N in review`.
  PR ready     `gh pr ready`, an MCP update_pull_request with draft: false.
  PR merged    `gh pr merge`, `glab mr merge`, an MCP merge_pull_request.
  PR closed    `gh pr close`, `glab mr close`, an MCP update_pull_request with
               state: closed.
  review asked a prompt that asks for a review and names one PR: `/pr-review <link
               or number>`, also pr-findings and pr-quiz, or "review <link>" in a
               short message. The request says what the session is for, so this is
               the surest signal: a `review` name right away, with `reviewing PR #N`
               when GitHub does not answer. Quiet for your own PR and for a PR of
               another repo.
  PR reviewed  `gh pr review N --approve | --request-changes | --comment`, an MCP
               create_pull_request_review, pull_request_review_write or
               submit_pending_pull_request_review with an event: a `review` name.
  plan start   the Skill tool loads `game-plan` (not `game-plan watch`): a
               `plan` name with status `planning`, unless the name already is one.
  map out      an MCP publish_version or publish_files (an artifact) in a
               session whose name is a `plan` name: status `plan published`.
  phase        plan mode (EnterPlanMode: planning, ExitPlanMode: implementing),
               or the Skill tool loading self-review, address-review (fixing
               review), ci-triage (fixing CI), brainstorming or writing-plans
               (planning), systematic-debugging or diagnosing-bugs (debugging):
               the work name gets the new phase. Quiet in a review, game plan or
               investigate session, and once the PR is merged or closed.

  wrong place  a short prompt that says "wrong session", "wrong repo" or "I'm in the
               wrong place": the `obsolete` name. Quiet when the name already is one.

A branch, worktree or PR command that runs in another repo (`cd <dir> &&`,
`git -C <dir>`) is named after that repo, not after the session's folder.

Claude Code cannot rename a session from a tool call, so this only adds context.
It stays quiet when the current name (the last `/rename`, read from the
transcript) already ends with the new status, or already names the new phase.

Off with TKRISZTIAN95_RENAME_SUGGEST=0. Never blocks: any error prints one line to
stderr and exits 1, which Claude Code shows as a non-blocking hook error.
"""

import json
import os
import re
import shlex
import subprocess
import sys

ENV_VAR = "TKRISZTIAN95_RENAME_SUGGEST"
GH_TIMEOUT = 20  # seconds per `gh` call; the hook lowers it, as hooks.json stops it after 10
# The [work] / [personal] tag is off by default. "1" or "full" shows the bucket name, "short" its shortest
# unique prefix: [w] / [p].
BUCKET_ENV_VAR = "TKRISZTIAN95_RENAME_BUCKET"
BUCKET_STYLES = {"1": "full", "full": "full", "short": "short"}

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
PR_STATUS = r"no PR|draft PR #\d+|PR #\d+ (?:in review|merged|closed)"
# A work status may lead with the phase the session is in: "planning, no PR", "fixing review, PR #42 in review".
PHASE = r"[A-Za-z][A-Za-z -]{0,23}"
# The earlier PRs of a session that went on after them: "draft PR #45, after #42". The newest PR leads.
AFTER = r"(?:, after #\d+(?:, #\d+)*)?"
WORK_STATUS = rf"(?:{PHASE}, )?(?:{PR_STATUS}){AFTER}"
OWNER = r"[A-Za-z0-9][\w-]*'s "  # "alice's PR #88": whose PR a review session is about
REVIEW_STATUS = (
    rf"reviewing(?: PR #\d+)?|{OWNER}PR #\d+(?: (?:merged|closed))?"
    rf"|(?:commented on|changes requested on|approved) (?:{OWNER})?PR #\d+"
)
INVESTIGATE_STATUS = r"investigating|done"
PLAN_STATUS = r"planning|plan published|watching|done"
OBSOLETE_STATUS = r"now in [\w.-]+"
STATUS_SUFFIX_RE = re.compile(
    rf"\((?:{WORK_STATUS}|{REVIEW_STATUS}|{INVESTIGATE_STATUS}|{PLAN_STATUS}|{OBSOLETE_STATUS})\)\s*$"
)
WORK_SUFFIX_RE = re.compile(rf"\((?:({PHASE}), )?({PR_STATUS})({AFTER})\)\s*$")
FULL_STATUS_RE = re.compile(rf"^(?:({PHASE}), )?({PR_STATUS})({AFTER})$")
# Phases a work session moves through. Any 1-3 words work; these keep the names alike across sessions.
PHASES = (
    "planning",
    "implementing",
    "testing",
    "debugging",
    "self-review",
    "fixing review",
    "fixing CI",
    "rebasing",
)
# Statuses after which the work is over: no phase.
FINAL_STATUSES = ("merged", "closed")
# Tool calls and skills that mark a phase change in a work session.
PHASE_TOOLS = {"EnterPlanMode": "planning", "ExitPlanMode": "implementing"}
PHASE_SKILLS = {
    "brainstorming": "planning",
    "writing-plans": "planning",
    "self-review": "self-review",
    "address-review": "fixing review",
    "ci-triage": "fixing CI",
    "systematic-debugging": "debugging",
    "diagnosing-bugs": "debugging",
}
REVIEW_NAME_RE = re.compile(r"^.+? - review\b")
PLAN_WORDS = "game plan"
PLAN_NAME_RE = re.compile(rf"^.+? - {PLAN_WORDS}\b")
OBSOLETE_WORD = "OBSOLETE"
OBSOLETE_NAME_RE = re.compile(rf"^\s*{OBSOLETE_WORD}\b", re.I)  # also a hand-typed "obsolete"
PLAN_SUFFIX_RE = re.compile(rf"\(({PLAN_STATUS})\)\s*$")
PLAN_SKILL_RE = re.compile(r"(?:^|:)game-plan$")
PUBLISH_TOOLS = ("publishversion", "publishfiles")
KINDS = ("auto", "work", "review", "investigate", "plan", "obsolete")
PR_FIELDS = "number,state,isDraft,title,headRefName,author,reviews"

HEREDOC_RE = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1[^\n]*\n.*?\n[ \t]*\2[ \t]*(?=\n|$)", re.S)
QUOTED_RE = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
HELD_RE = re.compile(r"\x00(\d+)\x00")
SEGMENT_RE = re.compile(r"&&|\|\||;|\||\n")
_ENV = r"^(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*"
_GIT = _ENV + r"git(?:\s+-C\s+\S+|\s+-c\s+\S+)*\s+"
BRANCH_RE = re.compile(_GIT + r"(?:checkout\s+-[bB]|switch\s+-[cC]|switch\s+--create)\s+(\S+)(?:\s+(?!-)(\S+))?")
WORKTREE_RE = re.compile(_GIT + r"worktree\s+add\b(.*)$")
PR_CMD_RE = re.compile(_ENV + r"(gh\s+pr|glab\s+mr)\s+(create|ready|merge|close|review)\b(.*)$", re.S)
NOOP_FLAG_RE = re.compile(r"(?:^|\s)(?:--help|-h|--dry-run)(?=$|\s)")
UNDO_FLAG_RE = re.compile(r"(?:^|\s)(?:--undo|--disable-auto|--auto)(?=$|\s)")
REVIEW_FLAGS = (
    ("approved", re.compile(r"(?:^|\s)(?:--approve|-a)(?=$|\s)")),
    ("changes", re.compile(r"(?:^|\s)(?:--request-changes|-r)(?=$|\s)")),
    ("commented", re.compile(r"(?:^|\s)(?:--comment|-c)(?=$|\s)")),
)
REVIEW_EVENTS = {"APPROVE": "approved", "REQUEST_CHANGES": "changes", "COMMENT": "commented"}
REPO_ARG_RE = re.compile(r"(?:^|\s)(?:-R|--repo)(?:\s+|=)([\w./-]+)")
SHA_RE = re.compile(r"[0-9a-f]{7,40}")
# What git prints for a detached worktree; the command itself may name the commit by a shell variable.
DETACHED_AT_RE = re.compile(r"(?:HEAD is now at|\(detached HEAD) ([0-9a-f]{7,40})\b")
# A typed skill that looks at a PR, and the PR number it may name in place of a link.
REVIEW_COMMAND_RE = re.compile(
    r"^\s*/(?:[\w-]+:)?(?:pr-review|pr-findings|pr-quiz|code-review|review)(?![\w-])(?:\s+#?(\d+)(?=\s|$))?"
)
REVIEW_WORD_RE = re.compile(r"(?<![\w-])review\b", re.I)
# Other slash commands, and review words about the user's own PR.
OWN_REVIEW_RE = re.compile(r"^\s*/|\b(?:self|address|ask)[- ]review\b|\b(?:my|our)\b", re.I)
# Notices the harness sends as a prompt; the user did not type them.
NOTICE_RE = re.compile(r"<(?:task-notification|agent-message|system-reminder)\b|\[SYSTEM NOTIFICATION")
REVIEW_PROMPT_MAX = 500  # a longer text with a link and the word "review" is a paste, not a request
# "wrong folder" alone is often about the code ("the file is in the wrong folder"), so it needs "I'm in".
WRONG_PLACE_RE = re.compile(
    r"\bwrong\s+(?:session|repo(?:sitory)?|checkout)\b"
    r"|\b(?:i\W?m|i am|we\W?re|we are|you\W?re|you are)\s+(?:\w+\s+)?in\s+(?:the\s+|a\s+)?wrong\s+"
    r"(?:place|folder|project|director(?:y|ies))\b",
    re.I,
)
WRONG_PROMPT_MAX = 300
NUMBER_ARG_RE = re.compile(r"(?:^|\s)#?(\d+)(?=$|\s)")


# --- parsing --------------------------------------------------------------------


ASSIGN_RE = re.compile(r"^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(\S+)$")
CD_RE = re.compile(r"^(?:cd|pushd)(?=\s|$)")
GIT_CMD_RE = re.compile(_ENV + r"git\s")
VAR_RE = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")


def command_segments(cmd):
    """[(masked, full)] per command segment; heredoc bodies dropped, quoted strings masked in `masked`."""
    return [(masked, full) for masked, full, _ in segments_in_folders(cmd, None)]


def split_words(text):
    try:
        return shlex.split(text)
    except ValueError:
        return text.split()


def resolve_folder(path, base, variables):
    """`path` of a `cd` or `git -C` as an absolute folder, or None when the text alone does not say."""
    path = VAR_RE.sub(lambda m: variables.get(m.group(1) or m.group(2), m.group(0)), path)
    path = os.path.expanduser(path)
    if re.search(r"[$`*?]", path) or path == "-":
        return None
    if os.path.isabs(path):
        return os.path.normpath(path)
    return os.path.normpath(os.path.join(base, path)) if base else None


def segments_in_folders(cmd, cwd):
    """[(masked, full, folder)] per command segment: `command_segments` plus the folder it runs in.

    Follows `cd`, `git -C`, simple `NAME=value` assignments and ( subshells ). The folder is None when it
    cannot be read from the text, for example after `cd "$(mktemp -d)"`.
    """
    cmd = HEREDOC_RE.sub("<<heredoc", cmd or "")
    held = []

    def hold(m):
        held.append(m.group(0))
        return f"\x00{len(held) - 1}\x00"

    def restore(text):
        return HELD_RE.sub(lambda m: held[int(m.group(1))], text)

    masked = QUOTED_RE.sub(hold, cmd)
    out, folder, outer, variables = [], cwd, [], dict(os.environ)
    for seg in SEGMENT_RE.split(masked):
        depth = seg.count("(") - seg.count(")")
        outer.extend([folder] * depth)  # a subshell: its `cd` ends with it
        seg = seg.strip().lstrip("({ ").strip()
        if seg:
            full = restore(seg)
            where = folder
            assigned = ASSIGN_RE.match(seg)
            if assigned:
                variables[assigned.group(1)] = "".join(split_words(restore(assigned.group(2))))
            elif CD_RE.match(seg):
                args = [w for w in split_words(restore(seg.rstrip(") "))) if not re.match(r"-[LP-]|\d*>", w)]
                folder = resolve_folder(args[1] if len(args) > 1 else "~", folder, variables)
            elif GIT_CMD_RE.match(seg):
                words = split_words(full)
                i = next((n for n, w in enumerate(words) if w == "git"), len(words)) + 1
                while i + 1 < len(words) and words[i] in ("-C", "-c"):
                    if words[i] == "-C":
                        where = resolve_folder(words[i + 1], where, variables)
                    i += 2
            out.append((seg, full, where))
        for _ in range(-depth):
            folder = outer.pop() if outer else folder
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


WORKTREE_VALUE_FLAGS = {"-b", "-B", "--reason"}


def worktree_branch_and_start(args):
    """(new branch, start point) of `git worktree add <args>`.

    `add <dir> <branch>` checks out an existing branch: that branch is both. `add -b <new> <dir> [<start>]`
    makes a new one. Without either, git names the branch after the folder and starts it at HEAD.
    """
    try:
        words = shlex.split(args)
    except ValueError:
        words = args.split()
    branch, positional, skip = None, [], False
    for i, w in enumerate(words):
        if skip:
            skip = False
            continue
        if w in ("-b", "-B") and i + 1 < len(words):
            branch = words[i + 1]
        if w in WORKTREE_VALUE_FLAGS:
            skip = True
        elif not w.startswith("-"):
            positional.append(w)
    start = positional[1] if len(positional) > 1 else None
    return (branch or start), start


def detached_start(args):
    """The commit `git worktree add <args>` checks out without a branch, or None when it makes or uses a branch."""
    try:
        words = shlex.split(args)
    except ValueError:
        words = args.split()
    if any(w in ("-b", "-B") for w in words):
        return None
    _, start = worktree_branch_and_start(args)
    if any(w in ("--detach", "-d") for w in words):
        return start or "HEAD"
    return start if SHA_RE.fullmatch(start or "") else None


def pr_repo(*texts):
    """The owner/repo a PR command names with -R, --repo or a PR URL, or None for the current one."""
    for text in texts:
        m = REPO_ARG_RE.search(text or "") or re.search(r"https?://([^\s/]+/[^\s/]+/[^\s/]+)/pull/\d+", text or "")
        if m:
            return m.group(1)
    return None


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


def review_request(prompt):
    """(PR number, owner/repo or None) of a prompt that asks to review one PR, or None."""
    if NOTICE_RE.search(prompt):
        return None
    links = {(pr_repo(m.group(0)), m.group(1)) for m in PR_URL_RE.finditer(prompt)}
    command = REVIEW_COMMAND_RE.match(prompt)
    if not command and (
        len(prompt) > REVIEW_PROMPT_MAX or not REVIEW_WORD_RE.search(prompt) or OWN_REVIEW_RE.search(prompt)
    ):
        return None
    if len(links) == 1:
        repo, num = links.pop()
        return (num, repo) if repo else None
    return (command.group(1), None) if command and command.group(1) and not links else None


def says_wrong_place(prompt):
    """True for a short prompt that says this session is the wrong one."""
    return len(prompt) <= WRONG_PROMPT_MAX and not NOTICE_RE.search(prompt) and bool(WRONG_PLACE_RE.search(prompt))


def events(payload):
    """[(status, pr, title_text, extra)] for one tool call; `extra` is left out when there is none.

    `extra` is (new branch, start point) for a work start ("no PR"): the branch may continue an existing PR,
    which `continued_pr` looks up. For "detached" (a worktree without a branch) it is the commit, which may
    be someone else's PR. For an asked or submitted review it is the owner/repo of the PR, or None for the
    current one.
    """
    if payload.get("hook_event_name") == "UserPromptSubmit":
        asked = review_request(str(payload.get("prompt") or ""))
        if asked:
            return [("asked", asked[0], "", asked[1])]
        return [("obsolete", None, "")] if says_wrong_place(str(payload.get("prompt") or "")) else []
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
                out.append(("no PR", None, m.group(1), (m.group(1), m.group(2))))
                continue
            if WORKTREE_RE.match(masked):
                m = WORKTREE_RE.match(full)
                at = detached_start(m.group(1)) if m else None
                if at:
                    out.append(("detached", None, "", at))
                    continue
                out.append(("no PR", None, full, worktree_branch_and_start(m.group(1) if m else "")))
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
            elif verb == "review" and m.group(1).startswith("gh"):
                state = next((st for st, rx in REVIEW_FLAGS if rx.search(rest)), None)
                if state:  # no flag: interactive, nothing submitted yet
                    out.append((state, num, "", pr_repo(full_rest)))
        if any(e[0] == "detached" for e in out):
            printed = stdout + "\n" + (str(resp.get("stderr") or "") if isinstance(resp, dict) else "")
            out.extend(("detached", None, "", sha) for sha in DETACHED_AT_RE.findall(printed))
        return out
    if name == "EnterWorktree":
        # `path` enters an existing worktree, whose branch may already have a PR; `name` makes a new branch.
        path = tin.get("path")
        branch = (git(path, "rev-parse", "--abbrev-ref", "HEAD") if path else "") or None
        if branch == "HEAD":
            return [("detached", None, "", git(path, "rev-parse", "HEAD"))]
        return [("no PR", None, json.dumps(tin), (branch, branch))]
    if name in PHASE_TOOLS:
        return [("phase", None, PHASE_TOOLS[name])]
    if name == "Skill":
        args = str(tin.get("args") or "").strip()
        skill = str(tin.get("skill") or "")
        if PLAN_SKILL_RE.search(skill) and not re.match(r"watch\b", args):
            return [("planning", None, args)]
        phase = PHASE_SKILLS.get(skill.rsplit(":", 1)[-1])
        if phase:
            return [("phase", None, phase)]
        return out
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
    elif tool in PUBLISH_TOOLS:
        out.append(("published", None, ""))
    elif tool in ("createpullrequestreview", "pullrequestreviewwrite", "submitpendingpullrequestreview"):
        method = str(tin.get("method") or "").lower()
        state = REVIEW_EVENTS.get(str(tin.get("event") or "").upper())
        if state and method in ("", "create", "submitpending", "submit_pending"):
            repo = f"{tin['owner']}/{tin['repo']}" if tin.get("owner") and tin.get("repo") else None
            out.append((state, num, "", repo))
    return out


def status_text(status, num, owner=None):
    """`owner` is the login of the PR's author, named only when the PR is someone else's."""
    n = f"#{num}" if num else "#N"
    pr = f"{owner}'s PR {n}" if owner else f"PR {n}"
    return {
        "no PR": "no PR",
        "draft": f"draft PR {n}",
        "review": f"PR {n} in review",
        "merged": f"{pr} merged",
        "closed": f"{pr} closed",
        "reviewing": pr if owner else (f"reviewing {pr}" if num else "reviewing"),
        "commented": f"commented on {pr}",
        "changes": f"changes requested on {pr}",
        "approved": f"approved {pr}",
        "planning": "planning",
        "published": "plan published",
    }[status]


REVIEW_STATES = ("reviewing", "commented", "changes", "approved")
PLAN_STATES = ("planning", "published")


# --- context ------------------------------------------------------------------------


def git(cwd, *args):
    try:
        r = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def default_branches(cwd):
    """Branch names a new branch usually starts from without continuing any PR: main, master, origin/HEAD's."""
    names = {"main", "master"}
    for remote in git(cwd, "remote").split():
        head = git(cwd, "symbolic-ref", "--short", f"refs/remotes/{remote}/HEAD")
        if head.startswith(remote + "/"):
            names.add(head[len(remote) + 1 :])
    return names


def head_branch(cwd, ref):
    """The branch name a start point or upstream names (origin/feat-x -> feat-x), or None for a sha, a tag, HEAD."""
    ref = (ref or "").strip()
    if not ref or ref.startswith("-"):
        return None
    ref = ref.removeprefix("refs/remotes/").removeprefix("refs/heads/")
    for remote in git(cwd, "remote").split():
        if ref.startswith(remote + "/"):
            return ref[len(remote) + 1 :] or None
    if git(cwd, "rev-parse", "--verify", "--quiet", f"refs/heads/{ref}"):
        return ref
    return None


# `gh` errors that answer the question (there is no PR) or mean it cannot be asked here at all (no GitHub
# remote, not signed in). Any other error, or a timeout, says nothing about the PR.
GH_NO_PR_RE = re.compile(r"no (?:open )?pull requests found|could not resolve to a|git remotes|gh auth login", re.I)
gh_failures = []  # the calls that failed without an answer


def gh_out(cwd, *args):
    """stdout of `gh <args>`, or "" when it fails, times out or is missing. `gh_failures` keeps unanswered calls."""
    if gh_failures:
        return ""  # the connection just failed: do not wait for it again
    try:
        r = subprocess.run(["gh", *args], cwd=cwd, capture_output=True, text=True, timeout=GH_TIMEOUT)
    except OSError:
        return ""  # not installed
    except subprocess.TimeoutExpired:
        gh_failures.append(args)
        return ""
    if r.returncode != 0 and not GH_NO_PR_RE.search(r.stderr or ""):
        gh_failures.append(args)
    return r.stdout.strip() if r.returncode == 0 else ""


def gh_open_prs(cwd, limit, *args):
    """Up to `limit` open PRs that `gh pr list <args>` finds, or []."""
    fields = PR_FIELDS + ",headRefOid"
    out = gh_out(cwd, "pr", "list", *args, "--state", "open", "--limit", str(limit), "--json", fields)
    try:
        prs = json.loads(out or "[]")
    except ValueError:
        return []
    return [p for p in prs if isinstance(p, dict) and p.get("number")] if isinstance(prs, list) else []


def gh_pr_for_head(cwd, head):
    """The open PR whose head branch is `head`, or None."""
    prs = gh_open_prs(cwd, 1, "--head", head)
    return prs[0] if prs else None


def continued_pr(cwd, branch, start=None):
    """The open PR a branch continues, or None.

    A branch made to rebase, fix or test an existing PR (`git worktree add -b rebase-pr-9 <dir> origin/feat-x`)
    has no PR of its own, yet the session works on PR #9. Its upstream or its start point names the PR's head
    branch. The default branch is skipped, so a plain new branch off main costs no `gh` call.
    """
    upstream = git(cwd, "rev-parse", "--abbrev-ref", "--symbolic-full-name", f"{branch}@{{u}}") if branch else ""
    skip = default_branches(cwd)
    seen = set()
    for ref in (upstream, start):
        head = head_branch(cwd, ref)
        if not head or head in skip or head in seen:
            continue
        seen.add(head)
        pr = gh_pr_for_head(cwd, head)
        if pr:
            return pr
    return None


def pr_for_commit(cwd, ref):
    """The open PR that commit `ref` is the head of, or else the only one that holds it, or None. A commit already on the default branch costs no `gh` call."""
    ref = (ref or "").strip()
    sha = git(cwd, "rev-parse", "--verify", "--quiet", ref + "^{commit}") if ref and not ref.startswith("-") else ""
    if not sha:
        return None
    names = default_branches(cwd)
    remotes = git(cwd, "remote").split()
    refs = [f"refs/heads/{n}" for n in names] + [f"refs/remotes/{r}/{n}" for r in remotes for n in names]
    bases = git(cwd, "for-each-ref", "--format=%(refname)", *refs).split()
    if not git(cwd, "rev-list", "-1", sha, *(["--not", *bases] if bases else [])):
        return None
    prs = gh_open_prs(cwd, 100)  # also has fork PRs, and needs no search index
    head = next((p for p in prs if p.get("headRefOid") == sha), None)
    if head or not prs:
        return head
    # The author may have pushed since: ask which PRs hold the commit (GitHub leaves fork PRs out here).
    numbers = gh_out(cwd, "api", f"repos/{{owner}}/{{repo}}/commits/{sha}/pulls", "--jq", ".[].number").split()
    holding = [p for p in prs if str(p["number"]) in numbers]
    return holding[0] if len(holding) == 1 else None  # several: a stack, cannot tell which one is meant


def holds_repo(cwd, repo):
    """True when a remote of `cwd` is `repo` (host/owner/name)."""
    path = repo.split("/", 1)[1].lower()
    urls = git(cwd, "config", "--get-regexp", r"^remote\..*\.url$").lower().splitlines()
    return any(re.search(rf"[/:]{re.escape(path)}(?:\.git)?/?$", u) for u in urls)


def project_name(cwd):
    """The main checkout's folder name, so a worktree reports its repo, not the worktree folder."""
    common = git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if common:
        common = common.rstrip("/")
        if os.path.basename(common) == ".git":
            return os.path.basename(os.path.dirname(common))
        return os.path.basename(common).removesuffix(".git")
    return os.path.basename(os.path.abspath(cwd or "."))


def main_checkout(cwd):
    """The main checkout's folder (also from a worktree), or None outside git."""
    common = git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir").rstrip("/")
    if not common:
        return None
    return os.path.dirname(common) if os.path.basename(common) == ".git" else common


def other_repo_folder(payload, cwd):
    """The folder of another repo that the command's last branch, worktree or PR step runs in, or None."""
    if payload.get("tool_name") != "Bash":
        return None
    found = None
    for masked, _, folder in segments_in_folders((payload.get("tool_input") or {}).get("command", ""), cwd):
        if NOOP_FLAG_RE.search(masked):
            continue
        if BRANCH_RE.match(masked) or WORKTREE_RE.match(masked) or PR_CMD_RE.match(masked):
            found = folder
    theirs = main_checkout(found) if found and os.path.isdir(found) else None
    if not theirs or os.path.realpath(theirs) == os.path.realpath(main_checkout(cwd) or cwd):
        return None
    return found


def bucket_rules():
    """[(name, [paths])] from the `focus` skill's config (`buckets`), or [] when there is none."""
    root = os.path.expanduser(os.environ.get("CLAUDE_FOCUS_DIR") or "~/.claude/focus")
    try:
        with open(os.path.join(root, "config.json"), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    rules = []
    for b in (data.get("buckets") or []) if isinstance(data, dict) else []:
        name = b.get("name") if isinstance(b, dict) else None
        if name and re.match(r"^[A-Za-z0-9_-]+$", name):
            rules.append((name, [p for p in b.get("paths") or [] if isinstance(p, str)]))
    return rules


def bucket_name(cwd):
    """The bucket (work, personal, ...) whose folder holds the repo, or None. The longest matching path wins.

    The main checkout's folder decides, so a worktree kept elsewhere still shows its repo's bucket.
    Opt-in: None unless TKRISZTIAN95_RENAME_BUCKET is 1, full or short.
    """
    if not bucket_style():
        return None
    best, best_len = None, -1
    for where in (main_checkout(cwd), cwd):
        if not where:
            continue
        where = os.path.realpath(os.path.expanduser(where))
        for name, paths in bucket_rules():
            for p in paths:
                p = os.path.realpath(os.path.expanduser(p)).rstrip(os.sep)
                if (where == p or where.startswith(p + os.sep)) and len(p) > best_len:
                    best, best_len = name, len(p)
        if best:
            return best
    return None


def bucket_style():
    """full, short, or None (tag off) from TKRISZTIAN95_RENAME_BUCKET."""
    return BUCKET_STYLES.get((os.environ.get(BUCKET_ENV_VAR) or "").strip().lower())


def short_bucket(name):
    """The shortest prefix no other bucket starts with: work -> w, personal -> p; work next to writing -> wo."""
    others = [n.lower() for n, _ in bucket_rules() if n.lower() != name.lower()]
    for i in range(1, len(name) + 1):
        if not any(o.startswith(name[:i].lower()) for o in others):
            return name[:i]
    return name


def bucket_tag(name):
    """The tag shown for a bucket, in the style TKRISZTIAN95_RENAME_BUCKET asks for."""
    if not name:
        return None
    return short_bucket(name) if bucket_style() == "short" else name


def label(cwd, tag=None):
    """`[tag] project`, or the bare project name when there is no tag. tag None: the repo's bucket; "none" hides it."""
    tag = bucket_tag(bucket_name(cwd)) if tag is None else tag
    project = project_name(cwd)
    return f"[{tag}] {project}" if tag and tag.lower() != "none" else project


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


def split_work_name(name):
    """(phase, PR status) of a name that ends in a work status, or (None, None)."""
    m = WORK_SUFFIX_RE.search(name or "")
    return (m.group(1), m.group(2)) if m else (None, None)


def is_final(status):
    return any((status or "").endswith(f" {s}") for s in FINAL_STATUSES)


def held_prs(cwd, name):
    """(newest PR or None, its status or None, [earlier PRs]) a work name of this repo holds, numbers as strings.

    Nothing for a review or game plan name, or a name of another repo: its numbers would point at the wrong PRs.
    """
    if not name or REVIEW_NAME_RE.search(name) or PLAN_NAME_RE.search(name):
        return None, None, []
    if not re.match(rf"(?:\[[^\]]*\] )?{re.escape(project_name(cwd))} (?:- |\()", name):
        return None, None, []
    m = WORK_SUFFIX_RE.search(name)
    if not m:
        return None, None, []
    newest = re.search(r"#(\d+)", m.group(2))
    return (newest.group(1) if newest else None), m.group(2), re.findall(r"#(\d+)", m.group(3))


def earlier_prs(numbers, status):
    """`numbers` once each, in order, without the PR that `status` names."""
    return [n for n in dict.fromkeys(numbers) if n and f"#{n}" not in status.split()]


def with_earlier(status, earlier):
    return f"{status}, after " + ", ".join(f"#{n}" for n in earlier) if earlier else status


def with_phase(phase, status):
    return f"{phase}, {status}" if phase else status


PHASE_HELP = (
    " Replace <phase> with what the session does now, 1-3 words, usually one of: "
    + ", ".join(PHASES)
    + ". Drop `<phase>, ` when the session only waits (a PR marked ready, waiting for reviewers)."
)


def ask(state, suggestion, name, key, apply_flags, notes="", phase=False):
    """The additionalContext that asks Claude to end its reply with the /rename line."""
    have = f'The current name is "{name}".' if name else "The session has no name the user set."
    keep = ""
    if name and not OBSOLETE_NAME_RE.search(name):
        keep = (
            " If the current name already has a ticket key or task words, keep them and change only what is "
            "out of date."
        )
    return (
        f"[rename-suggest] This session's work changed state ({state}). {have}{notes} The user runs several "
        "sessions in parallel and finds them by name. At the end of your reply, add one line they can copy: "
        f"`{suggestion}`. Replace <task> with 2-6 words on what the session does, from the PR title, the "
        "ticket or the conversation. Keep PR numbers and the status out of <task>; the status in parentheses "
        "names them."
        + (PHASE_HELP if phase else "")
        + (
            ""
            if key
            else " Add the ticket key before the task when the work has one (ABC-123, or #42 for a GitHub issue)."
        )
        + (" Replace #N with the PR number." if "#N" in suggestion else "")
        + keep
        + " Suggest it once; do not repeat it if ignored. If the user answers yes or asks you to rename, run "
        f'`python3 {os.path.abspath(__file__)} apply --task "<task>"'
        + apply_flags
        + "`, which writes the same name the way `/rename` does, and report the name it printed."
    )


def phase_hint(cwd, name, phase):
    """A work session moved to a new phase (plan mode, self-review, address-review, ci-triage ...)."""
    if name and OBSOLETE_NAME_RE.search(name):
        return ""  # a session to leave has no phase
    if name and (REVIEW_NAME_RE.search(name) or PLAN_NAME_RE.search(name)):
        return ""  # a review or a game plan has its own status, not a work phase
    if name and STATUS_SUFFIX_RE.search(name) and not WORK_SUFFIX_RE.search(name):
        return ""  # an investigation: it says so until the user turns it into work
    current_phase, pr_part = split_work_name(name)
    if current_phase == phase:
        return ""
    branch = git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
    if not pr_part:
        pr = None
        if branch and branch != "HEAD" and branch not in default_branches(cwd):
            pr = gh_pr(cwd) or continued_pr(cwd, branch)
        theirs, _ = someone_elses_pr(cwd, [pr])
        if theirs or gh_failures:
            return ""  # someone else's PR is not this user's work; no answer from GitHub: `no PR` would be a guess
        pr_part = pr_status(pr)
    if is_final(pr_part):
        return ""  # the PR is merged or closed: the work is over
    key = ticket_key(branch if branch != "HEAD" else "") or (
        ticket_key(STATUS_SUFFIX_RE.sub("", name)) if name else None
    )
    project = label(cwd)
    middle = f"{key} <task>" if key else "<task>"
    newest, _, earlier = held_prs(cwd, name)
    state = with_phase(phase, with_earlier(pr_part, earlier_prs([*earlier, newest], pr_part)))
    notes = f" The session moved to the `{phase}` phase."
    return ask(
        state,
        f"/rename {project} - {middle} ({state})",
        name,
        key,
        f' --kind work --phase "{phase}" --status "{pr_part}"',
        notes,
    )


def obsolete_hint(name):
    """The user said this is the wrong session: offer the name that says so."""
    if name and OBSOLETE_NAME_RE.search(name):
        return ""
    have = f'The current name is "{name}".' if name else "The session has no name the user set."
    return (
        "[rename-suggest] The user's prompt may say that this session is the wrong one for its work. If it does "
        "not (it is about code, or about another session), ignore this. "
        f"{have} The user runs several sessions in parallel and must see at a glance which one to leave. At the "
        f"end of your reply, add one line they can copy: `/rename {OBSOLETE_WORD} - <TICKET> <task> (now in <repo>)`. "
        "Take the ticket key and 2-6 task words from the current name or the conversation; leave the key out when "
        "there is none. Replace <repo> with the folder name of the repo the work belongs in; leave the brackets "
        "out when nobody knows it yet. Suggest it once. If the user answers yes or asks you to rename, run "
        f'`python3 {os.path.abspath(__file__)} apply --kind obsolete --task "<task>" --ticket <TICKET> --to <repo>` '
        "(drop the flags you have no value for), and report the name it printed."
    )


def hint(payload):
    evs = events(payload)
    if not evs:
        return ""
    cwd = payload.get("cwd") or os.getcwd()
    name = current_name(payload.get("transcript_path"))
    if evs[-1][0] == "obsolete":
        return obsolete_hint(name)
    elsewhere = other_repo_folder(payload, cwd)
    cwd = elsewhere or cwd  # work in another repo is named after that repo
    is_plan_name = bool(name and PLAN_NAME_RE.search(name))
    milestones = [e for e in evs if e[0] != "detached"]
    status, num, text, *rest = (milestones or evs)[-1]
    if status == "phase":
        return phase_hint(cwd, name, text)
    extra = rest[0] if rest else None
    continued = theirs = owner = me = None  # theirs: someone else's PR, so this is a review session
    if status == "detached":
        if is_plan_name or (name and WORK_SUFFIX_RE.search(name) and not name.rstrip().endswith("(no PR)")):
            return ""  # a look at some commit from a session that holds other work
        theirs, me = someone_elses_pr(cwd, (pr_for_commit(cwd, e[3]) for e in evs))
        if not theirs:
            return ""  # your own PR, a base commit, or no PR: nothing started
    elif status == "asked":
        pr_part = split_work_name(name)[1]
        bare = bool(name) and name.rstrip().endswith("(no PR)")
        if is_plan_name or (pr_part and not bare and not is_final(pr_part)):
            return ""  # the session holds other work that is still going on
        if extra and not holds_repo(cwd, extra):
            return ""  # a PR of another repo: this folder's name would be wrong
        asked = gh_pr(cwd, num, extra)
        me = gh_login(cwd) if asked else None
        if asked and login_of(asked.get("author")) == me:
            return ""  # your own PR
        theirs, status = asked, "reviewing"  # without an answer: the user asked for a review, so it is one
    elif status == "no PR" and extra:
        continued = continued_pr(cwd, *extra)
        theirs, me = someone_elses_pr(cwd, [continued or (pr_for_commit(cwd, extra[1]) if extra[1] else None)])
        if gh_failures and not theirs:
            return ""  # GitHub did not answer: `no PR`, or whose PR it is, would be a guess
    elif status in REVIEW_STATES:
        reviewed = gh_pr(cwd, num, extra)
        me = gh_login(cwd) if reviewed else None
        owner = pr_owner(reviewed, me)
        num = num or (reviewed or {}).get("number")
        text = f"{(reviewed or {}).get('headRefName') or ''} {(reviewed or {}).get('title') or ''}"
    elif status in ("merged", "closed") and num and name and REVIEW_NAME_RE.search(name):
        m = re.search(rf"({OWNER})PR #{num}(?!\d)", name)
        owner = m.group(1).removesuffix("'s ") if m else None
    if theirs:
        continued, status, num = None, "reviewing", theirs["number"]
    if status == "reviewing" and name and REVIEW_NAME_RE.search(name) and re.search(rf"PR #{num}(?!\d)", name):
        return ""  # already named after this PR
    if theirs:
        new_status = review_status(theirs, theirs["number"], me)
    else:
        new_status = pr_status(continued) if continued else status_text(status, num, owner)
    if status == "planning" and is_plan_name:
        return ""  # already a plan name; the later statuses come from the map and the watch
    if status == "published" and not is_plan_name:
        return ""  # an artifact outside a planning session says nothing about the session
    if new_status == "no PR" and name and WORK_SUFFIX_RE.search(name) and not is_final(split_work_name(name)[1]):
        return ""  # a new branch while the work in the name is still open: leave it
    review = status in REVIEW_STATES or (status in ("merged", "closed") and bool(name and REVIEW_NAME_RE.search(name)))
    plan = status in PLAN_STATES
    base_status, earlier = new_status, []
    if not (review or plan):
        newest, newest_status, earlier = held_prs(cwd, name)
        if num and str(num) in earlier and (status in FINAL_STATUSES or not is_final(newest_status)):
            return ""  # an earlier PR moved on; the name is about the newest one
        # Without a number the event is most likely about the newest PR, so that one is not an earlier PR.
        unnumbered = "#N" in base_status
        earlier = earlier_prs([*earlier, None if unnumbered else newest], base_status)
        new_status = with_earlier(base_status, earlier)
    if name and re.search(rf"[(,] ?{re.escape(new_status)}\)\s*$", name):
        return ""  # the name already ends with this status, with or without a phase
    if continued or theirs:
        pr = continued or theirs
        branch = pr.get("headRefName") or ""
        text = f"{pr.get('title') or ''} {text or ''}"
    elif status == "no PR":
        text = text or ""
        branch = text
    elif review or plan:
        branch = ""  # the local branch is not the reviewed PR's branch, nor a planning session's
    else:
        branch = git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
    key = ticket_key(branch, text) or (
        ticket_key(STATUS_SUFFIX_RE.sub("", name)) if (review or plan) and name else None
    )
    project = label(cwd)
    middle = f"{key} <task>" if key else "<task>"
    if review:
        middle = "review " + middle
    elif plan:
        middle = f"{PLAN_WORDS} " + middle
    # Work that is still going on names its phase: (implementing, no PR), (self-review, draft PR #42).
    phased = not (review or plan) and status not in FINAL_STATUSES
    shown = with_phase("<phase>", new_status) if phased else new_status
    notes = ""
    if continued:
        notes = (
            f" The new branch continues open PR #{continued['number']} (head `{continued.get('headRefName') or '?'}`,"
            f' "{continued.get("title") or ""}"), so the status is that PR\'s, not `no PR`.'
        )
    if theirs:
        notes = (
            f" The PR looked at is #{theirs['number']} by {pr_owner(theirs, me) or 'someone else'}"
            f' ("{theirs.get("title") or ""}"), not the user\'s own work, so this is a review session, not `no PR`.'
        )
    if earlier:
        notes += (
            f" This session already worked on PR {', '.join(f'#{n}' for n in earlier)}: keep `after ...` in the name, "
            "so the session is still found by those PRs. Keep the task words when the new work is the same topic."
        )
    if phased:
        current_phase = split_work_name(name)[0]
        if current_phase:
            notes += f" The current phase is `{current_phase}`; keep it if the session still does that."
    if plan:
        notes += (
            " This is a planning session: name the goal it plans (for example `checkout redesign`), not the "
            "planning; the name already says `game plan`."
        )
    flags = ""
    if theirs:
        flags = f" --kind review --pr {theirs['number']}"
    elif review:
        flags = f' --kind review --status "{new_status}"'
    elif plan:
        flags = f' --kind plan --status "{new_status}"'
    elif continued or phased or "#N" not in base_status:
        flags = f' --kind work --status "{base_status}"' + (' --phase "<phase>"' if phased else "")
    if elsewhere:
        flags += (f" --ticket '{key}'" if key else "") + f" --cwd {shlex.quote(elsewhere)}"
        notes += f" The work is in another repo than the session's folder, so the name says `{project_name(cwd)}`."
    return ask(new_status, f"/rename {project} - {middle} ({shown})", name, key, flags, notes, phase=phased)


def hook_main():
    global GH_TIMEOUT
    GH_TIMEOUT = 4
    if os.environ.get(ENV_VAR) == "0":
        return 0
    try:
        payload = json.load(sys.stdin)
        text = hint(payload)
    except Exception as exc:  # noqa: BLE001 - a hint hook must never break the session
        sys.stderr.write(f"rename-suggest hook: {type(exc).__name__}: {exc}, hint is OFF for this call\n")
        return 1
    if text:
        event = payload.get("hook_event_name") or "PostToolUse"
        out = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}
        print(json.dumps(out, ensure_ascii=False))
    return 0


# --- suggest / apply ------------------------------------------------------------------

TASK_MAX_WORDS = 6
UUID_RE = re.compile(r"^[0-9a-fA-F-]{8,64}$")


def gh_pr(cwd, num=None, repo=None):
    """PR_FIELDS of PR `num` (default: the current branch's) in `repo` (default: the one in `cwd`), or None."""
    args = [*([str(num)] if num else []), *(["--repo", repo] if repo else []), "--json", PR_FIELDS]
    try:
        obj = json.loads(gh_out(cwd, "pr", "view", *args) or "null")
    except ValueError:
        return None
    return obj if isinstance(obj, dict) and obj.get("number") else None


def gh_login(cwd):
    """The signed-in gh user's login in lower case (compare with `login_of`), or None."""
    return gh_out(cwd, "api", "user", "--jq", ".login").lower() or None


def login_of(obj):
    return str((obj or {}).get("login") or "").lower() or None


def pr_owner(pr, me):
    """The login to name in a review status, or None when the PR is yours or has no readable author."""
    login = str(((pr or {}).get("author") or {}).get("login") or "")
    if not login or login.lower() == me:
        return None
    login = login.removeprefix("app/").removesuffix("[bot]")
    return login if re.fullmatch(OWNER, login + "'s ") else None


def someone_elses_pr(cwd, prs):
    """(pr, me): the first of `prs` whose author is known and is not the signed-in `gh` user, else (None, me)."""
    me = None
    for pr in prs:
        if pr:
            me = me or gh_login(cwd)
            if me and pr_owner(pr, me):
                return pr, me
    return None, me


def review_status(pr, num, me):
    """<author>'s PR #N, commented on / changes requested on / approved <author>'s PR #N, or ... merged / closed.

    Without a known author, or on your own PR, it says `reviewing PR #N`, `approved PR #N` and so on.

    Mirrors GitHub: your latest approval or change request counts, a dismissal resets it, and a plain
    comment only counts when there is neither.
    """
    if not pr:
        return status_text("reviewing", num)
    n, owner = pr["number"], pr_owner(pr, me)
    state = str(pr.get("state") or "").upper()
    if state == "MERGED":
        return status_text("merged", n, owner)
    if state == "CLOSED":
        return status_text("closed", n, owner)
    verdict, commented = None, False
    for rv in pr.get("reviews") or []:
        if me and login_of(rv.get("author")) != me:
            continue
        st = str(rv.get("state") or "").upper()
        if st in ("APPROVED", "CHANGES_REQUESTED"):
            verdict = "approved" if st == "APPROVED" else "changes"
        elif st == "DISMISSED":
            verdict = None
        elif st == "COMMENTED":
            commented = True
    if not me:
        return status_text("reviewing", n, owner)  # cannot tell whose reviews these are
    return status_text(verdict or ("commented" if commented else "reviewing"), n, owner)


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


def clean_phase(phase):
    """1-3 words, or "" for none. "none" or "-" drops the phase; commas and brackets would break the status."""
    p = " ".join(re.sub(r"[^A-Za-z -]", " ", phase or "").split()[:3])
    return "" if p.lower() in ("", "none", "-") else p[:24].rstrip(" -")


def clean_task(task, key, kind="work"):
    """2-6 plain words: no ticket key, PR number, status or conventional-commit prefix, one space between words."""
    t = STATUS_SUFFIX_RE.sub("", task or "")
    t = re.sub(r"^\s*[a-z]+(?:\([^)]*\))?!?:\s*", "", t)  # feat(x): ...
    t = re.sub(
        rf"(?<![A-Za-z0-9])(?:{OWNER})?(?:PR|MR)\s*#?\d+(?![0-9])", " ", t, flags=re.I
    )  # the status names the PR
    if kind == "review":
        t = re.sub(r"^\s*review(?:ing)?\b\s*:?", "", t, flags=re.I)  # the name adds "review"
    if kind == "plan":
        t = re.sub(r"^\s*(?:game[\s-]*plan|plan(?:ning)?)\b\s*(?:for\b|:)?", "", t, flags=re.I)  # the name adds it
    if key:
        t = re.sub(rf"(?<![A-Za-z0-9]){re.escape(key)}(?![0-9])[\s:,-]*", "", t, flags=re.I)
    t = re.sub(r"[\s\-\u2013\u2014:|]+$", "", re.sub(r"^[\s\-\u2013\u2014:|]+", "", t))
    words = t.split()
    return " ".join(words[:TASK_MAX_WORDS])


def build_obsolete(cwd, task, key=None, to=None, current=None):
    """The name of a session to leave. No project or bucket: the word in front is the point."""
    current = current or ""
    held = STATUS_SUFFIX_RE.sub("", current)
    branch = git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
    key = key or ticket_key(held) or ticket_key(branch)
    if not clean_task(task, key) and " - " in held:  # the task words the current name already has
        task = re.sub(rf"^(?:review|{PLAN_WORDS})\b", "", held.split(" - ", 1)[1])
    task = clean_task(task, key)
    to = re.sub(r"[^\w.-]", "", os.path.basename((to or "").strip().rstrip("/")))
    status = f"now in {to}" if to else ""
    name = " - ".join(x for x in (OBSOLETE_WORD, " ".join(x for x in (key, task) if x)) if x)
    name += f" ({status})" if status else ""
    return {
        "name": name,
        "rename": f"/rename {name}",
        "kind": "obsolete",
        "ticket": key,
        "task": task,
        "status": status,
        "needs_task": not (task or key),
    }


def build(cwd, task, key=None, status=None, kind="auto", num=None, current=None, phase=None, bucket=None, after=None):
    cwd = os.path.abspath(cwd or os.getcwd())
    branch = git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
    pr = me = None
    if kind not in ("investigate", "plan") and (status is None or num):
        pr = gh_pr(cwd, num)
        if not pr and not num and branch and branch != "HEAD":
            pr = continued_pr(cwd, branch)  # a local branch that rebases or fixes another branch's PR
        elif not pr and not num and branch == "HEAD":
            pr = pr_for_commit(cwd, "HEAD")  # a detached review worktree at a PR's head
    newest, newest_status, earlier = held_prs(cwd, current)
    if kind in ("auto", "work") and status is None and not pr and not num and newest:
        # Back on the default branch after the cleanup, or no answer from GitHub: the PR in the name still counts.
        if gh_failures or branch in default_branches(cwd):
            pr = gh_pr(cwd, newest)
            status = None if pr else newest_status
    if pr and kind in ("auto", "review"):
        me = gh_login(cwd)
    if kind == "auto" and not pr and not num and current and PLAN_NAME_RE.search(current):
        kind = "plan"  # a planning session keeps its kind until a PR of its own appears
    if kind == "auto":
        author = login_of((pr or {}).get("author"))
        if num:  # --pr names a PR the branch does not hold: a review, unless it is your own
            kind = "work" if me and author == me else "review"
        else:
            kind = "review" if me and author and author != me else "work"
    if kind == "review":
        status = status or review_status(pr, num or (pr or {}).get("number"), me)
        key = key or ticket_key((pr or {}).get("headRefName", ""), (pr or {}).get("title", ""))
    elif kind == "investigate":
        status = status or "investigating"
        key = key or ticket_key(branch)
    elif kind == "plan":
        if not status:  # keep the plan status the current name has, so a re-run does not reset it
            m = PLAN_SUFFIX_RE.search(current or "") if current and PLAN_NAME_RE.search(current) else None
            status = m.group(1) if m else "planning"
        key = key or ticket_key(STATUS_SUFFIX_RE.sub("", current or "")) or ticket_key(branch)
    else:
        status = status or pr_status(pr)
        key = key or ticket_key((pr or {}).get("headRefName") or branch, (pr or {}).get("title", ""))
        earlier = [*earlier, newest]
        m = FULL_STATUS_RE.match(status)
        if m:  # --status "planning, no PR, after #42": the phase and the earlier PRs came with it
            phase = m.group(1) if phase is None else phase
            status = m.group(2)
            earlier = re.findall(r"\d+", m.group(3)) or earlier
        if after is not None:
            earlier = re.findall(r"\d+", after)
        earlier = earlier_prs(earlier, status)
        if phase is None and current and not (REVIEW_NAME_RE.search(current) or PLAN_NAME_RE.search(current)):
            phase = split_work_name(current)[0]  # keep the phase the name has, so a re-run does not drop it
        phase = clean_phase(phase)
        if is_final(status):
            phase = ""  # merged or closed: the work is over
    # Task words that only repeated the kind, key or PR number fall back to the PR title.
    task = clean_task(task, key, kind) or clean_task((pr or {}).get("title", ""), key, kind)
    project = project_name(cwd)
    if bucket is None:  # from the folder rules, in the style the env var asks for
        bucket = bucket_name(cwd)
        tag = bucket_tag(bucket)
    elif bucket.lower() == "none":
        bucket = tag = None
    else:  # --bucket: shown as given
        tag = bucket
    shown_project = label(cwd, tag or "none")
    lead = {"review": "review", "plan": PLAN_WORDS}.get(kind, "")
    middle = " ".join(x for x in (lead, key, task) if x)
    phase = phase if kind == "work" else ""
    earlier = earlier if kind == "work" else []
    shown = with_phase(phase, with_earlier(status, earlier))
    name = f"{shown_project} - {middle} ({shown})" if middle else f"{shown_project} ({shown})"
    return {
        "name": name,
        "rename": f"/rename {name}",
        "kind": kind,
        "project": project,
        "bucket": bucket,
        "ticket": key,
        "task": task,
        "status": status,
        "phase": phase or None,
        "earlier_prs": [int(n) for n in earlier],
        "branch": branch,
        "pr": (pr or {}).get("number") or (int(num) if num else None),
        "pr_title": (pr or {}).get("title"),
        "pr_author": login_of((pr or {}).get("author")),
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

    ap = argparse.ArgumentParser(
        description="Session names in one format: [bucket] <Project> - [review | game plan] <TICKET> <task> ([<phase>, ]<status>)"
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("hook", help="PostToolUse and UserPromptSubmit hook; reads the payload on stdin")
    for c in ("suggest", "apply"):
        p = sub.add_parser(c)
        p.add_argument("--task", default="", help="2-6 words on what the session does")
        p.add_argument("--ticket", default=None, help="ticket key, when the branch and PR title name none")
        p.add_argument("--status", default=None, help="override the status read from gh")
        p.add_argument(
            "--phase",
            default=None,
            help="work only: what the session does now (" + ", ".join(PHASES) + "); "
            'shown as "(<phase>, <status>)". Default: the current name\'s phase. "none" drops it',
        )
        p.add_argument(
            "--kind",
            default="auto",
            choices=KINDS,
            help="work: your branch and PR; review: someone else's PR; investigate: no PR planned; "
            "plan: a planning session (game-plan); obsolete: a session to leave (see --to); auto (default): review when the PR's author is not you, "
            "plan when the current name is a plan name and there is no PR, else work",
        )
        p.add_argument(
            "--bucket",
            default=None,
            help="tag shown before the project, as given: [work], [p]. Default: none, or with "
            "TKRISZTIAN95_RENAME_BUCKET=1 (full name) or =short ([w] / [p]) the bucket whose folder holds "
            "the repo, from ~/.claude/focus/config.json (the focus skill's buckets). none hides it",
        )
        p.add_argument("--pr", default=None, type=int, help="the PR the session is about, when it is not the branch's")
        p.add_argument(
            "--after",
            default=None,
            help='work only: earlier PRs of this session, "42, 43", shown as "(draft PR #45, after #42, #43)". '
            'Default: the PRs the current name holds. "none" drops them',
        )
        p.add_argument("--to", default=None, help="obsolete only: the repo the work went to, shown as (now in <repo>)")
        p.add_argument("--cwd", default=None)
        if c == "apply":
            p.add_argument(
                "--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("CLAUDE_SESSION_ID")
            )
    args = ap.parse_args(argv)
    if args.cmd == "hook":
        return hook_main()
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("CLAUDE_SESSION_ID")
    if args.cmd == "apply":
        sid = args.session
    current = current_name(transcript_for(sid or ""))
    if args.kind == "obsolete":
        out = build_obsolete(os.path.abspath(args.cwd or os.getcwd()), args.task, args.ticket, args.to, current)
    else:
        out = build(
            *(args.cwd, args.task, args.ticket, args.status, args.kind, args.pr),
            *(current, args.phase, args.bucket, args.after),
        )
    out["current"] = current
    out["up_to_date"] = out["current"] == out["name"]
    if args.cmd == "apply":
        if out["needs_task"]:
            raise SystemExit('rename-suggest: no task words; pass --task "<2-6 words>"')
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
