#!/usr/bin/env python3
"""Find past review-ledger records that look like a new review claim.

Every PR addressed with the address-review skill leaves a ledger
(~/.claude/review-ledger/<owner>/<repo>/pr-<N>.md, or $CLAUDE_REVIEW_LEDGER_DIR):
one record per review thread with the claim, the probes run, the verdict, the
scope and the fix. This script reads all of them, so the ledger of every past
session counts, and ranks the records against a new claim (BM25 over the claim,
the file:line, the probes and the verdict). The top hits show how a similar
claim was settled before: which probes decided it, and whether the reviewer was
right.

Usage:
  ledger_search.py search "<claim words>" [--path FILE] [--also "other wording"]
                   [--reviewer NAME] [--owner OWNER] [--skip-pr OWNER/REPO#N] [--limit 5]

Prints JSON Lines: a status record (records read, hits, top score), one
record per hit (best first) and a summary with the hits' verdicts. Past
evidence is a lead for which probe to run, never evidence for a new thread.

Read-only. Standard library only. The whole ledger is read on every run (a few
ms for hundreds of records), so there is no cache to go stale.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bm25  # noqa: E402  a copy of scripts/lib/bm25.py, kept identical by scripts/check-shared-files.sh

WEIGHTS = {"claim": 3.0, "location": 2.0, "verdict": 1.0, "probes": 1.0}
HEADING = re.compile(r"^##\s+(.+?)\s*$", re.M)
FIELD = re.compile(r"^\s*(?:[-*]\s+)?\**\s*([A-Za-z][A-Za-z ()/?-]*?)\s*\**\s*:\s*\**\s*(.*?)\s*$")
PR_FILE = re.compile(r"^pr-(\d+)\.md$")
TEMPLATE_ID = re.compile(r"^PRRT_x+$")
# The gate's rules (review-reply-gate.py): a placeholder counts as empty, and these are the verdicts.
PLACEHOLDER_RE = re.compile(r"^(?:todo|tbd|\?+|-+|…|\.\.\.|_+|<[^>]*>|n/?a)$", re.I)
VERDICTS = ("real", "not-reproducible", "reviewer-wrong", "needs-discussion")


def ledger_dir() -> str:
    return os.path.expanduser(os.environ.get("CLAUDE_REVIEW_LEDGER_DIR") or "~/.claude/review-ledger")


def clip(text: str, n: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def fields_of(body: str) -> dict[str, str]:
    """`- Field: value` lines, keyed by the lower-cased field name (first one wins, as in the gate)."""
    out: dict[str, str] = {}
    for line in body.splitlines():
        m = FIELD.match(line)
        if m:
            out.setdefault(m.group(1).strip().lower(), m.group(2).strip())
    return out


def first_token(value: str) -> str:
    """The verdict or scope keyword (`reviewer-wrong`), the way the review-reply gate reads it."""
    m = re.match(r"\s*`?([a-z-]+)", (value or "").lower())
    return m.group(1) if m else ""


def pr_of(root: str, path: str) -> str:
    """owner/repo#N from <root>/<owner>/<repo>/pr-<N>.md, else the path relative to the root."""
    rel = os.path.relpath(path, root)
    parts = rel.split(os.sep)
    m = PR_FILE.match(parts[-1])
    if m and len(parts) >= 3:
        return f"{parts[-3]}/{parts[-2]}#{m.group(1)}"
    return rel


def settled(f: dict[str, str]) -> bool:
    """A real claim with a verdict the gate accepts: only those say how a claim was settled."""
    claim = f.get("claim", "")
    return bool(claim) and not PLACEHOLDER_RE.match(claim) and first_token(f.get("verdict", "")) in VERDICTS


