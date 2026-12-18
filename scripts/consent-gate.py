#!/usr/bin/env python3
"""PreToolUse consent gate for high-impact outward actions.

Blocks a tool call that acts under the user's name outside this machine —
merging or approving a PR, posting a comment, cancelling a ticket, deploying,
publishing, a write call to an API — unless the user explicitly asked for it:

  (a) the user's latest typed message names the action with an explicit verb
      ("merge it", "post the review", "open a PR", "move PROJ-1 to Done"), or
  (b) that message is a yes to a question in Claude's previous text message
      that named the action (Claude: "Post this review?" — user: "yes"), or
  (c) that message is a reply Claude's previous text message quoted and defined
      as naming the action (Claude: '"post" posts the replies only, "post all"
      also resolves' — user: "post all" covers the resolve; "post" does not).

An answer the user picks or types in the AskUserQuestion dialog is a turn of
its own, judged by the same three rules, with the question as Claude's message
("Approve the stg deploy now?" — picked "Yes"). It replaces any older typed
message, so a "Not yet" there, or a dismissed dialog, blocks.

A typed question is not consent: "can we close the issue?" or "how is the
release now? did you publish it?" names nothing. Only the message's
non-question sentences count, so "can we close it? yes close it" and the tag
question "close the issue, ok?" still consent (see imperative_part). Dialog
answers are not treated as questions.

A bulk status change needs a scope: when the consenting message asks to move,
close or set the status of tickets in bulk ("move tickets to done if they are
merged") and names no ticket id, #N, tracker URL or single project, an MCP
write that sets an issue's state is blocked until Claude confirms which
project or tickets (see unscoped_bulk).

A bare "ok", "do it", "retry" or "do as suggested" is not consent for an
outward action. Local work (files, git commit, git push, gh pr edit, reads) is
never gated. One write passes without a named verb: moving a ticket to its
started state right after ticket-start.py asked for it (ticket_start_allows).

Opt-in: does nothing unless TKRISZTIAN95_CONSENT_GATE=1. Wired as a plugin
hook in hooks/hooks.json for the Bash tool and every MCP tool.

Reads the hook payload as JSON on stdin. Exit 0 = allow; exit 2 = block, with
the reason on stderr (Claude Code shows it to the model). Fails open: any error
reading the payload or the transcript exits 0, so a broken gate never bricks a
session.
"""

import json
import os
import re
import shlex
import sys

ENV_VAR = "TKRISZTIAN95_CONSENT_GATE"
WRITE_METHODS = ("POST", "PATCH", "PUT", "DELETE")
LOCAL_HOST_RE = re.compile(r"^(?:localhost|127(?:\.\d+){3}|0\.0\.0\.0|\[?::1\]?|[\w.-]+\.localhost)$", re.I)


# --- verbs -------------------------------------------------------------------


def verb(word):
    """Regex for one verb with its common inflections: post/posts/posted/posting."""
    w = re.escape(word)
    if word.endswith("e"):
        return w[:-1] + r"(?:e|es|ed|ing)"
    if re.search(r"[^aeiou]y$", word):
        return w[:-1] + r"(?:y|ies|ied|ying)"
    return w + r"(?:" + re.escape(word[-1]) + r")?(?:s|es|ed|ing)?"


def verbs(*words):
    return [verb(w) for w in words]


DET = r"(?:\s+(?:a|an|the|this|that|it|my|our|your|new|draft|its|one))*"


def create_noun(nouns):
    """'open a PR', 'create the draft pull request', 'file an issue', '/open-pr'."""
    return (
        r"(?:"
        + "|".join(verbs("create", "open", "raise", "submit", "file", "make", "send", "log", "report"))
        + r"|put\s+up|push\s+up)"
        + DET
        + r"(?:\s+[\w-]+){0,2}?\s+(?:"
        + nouns
        + r")"
    )


PR_NOUNS = r"prs?|pull\s+requests?|merge\s+requests?|mrs?"
ISSUE_NOUNS = r"issues?|bugs?|tickets?|tasks?|stor(?:y|ies)|work\s*items?"

COMMENT = verbs("comment", "reply", "respond", "post", "send") + [
    r"leave" + DET + r"(?:\s+\w+)?\s+(?:comment|note|reply|review)s?"
]
REVIEW = verbs("approve", "submit", "post", "send", "publish", "comment", "reply") + [
    r"request(?:ed|ing)?\s+changes",
    r"leave" + DET + r"(?:\s+\w+)?\s+(?:review|approval|comment)s?",
]
MERGE = verbs("merge")
READY = verbs("ready", "undraft", "publish") + [r"out\s+of\s+draft"]
CLOSE = verbs("close", "cancel", "abandon", "reject", "withdraw")
RELEASE = verbs("release", "publish", "tag", "ship") + [r"cut" + DET + r"\s+release"]
DEPLOY = verbs("deploy", "redeploy", "publish", "release", "ship", "promote", "rollback") + [
    r"roll\s+back",
    r"go\s+live",
]

