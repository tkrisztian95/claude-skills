#!/usr/bin/env python3
"""pr-quiz resolver: gate mode, pass status, result log, and config.

Used by the pr-quiz skill and by the pr-quiz gate hook. Standard library only.

  pr_quiz.py mode   --repo OWNER/NAME --pr N [--cwd DIR]
  pr_quiz.py status --repo OWNER/NAME --pr N [--cwd DIR]
  pr_quiz.py log    --repo OWNER/NAME --pr N --head-sha SHA --mode off|soft|hard
                    --result pass|fail|skip [--rounds N] [--missed cat,cat]
                    [--answer-seconds S] [--kind auto|author|review] [--reason TEXT] [--cwd DIR]
  pr_quiz.py config [--scope user|project] [--set-mode off|soft|hard] [--dry-run] [--cwd DIR]
  pr_quiz.py seal   --work DIR --round ID [--draft FILE]
  pr_quiz.py check  --work DIR --round ID
  pr_quiz.py reveal --work DIR --round ID --pick A|B|C|D

Sealed rounds keep the lie's position out of the asking agent's hands, so it
cannot leak it in chat before the user picks. A drafter writes
<work>/round-<id>.draft.json: {"focus", "slots": [4 x {"category", "where",
"truth": {"text", "evidence", "why"}, "lie": {"text", "evidence", "actual",
"why"}}]}, in label order A-D. "focus" names the one change the whole round is
about. "where" points the user to the place to read (a repo path and the
enclosing function or module); truth and lie share it. "why" is the one-line
lesson shown at the reveal.
`seal` draws the lie's slot with `secrets`, writes <work>/round-<id>.key.json
(mode 600) and prints only the 4 statements. The verifier writes one
"<label>: true|false ..." line per statement to <work>/round-<id>.verdict.txt;
`check` compares it with the key and prints only "match" (plus the
disagreeing labels on a mismatch, when the round is thrown away). `reveal`
prints the key after the pick, with a "feedback" line addressed to the user,
who made the pick.

Config (JSON), merged in this order, later overrides earlier key by key:
  1. built-in defaults
  2. user:    ~/.claude/pr-quiz.json
  3. project: <repo root>/.claude/pr-quiz.json   (repo root = nearest parent of --cwd with .git)
  4. env:     PR_QUIZ_MODE=off|soft|hard  (overrides the base "mode" only; rules still apply)
"rules" is appended across layers (user rules, then project rules); "rounds"
is merged one level deep.

Rules are evaluated in order and every matching rule applies, so the last match
wins. All "when" keys of a rule must match (AND): min_changed_lines,
max_changed_lines (additions + deletions), min_files, paths (fnmatch globs, any
changed file matches; a leading "**/" also matches at the repo root), labels
(any PR label, case-insensitive), base (base branch name or list of names).

`status` takes the newest result for the same repo + pr + head_sha: a later
fail cancels an earlier pass or skip, a later pass satisfies again, and the
newest result must be within pass_valid_hours. Skips that cannot satisfy the
gate (see below) are ignored.

Log: $SESSION_RETRO_DIR/quiz.jsonl (default ~/.claude/retros/quiz.jsonl), one
JSON object per line, appended with a single write.

Skips in hard mode follow "allow_skip_in_hard":
  false (default)  a skip needs a reason in the user's own words (10+ characters, not generic)
  true             a skip needs no reason
  "never"          no skip; `log --result skip` fails and `status` ignores every skip
Any other value is treated as false and reported. Each entry records the value
at log time, so `status` does not judge an old skip's reason again (except that
a current "never" ignores all skips).

`log --kind` defaults to auto: the script compares the PR author's login
(`gh pr view --json author`) with the signed-in user (`gh api user`). Same
login: "author"; another login: "review". The detected kind wins over a
--kind flag that disagrees (the entry records "kind_source": "gh" and a
warning); --kind is used only when gh cannot tell ("kind_source": "flag").
A soft-mode skip needs --reason: the user's one line, or "none given" when
they decline to give one. A hard-mode skip never accepts "none given".

Every command prints one JSON object on stdout. Errors print
{"error": "<code>", "message": "..."} and exit 1.
"""

