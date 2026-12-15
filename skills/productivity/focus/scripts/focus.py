#!/usr/bin/env python3
"""Topic registry and hook helper for the `focus` skill.

A topic is one problem domain or project you work on across sessions, repos and
PRs. Each topic has its own Claude artifact (a page backed by the artifact's
`db`). Topics are grouped into buckets (work, personal, ...) chosen from the
session's working directory, so topics of one bucket never show up in another.

Storage (root: $CLAUDE_FOCUS_DIR, default ~/.claude/focus):

  config.json                         buckets (path prefixes), hint level, nudges
  <bucket>/topics.json                topics: goal, scope, branches, PRs, artifact URL
  <bucket>/sessions/<session_id>.json which topic a session is on, prompt/drift counts
  <bucket>/<slug>/items.json          topic tree items (follow-ups, branch-offs, parked)
  <bucket>/<slug>/export/...          JSON rows ready for ArtifactData writes

Commands (the skill runs these; see SKILL.md):

  where [--session ID]                 bucket, repo, branch, matched topic (JSON)
  list [--all]                         topics in this bucket
  show SLUG                            one topic (JSON)
  new SLUG --title T --goal G [--in X]... [--out X]... [--session ID] [--no-branch]
  edit SLUG [--title T] [--goal G] [--in X]... [--out X]...
  set-url SLUG URL                     store the topic's artifact URL
  join SLUG [--session ID] [--no-branch]
  leave [--session ID]
  add-branch SLUG [REPO@BRANCH]        default: this repo and branch
  add-pr SLUG PR...                    owner/repo#N or a PR URL
  remove-pr SLUG PR...
  status SLUG active|parked|done
  drift --session ID                   count one drift warning for this session
  item-add SLUG KIND TITLE [--under ID] [--link URL] [--session ID]
  item-status SLUG ID open|done|moved|parked
  item-move SLUG ID --under ID
  items SLUG                           the topic tree's stored items
  export SLUG [--no-gh]                write topic/PR/session rows for ArtifactData
  render SLUG --out FILE [--local]     page HTML; --local embeds the data snapshot
  hook session-start|prompt|post-tool|stop  Claude Code hook (payload JSON on stdin)

Hooks never block: any error prints one line to stderr and exits 1, which
Claude Code treats as a non-blocking error. Exit 2 is never used: it would
block a prompt (UserPromptSubmit) or force Claude to keep going (Stop).
"""

import argparse
import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile

try:
    import fcntl
except ImportError:  # Windows: no lock, writes stay atomic
    fcntl = None

try:
    import bm25  # a copy of scripts/lib/bm25.py, kept identical by scripts/check-shared-files.sh
except ImportError:  # a missing copy turns the topic suggestion off, never the hook
    bm25 = None

HERE = os.path.dirname(os.path.abspath(__file__))
SELF = "python3 " + shlex.quote(os.path.abspath(__file__))  # how hook text tells Claude to run this script
TEMPLATE = os.path.join(HERE, "..", "assets", "topic-page.html")
DEFAULT_BRANCHES = {"main", "master", "develop", "development", "trunk"}
HINT_LEVELS = ("all", "start", "off")
DEFAULT_CONFIG = {
    "buckets": [],
    "hints": "all",
    "nudge_after_prompts": 40,
    "stale_hours": 24,
    "live_minutes": 30,
    "suggest_topics": True,
}
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
PR_URL_RE = re.compile(r"github\.com/([^/\s]+)/([^/\s]+)/pull/(\d+)")
PR_REF_RE = re.compile(r"^([^/\s#]+)/([^/\s#]+)#(\d+)$")


# --- time and files ----------------------------------------------------------


def now():
    return dt.datetime.now(dt.timezone.utc)


def iso(t=None):
    return (t or now()).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_iso(s):
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def root_dir():
    return os.path.expanduser(os.environ.get("CLAUDE_FOCUS_DIR") or "~/.claude/focus")


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def write_json(path, data):
    """Atomic write: temp file in the same folder, then rename."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


@contextlib.contextmanager
def locked(path):
    """Exclusive lock beside `path`, so two sessions don't lose each other's writes."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".lock", "w") as lock:
        if fcntl:
            fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl:
                fcntl.flock(lock, fcntl.LOCK_UN)


# --- config and bucket -------------------------------------------------------


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    path = os.path.join(root_dir(), "config.json")
    try:
        data = read_json(path, {})
    except json.JSONDecodeError as e:
        raise FocusError(f"cannot parse {path}: {e}") from e
    cfg.update({k: v for k, v in data.items() if k in DEFAULT_CONFIG})
    if cfg["hints"] not in HINT_LEVELS:
        cfg["hints"] = "all"
    return cfg


def bucket_for(cwd, cfg):
    """Longest matching path prefix wins. No match: 'default'."""
    cwd = os.path.realpath(os.path.expanduser(cwd))
    best, best_len = "default", -1
    for b in cfg.get("buckets") or []:
        name = b.get("name")
        if not name or not re.match(r"^[A-Za-z0-9_-]+$", name):
            continue
        for p in b.get("paths") or []:
            p = os.path.realpath(os.path.expanduser(p)).rstrip(os.sep)
            if (cwd == p or cwd.startswith(p + os.sep)) and len(p) > best_len:
                best, best_len = name, len(p)
    return best


# --- git ---------------------------------------------------------------------


def git(cwd, *args):
    try:
        r = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def repo_from_remote(url):
    m = re.search(r"[:/]([^/:\s]+)/([^/\s]+?)(?:\.git)?/?$", url or "")
    return f"{m.group(1)}/{m.group(2)}" if m else ""


def worktree_of(cwd):
    """The checkout this folder belongs to (git toplevel), else the folder itself."""
    return os.path.realpath(git(cwd, "rev-parse", "--show-toplevel") or cwd)


def repo_info(cwd):
    """(repo, branch, is_default_branch). repo is owner/name from origin, else the folder name."""
    top = git(cwd, "rev-parse", "--show-toplevel")
    if not top:
        return "", "", False
    repo = repo_from_remote(git(cwd, "remote", "get-url", "origin"))
    if not repo:
        common = git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
        base = os.path.dirname(common) if common.endswith(os.sep + ".git") else top
        repo = os.path.basename(base)
    branch = git(cwd, "symbolic-ref", "--short", "-q", "HEAD")  # empty when detached
    origin_head = git(cwd, "symbolic-ref", "--short", "refs/remotes/origin/HEAD").split("/", 1)[-1]
    is_default = branch in DEFAULT_BRANCHES or (branch and branch == origin_head)
    return repo, branch, bool(is_default)


# --- registry ----------------------------------------------------------------


class FocusError(Exception):
    pass


class Registry:
    def __init__(self, bucket):
        self.bucket = bucket
        self.dir = os.path.join(root_dir(), bucket)
        self.path = os.path.join(self.dir, "topics.json")

    def load(self):
        try:
            data = read_json(self.path, {"version": 1, "topics": {}})
        except json.JSONDecodeError as e:
            raise FocusError(f"cannot parse {self.path}: {e}") from e
        data.setdefault("topics", {})
        return data

    def save(self, data):
        write_json(self.path, data)

    @contextlib.contextmanager
    def edit(self):
        with locked(self.path):
            data = self.load()
            yield data
            self.save(data)

    def session_path(self, sid):
        safe = re.sub(r"[^A-Za-z0-9_-]", "_", sid)
        return os.path.join(self.dir, "sessions", safe + ".json")

    def session(self, sid):
        if not sid:
            return {}
        try:
            return read_json(self.session_path(sid), {})
        except json.JSONDecodeError:
            return {}

    def save_session(self, sid, data):
        if sid:
            write_json(self.session_path(sid), data)


def topic_or_die(data, slug):
    t = data["topics"].get(slug)
    if not t:
        known = ", ".join(sorted(data["topics"])) or "none"
        raise FocusError(f"no topic '{slug}' in this bucket (known: {known})")
    return t


def norm_pr(ref):
    ref = ref.strip()
    m = PR_URL_RE.search(ref)
    if m:
        return f"{m.group(1)}/{m.group(2)}#{m.group(3)}"
    m = PR_REF_RE.match(ref)
    if m:
        return f"{m.group(1)}/{m.group(2)}#{m.group(3)}"
    raise FocusError(f"not a PR reference: {ref!r} (use owner/repo#N or a PR URL)")


def pr_doc_id(pr):
    owner_repo, n = pr.split("#")
    owner, repo = owner_repo.split("/")
    return f"{owner}~{repo}~{n}"


# --- topic tree items ----------------------------------------------------------

