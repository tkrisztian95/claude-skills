#!/usr/bin/env python3
"""Watch a GitHub pull request and print one line per new event.

Built for Claude Code's Monitor tool: every stdout line becomes a notification
in the session, so the user does not have to ask "check the PR again".

    pr-watch.py [<owner/repo>] <number> [--interval SECONDS] [--once]
                [--state FILE] [--include-self]

Each poll is one `gh api graphql` call. Events, one line each:

    push         a new head commit (sha and author)
    review       a submitted review (APPROVED, CHANGES_REQUESTED, a COMMENTED
                 review with a body)
    new-thread   a new inline review thread
    thread-reply a reply in an existing review thread
    comment      a new top-level PR comment
    edited       an edited comment (SonarCloud and other bots edit one comment
                 in place on every analysis)
    resolved / unresolved   a review thread changed state
    checks       the head commit's check rollup left PENDING (SUCCESS,
                 FAILURE, ERROR) or changed between terminal states
    conflicts    the PR started or stopped conflicting with its base
    behind       the PR fell behind its base (GitHub's "Update branch") or
                 caught up again; GitHub reports it only when branch protection
                 requires an up-to-date branch
    decision     the review decision changed
    draft / ready  the draft flag changed
    merged / closed  the PR ended; the watcher exits 0

Lines never quote comment bodies or commit messages: those are untrusted text
written by other people. A line names the author, the file and the URL; read
the content itself with `gh` when handling the event.

Activity by the authenticated `gh` user is skipped (your own replies and
pushes are not news) unless --include-self is given.

Seen state is kept in --state (default: $TMPDIR/pr-watch/<owner>__<repo>__<n>.json),
so a re-armed watcher reports what happened while it was down and does not
repeat old events. The first run with no state prints one `watching` line and
records the current state as the baseline.

--once exits 0 after the first poll that prints an event: use it with a
background job that should wake the session once.

Transient `gh` failures are retried. After 3 failures in a row one `error`
line is printed (silence must not look like "nothing happened"); a later
success prints `recovered`.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      url state isDraft mergeable mergeStateStatus reviewDecision headRefOid
      commits(last: 1) { nodes { commit {
        oid author { name user { login } } statusCheckRollup { state }
      } } }
      reviews(last: 50) { nodes { id state body url author { login } } }
      comments(last: 50) { nodes { id updatedAt url author { login } } }
      reviewThreads(first: 100) { nodes {
        id isResolved path resolvedBy { login }
        comments(last: 50) { nodes { id updatedAt url author { login } } }
      } }
    }
  }
}
"""

FAIL_STREAK = 3
TERMINAL_CHECKS = {"SUCCESS", "FAILURE", "ERROR"}


def login(node) -> str:
    author = (node or {}).get("author") or {}
    return author.get("login") or "ghost"


def normalize(data: dict) -> dict:
    """Turn a GraphQL response into a flat, JSON-serialisable snapshot."""
    pr = data["data"]["repository"]["pullRequest"]
    commits = pr["commits"]["nodes"]
    commit = commits[0]["commit"] if commits else {}
    author = commit.get("author") or {}
    head_author = ((author.get("user") or {}).get("login")) or author.get("name") or "unknown"
    rollup = (commit.get("statusCheckRollup") or {}).get("state") or "NONE"

    reviews = {}
    for r in pr["reviews"]["nodes"]:
        # A thread reply creates an empty COMMENTED review; the thread comment
        # already reports it.
        if r["state"] == "PENDING" or (r["state"] == "COMMENTED" and not (r.get("body") or "").strip()):
            continue
        reviews[r["id"]] = {"author": login(r), "state": r["state"], "url": r["url"]}

    comments = {
        c["id"]: {"author": login(c), "updatedAt": c["updatedAt"], "url": c["url"]} for c in pr["comments"]["nodes"]
    }

    threads, thread_comments = {}, {}
    for t in pr["reviewThreads"]["nodes"]:
        threads[t["id"]] = {
            "resolved": t["isResolved"],
            "resolvedBy": (t.get("resolvedBy") or {}).get("login") or "",
            "path": t.get("path") or "",
        }
        for c in t["comments"]["nodes"]:
            thread_comments[c["id"]] = {
                "author": login(c),
                "updatedAt": c["updatedAt"],
                "url": c["url"],
                "path": t.get("path") or "",
                "thread": t["id"],
            }

    return {
        "url": pr["url"],
        "state": pr["state"],
        "isDraft": pr["isDraft"],
        "mergeable": pr["mergeable"],
        "mergeState": pr.get("mergeStateStatus") or "UNKNOWN",
        "reviewDecision": pr.get("reviewDecision") or "NONE",
        "head": {"oid": pr["headRefOid"], "author": head_author},
        "checks": rollup,
        "reviews": reviews,
        "comments": comments,
        "threads": threads,
        "threadComments": thread_comments,
    }


