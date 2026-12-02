#!/usr/bin/env python3
"""PreToolUse readiness gate: no "ready for review" or approval over open items.

Before Claude marks a PR ready for review or approves it, this hook checks the
PR for two things the user should see first:

  (i)  unticked checkboxes (`- [ ]`) in the PR body that are neither a
       post-merge / after-deploy item nor linked to a ticket (an issue or
       tracker URL, a `#N` or `owner/repo#N` cross-ref, or an id like ABC-123).
       A box is post-merge when its own text says so ("after deploy", "post-merge",
       "once merged", "in prod") or when it sits under a heading that does
       ("## Post-merge checks"). Boxes in code fences and HTML comments are skipped.
  (ii) CI: any check that `gh pr checks` reports as failing, cancelled or pending.

If either list is non-empty, the call is blocked (exit 2) with both lists, and
Claude is told to show them to the user and ask. It passes when the user's
latest message names the action together with an override word ("mark ready
anyway", "approve it regardless", "ignore the lint failure and approve"), or is
a yes to a question of Claude's that named the action with such a word ("CI is
pending. Mark PR 12 ready anyway?" — "yes"). A question is not an override.

Gated calls are the same as for pr-quiz-gate.py, whose parser this reuses:
`gh pr ready` (not `--undo`), `gh pr review --approve`, the GraphQL and REST
forms, and the GitHub MCP server's review tools and `update_pull_request` with
`draft: false`. Consent words are read with consent-gate.py's helpers.

On by default; TKRISZTIAN95_READY_GATE=0 turns it off.

Exit codes: 0 allow; 2 block (reason on stderr); 1 fail open: anything went
wrong (gh missing or failing, no network, bad JSON, timeout). The first stderr
line is then "ready gate: <reason>, gate is OFF for this call", which Claude
Code shows as a non-blocking hook error. If only one of the two checks fails,
the other still runs and the failure is noted in the message. An internal error
never exits 2.
"""

import importlib.util
import json
import os
import re
import subprocess
import sys

ENV_VAR = "TKRISZTIAN95_READY_GATE"
HERE = os.path.dirname(os.path.abspath(__file__))

BOX_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\[ \]\s+(.*\S)\s*$")
HEADING_RE = re.compile(r"^\s*(?:#{1,6}\s+(.*\S)|\*\*([^*]+)\*\*:?\s*$|__([^_]+)__:?\s*$)")
FENCE_RE = re.compile(r"^\s*(?:```|~~~)")
POST_MERGE_RE = re.compile(
    r"\b(?:post[- ]?(?:merge|deploy(?:ment)?|release)|after\s+(?:the\s+)?(?:merge|merging|deploy(?:ment|ing)?|"
    r"release|releasing|rollout|roll-?out|it\s+(?:merges|is\s+merged|ships|is\s+deployed))|"
    r"once\s+(?:it\s+is\s+|it's\s+)?(?:merged|deployed|released|live|shipped)|"
    r"(?:on|in)\s+prod(?:uction)?\b|after\s+go[- ]live)", re.I)
TICKET_RE = re.compile(
    r"https?://\S+/(?:issues?|browse|tickets?|workitems?|work_items?)/\S+|"
    r"(?<![\w&])(?:[\w.-]+/[\w.-]+)?#\d+\b|"
    r"\b(?!(?:UTF|SHA|ISO|RFC|HTTP|TLS|MD|ES|CVE|PEP)-)[A-Z][A-Z0-9]{1,9}-\d{1,7}\b")
OVERRIDE_RE = re.compile(
    r"\b(?:anyway|anyhow|regardless|despite|even\s+(?:though|if|with)|override|ignor(?:e|ing)|nonetheless|"
    r"all\s+the\s+same|as\s+is)\b", re.I)
CHECK_FAILING = {"fail", "cancel"}
CHECK_PENDING = {"pending"}


class FailOpen(Exception):
    """Internal error: allow the call and say the gate is off."""