ITEM_KINDS = ("followup", "branch", "parked", "question", "todo", "waiting", "plan")
ITEM_STATUSES = ("open", "done", "moved", "parked")
MARKER_KIND = {"follow-up": "followup", "branch": "branch", "parked": "parked", "waiting": "waiting"}
MARKER_RE = re.compile(
    r"^[ \t]*(?:[-*][ \t]+)?(?:\*\*)?[ \t]*(?:↳|⑂|⏸|⏳|✓)\ufe0f?[ \t]*(Follow-up|Branch|Parked|Waiting|Done)"
    r"(?:[ \t]*\[under[ \t]+([A-Za-z0-9~._:@+-]+)\])?[ \t]*:[ \t]*(?:\*\*)?[ \t]*(.+?)[ \t]*(?:\*\*)?[ \t]*$",
    re.M | re.I,
)
ITEM_ID_RE = re.compile(r"\bi\d+\b")
MARKER_RULES = (
    "Topic tree markers, each on its own line as plain text (no backticks): "
    "'↳ Follow-up: <title>' when you defer something or find follow-up work (write "
    "'↳ Follow-up [under <id>]: <title>' to nest it under an item); '⑂ Branch: <title>' when a side "
    "topic moves to its own session or topic; '⏸ Parked: <subject>' when the user parks something; "
    "'⏳ Waiting: <who>: <what>' when the topic waits on someone else (a review, a mock, a ticket); "
    "'✓ Done: <id>' when an item is finished. A Stop hook adds them to the board's tree; run no command for them."
)


class Items:
    """The topic tree's stored items: <bucket>/<slug>/items.json."""

    def __init__(self, reg, slug):
        self.path = os.path.join(reg.dir, slug, "items.json")

    def load(self):
        try:
            d = read_json(self.path, {})
        except json.JSONDecodeError as e:
            raise FocusError(f"cannot parse {self.path}: {e}") from e
        d.setdefault("next", 1)
        d.setdefault("items", {})
        d.setdefault("seen", [])
        return d

    @contextlib.contextmanager
    def edit(self):
        with locked(self.path):
            d = self.load()
            yield d
            write_json(self.path, d)


PLAN_VERSION = 1


def load_plan(path):
    """Read and check a plan file written by the game-plan skill."""
    try:
        with open(path) as f:
            plan = json.load(f)
    except OSError as e:
        raise FocusError(f"cannot read plan {path}: {e}") from e
    except json.JSONDecodeError as e:
        raise FocusError(f"cannot parse plan {path}: {e}") from e
    if not isinstance(plan, dict) or plan.get("version") != PLAN_VERSION:
        raise FocusError(f"plan {path}: 'version' must be {PLAN_VERSION}")
    steps = plan.get("steps")
    if not isinstance(steps, list) or not steps:
        raise FocusError(f"plan {path}: 'steps' must be a non-empty list")
    ids = set()
    for kind in ("steps", "gates"):
        for e in plan.get(kind) or []:
            if not isinstance(e, dict) or not e.get("id") or not e.get("title"):
                raise FocusError(f"plan {path}: every entry in '{kind}' needs an 'id' and a 'title'")
            if e["id"] in ids:
                raise FocusError(f"plan {path}: id '{e['id']}' is used twice")
            ids.add(e["id"])
    step_ids = {e["id"] for e in steps}
    for e in steps:
        for b in e.get("blocked_by") or []:
            if b not in ids:
                raise FocusError(f"plan {path}: step '{e['id']}' is blocked by unknown id '{b}'")
    for g in plan.get("gates") or []:
        if g.get("before") not in step_ids:
            raise FocusError(f"plan {path}: gate '{g['id']}' needs 'before' set to a step id")
    for e in plan.get("decisions") or []:
        if not isinstance(e, dict) or not e.get("question"):
            raise FocusError(f"plan {path}: every entry in 'decisions' needs a 'question'")
    for e in plan.get("side_track") or []:
        if not isinstance(e, dict) or not e.get("title"):
            raise FocusError(f"plan {path}: every entry in 'side_track' needs a 'title'")
    return plan


def import_plan(d, plan):
    """Seed or update the topic tree from a plan. Idempotent: entries are keyed, so a replan updates in place.

    Steps become `todo` items in order, gates `waiting`, decisions `question`, side-track tickets `followup`,
    all under one `plan` node. A step is blocked by the previous step unless it names its own `blocked_by`,
    and by every gate placed before it. Statuses the user set are kept; open entries gone from the plan are
    marked `moved`.
    """
    keys = d.setdefault("plan_keys", {})
    seen, created, updated = set(), [], []

    def upsert(key, kind, title, parent, order, link="", ticket=""):
        seen.add(key)
        iid = keys.get(key)
        if iid in d["items"]:
            it = d["items"][iid]
            before = (it["kind"], it["title"], it.get("link", ""), it.get("ticket", ""), it["parent"])
            it.update(kind=kind, title=short(title, 200), link=link, ticket=ticket, parent=parent, order=order)
            if it.get("status") == "moved":
                it["status"] = "open"
            if before != (kind, it["title"], link, ticket, parent):
                updated.append(iid)
        else:
            iid = new_item(d, kind, title, parent, link=link, source="plan")
            d["items"][iid].update(ticket=ticket, order=order, blocked_by=[])
            keys[key] = iid
            created.append(iid)
        return iid

    title = plan.get("title") or plan.get("goal") or "path"
    root = upsert("plan", "plan", "Plan: " + title, "root", 0, link=plan.get("map_url", ""))
    gates = plan.get("gates") or []
    order = 0
    ids = {}
    for s in plan["steps"]:
        order += 1
        ids[s["id"]] = upsert(
            "step:" + s["id"], "todo", s["title"], root, order, link=s.get("link", ""), ticket=s.get("ticket", "")
        )
    for g in gates:
        # A gate sorts just before the step it holds back.
        before = d["items"][ids[g["before"]]]["order"] - 0.5
        ids[g["id"]] = upsert("gate:" + g["id"], "waiting", "Gate: " + g["title"], root, before, link=g.get("link", ""))
    prev = None
    for s in plan["steps"]:
        deps = list(s["blocked_by"]) if s.get("blocked_by") is not None else ([prev] if prev else [])
        deps += [g["id"] for g in gates if g["before"] == s["id"]]
        it = d["items"][ids[s["id"]]]
        new = [ids[x] for x in dict.fromkeys(deps)]
        if it.get("blocked_by") != new and ids[s["id"]] not in created:
            updated.append(ids[s["id"]])
        it["blocked_by"] = new
        prev = s["id"]
    for n, q in enumerate(plan.get("decisions") or [], start=1):
        order += 1
        text = q["question"] + (f" (default: {q['default']})" if q.get("default") else "")
        upsert(f"decision:{q.get('id') or n}", "question", text, root, order)
    for n, e in enumerate(plan.get("side_track") or [], start=1):
        order += 1
        upsert(
            f"side:{e.get('id') or e.get('ticket') or n}",
            "followup",
            "Side track: " + e["title"],
            root,
            order,
            link=e.get("link", ""),
            ticket=e.get("ticket", ""),
        )

    retired = []
    for key, iid in keys.items():
        it = d["items"].get(iid)
        if key not in seen and it and it.get("status") == "open":
            it["status"] = "moved"
            retired.append(iid)
    return {"plan_item": root, "created": created, "updated": list(dict.fromkeys(updated)), "retired": retired}


def is_blocked(items, it):
    """An item waits while any item it is blocked by is still open or parked."""
    return any(items.get(b, {}).get("status") in ("open", "parked") for b in it.get("blocked_by") or [])


def pr_node_id(pr):
    return "pr~" + pr_doc_id(pr)


def derived_ids(t):
    return {"root"} | {pr_node_id(p) for p in t.get("prs", [])}


def check_parent(d, t, parent):
    if parent not in d["items"] and parent not in derived_ids(t):
        raise FocusError(f"no item '{parent}' (use root, pr~<owner>~<repo>~<N> or an item id like i3)")


def new_item(d, kind, title, parent, session="", link="", source="cli"):
    iid = f"i{d['next']}"
    d["next"] += 1
    d["items"][iid] = {
        "id": iid,
        "kind": kind,
        "title": short(title, 200),
        "parent": parent,
        "status": "parked" if kind == "parked" else "open",
        "link": link,
        "session": session,
        "source": source,
        "at": iso(),
    }
    return iid


def descendants(d, iid):
    out, stack = set(), [iid]
    while stack:
        cur = stack.pop()
        for k, v in d["items"].items():
            if v.get("parent") == cur and k not in out:
                out.add(k)
                stack.append(k)
    return out


def branch_parent(t, repo, branch):
    """The PR node whose head is this repo@branch, else the root."""
    for pr, head in (t.get("pr_heads") or {}).items():
        if pr in t.get("prs", []) and head == branch and pr.split("#")[0] == repo:
            return pr_node_id(pr)
    return "root"