# What a user may say to authorize a tool verb (from an MCP tool name, an acli
# subcommand, or a GraphQL mutation name).
SYNONYMS = {
    # save_* MCP tools create or update a record (Linear: status, assignee, labels), so status-change
    # verbs name them too: "move ENG-1 to In Progress", "mark it done", "assign it to me".
    "save": (
        "save",
        "create",
        "update",
        "edit",
        "post",
        "log",
        "move",
        "mark",
        "set",
        "change",
        "assign",
        "transition",
    ),
    "create": ("create", "file", "raise", "log"),
    "add": ("add", "post", "reply", "comment", "attach"),
    "update": ("update", "edit", "change", "modify", "rename", "move", "assign", "mark"),
    "edit": ("edit", "update", "change", "modify", "rename"),
    "delete": ("delete", "remove", "drop", "cancel", "archive"),
    "remove": ("remove", "delete", "drop"),
    "send": ("send", "post", "message", "dm", "ping", "notify", "reply", "share", "email"),
    "post": ("post", "send", "comment", "reply", "publish", "share"),
    "reply": ("reply", "respond", "answer", "comment", "post", "send"),
    "comment": ("comment", "reply", "post"),
    "merge": ("merge",),
    "submit": ("submit", "post", "send", "approve", "publish"),
    "approve": ("approve",),
    "resolve": ("resolve", "close", "mark"),
    "publish": ("publish", "release", "deploy", "ship", "share", "post"),
    "share": ("share", "send", "post", "publish", "invite"),
    "mark": ("mark", "flag", "resolve", "close"),
    "close": ("close", "cancel", "resolve"),
    "transition": ("transition", "move", "close", "resolve", "reopen", "start", "cancel", "mark"),
    "assign": ("assign", "reassign"),
    "cancel": ("cancel", "abort"),
}
MCP_VERBS = (
    "save",
    "create",
    "update",
    "delete",
    "send",
    "post",
    "merge",
    "submit",
    "resolve",
    "publish",
    "share",
    "mark",
)
READ_VERBS = ("get", "list", "search", "read", "find", "fetch", "view", "query", "show", "describe", "count")
# Browser tools that only open, close or switch a tab on this machine. They post
# nothing, so a gated verb in their name ("tabs_create") is not an outward act.
LOCAL_TAB_TOOLS = re.compile(r"^mcp__(?:\w+_)?claude-in-chrome__tabs_[a-z_]+$")


# Repo and org settings change through PATCH, PUT and DELETE, and people name them with these
# verbs: "enable secret scanning", "turn off the wiki", "archive the repo". Turning something off
# is also a DELETE (gh api -X DELETE repos/o/r/vulnerability-alerts); turning it on never is.
def toggle(*states):
    return r"(?:turn|switch)(?:s|ed|ing)?(?:\s+\w+){0,3}?\s+(?:" + "|".join(states) + r")"


SETTING_ON = verbs("enable", "configure", "set", "archive", "unarchive") + [toggle("on")]
SETTING_OFF = verbs("disable") + [toggle("off")]

METHOD_FAMILY = {
    "POST": verbs(
        "post",
        "send",
        "create",
        "comment",
        "reply",
        "submit",
        "publish",
        "approve",
        "resolve",
        "merge",
        "trigger",
        "dispatch",
    ),
    "PATCH": verbs(
        "update", "edit", "change", "patch", "rename", "close", "reopen", "mark", "merge", "resolve", "assign", "move"
    )
    + SETTING_ON
    + SETTING_OFF,
    "DELETE": verbs("delete", "remove", "drop", "cancel", "unpublish", "revoke") + SETTING_OFF,
}
METHOD_FAMILY["PUT"] = METHOD_FAMILY["PATCH"] + verbs("put", "merge")


def family_for_words(words, fallback):
    """Verbs a user may use to authorize the tool verbs in words."""
    fam = []
    for w in words:
        for syn in SYNONYMS.get(w, ()):
            fam.append(verb(syn))
    return fam or fallback


NEGATION_RE = re.compile(
    r"\b(?:don'?t|do\s+not|never|not|no|without|stop|shouldn'?t|won'?t|can'?t|cannot|hold\s+off\s+on)\b[\w\s']{0,12}$",
    re.I,
)


def names_action(text, family):
    """True when text contains a verb from family that isn't negated just before it."""
    for pattern in family:
        for m in re.finditer(r"(?<![\w-])(?:" + pattern + r")(?![\w])", text, re.I):
            if not NEGATION_RE.search(text[max(0, m.start() - 40) : m.start()]):
                return True
    return False


AFFIRM_RE = re.compile(
    r"^\W*(?:(?:yes|yep|yeah|yup|ya|y|sure|ok(?:ay)?|k|go(?:\s+ahead|\s+for\s+it)?|do\s+it|please(?:\s+do)?|"
    r"proceed|confirm(?:ed)?|approved?|absolutely|definitely|correct|right|sounds\s+good|ship\s+it)\b|\U0001F44D|✅)",
    re.I,
)
DENY_RE = re.compile(r"\b(?:no|nope|not|don'?t|do\s+not|never|wait|hold|stop|later|instead)\b", re.I)


# A quoted span on one line: "…", `…` or “…”. A title such as "feat(x): y" sits
# in one, and its colon or period must not end the sentence around it.
QUOTED_SPAN_RE = re.compile(r'"[^"\n]*"|`[^`\n]*`|“[^”\n]*”')


def questions_in(text):
    """The sentences of text that end in a question mark. Sentences end at . ! ? : or a newline
    followed by whitespace, but not inside a quoted span."""
    spans = []

    def hide(m):
        spans.append(m.group(0))
        return f"\x00{len(spans) - 1}\x00"

    masked = QUOTED_SPAN_RE.sub(hide, text)
    sentences = [
        re.sub(r"\x00(\d+)\x00", lambda m: spans[int(m.group(1))], s) for s in re.split(r"(?<=[.!?:\n])\s+", masked)
    ]
    return [s for s in sentences if re.search(r"\?[\s*_`)\]]*$", s)]


