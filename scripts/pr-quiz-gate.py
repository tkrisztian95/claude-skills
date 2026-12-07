#!/usr/bin/env python3
"""PreToolUse hard gate for the pr-quiz skill.

Blocks marking a PR ready for review or approving it while the PR's effective
pr-quiz mode is `hard` and the quiz is not satisfied for the PR's current head
commit. The mode, the rules and the log are owned by the pr-quiz resolver,
skills/productivity/pr-quiz/scripts/pr_quiz.py; this hook only asks it:

  pr_quiz.py status --repo OWNER/NAME --pr N
    -> {"mode": "off|soft|hard", "satisfied": bool, "via": "pass|skip|null", ...}

Gated tool calls:
  - Bash: `gh pr ready [N|URL|branch]` (not `--undo`),
          `gh pr review [N|URL|branch] --approve|-a`,
          `gh api graphql` with markPullRequestReadyForReview, or
          addPullRequestReview / submitPullRequestReview with event APPROVE,
          `gh api repos/O/R/pulls/N/reviews[/ID/events]` with event=APPROVE.
  - MCP (github/github-mcp-server tool names, any server prefix):
          pull_request_review_write (method create|submit_pending, event APPROVE),
          create_pull_request_review, create_and_submit_pull_request_review,
          submit_pending_pull_request_review (event APPROVE),
          update_pull_request with draft=false.

Order, cheapest first: is the call gated (parse only), can the mode be hard at
all (env PR_QUIZ_MODE=hard, or a pr-quiz.json that mentions "hard"; no
subprocess), then resolve the repo and PR (`gh` only when the command does not
name both), then `pr_quiz.py status`.

Exit codes:
  0  allow (not gated, mode off/soft, quiz satisfied by a pass or a logged skip);
  2  block: mode is hard and the quiz is not satisfied (reason on stderr);
  1  fail open: anything went wrong (resolver missing, gh failed, no network,
     bad JSON, timeout). The first stderr line is
     "pr-quiz gate: <reason>, gate is OFF for this call", which Claude Code shows
     as a non-blocking hook error. An internal error never exits 2.
"""

import importlib.util
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RESOLVER = os.path.join(ROOT, "skills", "productivity", "pr-quiz", "scripts", "pr_quiz.py")
CONFIG_NAME = "pr-quiz.json"
DEADLINE = 12.0  # seconds; the hook timeout in hooks/hooks.json is 15
START = time.monotonic()

PR_URL_RE = re.compile(r"^https?://[^/]+/([^/]+/[^/]+)/pull/(\d+)(?:[/?#].*)?$")
REST_REVIEW_RE = re.compile(r"^/?repos/([^/]+)/([^/]+)/pulls/(\d+)/reviews(?:/\d+/events)?/?$")
APPROVE_RE = re.compile(r"""\bevent\b["']?\s*[:=]\s*\\?["']?APPROVE\b""", re.I)
MCP_REVIEW_TOOLS = {
    "create_pull_request_review",
    "create_and_submit_pull_request_review",
    "submit_pending_pull_request_review",
}


class FailOpen(Exception):
    """Internal error: allow the call and say the gate is off."""


def fail_open(reason):
    sys.stderr.write(f"pr-quiz gate: {reason}, gate is OFF for this call\n")
    return 1


# --- running things ------------------------------------------------------------


def remaining():
    left = DEADLINE - (time.monotonic() - START)
    if left <= 0.5:
        raise FailOpen("timed out")
    return left


def run(argv, cwd, what):
    try:
        proc = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=min(remaining(), 8.0))
    except FileNotFoundError as exc:
        raise FailOpen(f"{what}: {argv[0]} not found") from exc
    except subprocess.TimeoutExpired as exc:
        raise FailOpen(f"{what} timed out") from exc
    except OSError as exc:
        raise FailOpen(f"{what} failed ({exc.__class__.__name__})") from exc
    if proc.returncode != 0:
        detail = ""
        try:  # pr_quiz.py prints {"error": ..., "message": ...} on stdout
            detail = str(json.loads(proc.stdout).get("message") or "")
        except (ValueError, AttributeError):
            pass
        lines = (detail or proc.stderr or proc.stdout).strip().splitlines()
        raise FailOpen(f"{what} failed (exit {proc.returncode}{': ' + lines[0][:160] if lines else ''})")
    return proc.stdout