def diff(old: dict, new: dict, me: str = "") -> tuple[list[str], bool]:
    """Return (event lines, done). `done` is True once the PR is merged or closed."""
    events: list[str] = []

    def other(who: str) -> bool:
        return not me or who.lower() != me.lower()

    if new["head"]["oid"] != old["head"]["oid"] and other(new["head"]["author"]):
        events.append(
            f"push: {new['head']['oid'][:7]} by {new['head']['author']} {new['url']}/commits/{new['head']['oid']}"
        )

    for rid, r in new["reviews"].items():
        if rid not in old["reviews"] and other(r["author"]):
            events.append(f"review: {r['author']} {r['state']} {r['url']}")

    known_threads = set(old["threads"])
    for cid, c in new["threadComments"].items():
        if cid in old["threadComments"]:
            if c["updatedAt"] != old["threadComments"][cid]["updatedAt"] and other(c["author"]):
                events.append(f"edited: {c['author']} on {c['path']} {c['url']}")
            continue
        if not other(c["author"]):
            continue
        kind = "thread-reply" if c["thread"] in known_threads else "new-thread"
        events.append(f"{kind}: {c['author']} on {c['path']} {c['url']}")

    for cid, c in new["comments"].items():
        prev = old["comments"].get(cid)
        if not other(c["author"]):
            continue
        if prev is None:
            events.append(f"comment: {c['author']} {c['url']}")
        elif prev["updatedAt"] != c["updatedAt"]:
            events.append(f"edited: {c['author']} {c['url']}")

    for tid, t in new["threads"].items():
        prev = old["threads"].get(tid)
        if prev is None or prev["resolved"] == t["resolved"]:
            continue
        who = t["resolvedBy"] if t["resolved"] else ""
        if t["resolved"] and not other(who):
            continue
        verb = "resolved" if t["resolved"] else "unresolved"
        suffix = f" by {who}" if who else ""
        events.append(f"{verb}: thread on {t['path']}{suffix}")

    if new["checks"] != old["checks"] and new["checks"] in TERMINAL_CHECKS:
        events.append(f"checks: {old['checks']} -> {new['checks']} on {new['head']['oid'][:7]} {new['url']}/checks")

    if new["mergeable"] != old["mergeable"] and "UNKNOWN" not in (new["mergeable"], old["mergeable"]):
        if new["mergeable"] == "CONFLICTING":
            events.append(f"conflicts: the PR now conflicts with its base {new['url']}")
        elif old["mergeable"] == "CONFLICTING":
            events.append("conflicts: cleared")

    # A state file from before mergeState existed has no key: report a PR that
    # is already behind once, and nothing else.
    old_ms, new_ms = old.get("mergeState"), new.get("mergeState") or "UNKNOWN"
    if new_ms != old_ms and "UNKNOWN" not in (new_ms, old_ms):
        if new_ms == "BEHIND":
            events.append(f"behind: the PR is behind its base, update the branch {new['url']}")
        elif old_ms == "BEHIND" and new_ms != "DIRTY":  # DIRTY reports as conflicts
            events.append("behind: cleared, up to date with its base")

    if new["reviewDecision"] != old["reviewDecision"]:
        events.append(f"decision: {old['reviewDecision']} -> {new['reviewDecision']}")

    if new["isDraft"] != old["isDraft"]:
        events.append("draft: converted to draft" if new["isDraft"] else "ready: marked ready for review")

    done = new["state"] in ("MERGED", "CLOSED")
    if done and old["state"] != new["state"]:
        events.append(f"{new['state'].lower()}: {new['url']} (watcher stopped)")
    elif done:
        events.append(f"{new['state'].lower()}: {new['url']} is already {new['state'].lower()} (watcher stopped)")
    return events, done