def answers_question(user_text, claude_text, family, deny_text=None):
    """User said yes to a question of Claude's that named the action. deny_text (default user_text) is the
    text checked for a no-word: the whole message, when user_text is only its imperative part."""
    if not claude_text or not AFFIRM_RE.search(user_text) or DENY_RE.search(deny_text or user_text):
        return False
    return any(names_action(q, family) for q in questions_in(claude_text))


# A quoted reply Claude offered: "post all" or 'post all'. An apostrophe inside a
# word (don't) is not a quote mark.
QUOTED_RE = re.compile(r"(?<!\w)\"([^\"\n]{1,60})\"(?!\w)|(?<!\w)'([^'\n]{1,60})'(?!\w)")
CLAUSE_END_RE = re.compile(r"[;,.?!\n(\"']")


def normalize_reply(text):
    return re.sub(r"\s+", " ", text.lower()).strip().rstrip(".!").strip()


def picks_defined_reply(user_text, claude_text, family):
    """User typed a reply that Claude's previous message quoted and defined as naming the action:
    Claude: '"post" posts the replies only, "post all" also resolves.' — user: "post all".
    The definition is the clause right after the closing quote. The user may add a subset
    ("post all but 2"), but not a denial ("post all, but don't resolve")."""
    if not claude_text:
        return False
    text = claude_text.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    reply = normalize_reply(user_text)
    for m in QUOTED_RE.finditer(text):
        offered = normalize_reply(m.group(1) or m.group(2) or "")
        if not offered:
            continue
        if reply == offered:
            rest = ""
        elif reply.startswith(offered) and reply[len(offered)] in " ,":
            rest = reply[len(offered) :]
        else:
            continue
        if DENY_RE.search(rest):
            continue
        after = text[m.end() :]
        end = CLAUSE_END_RE.search(after)
        clause = after[: end.start()] if end else after
        if names_action(clause, family):
            return True
    return False


def consents(user_text, claude_text, family):
    """One user turn consents to an action in family by any of the three rules in the module docstring."""
    return (
        names_action(user_text, family)
        or answers_question(user_text, claude_text, family)
        or picks_defined_reply(user_text, claude_text, family)
    )


# --- questions ------------------------------------------------------------------
# A typed question never consents: "can we close the issue?" asks, it does not tell. The rule, per sentence
# (split at . ! ? ; followed by a space, and at line breaks):
#   - a sentence that ends with "?", or starts with a question word (QUESTION_START_RE, after leading
#     whitespace and fillers like "so", "and"), is a question and is dropped;
#   - a tag question is not a question: "close the issue, ok?" is judged as "close the issue";
#   - a leading yes is its own sentence: "yes, and can you also delete the branch?" keeps "yes";
#   - "when/where X, Y" without "?" is a condition: only Y is judged ("when CI is green, merge it").
# The rules then run on the sentences left (the imperative part). A no-word anywhere in the message still
# cancels a yes. Dialog answers are not filtered: Claude wrote the options, and a pick is an answer.

QUESTION_START_RE = re.compile(
    r"^\W*(?:(?:so|and|but|also|then|well|now|hey|hmm|btw)\b[\s,]*)*"
    r"(?:can|could|should|would|shall|is|are|does|did|how|what|why|when|where|which|"
    r"do(?!\s+(?:it|so|that|this|both|all|as|the|them|those|these|one|a|an|my|our|your)\b))\b",
    re.I,
)
ENDS_WITH_Q_RE = re.compile(r"\?[!?.\s)\]*_`'\"]*$")
TAG_QUESTION_RE = re.compile(
    r",\s*(?:ok(?:ay)?|alright|all\s+right|right|yes|yeah|please|k|cool|good|sure|thanks)\s*\?+[!?.\s]*$", re.I
)
LEAD_AFFIRM_RE = re.compile(
    r"^(\W*(?:yes|yep|yeah|yup|sure|ok(?:ay)?|great|perfect|good|thanks)\b)\s*[,:;\-–—]\s*", re.I
)
CONDITION_RE = re.compile(r"^\W*(?:when|where)\b[^,?]*,\s*(\S[\s\S]*)$", re.I)
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?;])\s+|\n+")


def is_question(sentence):
    return bool(ENDS_WITH_Q_RE.search(sentence) or QUESTION_START_RE.match(sentence))


def imperative_part(text):
    """The sentences of a typed message that are not questions, joined; "" when it only asks."""
    kept = []
    for s in SENTENCE_SPLIT_RE.split(text or ""):
        s = s.strip()
        m = LEAD_AFFIRM_RE.match(s)
        if m:
            kept.append(m.group(1).strip())
            s = s[m.end() :]
        tag = TAG_QUESTION_RE.search(s)
        if tag:
            s = s[: tag.start()]
        cond = CONDITION_RE.match(s)
        if cond and not ENDS_WITH_Q_RE.search(s):
            s = cond.group(1)
        if s.strip() and not is_question(s):
            kept.append(s.strip())
    return ". ".join(kept)


def typed_consents(user_text, claude_text, family):
    """consents() for a typed message: only its imperative part can name the action or say yes."""
    told = imperative_part(user_text)
    return (
        names_action(told, family)
        or answers_question(told, claude_text, family, deny_text=user_text)
        or picks_defined_reply(told, claude_text, family)
    )