def run_json(argv, cwd, what):
    out = run(argv, cwd, what)
    try:
        data = json.loads(out)
    except ValueError as exc:
        raise FailOpen(f"{what} printed unparsable JSON") from exc
    if not isinstance(data, dict):
        raise FailOpen(f"{what} printed unexpected JSON")
    return data


# --- parsing commands ------------------------------------------------------------


def load_shell_parser():
    """The shell splitter of consent-gate.py: compound commands, $(...), bash -c, heredocs."""
    path = os.path.join(HERE, "consent-gate.py")
    spec = importlib.util.spec_from_file_location("consent_gate", path) if os.path.isfile(path) else None
    if spec is None or spec.loader is None:
        raise FailOpen(f"command parser not found at {path}")
    try:
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception as exc:  # noqa: BLE001
        raise FailOpen(f"cannot load the command parser at {path} ({exc.__class__.__name__})") from exc
    return mod


def fields(args):
    """gh api -f/-F/--field/--raw-field key=value pairs."""
    out = {}
    for i, a in enumerate(args):
        val = None
        if a in ("-f", "-F", "--field", "--raw-field") and i + 1 < len(args):
            val = args[i + 1]
        elif a.startswith(("--field=", "--raw-field=")):
            val = a.split("=", 1)[1]
        elif re.match(r"^-[fF].+", a):
            val = a[2:]
        if val and "=" in val:
            k, v = val.split("=", 1)
            out[k] = v
    return out


class Target:
    """A gated call: a label for messages, plus what is known of repo and PR."""

    def __init__(self, label, cwd, repo=None, pr=None, selector=None, node_id=None, repo_from_cwd=False):
        self.label = label
        self.cwd = cwd
        self.repo = repo
        self.pr = pr
        self.selector = selector  # N, URL or branch for `gh pr view`
        self.node_id = node_id  # GraphQL node id of a PullRequest or PullRequestReview
        self.repo_from_cwd = repo_from_cwd


def classify_gh_pr(sub, args, cwd, parser):
    value_flags = ("-R", "--repo", "-b", "--body", "-F", "--body-file")
    if sub == "ready":
        if "--undo" in args:
            return None
        label = "gh pr ready"
    elif sub == "review":
        if not any(a in ("-a", "--approve") for a in args):
            return None
        label = "gh pr review --approve"
    else:
        return None
    repo = parser.flag_value(args, ("-R", "--repo"))
    pos = parser.positionals(args, value_flags)
    selector = pos[0] if pos else None
    t = Target(label, cwd, repo=repo, selector=selector)
    if selector:
        m = PR_URL_RE.match(selector)
        if m:
            t.repo, t.pr = m.group(1), int(m.group(2))
        elif selector.isdigit() and repo:
            t.pr = int(selector)
    if t.repo and t.repo.count("/") == 2:  # HOST/OWNER/NAME
        t.repo = t.repo.split("/", 1)[1]
    return t