def load(name, filename):
    path = os.path.join(HERE, filename)
    spec = importlib.util.spec_from_file_location(name, path) if os.path.isfile(path) else None
    if spec is None or spec.loader is None:
        raise FailOpen(f"helper not found at {path}")
    try:
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception as exc:  # noqa: BLE001
        raise FailOpen(f"cannot load {path} ({exc.__class__.__name__})")
    return mod


# --- the PR body ----------------------------------------------------------------------


def open_boxes(body):
    """Unticked boxes that are not post-merge and not linked to a ticket, in order."""
    out, heading, fenced = [], "", False
    text = re.sub(r"<!--[\s\S]*?-->", "", body or "")
    for line in text.splitlines():
        if FENCE_RE.match(line):
            fenced = not fenced
            continue
        if fenced:
            continue
        h = HEADING_RE.match(line)
        if h:
            heading = next(g for g in h.groups() if g)
            continue
        m = BOX_RE.match(line)
        if not m:
            continue
        item = m.group(1)
        if POST_MERGE_RE.search(item) or POST_MERGE_RE.search(heading) or TICKET_RE.search(item):
            continue
        out.append(item)
    return out


# --- CI -------------------------------------------------------------------------------


def checks(quiz, t):
    """(failing, pending) check names. `gh pr checks` exits non-zero when a check fails (1) or is pending
    (8), so the exit code alone is not an error: the JSON on stdout is the answer."""
    argv = ["gh", "pr", "checks", str(t.pr), "-R", t.repo, "--json", "name,state,bucket,link"]
    try:
        proc = subprocess.run(argv, cwd=t.cwd, capture_output=True, text=True, timeout=min(quiz.remaining(), 8.0))
    except FileNotFoundError:
        raise FailOpen("gh pr checks: gh not found")
    except subprocess.TimeoutExpired:
        raise FailOpen("gh pr checks timed out")
    except OSError as exc:
        raise FailOpen(f"gh pr checks failed ({exc.__class__.__name__})")
    try:
        data = json.loads(proc.stdout)
    except ValueError:
        if re.search(r"no checks reported", proc.stderr + proc.stdout, re.I):
            return [], []
        lines = (proc.stderr or proc.stdout).strip().splitlines()
        raise FailOpen(f"gh pr checks failed (exit {proc.returncode}{': ' + lines[0][:160] if lines else ''})")
    if not isinstance(data, list):
        raise FailOpen("gh pr checks printed unexpected JSON")
    failing, pending = [], []
    for c in data:
        if not isinstance(c, dict):
            continue
        bucket = str(c.get("bucket") or "").lower()
        state = str(c.get("state") or "").upper()
        name = str(c.get("name") or "?")
        if bucket in CHECK_FAILING or (not bucket and state in ("FAILURE", "ERROR", "CANCELLED", "TIMED_OUT",
                                                                 "ACTION_REQUIRED", "STARTUP_FAILURE")):
            failing.append(name)
        elif bucket in CHECK_PENDING or (not bucket and state in ("PENDING", "QUEUED", "IN_PROGRESS", "WAITING",
                                                                    "REQUESTED", "EXPECTED")):
            pending.append(name)
    return failing, pending


# --- the user's override ------------------------------------------------------------------


def family_for(label, cg):
    if "approve" in label.lower() or "review" in label.lower():
        return cg.verbs("approve")
    return cg.READY


def overridden(cg, transcript, family):
    """True when the user's latest turn names the action with an override word, or says yes to a question of
    Claude's that named the action with one."""
    if not transcript or not os.path.isfile(transcript):
        return False
    turns = cg.last_turns(cg.main_transcript(transcript))
    if not turns:
        return False
    kind, pairs = turns
    if kind == "dismissed":
        return False
    for u, c in pairs:
        told = cg.imperative_part(u) if kind == "typed" else u
        if cg.names_action(told, family) and OVERRIDE_RE.search(told) and not cg.DENY_RE.search(u):
            return True
        if not c or not cg.AFFIRM_RE.search(told) or cg.DENY_RE.search(u):
            continue
        questions = [q for q in re.split(r"(?<=[.!?:\n])\s+", c) if re.search(r"\?[\s*_`)\]]*$", q)]
        if any(cg.names_action(q, family) and OVERRIDE_RE.search(q) for q in questions):
            return True
    return False


