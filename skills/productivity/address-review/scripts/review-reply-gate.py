#!/usr/bin/env python3
"""PreToolUse gate for the address-review skill.

Blocks replying to or resolving a GitHub PR review thread from the Bash tool
unless the thread has a complete record in the review ledger: the claim, the
probes that confirm and try to disprove it, a verdict, and — for real issues —
the scope decision plus the fix evidence or the follow-up link (and, for an
issue the PR added but defers, the reason it waits).

Wire it as a Claude Code PreToolUse hook on the Bash tool (see SKILL.md).
Reads the hook payload as JSON on stdin. Exit 0 = allow; exit 2 = block, with
the reason on stderr (Claude Code shows it to the model).

Ledger location: $CLAUDE_REVIEW_LEDGER_DIR, else ~/.claude/review-ledger.
Every *.md file below it is searched for a `## <THREAD_ID> ...` heading.
"""

import json
import os
import re
import shlex
import sys

MUTATION_RE = re.compile(r"\b(addPullRequestReviewThreadReply|resolveReviewThread)\b")
# Reply routes the ledger cannot key by thread id: REST replies and the legacy
# addPullRequestReviewComment(inReplyTo: ...) mutation.
REST_REPLY_RE = re.compile(r"pulls/(?:\d+/)?comments/\d+/replies")
LEGACY_REPLY_RE = re.compile(r"\baddPullRequestReviewComment\b[\s\S]*?\binReplyTo\b")
THREAD_ID_RE = re.compile(r"\bPRRT_[A-Za-z0-9_-]+")
# A path naming a file (`PRRT_x.md`) or folder (`PRRT_x/`) after a thread id.
# Thread ids can differ only by letter case, so on a case-insensitive disk two
# threads share one file and one gets the other's reply.
PATH_NAMED_BY_ID_RE = re.compile(r"\bPRRT_[A-Za-z0-9_-]+(?:\.[A-Za-z0-9]+\b|/)")
WRITE_FLAG_RE = re.compile(r"(?:^|\s)(?:-f|-F|--field|--raw-field|--input|-X\s*POST|--method\s+POST)\b", re.I)

PLACEHOLDER_RE = re.compile(r"^(?:todo|tbd|\?+|-+|…|\.\.\.|_+|<[^>]*>|n/?a)$", re.I)
SHA_RE = re.compile(r"\b[0-9a-f]{7,40}\b")
LINK_RE = re.compile(r"https?://\S+|\b[A-Z][A-Z0-9]+-\d+\b|#\d+\b")

VERDICTS = ("real", "not-reproducible", "reviewer-wrong", "needs-discussion")
SCOPES = ("introduced", "introduced-followup", "pre-existing-required", "pre-existing-followup")

BASE_FIELDS = ("Claim", "Probe (confirm)", "Probe (disprove)", "Verdict")
FIX_FIELDS = ("Fix", "Verify (after)", "Inverse check")


def ledger_dir():
    return os.path.expanduser(os.environ.get("CLAUDE_REVIEW_LEDGER_DIR") or "~/.claude/review-ledger")


def referenced_files(command, cwd):
    """Contents of files a gh/curl command reads its body from (-F x=@f, --input f, -d @f)."""
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        tokens = command.split()
    paths = []
    for i, tok in enumerate(tokens):
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
        if tok in ("-F", "--field", "-f", "--raw-field", "-d", "--data", "--data-binary") and "@" in nxt:
            paths.append(nxt.split("@", 1)[1])
        elif tok == "--input" and nxt and nxt != "-":
            paths.append(nxt)
        elif re.match(r"^(?:-F|--field=)[^=]+=@", tok):
            paths.append(tok.split("@", 1)[1])
    contents = []
    for p in paths:
        full = p if os.path.isabs(p) else os.path.join(cwd or os.getcwd(), p)
        try:
            with open(os.path.expanduser(full), encoding="utf-8", errors="replace") as fh:
                contents.append(fh.read())
        except OSError:
            continue
    return "\n".join(contents)


def find_record(thread_id):
    """Return (path, record_text) for the ledger record headed by thread_id, or (None, None)."""
    root = ledger_dir()
    # Thread ids are base64url, so "-" and "_" are id characters: \b would miss an id
    # ending in "-" and would match an id that is a prefix of a longer one.
    heading_re = re.compile(r"^##\s+(?:.*?[^A-Za-z0-9_-])?" + re.escape(thread_id) + r"(?![A-Za-z0-9_-]).*$", re.M)
    for dirpath, _dirs, files in os.walk(root):
        for name in sorted(files):
            if not name.endswith(".md"):
                continue
            path = os.path.join(dirpath, name)
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
            except OSError:
                continue
            m = heading_re.search(text)
            if not m:
                continue
            rest = text[m.end() :]
            nxt = re.search(r"^##\s", rest, re.M)
            return path, rest[: nxt.start()] if nxt else rest
    return None, None