def classify_gh_api(args, raw_command, cwd, parser):
    rest = args[1:]
    endpoint = (
        parser.positionals(
            rest,
            (
                "-X",
                "--method",
                "-H",
                "--header",
                "-f",
                "-F",
                "--field",
                "--raw-field",
                "--input",
                "-q",
                "--jq",
                "-t",
                "--template",
                "--hostname",
                "--cache",
            ),
        )
        or [""]
    )[0]
    method = (parser.flag_value(rest, ("-X", "--method")) or "").upper()
    if method == "GET":
        return None
    flds = fields(rest)
    text = " ".join(rest) + "\n" + parser.referenced_files(rest) + "\n" + raw_command
    if endpoint.strip("/") == "graphql":
        ready = re.search(r"\bmarkPullRequestReadyForReview\b", text)
        approve = re.search(r"\b(?:addPullRequestReview|submitPullRequestReview)\b", text) and (
            re.search(r"\bevent\s*:\s*APPROVE\b", text) or any(v.upper() == "APPROVE" for v in flds.values())
        )
        if not (ready or approve):
            return None
        label = "gh api graphql " + ("markPullRequestReadyForReview" if ready else "review APPROVE")
        node = None
        m = re.search(r"\bpullRequest(?:Review)?Id\s*:\s*(?:\\?\"([^\"\\]+)\\?\"|(\$\w+))", text)
        if m and m.group(1):
            node = m.group(1)
        elif m and m.group(2):
            node = flds.get(m.group(2)[1:])
        if not node:
            node = flds.get("pullRequestId") or flds.get("pullRequestReviewId")
        if not node:
            raise FailOpen(f"`{label}`: cannot find the pull request id in the command")
        return Target(label, cwd, node_id=node)
    m = REST_REVIEW_RE.match(endpoint)
    if not m:
        return None
    if not (APPROVE_RE.search(text) or flds.get("event", "").upper() == "APPROVE"):
        return None
    owner, name, pr = m.groups()
    t = Target("gh api pulls/reviews APPROVE", cwd, pr=int(pr))
    if "{" in owner or "{" in name or ":" in owner:
        t.repo_from_cwd = True  # gh fills {owner}/{repo} from the current repo
    else:
        t.repo = f"{owner}/{name}"
    return t


def bash_targets(command, cwd):
    if not re.search(r"\bgh\b", command):
        return []  # nothing to parse; keep the common case fast
    parser = load_shell_parser()
    parser.CWD = cwd  # referenced_files() reads -F @file / --input paths relative to it
    found = []
    for argv in parser.simple_commands(command):
        prog, args = argv[0], argv[1:]
        if prog == "cd" and args:
            cwd = os.path.normpath(os.path.join(cwd, os.path.expanduser(args[0])))
            parser.CWD = cwd
            continue
        if prog != "gh" or not args:
            continue
        hit = None
        if args[0] == "pr" and len(args) > 1:
            hit = classify_gh_pr(args[1], args[2:], cwd, parser)
        elif args[0] == "api":
            hit = classify_gh_api(args, command, cwd, parser)
        if hit:
            found.append(hit)
    return found


def mcp_targets(tool_name, tool_input, cwd):
    tool = tool_name.rsplit("__", 1)[-1]
    ti = tool_input if isinstance(tool_input, dict) else {}
    event = str(ti.get("event") or "").upper()
    if tool == "pull_request_review_write":
        gated = str(ti.get("method") or "") in ("create", "submit_pending") and event == "APPROVE"
    elif tool in MCP_REVIEW_TOOLS:
        gated = event == "APPROVE"
    elif tool == "update_pull_request":
        gated = ti.get("draft") is False or str(ti.get("draft")).lower() == "false"
    else:
        gated = False
    if not gated:
        return []
    owner, name, raw_pr = ti.get("owner"), ti.get("repo"), ti.get("pullNumber")
    if raw_pr is None or isinstance(raw_pr, bool) or not str(raw_pr).strip().isdigit():
        raise FailOpen(f"`{tool}`: no pullNumber in the tool input")
    pr = int(str(raw_pr).strip())
    if not owner or not name:
        raise FailOpen(f"`{tool}`: no owner/repo in the tool input")
    return [Target(tool_name, cwd, repo=f"{owner}/{name}", pr=pr)]


# --- cheap check: can the mode be hard at all? ------------------------------------