# --- main ---------------------------------------------------------------------------------


def report(t, boxes, failing, pending, notes):
    lines = [f"ready gate: blocked `{t.label}` on {t.repo} PR {t.pr}. These are open, and the user has not seen "
             "them or said to go ahead anyway:"]
    if boxes:
        lines.append("- Unticked PR-body checkboxes that are not post-merge and not tracked in a ticket:")
        lines.extend(f"  - [ ] {b}" for b in boxes)
    if failing:
        lines.append("- CI failing: " + ", ".join(failing))
    if pending:
        lines.append("- CI pending: " + ", ".join(pending))
    lines.extend(f"- Not checked: {n}" for n in notes)
    verb = "approve it" if "approve" in t.label.lower() else "mark it ready"
    lines.append(
        f"Show the user this list and ask with the explicit verb and the word \"anyway\", for example "
        f"\"CI is pending and 1 test-plan item is unticked. {verb[0].upper() + verb[1:]} anyway (PR {t.pr})?\". "
        "Run it only after they say yes or tell you to (\"mark ready anyway\", \"approve anyway\"). Or fix the "
        "cause first: run and tick the items, track a post-merge item in a ticket and link it, or wait for CI. "
        "If you are a subagent, stop and report this to your caller. Do not edit the PR body to tick boxes you "
        "did not verify, and do not reword the command to get past this gate.")
    return "\n".join(lines) + "\n"


def main():
    if os.environ.get(ENV_VAR) == "0":
        return 0
    try:
        try:
            payload = json.load(sys.stdin)
        except ValueError:
            raise FailOpen("hook input is not JSON")
        if not isinstance(payload, dict):
            raise FailOpen("hook input is not a JSON object")
        cwd = payload.get("cwd") or os.getcwd()
        tool = payload.get("tool_name") or ""
        tool_input = payload.get("tool_input")
        if tool == "Bash":
            command = (tool_input or {}).get("command") if isinstance(tool_input, dict) else None
            if not isinstance(command, str) or not re.search(r"\bgh\b", command):
                return 0
        elif not tool.startswith("mcp__"):
            return 0
        quiz = load("pr_quiz_gate", "pr-quiz-gate.py")
        try:
            if tool == "Bash":
                targets = quiz.bash_targets(command, cwd)
            else:
                targets = quiz.mcp_targets(tool, tool_input, cwd)
            if not targets:
                return 0
            cg = load("consent_gate", "consent-gate.py")
            blocks, offs = [], []
            for t in targets:
                quiz.resolve(t)
                boxes, failing, pending, notes = [], [], [], []
                try:
                    body = quiz.run_json(["gh", "pr", "view", str(t.pr), "-R", t.repo, "--json", "body"], t.cwd,
                                         "gh pr view")
                    boxes = open_boxes(str(body.get("body") or ""))
                except quiz.FailOpen as exc:
                    notes.append(f"the PR body ({exc})")
                try:
                    failing, pending = checks(quiz, t)
                except (FailOpen, quiz.FailOpen) as exc:
                    notes.append(f"CI status ({exc})")
                if not (boxes or failing or pending):
                    offs.extend(notes)
                    continue
                if overridden(cg, payload.get("transcript_path") or "", family_for(t.label, cg)):
                    continue
                blocks.append(report(t, boxes, failing, pending, notes))
        except quiz.FailOpen as exc:
            raise FailOpen(str(exc))
    except FailOpen as exc:
        sys.stderr.write(f"ready gate: {exc}, gate is OFF for this call\n")
        return 1
    except Exception as exc:  # noqa: BLE001 - never block on an internal error
        sys.stderr.write(f"ready gate: internal error ({exc.__class__.__name__}), gate is OFF for this call\n")
        return 1
    if blocks:
        sys.stderr.write("".join(blocks))
        return 2
    if offs:
        sys.stderr.write(f"ready gate: could not check {'; '.join(offs)}, gate is OFF for this call\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