# --- bulk status changes -----------------------------------------------------------
# "move tickets to done if they are merged" names the verb but not which tickets. A status change on an
# issue then needs a scope in the same message: a ticket id (ABC-123), a #N, a tracker URL, or one named
# project ("the Payments project", "project Payments"). Or the message is a yes to Claude's question that
# named the scope ("Move ABC-12 and ABC-13 to Done?" — "yes").

STATUS_FIELDS = (
    "state",
    "status",
    "stateId",
    "statusId",
    "state_id",
    "status_id",
    "stateName",
    "statusName",
    "transition",
    "transitionId",
    "transition_id",
)
ISSUE_TOOL_RE = re.compile(r"issue|ticket|workitem|story", re.I)
STATUS_TOOL_VERBS = ("save", "update", "edit", "transition", "move", "set", "close")
STATUS_VERBS = verbs("move", "close", "set", "mark", "transition", "resolve", "cancel", "complete", "finish", "update")
BULK_NOUN_RE = re.compile(
    r"\b(?:tickets|issues|stories|tasks|work\s*items|bugs|cards)\b|"
    r"\b(?:all|every|each|any)\b(?:\s+[\w-]+){0,3}?\s+(?:tickets?|issues?|stor(?:y|ies)|tasks?|work\s*items?|"
    r"bugs?|cards?)\b",
    re.I,
)
SCOPE_KEY_RE = re.compile(
    r"(?<![\w/.-])(?!(?:utf|sha|iso|rfc|cve|pep|es|md)-)[A-Za-z][A-Za-z0-9]{1,9}-\d{1,7}(?![\w-])", re.I
)
SCOPE_REF_RE = re.compile(r"(?<![\w&])#\d+\b|https?://\S+/(?:issues?|browse|tickets?|workitems?)/\S+", re.I)
NOT_A_NAME = (
    r"(?:the|this|that|these|those|our|my|your|their|its|a|an|same|right|wrong|other|each|every|any|"
    r"all|one|current|whole|entire|is|was|that|which|where|and|or|to|in|with|for|of|on|at)\b"
)
SCOPE_PROJECT_RE = re.compile(
    r"\bproject\s+(?:named\s+|called\s+)?[\"'“]?(?!" + NOT_A_NAME + r")[A-Za-z0-9]|"
    r"(?<![\w-])(?!" + NOT_A_NAME + r")[A-Za-z0-9][\w.&-]*[\"'”]?\s+project\b",
    re.I,
)


def is_status_change(payload):
    """An MCP write on an issue that sets its state: save_issue {state}, transitionJiraIssue, update_issue."""
    tool = payload.get("tool_name") or ""
    if not tool.startswith("mcp__") or "__" not in tool[5:]:
        return False
    name = tool.rsplit("__", 1)[1]
    words = []
    for part in re.split(r"[_\-]+", name):
        words.extend(camel_words(part) or [part.lower()])
    if not ISSUE_TOOL_RE.search("".join(words)) or not any(w in STATUS_TOOL_VERBS for w in words):
        return False
    if "transition" in words:
        return True
    ti = payload.get("tool_input")
    ti = ti if isinstance(ti, dict) else {}
    fields = ti.get("fields") if isinstance(ti.get("fields"), dict) else {}
    return any(d.get(f) not in (None, "", [], {}) for d in (ti, fields) for f in STATUS_FIELDS)


def has_scope(text):
    return bool(
        SCOPE_KEY_RE.search(text or "") or SCOPE_REF_RE.search(text or "") or SCOPE_PROJECT_RE.search(text or "")
    )


def unscoped_bulk(pairs, family):
    """The user text of the first turn that asks for a bulk status change with no scope, or None."""
    for u, c in pairs:
        if not (names_action(u, STATUS_VERBS) and BULK_NOUN_RE.search(u)) or has_scope(u):
            continue
        if c and has_scope(c) and answers_question(u, c, family):
            continue  # "yes, move them" to Claude's question that listed the tickets
        return u
    return None


# A verb right after one of these words is used as a noun: "after the merge", "which merge method".
NOUN_BEFORE_RE = re.compile(r"\b(?:the|a|an|this|that|which|what|each|every|its|your|my|our|their)\s+$", re.I)


def asks_about(question, family):
    """True when the question uses a verb of the family as a verb ("Merge PR 12?", "Should I merge it?"),
    not as a noun ("Delete the branch after the merge?")."""
    for pattern in family:
        for m in re.finditer(r"(?<![\w-])(?:" + pattern + r")(?![\w])", question, re.I):
            if not NOUN_BEFORE_RE.search(question[max(0, m.start() - 20) : m.start()]):
                return True
    return False


def turn_consents(kind, turns, family):
    """Whether the user's latest turn consents to an action in family.

    A typed message is judged by the three rules (consents). A dialog answer is judged the same way, but an
    answer with a no-word never consents: Claude writes the option labels, and a "no" label often repeats
    the verb ("Not yet, merge after CI"). With several questions, one answer must consent and no answer to
    a question that asks about the action may say no: a "Yes" to "Delete the branch after the merge?" does
    not cancel a "No" to "Merge PR 12?". A no to a question that only mentions the action as a noun
    ("Which merge method?" — "Squash (not rebase)") is a detail, not a no. A dismissed dialog consents to
    nothing."""
    if kind == "dismissed":
        return False
    if kind == "typed":
        return any(typed_consents(u, c, family) for u, c in turns)
    if not any(consents(u, c, family) and not DENY_RE.search(u) for u, c in turns):
        return False
    return not any(DENY_RE.search(u) for u, c in turns if asks_about(c or "", family))