import argparse
import copy
import fnmatch
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

MODES = ("off", "soft", "hard")
RESULTS = ("pass", "fail", "skip")
KINDS = ("author", "review")
NO_REASON = "none given"  # logged when the user declines to say why a soft-mode skip is fine
CATEGORIES = ("behaviour", "scope-risk", "decisions", "verification")
SKIP_POLICIES = (False, True, "never")  # values of allow_skip_in_hard
WHEN_KEYS = ("min_changed_lines", "max_changed_lines", "min_files", "paths", "labels", "base")
DEFAULTS = {
    "mode": "soft",
    "rules": [],
    "pass_valid_hours": 24,
    "rounds": {"soft": 1, "hard": 3},
    "allow_skip_in_hard": False,
}
GH_FIELDS = "additions,deletions,changedFiles,files,labels,baseRefName,headRefOid"
SHA = re.compile(r"^[0-9a-f]{40}$")
# A hard-mode skip needs a reason in the user's own words. A reason made only of
# these words says nothing about why the quiz is not needed.
MIN_REASON_CHARS = 10
FILLER = {
    "skip",
    "skipping",
    "skipped",
    "skip it",
    "no",
    "time",
    "no time",
    "n/a",
    "na",
    "n",
    "a",
    "later",
    "ok",
    "okay",
    "not",
    "now",
    "not now",
    "none",
    "nothing",
    "it",
    "the",
    "this",
    "quiz",
    "please",
    "pls",
    "just",
    "for",
    "i",
    "m",
    "am",
    "im",
    "too",
    "busy",
    "whatever",
    "fine",
    "yes",
    "go",
    "ahead",
    "do",
    "dont",
    "don't",
    "need",
    "want",
    "to",
    "in",
    "hurry",
    "rush",
    "again",
    "one",
    "given",
}


class Fail(Exception):
    def __init__(self, code, message, **extra):
        super().__init__(message)
        self.code, self.message, self.extra = code, message, extra


class JsonArgParser(argparse.ArgumentParser):
    def error(self, message):
        raise Fail("bad_args", message)


def out(obj):
    print(json.dumps(obj, indent=1, sort_keys=False))


# --- config -----------------------------------------------------------------


def user_config_path():
    return os.path.join(os.path.expanduser("~"), ".claude", "pr-quiz.json")


def repo_root(cwd):
    """Nearest directory at or above cwd that holds .git (a dir, or a file in a worktree)."""
    d = os.path.abspath(cwd or os.getcwd())
    while True:
        if os.path.exists(os.path.join(d, ".git")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def project_config_path(cwd):
    root = repo_root(cwd)
    return os.path.join(root, ".claude", "pr-quiz.json") if root else None


def read_json_file(path):
    """Return the parsed object, or None when the file does not exist."""
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path) as fh:
            data = json.load(fh)
    except (OSError, ValueError) as e:
        raise Fail("bad_config", f"cannot read {path}: {e}", path=path) from e
    if not isinstance(data, dict):
        raise Fail("bad_config", f"{path}: top level must be a JSON object", path=path)
    return data


def validate_layer(layer, where):
    if "mode" in layer and layer["mode"] not in MODES:
        raise Fail("bad_config", f"{where}: mode must be one of {', '.join(MODES)}, got {layer['mode']!r}")
    if "rules" in layer:
        if not isinstance(layer["rules"], list):
            raise Fail("bad_config", f"{where}: rules must be a list")
        for i, r in enumerate(layer["rules"]):
            if not isinstance(r, dict) or r.get("mode") not in MODES or not isinstance(r.get("when", {}), dict):
                raise Fail("bad_config", f"{where}: rules[{i}] needs a 'when' object and a mode in {MODES}")
    if "pass_valid_hours" in layer:
        v = layer["pass_valid_hours"]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
            raise Fail("bad_config", f"{where}: pass_valid_hours must be a positive number")
    if "rounds" in layer and not isinstance(layer["rounds"], dict):
        raise Fail("bad_config", f'{where}: rounds must be an object such as {{"soft": 1, "hard": 3}}')