def apply_markers(reg, t, slug, sid, repo, branch, texts):
    """Add tree items for the markers in this turn's replies. Returns how many were added."""
    found = []
    for uuid, text in texts:
        clean = re.sub(r"```.*?```", "", text, flags=re.S)
        for m in MARKER_RE.finditer(clean):
            value = m.group(3).strip()
            if value and not value.startswith(("<", "`")):
                found.append((uuid, m.group(1).lower(), m.group(2), value))
    if not found:
        return 0
    default_parent = branch_parent(t, repo, branch)
    added = 0
    with Items(reg, slug).edit() as d:
        for uuid, word, under, value in found:
            key = hashlib.sha1(f"{uuid}|{word}|{under}|{value}".encode()).hexdigest()[:16]
            if key in d["seen"]:
                continue
            d["seen"] = (d["seen"] + [key])[-500:]
            if word == "done":
                for iid in ITEM_ID_RE.findall(value):
                    if iid in d["items"]:
                        d["items"][iid].update({"status": "done", "closed": iso()})
                continue
            parent = under if under and (under in d["items"] or under in derived_ids(t)) else default_parent
            new_item(d, MARKER_KIND[word], value.rstrip("."), parent, session=sid, source="marker")
            added += 1
    return added


def open_items(reg, slug):
    return [i for i in Items(reg, slug).load()["items"].values() if i.get("status") == "open"]


def active_topics(data):
    return {s: t for s, t in data["topics"].items() if t.get("status", "active") == "active"}


def resolve(reg, data, sid, repo, branch):
    """Which topic is this session on?

    Returns (slug or None, how, candidates). how: 'session' (joined before),
    'branch' (repo@branch is claimed by exactly one active topic), 'conflict'
    (claimed by several; candidates lists them), 'repo' (no claim, but topics
    work in this repo; candidates lists them), or 'none'.
    """
    sess = reg.session(sid)
    slug = sess.get("topic")
    if slug and data["topics"].get(slug, {}).get("status", "active") != "done":
        return slug, "session", []
    active = active_topics(data)
    key = f"{repo}@{branch}" if repo and branch else ""
    claimed = sorted(s for s, t in active.items() if key and key in t.get("branches", []))
    if len(claimed) == 1:
        return claimed[0], "branch", []
    if len(claimed) > 1:
        return None, "conflict", claimed
    same_repo = sorted(
        s
        for s, t in active.items()
        if repo
        and any(b.split("@")[0] == repo for b in t.get("branches", []))
        or repo
        and any(p.split("#")[0] == repo for p in t.get("prs", []))
    )
    return None, ("repo" if same_repo else "none"), same_repo


def bind_session(reg, sid, slug, repo, branch, auto=False):
    """Link a session to a topic. auto: joined by the branch claim, not by the user."""
    if not sid:
        return
    sess = reg.session(sid)
    if sess.get("topic") != slug:
        sess.update({"topic": slug, "joined": iso(), "drift": 0, "auto_joined": auto})
    sess.setdefault("prompts", 0)
    sess.update({"repo": repo, "branch": branch, "last": iso()})
    reg.save_session(sid, sess)


# --- context for hooks --------------------------------------------------------


def short(text, n=160):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def topic_line(slug, t):
    return f"- {slug}: {t.get('title', slug)} — {short(t.get('goal'), 120)}"


def stale_hours(t, cfg):
    last = parse_iso(t.get("refreshed"))
    if not last:
        return None
    h = (now() - last).total_seconds() / 3600
    return int(h) if h >= cfg["stale_hours"] else None


def matched_context(reg, data, slug, sid, how, cfg, first, fresh_auto=False):
    t = data["topics"][slug]
    others = [topic_line(s, o) for s, o in sorted(active_topics(data).items()) if s != slug]
    url = t.get("artifact_url") or ""
    lines = [
        f'[focus] Session {sid} is on topic "{t.get("title", slug)}" (slug {slug}, bucket {reg.bucket}'
        + (", joined automatically because this branch belongs to it" if how == "branch" else "")
        + ").",
        f"Goal: {short(t.get('goal'), 300)}",
    ]
    if t.get("scope_in"):
        lines.append("In scope: " + "; ".join(t["scope_in"]))
    if t.get("scope_out"):
        lines.append("Out of scope: " + "; ".join(t["scope_out"]))
    if t.get("prs"):
        lines.append("PRs: " + ", ".join(t["prs"]))
    lines.append("Artifact: " + (url or "none yet. Offer to publish it with the focus skill."))
    if others:
        lines.append("Other active topics in this bucket:")
        lines.extend(others)
    drift_line = (
        "Drift check: if the user's message is outside this topic's goal and scope, start your reply "
        "with one line: '⚠ Drift: this looks like <other topic or new subject>, not "
        f'"{t.get("title", slug)}".\' '
    )
    if fresh_auto:
        drift_line += (
            "This session joined this topic automatically because its branch belongs to it, and this is its "
            "first prompt, so the user may have meant other work. Offer instead: stay on this topic; or leave it "
            "and start a topic for the new work in this session (/focus leave, then /focus new <name> --no-branch), "
            "and before committing move that work to its own branch in a worktree "
            "(git worktree add ../<repo>-<name> -b <branch> origin/main), because this checkout's branch belongs "
            "to this topic; or park it (a '⏸ Parked: <subject>' line). "
        )
    else:
        drift_line += (
            "Then offer: finish this topic first, park it (a '⏸ Parked: <subject>' line), or start a new "
            "session for it (and /focus join <slug> there when it matches another topic). "
        )
    lines.append(
        drift_line + "Do not start the off-topic work until the user picks. "
        "Keep that first line's wording exact: a Stop hook counts the warning from it and logs it for the board."
    )
    items = open_items(reg, slug)
    if items:
        lines.append("Open items on the topic tree (id kind: title):")
        lines.extend(f"- {i['id']} {i['kind']}: {short(i['title'], 100)}" for i in items[:15])
        if len(items) > 15:
            lines.append(f"- … and {len(items) - 15} more on the board")
    lines.append(MARKER_RULES)
    if first:
        lines.append(
            "In your first reply, open with one line: "
            f"'🎯 {t.get('title', slug)}' plus "
            + ("the artifact link." if url else "the hint that /focus publishes its board.")
        )
    h = stale_hours(t, cfg)
    if h is not None:
        lines.append(f"The board data is {h} h old. Suggest /focus to refresh it.")
    return "\n".join(lines)


def untracked_context(reg, data, sid, repo, branch, how, candidates, first):
    where = f"{repo}@{branch}" if repo else "a folder outside git"
    active = active_topics(data)
    lines = [f"[focus] Session {sid} is not linked to a topic (bucket {reg.bucket}, {where})."]
    if how == "conflict":
        lines.append(
            "This branch is claimed by several topics: "
            + ", ".join(candidates)
            + ". Ask the user which one (/focus join <slug>). Do not guess."
        )
    elif how == "repo":
        lines.append("Topics that already work in this repo: " + ", ".join(candidates) + ".")
    if active:
        lines.append("Active topics in this bucket:")
        lines.extend(topic_line(s, t) for s, t in sorted(active.items()))
        lines.append(
            "If the user's message fits one of these topics, say which one and suggest "
            "'/focus join <slug>'. Otherwise end your reply with one line: "
            "'💡 Untracked session. /focus new <name> starts a topic with its own board.'"
        )
    else:
        lines.append(
            "No topics exist in this bucket yet. End your reply with one line: "
            "'💡 Untracked session. /focus new <name> starts a topic with its own board.'"
        )
    if first:
        lines.append("Mention this in your first reply even if the request is unrelated.")
    return "\n".join(lines)


# Topic suggestion for an untracked session: the top topic must score this many times the
# second one, share this many distinct words with the message, and the whole check should
# finish within this many seconds (a slower run is logged, so it gets noticed).
SUGGEST_LEAD = 1.5
SUGGEST_MIN_TERMS = 2
SUGGEST_BUDGET_S = 0.05
SUGGEST_WEIGHTS = {"title": 3.0, "slug": 2.0, "goal": 1.5, "scope": 1.0, "items": 1.0}
# Words of almost any task message. They rank like any word but never count as shared words.
GENERIC_WORDS = frozenset(
    "add bug can change check could create fix get help issue make need new please pr run should start "
    "test update use want work would".split()
)


def generic_stems():
    """GENERIC_WORDS and their -s/-es/-ed/-ing forms, tokenized like the prompt (bm25 strips endings)."""
    forms = set()
    for w in GENERIC_WORDS:
        base = w[:-1] if w.endswith("e") else w
        forms |= {w, w + "s", w + "es", w + "d", base + "ed", base + "ing", w + w[-1] + "ing", w + w[-1] + "ed"}
    return {t for f in forms for t in bm25.tokenize(f)}


def log_line(name, text):
    """Append one line to a log under CLAUDE_FOCUS_DIR. Never raises."""
    try:
        os.makedirs(root_dir(), exist_ok=True)
        with open(os.path.join(root_dir(), name), "a", encoding="utf-8") as f:
            f.write(f"{iso()} {text}\n")
    except OSError:
        pass