def parse_fields(record):
    """Map lower-cased field name -> value for `- Field: value` / `**Field:** value` lines."""
    fields = {}
    line_re = re.compile(r"^\s*(?:[-*]\s+)?\**\s*([A-Za-z][A-Za-z ()/?-]*?)\s*\**\s*:\s*\**\s*(.*?)\s*$")
    for line in record.splitlines():
        m = line_re.match(line)
        if m:
            fields.setdefault(m.group(1).strip().lower(), m.group(2).strip())
    return fields


def filled(fields, name):
    value = fields.get(name.lower(), "")
    return bool(value) and not PLACEHOLDER_RE.match(value)


def first_token(value):
    m = re.match(r"\s*`?([a-z-]+)", (value or "").lower())
    return m.group(1) if m else ""


def check_record(fields, action):
    """Return a list of problems; empty means the action may proceed."""
    problems = [f"missing `{n}`" for n in BASE_FIELDS if not filled(fields, n)]
    verdict = first_token(fields.get("verdict"))
    if filled(fields, "Verdict") and verdict not in VERDICTS:
        problems.append(f"`Verdict` must start with one of: {', '.join(VERDICTS)}")
        return problems

    if verdict == "needs-discussion" and action == "resolve":
        problems.append("verdict is needs-discussion — reply to ask, but do not resolve until it is settled")

    if verdict != "real":
        return problems

    if not filled(fields, "Base check"):
        problems.append("missing `Base check` (does the issue reproduce on the base branch?)")
    scope = first_token(fields.get("scope"))
    if scope not in SCOPES:
        problems.append(f"`Scope` must start with one of: {', '.join(SCOPES)}")
        return problems

    if scope in ("introduced", "pre-existing-required"):
        problems += [f"missing `{n}`" for n in FIX_FIELDS if not filled(fields, n)]
        if filled(fields, "Fix") and not SHA_RE.search(fields["fix"]):
            problems.append("`Fix` must name the commit SHA that fixes it")
    if (
        scope == "introduced"
        and not filled(fields, "Fix")
        and re.search(r"defer|follow-?up", fields.get("scope", ""), re.I)
    ):
        problems.append("if the fix is deferred to a follow-up, write `Scope: introduced-followup`")
    if scope == "pre-existing-required" and not filled(fields, "Required because"):
        problems.append("missing `Required because` (why this PR cannot be complete without the pre-existing fix)")
    if scope == "introduced-followup" and not filled(fields, "Deferred because"):
        problems.append("missing `Deferred because` (why the fix for an issue this PR added waits for a follow-up)")
    if scope in ("introduced-followup", "pre-existing-followup"):
        if not filled(fields, "Follow-up") or not LINK_RE.search(fields.get("follow-up", "")):
            problems.append("missing `Follow-up` link (issue/PR URL or ticket key) for the deferred fix")
    return problems


def block(message):
    sys.stderr.write("address-review gate: " + message.rstrip() + "\n")
    sys.exit(2)


def main():
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    if payload.get("tool_name") != "Bash":
        return 0
    command = (payload.get("tool_input") or {}).get("command") or ""
    if not re.search(r"\bgh\b|\bcurl\b", command):
        return 0

    text = command + "\n" + referenced_files(command, payload.get("cwd"))

    if (REST_REPLY_RE.search(text) and WRITE_FLAG_RE.search(command)) or (
        "graphql" in text and LEGACY_REPLY_RE.search(text)
    ):
        block(
            "reply to review threads with the GraphQL `addPullRequestReviewThreadReply` mutation and the "
            "`PRRT_...` thread id, so the ledger record can be checked. REST /replies and "
            "addPullRequestReviewComment(inReplyTo) are not allowed while the gate is on."
        )

    if "graphql" not in text:
        return 0
    mutations = set(MUTATION_RE.findall(text))
    if not mutations:
        return 0

    action = "resolve" if "resolveReviewThread" in mutations else "reply"
    named = PATH_NAMED_BY_ID_RE.search(command)
    if named:
        block(
            f"`{named.group(0)}` is a path named by a thread id. Thread ids can differ only by letter case "
            "(…UTCX / …UTCx), and on a case-insensitive disk such files overwrite each other, so a thread "
            "gets another thread's reply. Name reply files by the batch number (`reply-3.md`) or pass the "
            "body inline."
        )
    thread_ids = sorted(set(THREAD_ID_RE.findall(text)))
    if not thread_ids:
        block(
            "could not find a `PRRT_...` thread id in the command or the files it reads. Put the thread id "
            "literally in the command (or in `-f threadId=PRRT_...`) so the ledger record can be checked."
        )

    failures = []
    for tid in thread_ids:
        path, record = find_record(tid)
        if record is None:
            failures.append(
                f"{tid}: no ledger record. Add a `## {tid} — <reviewer> — <file:line>` section to "
                f"{ledger_dir()}/<owner>/<repo>/pr-<N>.md (template: assets/ledger-template.md)."
            )
            continue
        problems = check_record(parse_fields(record), action)
        if problems:
            failures.append(f"{tid} ({path}): " + "; ".join(problems))

    if failures:
        block(
            f"cannot {action} — the ledger lacks evidence.\n- "
            + "\n- ".join(failures)
            + "\nRun the probes and record what you observed. Never write placeholder or unobserved evidence "
            "to get past this gate; if you cannot probe, tell the user."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
