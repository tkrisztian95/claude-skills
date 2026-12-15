#!/usr/bin/env python3
"""Warn when a skill's trigger phrase reads more like another skill's description.

A skill's `description` decides when Claude loads it, and most descriptions
quote the phrases that should trigger them ("recap this session"). This script
takes every quoted phrase with at least 2 specific words, ranks all shipped
skills against it with BM25 (name and description), and warns when another
skill ranks first. That is a hint that two descriptions compete for the same
words. It is a proxy: Claude does not pick skills with BM25, so it warns and
never fails the build.

Usage: python3 scripts/trigger_overlap.py [--all] [--strict]
  --all     also check personal/ and in-progress/ skills (not shipped)
  --strict  exit 1 when there is a warning (default: always exit 0)

Under GitHub Actions each warning is a ::warning annotation on the SKILL.md.
Standard library only; uses scripts/lib/bm25.py.
"""

from __future__ import annotations

import argparse
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts", "lib"))
import bm25  # noqa: E402

SHIPPED = ("engineering", "productivity")
QUOTED = re.compile(r'"([^"]{3,80})"')
DESCRIPTION = re.compile(r"^description:\s*(?:>-|>|\|-|\|)?\s*\n?(.*?)(?=^[A-Za-z][\w-]*:|\Z)", re.S | re.M)
NAME = re.compile(r"^name:\s*(\S+)", re.M)


def read_skill(path: str) -> tuple[str, str] | None:
    """(name, description) from a SKILL.md front matter, or None when it has none."""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    parts = text.split("---", 2)
    if len(parts) < 3:
        return None
    front = parts[1]
    name, desc = NAME.search(front), DESCRIPTION.search(front)
    if not (name and desc):
        return None
    return name.group(1), " ".join(desc.group(1).split()).strip('"').replace('\\"', '"')


def load(root: str, buckets: tuple[str, ...] | None) -> list[tuple[str, str, str]]:
    """(name, path relative to root, description) for every skill in the buckets (None: all)."""
    skills = []
    for path in sorted(glob.glob(os.path.join(root, "skills", "*", "*", "SKILL.md"))):
        rel = os.path.relpath(path, root)
        if buckets is not None and rel.split(os.sep)[1] not in buckets:
            continue
        got = read_skill(path)
        if got:
            skills.append((got[0], rel, got[1]))
    return skills


def overlaps(skills: list[tuple[str, str, str]]) -> list[dict]:
    """One record per quoted phrase that ranks another skill above its own, biggest lead first."""
    idx = bm25.Index([{"name": n.replace("-", " "), "desc": d} for n, _, d in skills], {"name": 3.0, "desc": 1.0})
    found = []
    for i, (name, path, desc) in enumerate(skills):
        for phrase in dict.fromkeys(QUOTED.findall(desc)):
            if len(set(bm25.tokenize(phrase))) < 2:
                continue
            ranked = idx.search(phrase)
            if not ranked or ranked[0][0] == i:
                continue
            own = dict(ranked).get(i, 0.0)
            other, top = ranked[0]
            found.append(
                dict(
                    skill=name,
                    path=path,
                    phrase=phrase,
                    other=skills[other][0],
                    score=round(top, 2),
                    own=round(own, 2),
                    lead=round(top / own, 2) if own else None,
                )
            )
    return sorted(found, key=lambda r: -(r["lead"] or 99))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--root", default=ROOT, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    skills = load(a.root, None if a.all else SHIPPED)
    found = overlaps(skills)
    annotate = os.environ.get("GITHUB_ACTIONS") == "true"
    for r in found:
        own = f"its own score {r['own']}" if r["own"] else "it does not match its own skill at all"
        msg = f'{r["skill"]}: trigger "{r["phrase"]}" ranks {r["other"]} first ({r["score"]}; {own})'
        print(f"::warning file={r['path']}::{msg}" if annotate else f"warn {msg}")
    print(f"trigger-overlap: {len(skills)} skills, {len(found)} phrase(s) rank another skill first (warning only)")
    return 1 if a.strict and found else 0


if __name__ == "__main__":
    sys.exit(main())