def topic_text(reg, slug, t):
    """The words a topic is known by, by field, for the ranked match."""
    return {
        "title": t.get("title") or slug,
        "slug": slug.replace("-", " "),
        "goal": t.get("goal") or "",
        "scope": " ".join(t.get("scope_in") or []),
        "items": " ".join(i.get("title", "") for i in open_items(reg, slug)),
    }


def suggest_topic(reg, data, prompt):
    """The active topic an untracked session's message clearly matches, as (slug, shared words), or None.

    BM25 ranks the active topics against the message. A topic is suggested only when it ranks
    first, leads the second by SUGGEST_LEAD, and shares at least SUGGEST_MIN_TERMS distinct
    words with the message, so one common word never links a session to a topic.
    """
    active = active_topics(data)
    if bm25 is None or not active or not prompt.strip():
        return None
    slugs = sorted(active)
    docs = [topic_text(reg, s, active[s]) for s in slugs]
    ranked = bm25.Index(docs, SUGGEST_WEIGHTS).search(prompt)
    if not ranked:
        return None
    best, top = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    if second and top < SUGGEST_LEAD * second:
        return None
    words = set(bm25.tokenize(prompt)) - generic_stems()
    shared = sorted(words & set(bm25.tokenize(" ".join(docs[best].values()))))
    if len(shared) < SUGGEST_MIN_TERMS:
        return None
    return slugs[best], shared


def maybe_suggest(reg, data, sess, prompt, cfg):
    """suggest_topic for the prompt hook: once per topic per session, off by config or env, never raises."""
    if not cfg.get("suggest_topics", True) or os.environ.get("FOCUS_SUGGEST") == "0":
        return None
    started = now()
    try:
        hit = suggest_topic(reg, data, prompt)
    except Exception as e:  # a suggestion must never break the hook
        log_line("suggest.log", f"error {type(e).__name__}: {e}")
        return None
    took = (now() - started).total_seconds()
    if took > SUGGEST_BUDGET_S:
        log_line("suggest.log", f"slow {took * 1000:.0f} ms for {len(active_topics(data))} topics")
    if not hit or hit[0] in sess.get("suggested", []):
        return None
    sess.setdefault("suggested", []).append(hit[0])
    return hit


def nudge(sess, cfg, slug=None):
    n = sess.get("prompts", 0)
    limit = cfg.get("nudge_after_prompts") or 0
    parts = []
    if limit and n >= limit and (n - limit) % 10 == 0:
        carry = f"/focus join {slug} links it to this topic and " if slug else ""
        parts.append(
            f"This session has had {n} prompts. Suggest a fresh session once the open item is "
            f"finished: in the new session, {carry}/recap picks up where this one left off. "
            "Do not suggest /wrap or /focus done for this: /wrap is the end-of-day sweep and "
            "/focus done closes the topic, and neither starts a fresh session."
        )
    d = sess.get("drift", 0)
    if d and d % 3 == 0:
        parts.append(f"{d} drift warnings so far in this session. Suggest a new session for the side topics.")
    return " ".join(parts)


def emit(event, context, message, cfg, show):
    out = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": context}}
    if message and show:
        out["systemMessage"] = message
    print(json.dumps(out, ensure_ascii=False))


# Each pattern must start a command segment (after optional VAR=value assignments), so the same words
# inside a heredoc body, a quoted string or another program's arguments do not count.
_ENV = r"^(?:[A-Za-z_][A-Za-z0-9_]*=\S*\s+)*"
_GIT = _ENV + r"git(?:\s+-C\s+\S+)*\s+"
GIT_NEW_BRANCH_RE = re.compile(_GIT + r"(?:checkout\s+-[bB]|switch\s+-[cC]|worktree\s+add\b.*\s-[bB])\s+(\S+)")
GIT_PUSH_RE = re.compile(_GIT + r"push\b(.*)$")
GH_PR_RE = re.compile(_ENV + r"gh\s+pr\s+(create|merge|ready|review|comment|close|reopen|edit)\b")
GH_API_RE = re.compile(_ENV + r"gh\s+api\b")
GH_API_PR_WRITE_RE = re.compile(
    r"\b(addPullRequestReviewThreadReply|resolveReviewThread|unresolveReviewThread)\b"
    r"|\bpulls/\d+/comments/\d+/replies\b"
)
PUSH_DELETE_RE = re.compile(r"(?:^|\s)(?:--delete|-d)(?=\s|$)|(?:^|\s):\S")
HEREDOC_RE = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1[^\n]*\n.*?\n[ \t]*\2[ \t]*(?=\n|$)", re.S)
QUOTED_RE = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
PLACEHOLDER_ID_RE = re.compile(r"\x00(\d+)\x00")


# GitHub MCP server tools that change a PR. Keep in sync with the PostToolUse matcher in hooks/hooks.json.
MCP_PR_TOOLS = (
    "create_pull_request|merge_pull_request|update_pull_request|update_pull_request_branch|"
    "pull_request_review_write|create_pull_request_review|create_and_submit_pull_request_review|"
    "submit_pending_pull_request_review|add_reply_to_pull_request_comment"
)
MCP_PR_TOOL_RE = re.compile(r"^mcp__.*__(" + MCP_PR_TOOLS + r")$")


def mcp_pr_refs(tool_input):
    """owner/repo#N from a GitHub MCP tool's input, if it names one."""
    ti = tool_input or {}
    owner, repo_name = ti.get("owner"), ti.get("repo")
    n = ti.get("pullNumber") or ti.get("pull_number") or ti.get("pullRequestNumber")
    if owner and repo_name and str(n or "").isdigit():
        return [f"{owner}/{repo_name}#{n}"]
    return []


NOOP_FLAG_RE = re.compile(r"(?:^|\s)(?:--help|-h|--dry-run|-n)(?=$|\s|[;|&>])")
SEGMENT_RE = re.compile(r"&&|\|\||;|\n")


def command_segments(cmd):
    """[(masked, full)] per command segment. Heredoc bodies are dropped; quoted strings are masked in
    `masked` (so their words neither split segments nor start a command) and restored in `full`."""
    cmd = HEREDOC_RE.sub("<<heredoc", cmd)
    held = []

    def hold(m):
        held.append(m.group(0))
        return f"\x00{len(held) - 1}\x00"

    masked = QUOTED_RE.sub(hold, cmd)
    out = []
    for seg in SEGMENT_RE.split(masked):
        seg = seg.strip().lstrip("({ ").strip()
        if seg:
            out.append((seg, PLACEHOLDER_ID_RE.sub(lambda m: held[int(m.group(1))], seg)))
    return out


def pr_event_in(cmd):
    """True when a command segment changes PR state: gh pr create/merge/..., a git push that is not a
    branch deletion, or a gh api review-thread write. --help/-h/--dry-run/-n segments do not count."""
    for masked, full in command_segments(cmd):
        if NOOP_FLAG_RE.search(masked):
            continue
        push = GIT_PUSH_RE.match(masked)
        if push and not PUSH_DELETE_RE.search(push.group(1)):
            return True
        if GH_PR_RE.match(masked) or (GH_API_RE.match(masked) and GH_API_PR_WRITE_RE.search(full)):
            return True
    return False


def new_branch_in(cmd):
    """The branch a command segment creates (git checkout -b / switch -c / worktree add -b), or None."""
    for masked, _ in command_segments(cmd):
        m = GIT_NEW_BRANCH_RE.match(masked)
        if m and not NOOP_FLAG_RE.search(masked):
            return m.group(1)
    return None


DRIFT_RE = re.compile(r"⚠\ufe0f?\s*Drift:\s*this looks like\s+(.+?)(?:,\s*not\s+[\"“].*)?$", re.M)


def last_turn_texts(path):
    """[(uuid, text)] of the assistant text blocks since the user's last real prompt."""
    entries = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    entries.append(json.loads(line))
                except ValueError:
                    continue
    texts = []
    for e in reversed(entries):
        content = (e.get("message") or {}).get("content")
        if e.get("type") == "user" and not e.get("isMeta"):
            is_prompt = isinstance(content, str) or (
                isinstance(content, list) and any(isinstance(c, dict) and c.get("type") == "text" for c in content)
            )
            if is_prompt:
                break
        elif e.get("type") == "assistant" and isinstance(content, list):
            for c in reversed(content):
                if isinstance(c, dict) and c.get("type") == "text":
                    texts.append((e.get("uuid") or "", c.get("text") or ""))
    return list(reversed(texts))