def mentions_hard(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return "hard" in fh.read(1 << 20)
    except FileNotFoundError:
        return False
    except OSError:
        return True  # unreadable: let the resolver decide


def project_config(cwd):
    d = os.path.abspath(cwd)
    while True:
        cand = os.path.join(d, ".claude", CONFIG_NAME)
        if os.path.exists(cand):
            return cand
        if os.path.exists(os.path.join(d, ".git")):
            return None
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def can_be_hard(cwd):
    if os.environ.get("PR_QUIZ_MODE", "").strip().lower() == "hard":
        return True
    if mentions_hard(os.path.join(os.path.expanduser("~"), ".claude", CONFIG_NAME)):
        return True
    proj = project_config(cwd)
    return bool(proj and mentions_hard(proj))


# --- resolving the PR ----------------------------------------------------------------


def resolve(t):
    if t.node_id:
        q = (
            "query($id: ID!) { node(id: $id) { "
            "... on PullRequest { number repository { nameWithOwner } } "
            "... on PullRequestReview { pullRequest { number repository { nameWithOwner } } } } }"
        )
        data = run_json(
            ["gh", "api", "graphql", "-f", "query=" + q, "-f", "id=" + t.node_id],
            t.cwd,
            "gh api graphql (resolve PR id)",
        )
        node = ((data.get("data") or {}).get("node")) or {}
        node = node.get("pullRequest") or node
        try:
            t.repo, t.pr = node["repository"]["nameWithOwner"], int(node["number"])
        except (KeyError, TypeError, ValueError) as exc:
            raise FailOpen(f"cannot resolve pull request id {t.node_id}") from exc
        return
    if t.repo_from_cwd:
        t.repo = run(
            ["gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"], t.cwd, "gh repo view"
        ).strip()
        if not re.match(r"^[^/\s]+/[^/\s]+$", t.repo):
            raise FailOpen("gh repo view printed no OWNER/NAME")
        return
    if t.repo and t.pr:
        return
    argv = ["gh", "pr", "view"] + ([t.selector] if t.selector else []) + (["-R", t.repo] if t.repo else [])
    data = run_json(argv + ["--json", "number,url"], t.cwd, "gh pr view")
    m = PR_URL_RE.match(str(data.get("url") or ""))
    if not m:
        raise FailOpen("gh pr view returned no PR url")
    t.repo, t.pr = m.group(1), int(m.group(2))


# --- the decision ----------------------------------------------------------------------


def resolver(*args, cwd):
    if not os.path.isfile(RESOLVER):
        raise FailOpen(f"pr-quiz resolver not found at {RESOLVER}")
    return run_json([sys.executable, RESOLVER] + list(args), cwd, "pr_quiz.py " + args[0])


def changed_lines(pr):
    try:
        if "changed_lines" in pr:
            return int(pr["changed_lines"])
        return int(pr.get("additions", 0)) + int(pr.get("deletions", 0))
    except (TypeError, ValueError):
        return None


def describe_rule(rule, pr):
    if isinstance(rule, str):
        return rule
    if not isinstance(rule, dict):
        return json.dumps(rule)
    when = rule.get("when")
    if not isinstance(when, dict):
        when = {}
    lines, files, parts = changed_lines(pr), pr.get("files"), []
    nfiles = pr.get("changed_files", len(files) if isinstance(files, list) else files)
    for key, val in when.items():
        if key == "min_changed_lines":
            parts.append(f"{lines if lines is not None else '?'} changed lines ≥ {val}")
        elif key == "max_changed_lines":
            parts.append(f"{lines if lines is not None else '?'} changed lines ≤ {val}")
        elif key == "min_files":
            parts.append(f"{nfiles if nfiles is not None else '?'} files ≥ {val}")
        elif key == "paths":
            parts.append("a changed file matches " + ", ".join(map(str, val if isinstance(val, list) else [val])))
        elif key == "labels":
            parts.append("label " + ", ".join(map(str, val if isinstance(val, list) else [val])))
        elif key == "base":
            parts.append(f"base branch {val}")
        else:
            parts.append(f"{key} {val}")
    return f"{rule.get('mode', '?')}: " + (" and ".join(parts) or "rule matched")


def why_hard(status, t):
    # Newer resolvers put matched_rules and pr in `status`; older ones need a `mode` call.
    rules, pr = status.get("matched_rules"), status.get("pr")
    if not isinstance(rules, list) or not isinstance(pr, dict):
        try:
            info = resolver("mode", "--repo", t.repo, "--pr", str(t.pr), "--cwd", t.cwd, cwd=t.cwd)
            rules, pr = info.get("matched_rules"), info.get("pr")
        except FailOpen:
            return "matched rules unavailable"
    pr = pr if isinstance(pr, dict) else {}
    hard = [r for r in (rules or []) if not isinstance(r, dict) or r.get("mode") == "hard"]
    if hard:
        return "; ".join(describe_rule(r, pr) for r in hard)
    src = " (PR_QUIZ_MODE=hard)" if os.environ.get("PR_QUIZ_MODE", "").lower() == "hard" else ""
    return f"hard: base mode is hard{src}"


def skip_setting(status, t):
    """The effective allow_skip_in_hard (true, false or "never"), or None when it cannot be read.

    Newer resolvers report it in `status`; older ones need a `config` call."""
    if "allow_skip_in_hard" in status:
        return status["allow_skip_in_hard"]
    try:
        cfg = resolver("config", "--cwd", t.cwd, cwd=t.cwd).get("effective")
    except FailOpen:
        return None
    return cfg.get("allow_skip_in_hard") if isinstance(cfg, dict) else None


def check(t):
    status = resolver("status", "--repo", t.repo, "--pr", str(t.pr), cwd=t.cwd)
    mode = status.get("mode")
    if mode not in ("off", "soft", "hard"):
        raise FailOpen(f"pr_quiz.py status returned no valid mode ({mode!r})")
    if mode != "hard":
        return None
    satisfied = status.get("satisfied")
    if not isinstance(satisfied, bool):
        raise FailOpen("pr_quiz.py status returned no 'satisfied' flag")
    if satisfied:
        return None  # a pass, or a skip with the user's reason (visible in the log and the retro)
    head = str(status.get("head_sha") or "")[:7] or "?"
    if skip_setting(status, t) == "never":
        skip = (
            'Skipping is disabled (allow_skip_in_hard is "never"): only a pass unblocks this action, and '
            "a logged skip does not count."
        )
    else:
        skip = (
            "If the user explicitly says to skip the quiz, /pr-quiz logs the skip (with the user's own reason "
            "unless allow_skip_in_hard is true), and that skip is visible in the quiz log and the session retro."
        )
    return (
        f"pr-quiz gate: blocked `{t.label}` on {t.repo} PR {t.pr}. Mode is hard ({why_hard(status, t)}) and "
        f"the quiz is not passed for the current head commit {head}.\n"
        f"Run /pr-quiz for {t.repo} PR {t.pr} first. This action stays blocked until the user passes it. A pass "
        f"is tied to the head commit, so a new push needs a new pass. {skip} Do not edit the pr-quiz config or "
        "log, write a reason for the user, or reword the command to get past this gate. If you are a "
        "subagent, stop and report this to your caller.\n"
    )


def main():
    try:
        try:
            payload = json.load(sys.stdin)
        except ValueError as exc:
            raise FailOpen("hook input is not JSON") from exc
        if not isinstance(payload, dict):
            raise FailOpen("hook input is not a JSON object")
        cwd = payload.get("cwd") or os.getcwd()
        tool = payload.get("tool_name") or ""
        tool_input = payload.get("tool_input")
        if tool == "Bash":
            command = (tool_input or {}).get("command") if isinstance(tool_input, dict) else None
            targets = bash_targets(command, cwd) if isinstance(command, str) else []
        elif tool.startswith("mcp__"):
            targets = mcp_targets(tool, tool_input, cwd)
        else:
            targets = []
        if not targets:
            return 0
        if not any(can_be_hard(t.cwd) for t in targets):
            return 0
        blocks = []
        for t in targets:
            resolve(t)
            msg = check(t)
            if msg:
                blocks.append(msg)
    except FailOpen as exc:
        return fail_open(str(exc))
    except Exception as exc:  # noqa: BLE001 - never block on an internal error
        return fail_open(f"internal error ({exc.__class__.__name__})")
    if blocks:
        sys.stderr.write("".join(blocks))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