def summary(snap: dict) -> str:
    unresolved = sum(1 for t in snap["threads"].values() if not t["resolved"])
    behind = ", behind its base" if snap.get("mergeState") == "BEHIND" else ""
    return (
        f"watching {snap['url']}: head {snap['head']['oid'][:7]}, "
        f"{unresolved} unresolved thread(s), checks {snap['checks']}, "
        f"decision {snap['reviewDecision']}{behind}"
    )


def gh(*args: str) -> str:
    out = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        lines = (out.stderr or out.stdout).strip().splitlines()
        raise RuntimeError(lines[-1] if lines else f"gh exited {out.returncode}")
    return out.stdout


def fetch(owner: str, name: str, number: int) -> dict:
    raw = gh(
        "api", "graphql", "-f", f"query={QUERY}", "-F", f"owner={owner}", "-F", f"name={name}", "-F", f"number={number}"
    )
    data = json.loads(raw)
    if data.get("errors"):
        raise RuntimeError(data["errors"][0].get("message", "graphql error"))
    if not (data.get("data") or {}).get("repository") or not data["data"]["repository"].get("pullRequest"):
        raise RuntimeError(f"PR {owner}/{name}#{number} not found")
    return normalize(data)


def load_state(path: str) -> dict | None:
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def save_state(path: str, snap: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".pr-watch-")
    with os.fdopen(fd, "w") as f:
        json.dump(snap, f)
    os.replace(tmp, path)


def emit(line: str) -> None:
    print(line, flush=True)


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Print one line per new event on a GitHub PR.")
    p.add_argument("target", nargs="+", help="[<owner/repo>] <number>")
    p.add_argument("--interval", type=int, default=60, help="seconds between polls (min 15, default 60)")
    p.add_argument("--once", action="store_true", help="exit after the first poll that prints an event")
    p.add_argument("--state", help="seen-state file")
    p.add_argument("--include-self", action="store_true", help="also report your own activity")
    args = p.parse_args(argv)
    if len(args.target) == 1:
        args.repo, args.number = None, args.target[0]
    elif len(args.target) == 2:
        args.repo, args.number = args.target
    else:
        p.error("expected [<owner/repo>] <number>")
    if not str(args.number).lstrip("#").isdigit():
        p.error(f"not a PR number: {args.number}")
    args.number = int(str(args.number).lstrip("#"))
    args.interval = max(15, args.interval)
    return args


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    repo = args.repo or gh("repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner").strip()
    owner, name = repo.split("/", 1)
    state_path = args.state or os.path.join(
        os.environ.get("TMPDIR") or "/tmp", "pr-watch", f"{owner}__{name}__{args.number}.json"
    )
    me = ""
    if not args.include_self:
        try:
            me = gh("api", "user", "-q", ".login").strip()
        except Exception:  # no filter is better than no watcher
            me = ""

    old = load_state(state_path)
    failures = 0
    while True:
        try:
            snap = fetch(owner, name, args.number)
        except Exception as exc:  # network, rate limit, auth: keep polling
            failures += 1
            print(f"pr-watch: poll failed: {exc}", file=sys.stderr, flush=True)
            if failures == FAIL_STREAK:
                emit(f"error: {FAIL_STREAK} polls failed in a row, still retrying: {exc}")
            time.sleep(args.interval)
            continue
        if failures >= FAIL_STREAK:
            emit("recovered: polling works again")
        failures = 0

        if old is None:
            save_state(state_path, snap)
            old = snap
            if snap["state"] in ("MERGED", "CLOSED"):
                emit(f"{snap['state'].lower()}: {snap['url']} is already {snap['state'].lower()} (watcher stopped)")
                return 0
            emit(summary(snap))  # the baseline; --once keeps polling for a real event
        else:
            events, done = diff(old, snap, me)
            save_state(state_path, snap)
            old = snap
            for line in events:
                emit(line)
            if done or (args.once and events):
                return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(130)