def read_ledger(root: str) -> tuple[list[dict], int, int]:
    """(settled records, files read, unsettled records skipped).

    A record is one `## <id> — <reviewer> — <location>` section. Records still being filled in (a
    placeholder claim, no verdict yet) are skipped and only counted.
    """
    records, files, unsettled = [], 0, 0
    for dirpath, _dirs, names in os.walk(root):
        for name in sorted(names):
            if not name.endswith(".md"):
                continue
            path = os.path.join(dirpath, name)
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
            except OSError:
                continue
            files += 1
            heads = list(HEADING.finditer(text))
            for i, h in enumerate(heads):
                body = text[h.end() : heads[i + 1].start() if i + 1 < len(heads) else len(text)]
                parts = [p.strip() for p in re.split(r"\s+[—–-]\s+", h.group(1), maxsplit=2)]
                thread = parts[0]
                f = fields_of(body)
                if TEMPLATE_ID.match(thread) or not (f.get("claim") or f.get("verdict")):
                    continue
                if not settled(f):
                    unsettled += 1
                    continue
                records.append(
                    dict(
                        thread=thread,
                        reviewer=parts[1] if len(parts) > 1 else "",
                        location=parts[2] if len(parts) > 2 else "",
                        pr=pr_of(root, path),
                        fields=f,
                    )
                )
    return records, files, unsettled


def search(records: list[dict], query: str, also: list[str], path: str | None, limit: int) -> list[tuple[dict, float]]:
    docs = [
        dict(
            claim=r["fields"].get("claim", ""),
            location=r["location"],
            verdict=r["fields"].get("verdict", ""),
            probes=" ".join(r["fields"].get(k, "") for k in ("probe (confirm)", "probe (disprove)")),
        )
        for r in records
    ]
    variants = [query, *also] + ([path, os.path.basename(path)] if path else [])
    ranked = bm25.Index(docs, WEIGHTS).search(variants, k=limit)
    return [(records[i], round(score, 2)) for i, score in ranked]


def hit_record(rank: int, r: dict, score: float) -> dict:
    f = r["fields"]
    out = dict(
        kind="hit",
        rank=rank,
        score=score,
        pr=r["pr"],
        thread=r["thread"],
        reviewer=r["reviewer"],
        location=r["location"],
        verdict=clip(f.get("verdict", ""), 160),
        scope=clip(f.get("scope", ""), 80),
        claim=clip(f.get("claim", ""), 240),
        probe_confirm=clip(f.get("probe (confirm)", ""), 280),
        probe_disprove=clip(f.get("probe (disprove)", ""), 280),
    )
    for key, name in (("fix", "fix"), ("follow-up", "follow_up")):
        if f.get(key):
            out[name] = clip(f[key], 160)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("--also", action="append", default=[], metavar="WORDS", help="another wording (repeatable)")
    s.add_argument("--path", help="the file the claim is about; its words count as well")
    s.add_argument("--reviewer", help="only records from this reviewer (case-insensitive substring)")
    s.add_argument("--owner", help="only records from PRs of this owner (org or user), e.g. the current repo's")
    s.add_argument("--skip-pr", action="append", default=[], metavar="OWNER/REPO#N", help="leave this PR's records out")
    s.add_argument("--limit", type=int, default=5)
    a = ap.parse_args(argv)

    root = ledger_dir()
    records, files, unsettled = read_ledger(root) if os.path.isdir(root) else ([], 0, 0)
    skip = {p.lower() for p in a.skip_pr}
    pool = [
        r
        for r in records
        if r["pr"].lower() not in skip
        and (not a.reviewer or a.reviewer.lower() in r["reviewer"].lower())
        and (not a.owner or r["pr"].lower().startswith(a.owner.lower().rstrip("/") + "/"))
    ]
    hits = search(pool, a.query, a.also, a.path, a.limit)
    print(
        json.dumps(
            dict(
                kind="status",
                check="search",
                ok=os.path.isdir(root),
                ledger=root,
                files=files,
                records=len(records),
                unsettled=unsettled,
                searched=len(pool),
                hits=len(hits),
                top=hits[0][1] if hits else 0.0,
                **({} if os.path.isdir(root) else {"reason": "no ledger folder yet"}),
            ),
            ensure_ascii=False,
        )
    )
    for rank, (r, score) in enumerate(hits, 1):
        print(json.dumps(hit_record(rank, r, score), ensure_ascii=False))
    verdicts = Counter(first_token(r["fields"].get("verdict", "")) for r, _ in hits)
    print(json.dumps(dict(kind="summary", hits=len(hits), verdicts=dict(verdicts)), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