# --- detecting outward actions ------------------------------------------------

HEREDOC_RE = re.compile(r"(?<!<)<<(?!<)-?\s*(['\"]?)([A-Za-z_][\w-]*)\1")
WRAPPERS = {"sudo", "env", "command", "exec", "builtin", "time", "nohup", "nice", "npx", "bunx", "noglob", "xargs"}
SEPARATORS = set(";&|()<>\n")


def strip_heredocs(command):
    out, pending = [], []
    for line in command.split("\n"):
        if pending:
            if line.strip() == pending[0]:
                pending.pop(0)
            continue
        out.append(line)
        pending.extend(m.group(2) for m in HEREDOC_RE.finditer(line))
    return "\n".join(out)


def tokenize(command):
    lex = shlex.shlex(command, posix=True, punctuation_chars=";&|()<>\n")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    return list(lex)


def simple_commands(command, depth=0):
    """Yield the argv of every simple command in a shell string, including $(...) and bash -c."""
    if depth > 3:
        return
    command = strip_heredocs(command)
    try:
        tokens = tokenize(command)
    except ValueError:
        # Unbalanced quotes: fall back to a quote-unaware split.
        tokens = [t for t in re.split(r"([;&|()<>\n])|\s+", command) if t]
    argv = []
    for tok in tokens + [";"]:
        if tok and set(tok) <= SEPARATORS:
            if argv:
                yield from expand(argv, depth)
            argv = []
            continue
        argv.append(tok)
        for inner in re.findall(r"\$\((.*)", tok, re.S) + re.findall(r"`([^`]*)`", tok):
            yield from simple_commands(inner, depth + 1)


def expand(argv, depth):
    i = 0
    while i < len(argv) and (re.match(r"^[A-Za-z_]\w*=", argv[i]) or argv[i] in WRAPPERS or argv[i].startswith("-")):
        i += 1
    if i < len(argv) and argv[i] == "timeout":
        i += 2
    argv = argv[i:]
    if not argv:
        return
    prog = os.path.basename(argv[0])
    if prog in ("bash", "sh", "zsh", "dash"):
        idx = next((i for i, a in enumerate(argv[1:], 1) if re.match(r"^-[a-z]*c[a-z]*$", a)), None)
        if idx is not None and idx + 1 < len(argv):
            yield from simple_commands(argv[idx + 1], depth + 1)
            return
    if prog == "eval":
        yield from simple_commands(" ".join(argv[1:]), depth + 1)
        return
    if prog in ("pnpm", "yarn") and len(argv) > 1 and argv[1] in ("dlx", "exec"):
        argv = argv[2:]
        if not argv:
            return
    yield [os.path.basename(argv[0])] + argv[1:]


def positionals(args, value_flags=()):
    out, skip = [], False
    for a in args:
        if skip:
            skip = False
            continue
        if a.startswith("-"):
            skip = a in value_flags
            continue
        out.append(a)
    return out


def flag_value(args, names):
    """Value of the first flag in names: -X POST, -XPOST, --method=POST."""
    for i, a in enumerate(args):
        for n in names:
            if a == n and i + 1 < len(args):
                return args[i + 1]
            if n.startswith("--") and a.startswith(n + "="):
                return a[len(n) + 1 :]
            if not n.startswith("--") and a.startswith(n) and len(a) > len(n):
                return a[len(n) :]
    return None


CWD = None


def referenced_files(args):
    """Contents of files gh reads a body from: -F query=@file, --input file."""
    paths = []
    for i, a in enumerate(args):
        nxt = args[i + 1] if i + 1 < len(args) else ""
        if a in ("-F", "--field") and "=@" in nxt:
            paths.append(nxt.split("=@", 1)[1])
        elif a == "--input" and nxt and nxt != "-":
            paths.append(nxt)
    out = []
    for p in paths:
        full = os.path.join(CWD or os.getcwd(), os.path.expanduser(p))
        try:
            with open(full, encoding="utf-8", errors="replace") as fh:
                out.append(fh.read(1 << 20))
        except OSError:
            continue
    return "\n".join(out)