def merge(base, layer):
    """Override key by key; "rules" lists are appended, dicts merge one level deep."""
    merged = copy.deepcopy(base)
    for k, v in layer.items():
        if k == "rules" and isinstance(merged.get(k), list) and isinstance(v, list):
            merged[k] = merged[k] + copy.deepcopy(v)
        elif isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = {**merged[k], **v}
        else:
            merged[k] = copy.deepcopy(v)
    return merged


def load_config(cwd):
    """Return (effective config, sources, warnings)."""
    cfg = copy.deepcopy(DEFAULTS)
    sources, warnings = ["defaults"], []
    for scope, path in (("user", user_config_path()), ("project", project_config_path(cwd))):
        layer = read_json_file(path)
        if layer is None:
            continue
        validate_layer(layer, path)
        cfg = merge(cfg, layer)
        sources.append(f"{scope}:{path}")
    env = os.environ.get("PR_QUIZ_MODE", "").strip()
    if env:
        if env in MODES:
            cfg["mode"] = env
            sources.append(f"env:PR_QUIZ_MODE={env}")
        else:
            warnings.append(f"ignored PR_QUIZ_MODE={env!r}: not one of {', '.join(MODES)}")
    if cfg.get("allow_skip_in_hard") not in SKIP_POLICIES:
        warnings.append(
            f"invalid allow_skip_in_hard {cfg.get('allow_skip_in_hard')!r}: "
            'expected false, true or "never"; treated as false'
        )
        cfg["invalid"] = {"allow_skip_in_hard": cfg.get("allow_skip_in_hard")}
        cfg["allow_skip_in_hard"] = False
    return cfg, sources, warnings


# --- rules ------------------------------------------------------------------


def path_matches(path, pattern):
    if fnmatch.fnmatchcase(path, pattern):
        return True
    return pattern.startswith("**/") and fnmatch.fnmatchcase(path, pattern[3:])


def as_list(v):
    return v if isinstance(v, list) else [v]


def rule_matches(when, pr):
    """True when every key of `when` matches the PR facts. Unknown keys raise Fail."""
    unknown = [k for k in when if k not in WHEN_KEYS]
    if unknown:
        raise Fail("bad_config", f"unknown 'when' key(s) {unknown}; allowed: {', '.join(WHEN_KEYS)}")
    lines = pr["additions"] + pr["deletions"]
    for k, v in when.items():
        if k == "min_changed_lines" and not lines >= v:
            return False
        if k == "max_changed_lines" and not lines <= v:
            return False
        if k == "min_files" and not pr["changed_files"] >= v:
            return False
        if k == "paths" and not any(path_matches(f, g) for f in pr["files"] for g in as_list(v)):
            return False
        if k == "labels":
            want = {str(x).lower() for x in as_list(v)}
            if not any(lb.lower() in want for lb in pr["labels"]):
                return False
        if k == "base" and pr["base"] not in as_list(v):
            return False
    return True


def resolve_mode(cfg, pr):
    mode, matched = cfg["mode"], []
    for i, rule in enumerate(cfg.get("rules") or []):
        if rule_matches(rule.get("when") or {}, pr):
            mode = rule["mode"]
            matched.append({"index": i, "when": rule.get("when") or {}, "mode": rule["mode"]})
    return mode, matched


# --- gh ---------------------------------------------------------------------


def pr_facts(repo, pr):
    cmd = ["gh", "pr", "view", str(pr), "--repo", repo, "--json", GH_FIELDS]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except FileNotFoundError as exc:
        raise Fail("gh_missing", "the GitHub CLI `gh` is not on PATH; install it and run `gh auth login`") from exc
    except subprocess.TimeoutExpired as exc:
        raise Fail("gh_failed", f"`{' '.join(cmd)}` timed out after 60 s") from exc
    if p.returncode != 0:
        msg = (p.stderr or p.stdout).strip().splitlines()
        raise Fail(
            "gh_failed",
            f"`gh pr view {pr} --repo {repo}` failed: {msg[-1] if msg else 'no output'}",
            exit_code=p.returncode,
        )
    try:
        d = json.loads(p.stdout)
    except ValueError as exc:
        raise Fail("gh_failed", "`gh pr view` did not return JSON") from exc
    files = [f.get("path") for f in d.get("files") or [] if isinstance(f, dict) and f.get("path")]
    return {
        "additions": int(d.get("additions") or 0),
        "deletions": int(d.get("deletions") or 0),
        "changed_lines": int(d.get("additions") or 0) + int(d.get("deletions") or 0),
        "changed_files": int(d.get("changedFiles") or len(files)),
        "files": files,
        "labels": [lb.get("name") for lb in d.get("labels") or [] if isinstance(lb, dict) and lb.get("name")],
        "base": d.get("baseRefName") or "",
        "head_sha": d.get("headRefOid") or "",
    }