def stop_hook(reg, data, sid, slug, repo, branch, payload):
    """Count a drift warning and add tree items from this turn's replies. Untracked sessions: nothing."""
    if not slug or not sid:
        return None
    path = payload.get("transcript_path") or ""
    if not path:
        raise FocusError("no transcript_path in the Stop payload")
    texts = last_turn_texts(os.path.expanduser(path))
    sess = reg.session(sid)
    changed = False
    for uuid, text in texts:
        m = DRIFT_RE.search(text)
        if not m:
            continue
        key = uuid or hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
        if key not in sess.get("drift_seen", []):
            sess["drift"] = sess.get("drift", 0) + 1
            sess.setdefault("drift_log", []).append(
                {"subject": short(m.group(1).strip().rstrip("."), 120), "at": iso()}
            )
            sess["drift_seen"] = (sess.get("drift_seen", []) + [key])[-20:]
            changed = True
        break
    added = apply_markers(reg, data["topics"][slug], slug, sid, repo, branch, texts)
    if added:
        sess["items"] = sess.get("items", 0) + added
        changed = True
    if changed:
        if not sess.get("topic"):
            sess["topic"] = slug
        reg.save_session(sid, sess)
    return None


def live_others(reg, sid, worktree, cfg):
    """Other sessions seen in this checkout within live_minutes: [(sid, minutes ago, session)]."""
    sdir = os.path.join(reg.dir, "sessions")
    limit = cfg.get("live_minutes") or 0
    found = []
    for name in sorted(os.listdir(sdir)) if os.path.isdir(sdir) else []:
        other = name[:-5]
        if not name.endswith(".json") or other == re.sub(r"[^A-Za-z0-9_-]", "_", sid):
            continue
        s = read_json(os.path.join(sdir, name), {})
        last = parse_iso(s.get("last"))
        if s.get("worktree") != worktree or not last:
            continue
        minutes = int((now() - last).total_seconds() // 60)
        if minutes <= limit:
            found.append((other, minutes, s))
    return sorted(found, key=lambda x: x[1])


def shared_checkout_warning(others, worktree, data):
    lines, ids = [], []
    for other, minutes, s in others[:3]:
        topic = data["topics"].get(s.get("topic") or "", {}).get("title") or "no topic"
        lines.append(
            f"[focus] Another session is active in this checkout: {other[:8]} (last seen {minutes} min "
            f"ago, branch {s.get('branch') or '?'}, topic {topic})."
        )
        ids.append(f"{other[:8]}, {minutes} min ago")
    lines.append(
        "Both sessions share this branch and topic, and commits from one land on the other's branch. Tell the "
        "user in your first reply. For separate work, suggest a worktree: "
        f"git worktree add ../{os.path.basename(worktree)}-<name> -b <branch> origin/main, then start the "
        "session there."
    )
    msg = "focus: ⚠ another session (" + "; ".join(ids) + ") uses this checkout · use a worktree for separate work"
    return "\n".join(lines), msg


def hook(event, payload):
    cfg = load_config()
    cwd = payload.get("cwd") or os.getcwd()
    sid = payload.get("session_id") or ""
    reg = Registry(bucket_for(cwd, cfg))
    data = reg.load()
    repo, branch, _ = repo_info(cwd)
    slug, how, candidates = resolve(reg, data, sid, repo, branch)
    if slug and how == "branch":
        bind_session(reg, sid, slug, repo, branch, auto=True)
    if event == "stop":
        return stop_hook(reg, data, sid, slug, repo, branch, payload)
    hints = cfg["hints"]
    name = {"session-start": "SessionStart", "prompt": "UserPromptSubmit", "post-tool": "PostToolUse"}[event]

    if event == "session-start":
        worktree = worktree_of(cwd)
        others = live_others(reg, sid, worktree, cfg)
        if sid:
            sess_start = reg.session(sid)
            sess_start.setdefault("topic", slug)
            sess_start.setdefault("prompts", 0)
            sess_start.update({"repo": repo, "branch": branch, "worktree": worktree, "last": iso()})
            reg.save_session(sid, sess_start)
        if slug:
            t = data["topics"][slug]
            sess0 = reg.session(sid)
            ctx = matched_context(
                reg,
                data,
                slug,
                sid,
                how,
                cfg,
                first=True,
                fresh_auto=bool(sess0.get("auto_joined")) and sess0.get("prompts", 0) == 0,
            )
            msg = f"🎯 focus: {t.get('title', slug)}" + (
                f" · {t['artifact_url']}" if t.get("artifact_url") else " · no board yet (/focus)"
            )
            n_open = len(open_items(reg, slug))
            if n_open:
                msg += f" · {n_open} open item{'s' if n_open > 1 else ''}"
            top = (t.get("queue_top") or {}).get("needs_you") or []
            if top:
                ctx += (
                    "\nNext up, from the last refresh: "
                    + "; ".join(f"{k}. {lead}" for k, lead in enumerate(top, 1))
                    + ". Mention the first one in your first reply."
                )
                msg += f" · next: {top[0]}"
        else:
            ctx = untracked_context(reg, data, sid, repo, branch, how, candidates, first=True)
            if how == "conflict":
                msg = f"focus: branch claimed by {', '.join(candidates)} · /focus join <slug>"
            elif active_topics(data):
                msg = "focus: untracked session · /focus join <slug> or /focus new <name> · topics: " + ", ".join(
                    sorted(active_topics(data))
                )
            else:
                msg = "focus: untracked session · /focus new <name> starts a topic board"
        if others:
            warn_ctx, warn_msg = shared_checkout_warning(others, worktree, data)
            ctx += "\n" + warn_ctx
            msg = warn_msg + " · " + msg
        return emit(name, ctx, msg, cfg, hints in ("all", "start"))

    if event == "prompt":
        prompt = str(payload.get("prompt") or "")
        sess = reg.session(sid)
        sess["prompts"] = sess.get("prompts", 0) + 1
        sess["last"] = iso()
        sess.setdefault("topic", slug)
        sess.update({"repo": repo, "branch": branch, "worktree": worktree_of(cwd)})
        reg.save_session(sid, sess)
        if prompt.lstrip().startswith(("/focus", "/tkrisztian95-skills:focus")):
            return emit(name, f"[focus] session id: {sid} (pass it as --session).", "", cfg, False)
        first = sess["prompts"] == 1
        if slug:
            t = data["topics"][slug]
            ctx = matched_context(
                reg, data, slug, sid, how, cfg, first=first, fresh_auto=bool(sess.get("auto_joined")) and first
            )
            msg = f"🎯 {t.get('title', slug)}"
        else:
            ctx = untracked_context(reg, data, sid, repo, branch, how, candidates, first=first)
            msg = "focus: untracked · /focus join <slug> | /focus new <name>"
            hit = None if how == "conflict" else maybe_suggest(reg, data, sess, prompt, cfg)
            if hit:
                hs, shared = hit
                reg.save_session(sid, sess)
                ctx += (
                    f'\nThis message matches topic "{data["topics"][hs].get("title", hs)}" (slug {hs}; shared '
                    f"words: {', '.join(shared[:6])}). In your reply, suggest in one line: '/focus join {hs}' "
                    "links this session to it. Do not join it yourself; the user decides."
                )
                msg = f"focus: untracked · looks like {hs} · /focus join {hs}"
        extra = nudge(sess, cfg, slug)
        if extra:
            ctx += "\n" + extra
            msg += " · " + ("long session, consider a fresh one" if "prompts" in extra else "many drifts")
        return emit(name, ctx, msg, cfg, hints == "all")

    # post-tool: Bash commands or GitHub MCP tools that change PR or branch state
    tool_name = str(payload.get("tool_name") or "")
    response_obj = payload.get("tool_response")
    if isinstance(response_obj, dict) and (response_obj.get("interrupted") or response_obj.get("isError")):
        return None
    response = json.dumps(response_obj or "", ensure_ascii=False)
    pr_urls = {norm_pr(m.group(0)) for m in PR_URL_RE.finditer(response)}
    if tool_name.startswith("mcp__"):
        if not MCP_PR_TOOL_RE.match(tool_name):
            return None
        pr_event, new_branch = True, None
        pr_urls |= set(mcp_pr_refs(payload.get("tool_input")))
    else:
        cmd = str((payload.get("tool_input") or {}).get("command") or "")
        pr_event = pr_event_in(cmd)
        new_branch = new_branch_in(cmd)
    if not (pr_event or new_branch):
        return None
    pr_urls = sorted(pr_urls)
    lines, msg = [], ""
    if slug:
        t = data["topics"][slug]
        known = set(t.get("prs", []))
        new_prs = [p for p in pr_urls if p not in known]
        if new_branch:
            nb = new_branch
            lines.append(
                f"[focus] New branch {nb}. Ask whether it belongs to topic {slug}; if yes run "
                f"{SELF} add-branch {slug} {repo}@{nb}."
            )
            msg = f"focus: new branch {nb} · /focus add-branch?"
        if pr_event:
            if new_prs:
                lines.append(
                    f"[focus] PR {', '.join(new_prs)} is not linked to topic {slug}. Ask whether to "
                    f"link it ({SELF} add-pr {slug} {' '.join(new_prs)}), then update its row on the board."
                )
                msg = f"focus: link {', '.join(new_prs)} to {slug}?"
            else:
                lines.append(
                    f"[focus] PR state changed in topic {slug}. Before you end this turn, refresh "
                    "the PR rows on the topic board (focus skill: export, then ArtifactData batch)."
                )
                msg = msg or f"focus: PR changed · board update due for {slug}"
    else:
        lines.append(
            "[focus] This session is untracked, so the PR or branch you just touched is on no topic "
            "board. End your reply with one line suggesting /focus new <name> or /focus join <slug>."
        )
        msg = "focus: untracked PR/branch work · /focus new | /focus join"
    return emit(name, "\n".join(lines), msg, cfg, hints == "all")


# --- PR status and review ledger ----------------------------------------------

PR_QUERY = """query($owner:String!,$repo:String!,$n:Int!){repository(owner:$owner,name:$repo){pullRequest(number:$n){
number title url state isDraft reviewDecision mergeStateStatus headRefName baseRefName updatedAt
commits(last:1){nodes{commit{statusCheckRollup{state}}}}
reviewThreads(first:100){nodes{isResolved isOutdated}}
reviewRequests(first:20){nodes{requestedReviewer{... on User{login} ... on Team{name} ... on Bot{login}}}}}}}"""


def gh_pr(pr):
    owner_repo, n = pr.split("#")
    owner, repo = owner_repo.split("/")
    try:
        r = subprocess.run(
            [
                "gh",
                "api",
                "graphql",
                "-f",
                f"owner={owner}",
                "-f",
                f"repo={repo}",
                "-F",
                f"n={n}",
                "-f",
                f"query={PR_QUERY}",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"error": f"gh failed: {e}"}
    if r.returncode != 0:
        return {"error": short(r.stderr or r.stdout or "gh failed", 200)}
    try:
        node = json.loads(r.stdout)["data"]["repository"]["pullRequest"]
    except (ValueError, KeyError, TypeError):
        return {"error": "unexpected gh output"}
    if not node:
        return {"error": "PR not found"}
    commits = (node.get("commits") or {}).get("nodes") or []
    rollup = ((commits[0].get("commit") or {}).get("statusCheckRollup") or {}) if commits else {}
    threads = (node.get("reviewThreads") or {}).get("nodes") or []
    return {
        "number": node["number"],
        "title": node["title"],
        "url": node["url"],
        "state": "DRAFT" if node["isDraft"] and node["state"] == "OPEN" else node["state"],
        "review": node.get("reviewDecision") or "",
        "merge_state": node.get("mergeStateStatus") or "",
        "checks": rollup.get("state") or "NONE",
        "threads_open": sum(1 for t in threads if not t.get("isResolved")),
        "threads_total": len(threads),
        "head": node.get("headRefName") or "",
        "base": node.get("baseRefName") or "",
        "pr_updated": node.get("updatedAt") or "",
        "reviewers": [
            r
            for r in (
                ((n.get("requestedReviewer") or {}).get("login") or (n.get("requestedReviewer") or {}).get("name"))
                for n in (node.get("reviewRequests") or {}).get("nodes") or []
            )
            if r
        ],
    }


FIELD_RE = re.compile(r"^- ([A-Za-z ()-]+):\s*(.*)$")
PLACEHOLDER_RE = re.compile(r"^<.*>$")


def ledger_sections(pr):
    """One dict of observed fields per thread in the address-review ledger, or None without a ledger."""
    owner_repo, n = pr.split("#")
    base = os.path.expanduser(os.environ.get("CLAUDE_REVIEW_LEDGER_DIR") or "~/.claude/review-ledger")
    path = os.path.join(base, owner_repo, f"pr-{n}.md")
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    sections = []
    for section in re.split(r"^## ", text, flags=re.M)[1:]:
        lines = section.splitlines()
        fields = {"_head": lines[0].strip() if lines else ""}
        for line in lines[1:]:
            m = FIELD_RE.match(line.strip())
            if m and not PLACEHOLDER_RE.match(m.group(2).strip()) and m.group(2).strip():
                fields[m.group(1).strip()] = m.group(2).strip()
        sections.append(fields)
    return sections


def ledger_counts(pr):
    """Counts from the address-review ledger for this PR, or None if there is none."""
    sections = ledger_sections(pr)
    if sections is None:
        return None
    counts = {"threads": 0, "probed": 0, "real": 0, "not_real": 0, "discuss": 0, "fixed": 0, "followup": 0, "posted": 0}
    for fields in sections:
        counts["threads"] += 1
        verdict = fields.get("Verdict", "").split(" ")[0].lower()
        if verdict:
            counts["probed"] += 1
            if verdict == "real":
                counts["real"] += 1
            elif verdict == "needs-discussion":
                counts["discuss"] += 1
            else:
                counts["not_real"] += 1
        if re.match(r"^[0-9a-f]{7,40}\b", fields.get("Fix", "")):
            counts["fixed"] += 1
        if fields.get("Follow-up"):
            counts["followup"] += 1
        if fields.get("Posted"):
            counts["posted"] += 1
    return counts


# --- export and render --------------------------------------------------------


def topic_doc(slug, t, bucket):
    return {
        "slug": slug,
        "bucket": bucket,
        "title": t.get("title", slug),
        "goal": t.get("goal", ""),
        "scope_in": t.get("scope_in", []),
        "scope_out": t.get("scope_out", []),
        "status": t.get("status", "active"),
        "branches": t.get("branches", []),
        "prs": t.get("prs", []),
        "tickets": t.get("tickets", []),
        "plan": t.get("plan", {}),
        "created": t.get("created", ""),
        "updated": iso(),
    }


def session_docs(reg, slug):
    out = {}
    sdir = os.path.join(reg.dir, "sessions")
    for name in sorted(os.listdir(sdir)) if os.path.isdir(sdir) else []:
        if not name.endswith(".json"):
            continue
        s = read_json(os.path.join(sdir, name), {})
        if s.get("topic") == slug:
            sid = name[:-5]
            out[sid] = {
                "session": sid[:8],
                "repo": s.get("repo", ""),
                "branch": s.get("branch", ""),
                "prompts": s.get("prompts", 0),
                "drift": s.get("drift", 0),
                "items": s.get("items", 0),
                "joined": s.get("joined", ""),
                "last": s.get("last", ""),
            }
    return out


def drift_docs(reg, slug):
    out = {}
    sdir = os.path.join(reg.dir, "sessions")
    for name in sorted(os.listdir(sdir)) if os.path.isdir(sdir) else []:
        if not name.endswith(".json"):
            continue
        s = read_json(os.path.join(sdir, name), {})
        if s.get("topic") != slug:
            continue
        sid = name[:-5]
        for d in s.get("drift_log", []):
            doc_id = "d-" + re.sub(r"\D", "", d.get("at", "")) + "-" + sid[:8]
            out[doc_id] = {"subject": d.get("subject", ""), "session": sid, "at": d.get("at", "")}
    return out


def item_docs(reg, t, slug, pr_rows):
    """The whole tree: root, one node per linked PR, ledger follow-ups under their PR, stored items."""
    out = {
        "root": {
            "id": "root",
            "kind": "root",
            "title": t.get("title", slug),
            "parent": "",
            "status": t.get("status", "active"),
        }
    }
    for pr in t.get("prs", []):
        row = pr_rows.get(pr_doc_id(pr), {})
        nid = pr_node_id(pr)
        owner_repo, n = pr.split("#")
        out[nid] = {
            "id": nid,
            "kind": "pr",
            "pr": pr,
            "title": row.get("title") or pr,
            "parent": "root",
            "status": "done" if row.get("state") in ("MERGED", "CLOSED") else "open",
            "link": row.get("url") or f"https://github.com/{owner_repo}/pull/{n}",
        }
        for idx, sec in enumerate(ledger_sections(pr) or [], start=1):
            fu = sec.get("Follow-up")
            if not fu:
                continue
            lid = f"lf~{pr_doc_id(pr)}~{idx}"
            out[lid] = {
                "id": lid,
                "kind": "followup",
                "parent": nid,
                "status": "open",
                "source": "ledger",
                "title": "Review follow-up: " + short(sec.get("Claim") or sec.get("_head", ""), 140),
                "link": fu if fu.startswith("http") else "",
                "ticket": "" if fu.startswith("http") else fu,
            }
    for iid, it in Items(reg, slug).load()["items"].items():
        out[iid] = dict(it)
    return out


BLOCKED_CHECKS = ("FAILURE", "ERROR")
RUNNING_CHECKS = ("PENDING", "EXPECTED")


def stack_depth(rows):
    """Depth of each open PR in its repo's stack: 0 sits on a branch no other open PR owns."""
    open_rows = [r for r in rows if r.get("state") in ("OPEN", "DRAFT")]
    by_head = {(r["repo"], r.get("head")): r for r in open_rows if r.get("head")}
    depth = {}

    def walk(r, seen):
        key = r["pr"]
        if key in depth:
            return depth[key]
        parent = by_head.get((r["repo"], r.get("base")))
        d = 0 if not parent or parent["pr"] in seen else walk(parent, seen | {key}) + 1
        depth[key] = d
        return d

    for r in open_rows:
        walk(r, set())
    return depth


def build_queue(pr_rows, items):
    """'Needs you' in suggested order, and 'waiting on others', from PR rows and tree items.

    Needs-you ranks: 0 refresh failed, 1 blocked (failing checks, changes requested, conflicts),
    2 open review threads, 3 behind its base, 4 draft ready to mark ready, 5 approved and clean (merge),
    6 open questions, 7 open follow-ups and to-dos. Within a rank: lower in the PR stack first, then by number
    or age. Waiting on others: reviews, running checks, `waiting` items. Branch-offs (`branch` items) are the
    user's own work in another session, so they appear in neither list, only in the tree.
    """
    rows = list(pr_rows.values())
    depth = stack_depth(rows)
    needs, waiting = [], []

    def add(lst, rank, lead, detail="", link="", ref="", order=(0, 0, "")):
        lst.append({"rank": rank, "lead": lead, "detail": detail, "link": link, "ref": ref, "_o": order})

    for r in rows:
        ref = r.get("pr", "")
        if r.get("error"):
            add(needs, 0, f"Refresh failed for {ref}", r["error"], ref=ref, order=(0, 0, ref))
            continue
        if r.get("state") not in ("OPEN", "DRAFT"):
            continue
        n, link = r.get("number", 0), r.get("url", "")
        o = (depth.get(ref, 0), n, "")
        blocked = []
        if r.get("checks") in BLOCKED_CHECKS:
            blocked.append("failing checks")
        if r.get("review") == "CHANGES_REQUESTED":
            blocked.append("changes requested")
        if r.get("merge_state") == "DIRTY":
            blocked.append("conflicts")
        if len(blocked) == 1 and blocked[0] == "failing checks":
            add(needs, 1, f"Fix failing checks on #{n}", r.get("title", ""), link, ref, o)
        elif blocked:
            add(needs, 1, f"Unblock #{n}", ", ".join(blocked), link, ref, o)
        if r.get("threads_open"):
            k = r["threads_open"]
            add(needs, 2, f"Answer {k} open thread{'s' if k > 1 else ''} on #{n}", "address-review", link, ref, o)
        if r.get("merge_state") == "BEHIND":
            add(needs, 3, f"Rebase #{n} onto {r.get('base') or 'its base'}", "", link, ref, o)
        running = r.get("checks") in RUNNING_CHECKS
        clear = not blocked and not r.get("threads_open")
        if r.get("state") == "DRAFT":
            if clear and not running:
                add(needs, 4, f"Mark #{n} ready for review", r.get("title", ""), link, ref, o)
        elif clear and r.get("review") == "APPROVED" and r.get("merge_state") == "CLEAN" and not running:
            add(needs, 5, f"Merge #{n} (your call)", r.get("title", ""), link, ref, o)
        elif clear and r.get("review") != "APPROVED":
            who = r.get("reviewers") or []
            add(
                waiting,
                0,
                f"Review on #{n}",
                "from " + ", ".join(who) if who else "no reviewer requested",
                link,
                ref,
                o,
            )
        if running:
            add(waiting, 1, f"Checks running on #{n}", "", link, ref, o)

    for i in items.values():
        if i.get("status") != "open" or is_blocked(items, i):
            continue
        o = (0, i.get("order", 0), i.get("at", ""))
        if i.get("kind") == "question":
            add(needs, 6, f"Decide: {i['title']}", i["id"], i.get("link", ""), i["id"], o)
        elif i.get("kind") in ("followup", "todo"):
            add(needs, 7, i["title"], i["id"], i.get("link", ""), i["id"], o)
        elif i.get("kind") == "waiting":
            add(waiting, 2, i["title"], i["id"], i.get("link", ""), i["id"], o)
        # branch items are the user's own work in another session: they stay in the tree, not in the queue

    for lst in (needs, waiting):
        lst.sort(key=lambda e: (e["rank"],) + e["_o"])
        for e in lst:
            del e["_o"]
    return {"needs_you": needs, "waiting": waiting, "at": iso()}


def build_export(reg, data, slug, use_gh=True):
    t = topic_or_die(data, slug)
    rows = {
        "topic": {"main": topic_doc(slug, t, reg.bucket)},
        "prs": {},
        "sessions": session_docs(reg, slug),
        "drift": drift_docs(reg, slug),
    }
    for pr in t.get("prs", []):
        row = {"pr": pr, "repo": pr.split("#")[0], "refreshed": iso()}
        row.update(gh_pr(pr) if use_gh else {"error": "not refreshed (--no-gh)"})
        row["ledger"] = ledger_counts(pr)
        rows["prs"][pr_doc_id(pr)] = row
    rows["items"] = item_docs(reg, t, slug, rows["prs"])
    rows["queue"] = {"main": build_queue(rows["prs"], Items(reg, slug).load()["items"])}
    return rows


def write_export(reg, slug, rows):
    out_dir = os.path.join(reg.dir, slug, "export")
    manifest = []
    for coll, docs in rows.items():
        cdir = os.path.join(out_dir, coll)
        if os.path.isdir(cdir):
            for old in os.listdir(cdir):
                os.remove(os.path.join(cdir, old))
        for doc_id, doc in docs.items():
            path = os.path.join(cdir, doc_id + ".json")
            write_json(path, doc)
            manifest.append({"collection": coll, "doc_id": doc_id, "file_path": path})
    return manifest


def render(rows, title, local):
    with open(TEMPLATE, encoding="utf-8") as f:
        html = f.read()
    esc = title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    html = html.replace("{{TOPIC_TITLE}}", esc)
    seed = json.dumps(rows if local else {}, ensure_ascii=False).replace("</", "<\\/")
    return html.replace("{{SEED_JSON}}", seed)


# --- CLI ------------------------------------------------------------------------


def context(args):
    cfg = load_config()
    cwd = os.getcwd()
    reg = Registry(bucket_for(cwd, cfg))
    repo, branch, is_default = repo_info(cwd)
    return cfg, reg, repo, branch, is_default


def claim_branch(t, repo, branch, is_default):
    if repo and branch and not is_default:
        key = f"{repo}@{branch}"
        if key not in t.setdefault("branches", []):
            t["branches"].append(key)
            return key
    return None


def main(argv=None):
    p = argparse.ArgumentParser(prog="focus.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("where")
    w.add_argument("--session", default="")
    ls = sub.add_parser("list")
    ls.add_argument("--all", action="store_true")
    sub.add_parser("show").add_argument("slug")
    n = sub.add_parser("new")
    n.add_argument("slug")
    n.add_argument("--title", required=True)
    n.add_argument("--goal", required=True)
    n.add_argument("--in", dest="scope_in", action="append", default=[])
    n.add_argument("--out", dest="scope_out", action="append", default=[])
    n.add_argument("--session", default="")
    n.add_argument("--no-branch", action="store_true")
    e = sub.add_parser("edit")
    e.add_argument("slug")
    e.add_argument("--title")
    e.add_argument("--goal")
    e.add_argument("--in", dest="scope_in", action="append")
    e.add_argument("--out", dest="scope_out", action="append")
    u = sub.add_parser("set-url")
    u.add_argument("slug")
    u.add_argument("url")
    j = sub.add_parser("join")
    j.add_argument("slug")
    j.add_argument("--session", default="")
    j.add_argument("--no-branch", action="store_true")
    sub.add_parser("leave").add_argument("--session", default="")
    ab = sub.add_parser("add-branch")
    ab.add_argument("slug")
    ab.add_argument("ref", nargs="?")
    ap = sub.add_parser("add-pr")
    ap.add_argument("slug")
    ap.add_argument("prs", nargs="+")
    rp = sub.add_parser("remove-pr")
    rp.add_argument("slug")
    rp.add_argument("prs", nargs="+")
    st = sub.add_parser("status")
    st.add_argument("slug")
    st.add_argument("status", choices=["active", "parked", "done"])
    sub.add_parser("drift").add_argument("--session", required=True)
    ia = sub.add_parser("item-add")
    ia.add_argument("slug")
    ia.add_argument("kind", choices=ITEM_KINDS)
    ia.add_argument("title")
    ia.add_argument("--under", default="root")
    ia.add_argument("--link", default="")
    ia.add_argument("--session", default="")
    ist = sub.add_parser("item-status")
    ist.add_argument("slug")
    ist.add_argument("id")
    ist.add_argument("status", choices=ITEM_STATUSES)
    im = sub.add_parser("item-move")
    im.add_argument("slug")
    im.add_argument("id")
    im.add_argument("--under", required=True)
    sub.add_parser("items").add_argument("slug")
    pl = sub.add_parser("import-plan")
    pl.add_argument("slug")
    pl.add_argument("file")
    ex = sub.add_parser("export")
    ex.add_argument("slug")
    ex.add_argument("--no-gh", action="store_true")
    rd = sub.add_parser("render")
    rd.add_argument("slug")
    rd.add_argument("--out", required=True)
    rd.add_argument("--local", action="store_true")
    rd.add_argument("--no-gh", action="store_true")
    hk = sub.add_parser("hook")
    hk.add_argument("event", choices=["session-start", "prompt", "post-tool", "stop"])
    a = p.parse_args(argv)

    if a.cmd == "hook":
        try:
            hook(a.event, json.load(sys.stdin))
            return 0
        except Exception as err:  # never block a prompt or a session on our own error
            print(f"focus hook: {err}, hints are OFF for this call", file=sys.stderr)
            return 1

    try:
        return run(a)
    except FocusError as err:
        print(f"focus: {err}", file=sys.stderr)
        return 1


def out(obj):
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def run(a):
    cfg, reg, repo, branch, is_default = context(a)

    if a.cmd == "where":
        data = reg.load()
        slug, how, cands = resolve(reg, data, a.session, repo, branch)
        out(
            {
                "bucket": reg.bucket,
                "registry": reg.path,
                "repo": repo,
                "branch": branch,
                "default_branch": is_default,
                "topic": slug,
                "match": how,
                "candidates": cands,
                "artifact_url": data["topics"].get(slug, {}).get("artifact_url", "") if slug else "",
                "active_topics": sorted(active_topics(data)),
            }
        )
        return 0

    if a.cmd == "list":
        data = reg.load()
        rows = [
            {
                "slug": s,
                "title": t.get("title", s),
                "status": t.get("status", "active"),
                "prs": len(t.get("prs", [])),
                "branches": t.get("branches", []),
                "artifact_url": t.get("artifact_url", ""),
                "refreshed": t.get("refreshed", ""),
            }
            for s, t in sorted(data["topics"].items())
            if a.all or t.get("status", "active") != "done"
        ]
        out({"bucket": reg.bucket, "topics": rows})
        return 0

    if a.cmd == "show":
        data = reg.load()
        out({"slug": a.slug, "bucket": reg.bucket, **topic_or_die(data, a.slug)})
        return 0

    if a.cmd == "drift":
        sess = reg.session(a.session)
        sess["drift"] = sess.get("drift", 0) + 1
        reg.save_session(a.session, sess)
        out({"session": a.session, "drift": sess["drift"], "topic": sess.get("topic")})
        return 0

    if a.cmd == "leave":
        sess = reg.session(a.session)
        sess["topic"] = None
        reg.save_session(a.session, sess)
        out({"session": a.session, "topic": None})
        return 0

    if a.cmd == "import-plan":
        path = os.path.abspath(os.path.expanduser(a.file))
        plan = load_plan(path)
        topic_or_die(reg.load(), a.slug)
        with Items(reg, a.slug).edit() as d:
            result = import_plan(d, plan)
        with reg.edit() as data:
            t = topic_or_die(data, a.slug)
            t["plan"] = {"file": path, "map_url": plan.get("map_url", ""), "imported": iso()}
            tickets = [e.get("ticket") for e in plan["steps"] + (plan.get("side_track") or []) if e.get("ticket")]
            t["tickets"] = list(dict.fromkeys(t.get("tickets", []) + tickets))
        out({"slug": a.slug, "plan": path, **result})
        return 0

    if a.cmd in ("item-add", "item-status", "item-move", "items"):
        t = topic_or_die(reg.load(), a.slug)
        store = Items(reg, a.slug)
        if a.cmd == "items":
            out({"slug": a.slug, "items": sorted(store.load()["items"].values(), key=lambda i: int(i["id"][1:]))})
            return 0
        with store.edit() as d:
            if a.cmd == "item-add":
                check_parent(d, t, a.under)
                iid = new_item(d, a.kind, a.title, a.under, session=a.session, link=a.link)
                result = {"id": iid, **d["items"][iid]}
            else:
                if a.id not in d["items"]:
                    raise FocusError(f"no item '{a.id}' (stored items are i1, i2, ...)")
                if a.cmd == "item-status":
                    d["items"][a.id]["status"] = a.status
                else:
                    check_parent(d, t, a.under)
                    if a.under == a.id or a.under in descendants(d, a.id):
                        raise FocusError(f"cannot move {a.id} under its own descendant {a.under}")
                    d["items"][a.id]["parent"] = a.under
                result = d["items"][a.id]
        out(result)
        return 0

    if a.cmd in ("export", "render"):
        data = reg.load()
        t = topic_or_die(data, a.slug)
        if a.cmd == "render" and not a.local:
            rows = {}
        else:
            rows = build_export(reg, data, a.slug, use_gh=not a.no_gh)
        if a.cmd == "export":
            manifest = write_export(reg, a.slug, rows)
            errors = {d["pr"]: d["error"] for d in rows["prs"].values() if d.get("error")}
            if not a.no_gh:  # without gh nothing was refreshed; keep the stale-board hint honest
                heads = {d["pr"]: d["head"] for d in rows["prs"].values() if d.get("head")}
                q = rows["queue"]["main"]
                with reg.edit() as d2:
                    d2["topics"][a.slug]["refreshed"] = iso()
                    d2["topics"][a.slug].setdefault("pr_heads", {}).update(heads)
                    d2["topics"][a.slug]["queue_top"] = {
                        "at": q["at"],
                        "needs_you": [e["lead"] for e in q["needs_you"][:3]],
                    }
            out({"artifact_url": t.get("artifact_url", ""), "writes": manifest, "pr_errors": errors})
        else:
            html = render(rows, t.get("title", a.slug), a.local)
            os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(html)
            out({"file": os.path.abspath(a.out), "local": a.local})
        return 0

    with reg.edit() as data:
        if a.cmd == "new":
            if not SLUG_RE.match(a.slug):
                raise FocusError("slug must be lowercase letters, digits and hyphens (max 48)")
            if a.slug in data["topics"]:
                raise FocusError(f"topic '{a.slug}' already exists; use join or edit")
            t = {
                "title": a.title,
                "goal": a.goal,
                "scope_in": a.scope_in,
                "scope_out": a.scope_out,
                "status": "active",
                "branches": [],
                "prs": [],
                "tickets": [],
                "artifact_url": "",
                "created": iso(),
                "refreshed": "",
            }
            claimed = None if a.no_branch else claim_branch(t, repo, branch, is_default)
            data["topics"][a.slug] = t
            result = {"created": a.slug, "bucket": reg.bucket, "claimed_branch": claimed}
        elif a.cmd == "edit":
            t = topic_or_die(data, a.slug)
            for k in ("title", "goal", "scope_in", "scope_out"):
                v = getattr(a, k)
                if v is not None:
                    t[k] = v
            result = {"edited": a.slug}
        elif a.cmd == "set-url":
            topic_or_die(data, a.slug)["artifact_url"] = a.url
            result = {"slug": a.slug, "artifact_url": a.url}
        elif a.cmd == "join":
            t = topic_or_die(data, a.slug)
            if t.get("status") == "done":
                raise FocusError(f"topic '{a.slug}' is done; set it active first")
            claimed = None if a.no_branch else claim_branch(t, repo, branch, is_default)
            result = {"joined": a.slug, "claimed_branch": claimed}
        elif a.cmd == "add-branch":
            t = topic_or_die(data, a.slug)
            ref = a.ref or (f"{repo}@{branch}" if repo and branch else "")
            if not re.match(r"^[^@\s]+@\S+$", ref or ""):
                raise FocusError("give REPO@BRANCH, or run inside a git checkout")
            if ref not in t.setdefault("branches", []):
                t["branches"].append(ref)
            others = [s for s, o in active_topics(data).items() if s != a.slug and ref in o.get("branches", [])]
            result = {"slug": a.slug, "branch": ref, "also_claimed_by": others}
        elif a.cmd == "add-pr":
            t = topic_or_die(data, a.slug)
            added = []
            for ref in a.prs:
                pr = norm_pr(ref)
                if pr not in t.setdefault("prs", []):
                    t["prs"].append(pr)
                    added.append(pr)
            result = {"slug": a.slug, "added": added, "prs": t["prs"]}
        elif a.cmd == "remove-pr":
            t = topic_or_die(data, a.slug)
            gone = {norm_pr(r) for r in a.prs}
            t["prs"] = [p for p in t.get("prs", []) if p not in gone]
            result = {
                "slug": a.slug,
                "removed": sorted(gone),
                "prs": t["prs"],
                "delete_rows": [pr_doc_id(p) for p in sorted(gone)],
            }
        elif a.cmd == "status":
            topic_or_die(data, a.slug)["status"] = a.status
            result = {"slug": a.slug, "status": a.status}
        else:
            raise FocusError(f"unknown command {a.cmd}")

    if a.cmd in ("new", "join"):
        bind_session(reg, a.session, a.slug, repo, branch)
    out(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