def camel_words(name):
    return [w.lower() for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", name)]


FIELD_FLAGS = ("-f", "-F", "--field", "--raw-field")


def api_fields(args):
    """Fields a gh api call sends: -f key=value, -F key=value, --field=key=value."""
    out = {}
    for i, a in enumerate(args):
        kv = None
        if a in FIELD_FLAGS and i + 1 < len(args):
            kv = args[i + 1]
        elif a.startswith(("--field=", "--raw-field=")):
            kv = a.split("=", 1)[1]
        elif a[:2] in ("-f", "-F") and len(a) > 2 and not a.startswith("--"):
            kv = a[2:]
        if kv and "=" in kv:
            k, v = kv.split("=", 1)
            out[k] = v.strip("\"'")
    return out


def eyes_reaction_only(endpoint, text, fields):
    """True when the call only adds a 👀 reaction.

    address-review reacts 👀 on each review comment as it starts work on it. A
    reaction carries no text and can be removed, so it needs no consent. Any
    other reaction, or a reaction sent with another write, stays gated.
    """
    if endpoint.strip("/") == "graphql":
        calls = re.findall(r"\b(\w+)\s*\(\s*input\s*:", text)
        if not calls or any(c != "addReaction" for c in calls):
            return False
        values = re.findall(r"\bcontent\s*:\s*\"?(\$?\w+)", text)
        values = [fields.get(v[1:], "") if v.startswith("$") else v for v in values]
        return bool(values) and all(v.upper() == "EYES" for v in values)
    if re.search(r"/reactions/?$", endpoint):
        return fields.get("content", "").lower() == "eyes" and set(fields) == {"content"}
    return False


def classify_gh(args):
    a1 = args[0] if args else ""
    a2 = args[1] if len(args) > 1 else ""
    pr = {
        "merge": MERGE,
        "review": REVIEW,
        "comment": COMMENT,
        "ready": READY,
        "close": CLOSE,
        "create": [create_noun(PR_NOUNS)],
    }
    issue = {"comment": COMMENT, "close": CLOSE + verbs("resolve"), "create": [create_noun(ISSUE_NOUNS)]}
    if a1 == "pr" and a2 in pr:
        return f"gh pr {a2}", pr[a2]
    if a1 == "issue" and a2 in issue:
        return f"gh issue {a2}", issue[a2]
    if a1 == "release" and a2 == "create":
        return "gh release create", RELEASE
    if a1 != "api":
        return None
    rest = args[1:]
    method = (flag_value(rest, ("-X", "--method")) or "").upper()
    endpoint = (
        positionals(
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
    text = " ".join(rest) + "\n" + referenced_files(rest)
    if method in ("", "POST") and eyes_reaction_only(endpoint, text, api_fields(rest)):
        return None
    if endpoint.strip("/") == "graphql":
        m = re.search(r"\bmutation\b[^{]*\{\s*(\w+)", text)
        if not m and not re.search(r"\bmutation\b", text):
            return None
        words = camel_words(m.group(1)) if m else []
        return "gh api graphql mutation" + (f" {m.group(1)}" if m else ""), family_for_words(
            words, METHOD_FAMILY["POST"]
        )
    if not method and re.search(r"(?:^|\s)(?:-f|-F|--field|--raw-field|--input)(?:\s|=|$)", " " + text):
        method = "POST"  # gh api switches to POST when parameters are given
    if method in WRITE_METHODS:
        return f"gh api -X {method} {endpoint}".rstrip(), METHOD_FAMILY[method]
    return None


def classify_acli(args):
    # Subcommand words come before the first flag: acli jira workitem comment create --key ...
    pos = []
    for a in args:
        if a.startswith("-"):
            break
        pos.append(a)
    writes = [w for w in ("create", "edit", "transition", "delete", "assign") if w in pos]
    if "comment" in pos and not any(r in pos for r in ("list", "view", "get", "search")):
        writes.append("comment")
    if not writes:
        return None
    fam = family_for_words(writes, [])
    if "create" in writes:
        fam.append(create_noun(ISSUE_NOUNS))
    return "acli " + " ".join(pos[:4]), fam


VERCEL_VALUE_FLAGS = (
    "--token",
    "-t",
    "--scope",
    "-S",
    "--cwd",
    "--local-config",
    "-A",
    "--global-config",
    "-Q",
    "--team",
    "-T",
    "--env",
    "-e",
    "--build-env",
    "-b",
    "--meta",
    "-m",
    "--target",
)


def classify_vercel(args):
    if any(a in ("-v", "--version", "-h", "--help") for a in args):
        return None
    pos = positionals(args, VERCEL_VALUE_FLAGS)
    sub = pos[0] if pos else ""
    if sub in ("deploy", "publish", "promote", "rollback", "redeploy") or not sub:
        return f"vercel {sub or 'deploy'}".rstrip(), DEPLOY
    return None


def classify_pkg(prog, args):
    pos = positionals(args)
    sub = pos[0] if pos else ""
    if sub == "publish" or (prog == "npm" and sub == "deploy"):
        return f"{prog} {sub}", DEPLOY
    script = pos[1] if sub in ("run", "run-script") and len(pos) > 1 else (sub if prog == "yarn" else "")
    if re.match(r"(?:deploy|publish|release)(?:$|[:\-_])", script):
        return f"{prog} run {script}", DEPLOY
    return None


CURL_VALUE_FLAGS = (
    "-X",
    "--request",
    "-H",
    "--header",
    "-d",
    "--data",
    "--data-raw",
    "--data-binary",
    "--data-urlencode",
    "--json",
    "-F",
    "--form",
    "-u",
    "--user",
    "-o",
    "--output",
    "-A",
    "--user-agent",
    "-e",
    "--referer",
    "-b",
    "--cookie",
    "-c",
    "--cookie-jar",
    "-T",
    "--upload-file",
    "-w",
    "--write-out",
    "-m",
    "--max-time",
    "--connect-timeout",
    "--retry",
    "--url",
    "-x",
    "--proxy",
    "--cacert",
    "--cert",
    "--key",
    "-K",
    "--config",
)


def classify_curl(args):
    method = (flag_value(args, ("-X", "--request")) or "").upper()
    if not method:
        if any(a in ("-T", "--upload-file") for a in args):
            method = "PUT"
        elif not any(a in ("-G", "--get") for a in args) and any(
            re.match(r"^(?:-d|--data(?:-raw|-binary|-urlencode)?|--json|-F|--form)(?:=|$)", a) or re.match(r"^-d.", a)
            for a in args
        ):
            method = "POST"
    if method not in WRITE_METHODS:
        return None
    url = flag_value(args, ("--url",)) or next(iter(positionals(args, CURL_VALUE_FLAGS)), "")
    host = re.sub(r"^\w+://", "", url).split("/")[0].split("?")[0]
    host = re.sub(r":\d+$", "", host.split("@")[-1])
    if host and LOCAL_HOST_RE.match(host):
        return None
    return f"curl -X {method} {url}".rstrip(), METHOD_FAMILY[method]


def classify_argv(argv):
    prog, args = argv[0], argv[1:]
    if prog == "gh":
        return classify_gh(args)
    if prog == "acli":
        return classify_acli(args)
    if prog == "vercel":
        return classify_vercel(args)
    if prog in ("npm", "pnpm", "yarn", "bun"):
        return classify_pkg(prog, args)
    if prog == "curl":
        return classify_curl(args)
    return None


def classify_mcp(tool_name):
    if not tool_name.startswith("mcp__") or "__" not in tool_name[5:]:
        return None
    if LOCAL_TAB_TOOLS.match(tool_name):
        return None
    tool = tool_name.rsplit("__", 1)[1]
    words = []
    for part in re.split(r"[_\-]+", tool):
        words.extend(camel_words(part) or [part.lower()])
    if not words or words[0] in READ_VERBS:
        return None
    hits = [w for w in words if w in MCP_VERBS]
    if not hits:
        return None
    return tool_name, family_for_words(hits, [])


def outward_actions(payload):
    tool = payload.get("tool_name") or ""
    if tool == "Bash":
        command = (payload.get("tool_input") or {}).get("command") or ""
        found = []
        for argv in simple_commands(command):
            hit = classify_argv(argv)
            if hit:
                found.append(hit)
        return found
    hit = classify_mcp(tool)
    return [hit] if hit else []


# --- reading the transcript ---------------------------------------------------


def reverse_lines(path, chunk=1 << 16):
    with open(path, "rb") as fh:
        fh.seek(0, os.SEEK_END)
        pos, buf = fh.tell(), b""
        while pos > 0:
            step = min(chunk, pos)
            pos -= step
            fh.seek(pos)
            buf = fh.read(step) + buf
            lines = buf.split(b"\n")
            buf = lines[0]
            for line in reversed(lines[1:]):
                if line.strip():
                    yield line
        if buf.strip():
            yield buf


def content_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def clean_text(text):
    """Drop system reminders the harness adds, and straighten curly apostrophes."""
    return re.sub(r"<system-reminder>[\s\S]*?</system-reminder>", " ", text).replace("\u2019", "'").strip()


def human_text(entry):
    """Text of a message the user typed, or None for anything else. A message typed while Claude is working
    is recorded as a queued_command attachment; it counts only with origin kind "human" and command mode
    "prompt" (a peer agent's message or a task notification is not the user's)."""
    if entry.get("type") == "attachment":
        att = entry.get("attachment")
        if entry.get("isMeta") or (isinstance(att, dict) and att.get("isMeta")):
            return None
        if not isinstance(att, dict) or att.get("type") != "queued_command" or att.get("commandMode") != "prompt":
            return None
        origin = att.get("origin")
        if not isinstance(origin, dict) or origin.get("kind") != "human":
            return None
        return clean_text(content_text(att.get("prompt")))
    if entry.get("type") != "user" or entry.get("isMeta"):
        return None
    origin = entry.get("origin")
    if not isinstance(origin, dict) or origin.get("kind") != "human":
        return None
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
        return None
    text = content_text(content)
    m = re.search(r"<command-name>/?([^<]*)</command-name>", text)
    if m:  # a slash command: /open-pr reads as "open pr"
        args = re.search(r"<command-args>([\s\S]*?)</command-args>", text)
        text = re.sub(r"[-:_]", " ", m.group(1)) + " " + (args.group(1) if args else "")
    return clean_text(text)


def assistant_text(entry):
    if entry.get("type") != "assistant":
        return None
    text = content_text((entry.get("message") or {}).get("content"))
    return text.replace("’", "'").strip() or None


def main_transcript(path):
    """A subagent's transcript (<session>/subagents/agent-*.jsonl) has no typed user
    messages; consent comes from the main session, <session>.jsonl."""
    parent = os.path.dirname(path)
    if os.path.basename(parent) == "subagents":
        main = os.path.dirname(parent) + ".jsonl"
        if os.path.isfile(main):
            return main
    return path


def dialog_answers(entry):
    """{tool_use_id: [(answer text, question)]} for every tool_result in a user entry. The pairs are the
    AskUserQuestion answers when the harness recorded them; a dismissed dialog gives no pairs."""
    if entry.get("type") != "user":
        return {}
    content = (entry.get("message") or {}).get("content")
    if not isinstance(content, list):
        return {}
    ids = [b.get("tool_use_id") for b in content if isinstance(b, dict) and b.get("type") == "tool_result"]
    result = entry.get("toolUseResult")
    pairs = []
    if isinstance(result, dict) and isinstance(result.get("answers"), dict):
        notes = result.get("annotations")
        notes = notes if isinstance(notes, dict) else {}
        for question, answer in result["answers"].items():
            note = notes.get(question)
            note = note.get("notes") if isinstance(note, dict) else None
            text = " ".join(str(x) for x in (answer, note) if x)
            pairs.append((text.replace("\u2019", "'").strip(), str(question).replace("\u2019", "'")))
    return {i: pairs for i in ids if i}


def asked_ids(entry):
    """Ids of the AskUserQuestion calls in an assistant entry."""
    if entry.get("type") != "assistant":
        return set()
    content = (entry.get("message") or {}).get("content")
    if not isinstance(content, list):
        return set()
    return {
        b.get("id")
        for b in content
        if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "AskUserQuestion"
    }


def last_turns(path):
    """The user's latest turn as (kind, [(user text, Claude's text it answers)]), or None when there is none.
    kind is "typed", "dialog" or "dismissed".

    A typed message gives one pair: the message and Claude's last text message before it. Answers in the
    AskUserQuestion dialog are a turn too: one pair per question, the answer (plus any note) and the
    question. The newer of the two wins: a typed message after the dialog replaces it, and the dialog
    replaces any typed message before it. A dismissed dialog, or one with no answers, is "dismissed".
    Only a tool_result whose id matches an AskUserQuestion call counts as an answer."""
    user_text, results = None, {}
    for raw in reverse_lines(path):
        try:
            entry = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(entry, dict):
            continue
        text = human_text(entry)
        if user_text is None:
            if text is not None:
                user_text = text
                continue
            results.update(dialog_answers(entry))
            hit = [results[i] for i in asked_ids(entry) if i in results]
            if hit:  # the dialog is newer than any typed message left to read
                pairs = [p for pairs in hit for p in pairs]
                return ("dialog", pairs) if pairs else ("dismissed", [])
            continue
        if text is not None:
            return "typed", [(user_text, None)]
        said = assistant_text(entry)
        if said:
            return "typed", [(user_text, said)]
    if user_text is not None:
        return "typed", [(user_text, None)]
    return None  # no typed message and no dialog answer (headless run): the caller fails open


# --- ticket-start hook-in --------------------------------------------------------


def ticket_start_allows(payload):
    """True when ticket-start.py nudged Claude to move this ticket to its started state and the call does
    only that. The user asked for that move to be automatic, so it needs no named verb. Narrow on purpose:
    see start_move_allowed in ticket-start.py."""
    if os.environ.get("TKRISZTIAN95_TICKET_START") == "0":
        return False
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ticket-start.py")
    if not os.path.isfile(path):
        return False
    import importlib.util

    spec = importlib.util.spec_from_file_location("ticket_start", path)
    if spec is None or spec.loader is None:
        return False
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return bool(mod.start_move_allowed(payload))


# --- main ---------------------------------------------------------------------


def block(actions, user_text):
    names = ", ".join(f"`{label}`" for label, _ in actions)
    if user_text is None:
        said = "the question dialog was dismissed with no answer, which consents to nothing"
    else:
        quoted = user_text.strip().replace("\n", " ")
        quoted = quoted[:117] + "..." if len(quoted) > 120 else quoted
        said = (
            f'the user\'s latest message or dialog answer ("{quoted}") does not name it with an explicit verb, '
            "nor answer yes to a question of yours that named it"
        )
    sys.stderr.write(
        f"consent gate: blocked {names}. It acts under the user's name outside this machine, and {said}.\n"
        "Show the user the exact draft: the full command or tool input, the target (repo, PR, ticket, URL) and "
        'the full text that will be posted. Then ask with the explicit verb, for example "Merge PR 12 into main '
        'now?" or "Post this review comment?", and run it only after they answer yes or name the action. '
        'In the question dialog, ask one yes/no question that names the action, with a plain yes ("Yes") or '
        'an option that names it ("Yes, merge it"). A label like "Self-approve" does not count. Do not ask an '
        'either/or question ("merge it or close it?"): a yes to it is ambiguous. '
        "If you are a subagent, stop and report the draft to your caller instead. Do not reword, split or wrap "
        "the command to get past this gate.\n"
    )
    sys.exit(2)


def block_bulk(actions, user_text):
    names = ", ".join(f"`{label}`" for label, _ in actions)
    quoted = user_text.strip().replace("\n", " ")
    quoted = quoted[:117] + "..." if len(quoted) > 120 else quoted
    sys.stderr.write(
        f"consent gate: blocked {names}. It changes a ticket's status, and the user's message (\"{quoted}\") asks "
        "for a bulk status change without naming which project or tickets: no ticket id, no #N, no tracker URL "
        "and no single named project.\n"
        "Before you move any ticket, confirm which project or tickets the user means. Show the exact draft: each "
        'ticket you would change with its id, title, project and current -> new status. Then ask, for example "Move ABC-12 and '
        'ABC-13 (project Payments) from In Review to Done?". Run the moves only after they answer yes or name '
        "the tickets or the project. If you are a subagent, stop and report the list to your caller instead. Do "
        "not reword, split or wrap the call to get past this gate.\n"
    )
    sys.exit(2)


def main():
    if os.environ.get(ENV_VAR) != "1":
        return 0
    global CWD
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            return 0
        CWD = payload.get("cwd")
        actions = outward_actions(payload)
        if not actions:
            return 0
        transcript = payload.get("transcript_path") or ""
        if not transcript or not os.path.isfile(transcript):
            return 0
        turns = last_turns(main_transcript(transcript))
        if turns is None:
            return 0  # no typed message and no dialog answer to judge (headless run): fail open
        kind, pairs = turns
        user_text = None if kind == "dismissed" else "; ".join(u for u, _ in pairs)
        missing = [(label, fam) for label, fam in actions if not turn_consents(kind, pairs, fam)]
        bulk = None
        if missing and ticket_start_allows(payload):
            missing = []
        elif not missing and is_status_change(payload):
            bulk = unscoped_bulk(pairs, actions[0][1])
    except Exception:  # noqa: BLE001 - fail open on anything unexpected
        return 0
    if missing:
        block(missing, user_text)
    if bulk:
        block_bulk(actions, bulk)
    return 0


if __name__ == "__main__":
    sys.exit(main())