def gh_json(cmd):
    """Run a read-only gh command that prints JSON; return the parsed object or None."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if p.returncode != 0:
        return None
    try:
        return json.loads(p.stdout)
    except ValueError:
        return None


def detect_kind(repo, pr):
    """Return ("author" | "review", None) from gh, or (None, why) when gh cannot tell.

    "author" when the PR author's login equals the signed-in user's login, else
    "review". Deterministic: it never depends on which skill ran earlier.
    """
    view = gh_json(["gh", "pr", "view", str(pr), "--repo", repo, "--json", "author"])
    author = ((view or {}).get("author") or {}).get("login") if isinstance(view, dict) else None
    if not author:
        return None, f"could not read the author of PR {pr} in {repo} with `gh pr view --json author`"
    me = gh_json(["gh", "api", "user"])
    login = me.get("login") if isinstance(me, dict) else None
    if not login:
        return None, "could not read the signed-in user with `gh api user`"
    return ("author" if author.lower() == login.lower() else "review"), None


# --- log --------------------------------------------------------------------


def log_path():
    d = os.environ.get("SESSION_RETRO_DIR") or os.path.join(os.path.expanduser("~"), ".claude", "retros")
    return os.path.join(os.path.expanduser(d), "quiz.jsonl")


def reason_problem(reason):
    """Return why a hard-mode skip reason is rejected, or None when it is acceptable."""
    text = (reason or "").strip()
    if not text:
        return "a hard-mode skip needs a reason in the user's own words"
    if len(text) < MIN_REASON_CHARS:
        return f"the reason is shorter than {MIN_REASON_CHARS} characters"
    norm = re.sub(r"[^a-z0-9/' ]+", " ", text.lower())
    if norm.strip() in FILLER or all(w in FILLER for w in norm.split()):
        return "the reason is generic (like 'skip', 'no time', 'n/a', 'later', 'ok'); say why the quiz is not needed"
    return None


def parse_ts(ts):
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def read_log():
    path = log_path()
    entries = []
    if not os.path.isfile(path):
        return entries
    with open(path, errors="replace") as fh:
        for line in fh:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if isinstance(o, dict):
                entries.append(o)
    return entries


def append_log(entry):
    path = log_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = (json.dumps(entry, separators=(", ", ": ")) + "\n").encode()
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, data)  # one write with O_APPEND: lines never interleave
        os.fsync(fd)
    finally:
        os.close(fd)
    return path


def skip_counts(e, skip_policy):
    """True when a logged skip can satisfy a hard gate under the current policy."""
    if skip_policy == "never" or e.get("mode") != "hard":
        return False
    return e.get("allow_skip_in_hard") is True or reason_problem(e.get("reason")) is None


def find_valid(entries, repo, pr, head_sha, hours, now=None, skip_policy=False):
    """Return (valid pass, valid hard skip, note) from the newest result for this head SHA.

    The newest pass, fail or counting skip for the same repo + pr + head_sha
    decides: a later fail cancels an earlier pass or skip. It must be within
    `hours`. A skip counts when it was a hard-mode skip with an accepted reason,
    or allow_skip_in_hard was true when it was logged; under a current "never"
    policy no skip counts. Skips that do not count are ignored.
    """
    now = now or datetime.now(timezone.utc)
    oldest = now - timedelta(hours=hours)
    same_pr = [e for e in entries if str(e.get("repo", "")).lower() == repo.lower() and str(e.get("pr")) == str(pr)]
    newest = None  # (timestamp, entry)
    stale_sha = False
    for e in same_pr:
        result = e.get("result")
        if result not in ("pass", "fail", "skip"):
            continue
        if e.get("head_sha") != head_sha:
            stale_sha = stale_sha or result == "pass"
            continue
        if result == "skip" and not skip_counts(e, skip_policy):
            continue
        dt = parse_ts(e.get("ts"))
        if dt is None or dt > now + timedelta(minutes=5):
            continue
        if newest is None or dt >= newest[0]:
            newest = (dt, e)
    if newest is None:
        note = (
            "the last pass was for an older head SHA; a new push needs a new quiz"
            if stale_sha
            else "no pass for this head SHA"
        )
        return None, None, note
    dt, e = newest
    if dt < oldest:
        return None, None, f"the newest {e['result']} for this head SHA is older than {hours} h"
    if e["result"] == "fail":
        return None, None, "the newest result for this head SHA is a fail"
    if e["result"] == "pass":
        return e, None, "valid pass for this head SHA"
    return None, e, "hard-mode skip for this head SHA"


# --- commands ---------------------------------------------------------------


def cmd_mode(a):
    cfg, sources, warnings = load_config(a.cwd)
    pr = pr_facts(a.repo, a.pr)
    mode, matched = resolve_mode(cfg, pr)
    res = {
        "mode": mode,
        "matched_rules": matched,
        "pr": pr,
        "base_mode": cfg["mode"],
        "rounds": (cfg.get("rounds") or {}).get(mode, 1),
        "pass_valid_hours": cfg["pass_valid_hours"],
        "sources": sources,
    }
    if warnings:
        res["warnings"] = warnings
    return res


def cmd_status(a):
    cfg, _, warnings = load_config(a.cwd)
    pr = pr_facts(a.repo, a.pr)
    mode, matched = resolve_mode(cfg, pr)
    head = pr["head_sha"]
    good_pass, good_skip, note = find_valid(
        read_log(), a.repo, a.pr, head, cfg["pass_valid_hours"], skip_policy=cfg["allow_skip_in_hard"]
    )
    if good_pass:
        satisfied, via, reason = True, "pass", None
    elif mode == "hard" and good_skip is not None:
        satisfied, via, reason = True, "skip", good_skip.get("reason")
    else:
        satisfied, via, reason = mode in ("off", "soft"), None, None
    res = {
        "mode": mode,
        "passed": good_pass is not None,
        "pass": good_pass,
        "head_sha": head,
        "satisfied": satisfied,
        "via": via,
        "reason": reason,
        "note": note,
        "allow_skip_in_hard": cfg["allow_skip_in_hard"],
        "matched_rules": matched,
        "pr": pr,
    }
    if warnings:
        res["warnings"] = warnings
    return res


def cmd_log(a):
    if not SHA.match(a.head_sha or ""):
        raise Fail("bad_args", "--head-sha must be the full 40-character lowercase hex SHA (headRefOid)")
    missed = [c.strip() for c in (a.missed or "").split(",") if c.strip()]
    bad = [c for c in missed if c not in CATEGORIES]
    if bad:
        raise Fail("bad_args", f"unknown --missed categories {bad}; allowed: {', '.join(CATEGORIES)}")
    if a.rounds < 0:
        raise Fail("bad_args", "--rounds must be 0 or more")
    reason = (a.reason or "").strip() or None
    cfg, _, _ = load_config(a.cwd)
    allow = cfg["allow_skip_in_hard"]
    if a.mode == "soft" and a.result == "skip" and not reason:
        raise Fail(
            "reason_missing",
            "a soft-mode skip needs a reason: ask the user once, in one line, why the quiz is not "
            f'needed here, and pass their words as --reason; if they decline, pass --reason "{NO_REASON}"',
        )
    if a.mode == "hard" and a.result == "skip":
        if allow == "never":
            raise Fail("skip_not_allowed", "skip not allowed: allow_skip_in_hard is never")
        problem = None if allow is True else reason_problem(reason)
        if problem:
            raise Fail("reason_required", f"skip rejected in hard mode: {problem} (allow_skip_in_hard is false)")
    warnings = []
    detected, why = detect_kind(a.repo, a.pr)
    if detected:
        kind, kind_source = detected, "gh"
        if a.kind not in ("auto", detected):
            warnings.append(
                f"--kind {a.kind} ignored: gh shows this PR is {'yours' if detected == 'author' else 'not yours'}, "
                f"so kind is {detected}"
            )
    elif a.kind != "auto":
        kind, kind_source = a.kind, "flag"
        warnings.append(f"{why}; using --kind {a.kind}")
    else:
        raise Fail("kind_unknown", f"{why}; pass --kind author (your PR) or --kind review (someone else's)")
    entry = {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repo": a.repo,
        "pr": a.pr,
        "head_sha": a.head_sha,
        "mode": a.mode,
        "kind": kind,
        "kind_source": kind_source,
        "result": a.result,
        "rounds": a.rounds,
        "missed": missed,
        "answer_seconds": None if a.answer_seconds is None else int(round(a.answer_seconds)),
        "reason": reason,
        "allow_skip_in_hard": allow,
    }
    path = append_log(entry)
    res = {"logged": entry, "path": path}
    if warnings:
        res["warnings"] = warnings
    return res


# --- sealed rounds ------------------------------------------------------------
# The lie's position is drawn here and kept in a key file, so the agent that
# asks the question never learns it and cannot let it slip in chat before the
# user picks. `seal` prints only the 4 statements, `check` only whether the
# verifier agreed, and `reveal` opens the key after the pick.

LABELS = ("A", "B", "C", "D")
ROUND_ID = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
VERDICT_LINE = re.compile(r"^[^A-Za-z]*([A-D])[^A-Za-z]*[:\-][^A-Za-z]*(true|false)\b", re.IGNORECASE)


def round_paths(work, rnd):
    if not ROUND_ID.match(rnd or ""):
        raise Fail("bad_args", "--round must be 1-32 letters, digits, '-' or '_'")
    if not os.path.isdir(work or ""):
        raise Fail("bad_args", f"--work {work!r} is not a directory")
    base = os.path.join(work, f"round-{rnd}")
    return {"draft": base + ".draft.json", "key": base + ".key.json", "verdict": base + ".verdict.txt"}


def read_draft(path):
    try:
        with open(path) as fh:
            draft = json.load(fh)
    except FileNotFoundError as exc:
        raise Fail("no_draft", f"no draft at {path}") from exc
    except json.JSONDecodeError as e:
        raise Fail("bad_draft", f"{path} is not valid JSON: {e}") from e
    slots = draft.get("slots") if isinstance(draft, dict) else None
    if not isinstance(slots, list) or len(slots) != 4:
        raise Fail("bad_draft", 'the draft needs "slots": a list of exactly 4, in label order A-D')
    focus = draft.get("focus")
    if not isinstance(focus, str) or not focus.strip():
        raise Fail("bad_draft", 'the draft needs "focus": the one change all 4 statements are about')
    for i, s in enumerate(slots):
        where = f"slot {LABELS[i]}"
        if not isinstance(s, dict) or s.get("category") not in CATEGORIES:
            raise Fail("bad_draft", f'{where}: "category" must be one of {", ".join(CATEGORIES)}')
        if not isinstance(s.get("where"), str) or not s["where"].strip():
            raise Fail(
                "bad_draft",
                f'{where}: "where" must point to the place to read: a repo path '
                "and the enclosing function, class, component or module, or a ticket / PR body section",
            )
        for side in ("truth", "lie"):
            v = s.get(side)
            if (
                not isinstance(v, dict)
                or not str(v.get("text") or "").strip()
                or not str(v.get("evidence") or "").strip()
                or not str(v.get("why") or "").strip()
            ):
                raise Fail(
                    "bad_draft",
                    f'{where}: "{side}" needs non-empty "text", "evidence" '
                    'and "why" (the one-line lesson shown at the reveal)',
                )
        if not str(s["lie"].get("actual") or "").strip():
            raise Fail("bad_draft", f'{where}: "lie" needs "actual", what is really true')
        if s["truth"]["text"].strip() == s["lie"]["text"].strip():
            raise Fail("bad_draft", f"{where}: the truth and the lie are the same text")
    return focus.strip(), slots


def write_private(path, obj):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(obj, fh, indent=1)
        fh.write("\n")


def read_key(paths):
    try:
        with open(paths["key"]) as fh:
            return json.load(fh)
    except FileNotFoundError as exc:
        raise Fail("not_sealed", f"no sealed round at {paths['key']}; run seal first") from exc


def cmd_seal(a):
    paths = round_paths(a.work, a.round)
    focus, slots = read_draft(a.draft or paths["draft"])
    lie = secrets.randbelow(4)
    statements = []
    for i, s in enumerate(slots):
        side = "lie" if i == lie else "truth"
        # "where" belongs to the slot, not to the truth or the lie, so showing it gives nothing away.
        st = {
            "label": LABELS[i],
            "category": s["category"],
            "text": s[side]["text"].strip(),
            "where": s["where"].strip(),
            "true": i != lie,
            "evidence": s[side]["evidence"].strip(),
            "why": s[side]["why"].strip(),
        }
        if i == lie:
            st["actual"] = s["lie"]["actual"].strip()
        statements.append(st)
    write_private(paths["key"], {"round": a.round, "focus": focus, "lie": LABELS[lie], "statements": statements})
    if os.path.exists(paths["verdict"]):
        os.remove(paths["verdict"])  # a verdict on an earlier draw says nothing about this one
    return {
        "round": a.round,
        "sealed": True,
        "verdict_file": paths["verdict"],
        "focus": focus,
        "statements": [{k: st[k] for k in ("label", "category", "text", "where")} for st in statements],
    }


def cmd_check(a):
    paths = round_paths(a.work, a.round)
    key = read_key(paths)
    try:
        with open(paths["verdict"]) as fh:
            lines = fh.read().splitlines()
    except FileNotFoundError as exc:
        raise Fail("no_verdict", f"no verdict at {paths['verdict']}; the verifier writes it there") from exc
    verdicts = {}
    for line in lines:
        m = VERDICT_LINE.match(line)
        if m:
            verdicts.setdefault(m.group(1).upper(), (m.group(2).lower() == "true", line.strip()))
    missing = [lab for lab in LABELS if lab not in verdicts]
    if missing:
        raise Fail(
            "bad_verdict",
            f"no true/false verdict for {', '.join(missing)} in {paths['verdict']}; "
            "each line must start '<label>: true|false'",
        )
    disagree = [
        {"label": st["label"], "verifier_line": verdicts[st["label"]][1]}
        for st in key["statements"]
        if verdicts[st["label"]][0] != st["true"]
    ]
    if not disagree:
        return {"round": a.round, "match": True}
    # A round that fails the check is thrown away and never asked, so naming the
    # disagreeing labels gives nothing away. The key itself stays sealed.
    return {"round": a.round, "match": False, "disagree": disagree}


def cmd_reveal(a):
    paths = round_paths(a.work, a.round)
    key = read_key(paths)
    pick = (a.pick or "").strip().upper()
    if pick not in LABELS:
        raise Fail("bad_args", "--pick must be one of A, B, C, D")
    lie = next(st for st in key["statements"] if st["label"] == key["lie"])
    correct = pick == key["lie"]
    # The user made the pick; the agent only wrote the quiz. Spell that out so
    # the reveal never reads as if the agent missed the answer.
    if correct:
        feedback = f"You picked {pick}, and {pick} is the lie. You got this round right."
    else:
        nxt = (
            "This was the follow-up round, so the quiz ends here."
            if a.round.endswith("f")
            else "This round goes to a follow-up on the same focus."
        )
        feedback = f"You picked {pick}, but {pick} is true. The lie was {key['lie']} ({lie['category']}). {nxt}"
    res = {
        "round": a.round,
        "focus": key.get("focus", ""),
        "picked_by": "user",
        "pick": pick,
        "lie": key["lie"],
        "correct": correct,
        "feedback": feedback,
        "statements": key["statements"],
    }
    if not correct:
        res["missed_category"] = lie["category"]
    return res


def cmd_config(a):
    cfg, sources, warnings = load_config(a.cwd)
    paths = {"user": user_config_path(), "project": project_config_path(a.cwd)}
    if a.set_mode and not a.scope:
        raise Fail("bad_args", "--set-mode needs --scope user|project")
    if a.scope == "project" and not paths["project"]:
        raise Fail("no_repo", f"no git repo at or above {os.path.abspath(a.cwd or os.getcwd())}")
    res = {"effective": cfg, "sources": sources, "paths": paths}
    if "invalid" in cfg:
        res["invalid"] = cfg.pop("invalid")
    if a.scope:
        path = paths[a.scope]
        before = read_json_file(path)
        res.update(scope=a.scope, path=path, current=before)
        if a.set_mode:
            after = dict(before or {})
            after["mode"] = a.set_mode
            res.update(before=before, after=after, written=False)
            if not a.dry_run:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".pr-quiz.", suffix=".json")
                with os.fdopen(fd, "w") as fh:
                    json.dump(after, fh, indent=2)
                    fh.write("\n")
                os.replace(tmp, path)
                res["written"] = True
                res["effective"], res["sources"], warnings = load_config(a.cwd)
                res["effective"].pop("invalid", None)
            if os.environ.get("PR_QUIZ_MODE"):
                warnings.append("PR_QUIZ_MODE is set in the environment and overrides the base mode")
    if warnings:
        res["warnings"] = warnings
    return res


def parser():
    ap = JsonArgParser(prog="pr_quiz.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", parser_class=JsonArgParser)
    sub.required = True

    def pr_args(p):
        p.add_argument("--repo", required=True, help="OWNER/NAME")
        p.add_argument("--pr", required=True, type=int)

    m = sub.add_parser("mode", help="resolve the gate mode for a PR")
    pr_args(m)
    m.add_argument("--cwd", help="directory whose repo holds the project config (default: current)")
    s = sub.add_parser("status", help="is the gate satisfied for the PR's current head SHA")
    pr_args(s)
    s.add_argument("--cwd")
    lg = sub.add_parser("log", help="append one quiz result to quiz.jsonl")
    pr_args(lg)
    lg.add_argument("--head-sha", required=True)
    lg.add_argument("--mode", required=True, choices=MODES)
    lg.add_argument("--result", required=True, choices=RESULTS)
    lg.add_argument("--rounds", type=int, default=1)
    lg.add_argument("--missed", default="")
    lg.add_argument("--answer-seconds", type=float)
    lg.add_argument(
        "--kind",
        choices=("auto",) + KINDS,
        default="auto",
        help="auto (default) compares the PR author with `gh api user`; a flag is used only when gh cannot tell",
    )
    lg.add_argument(
        "--reason",
        help="skip reason in the user's own words (required for a soft-mode skip, "
        f"'{NO_REASON}' when they decline; for a hard-mode skip unless allow_skip_in_hard is true)",
    )
    lg.add_argument("--cwd", help="directory whose repo holds the project config (default: current)")
    c = sub.add_parser("config", help="show the effective config; --set-mode writes one scope")
    c.add_argument("--scope", choices=("user", "project"))
    c.add_argument("--set-mode", choices=MODES)
    c.add_argument("--dry-run", action="store_true", help="show before/after without writing")
    c.add_argument("--cwd")
    se = sub.add_parser("seal", help="draw the lie's position for a drafted round and seal the key")
    se.add_argument("--work", required=True, help="the quiz's private work directory")
    se.add_argument("--round", required=True, help="round id, e.g. 1, 2, 1f (follow-up)")
    se.add_argument("--draft", help="draft JSON (default: <work>/round-<id>.draft.json)")
    ck = sub.add_parser("check", help="compare the verifier's verdict file with the sealed key")
    ck.add_argument("--work", required=True)
    ck.add_argument("--round", required=True)
    rv = sub.add_parser("reveal", help="open the sealed key after the user's pick")
    rv.add_argument("--work", required=True)
    rv.add_argument("--round", required=True)
    rv.add_argument("--pick", required=True)
    return ap


def main(argv=None):
    try:
        a = parser().parse_args(argv)
        res = {
            "mode": cmd_mode,
            "status": cmd_status,
            "log": cmd_log,
            "config": cmd_config,
            "seal": cmd_seal,
            "check": cmd_check,
            "reveal": cmd_reveal,
        }[a.cmd](a)
    except Fail as e:
        out({"error": e.code, "message": e.message, **e.extra})
        return 1
    out(res)
    return 0


if __name__ == "__main__":
    sys.exit(main())
