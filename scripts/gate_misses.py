#!/usr/bin/env python3
"""Find approval words the consent gate missed, from local Claude Code transcripts.

The consent gate (scripts/consent-gate.py) lets an outward action through only
when the user's latest message names it with a verb from a fixed list. When it
blocks, its message quotes the user's words ('... answer ("Yes, write it into
the doc") does not name it ...'), and the transcript keeps that message as the
tool's error result. This script reads every transcript, finds each block, and
checks whether the same tool (or command) succeeded within the next 3
messages the user typed: the user did approve it, after Claude asked again. For those blocks it lists the
action verbs of the quoted message that the action's verb list does not already
match (nouns are left out unless --all-words). Blocks for a missing bulk scope
are skipped: they are not about the verb.
A word that recurs across blocks of one action ("write" for an MCP update) is a
candidate to add to that action's verbs in consent-gate.py.

It only proposes. A human reads the examples and decides; the gate stays a
fixed, regex-based list. A block that never succeeded later (the user did not
approve) is counted but proposes nothing.

Usage:
  python3 scripts/gate_misses.py [--days 30] [--projects-root ~/.claude/projects]
                                 [--min-count 1] [--examples 3] [--all-words]

Prints one JSON object: what was read, how many blocks were found and how many
were approved later, and the proposals, most frequent first. Read-only.
Standard library only. Quoted user words stay on this machine: never paste the
output anywhere public without reading it.
"""

from __future__ import annotations

import argparse
import glob
import importlib.util
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BLOCK_MARK = "consent gate: blocked "
NAMES_RE = re.compile(r"consent gate: blocked (.+?)\. It ")
# Both wordings the gate has used: "latest message (...)" and "latest message or dialog answer (...)".
QUOTED_RE = re.compile(r'latest message(?: or dialog answer)? \("(.*?)"\) does not name it', re.S)
# A block counts as approved only when the same action succeeds within this many typed user messages.
WINDOW = 3
WORD_RE = re.compile(r"[a-z][a-z'-]{2,}")
# Filler words, left out even with --all-words.
FILLER = frozenset("the and but for with this that these those you your yes yeah please its it's".split())
# Verbs a user approves an outward action with. Only these are proposed (--all-words lifts the filter),
# so nouns in the same message ("ticket", "card", "stack") are not.
ACTION_VERBS = frozenset(
    "accept add answer apply approve archive assign attach cancel close comment commit complete confirm create "
    "cut deliver delete deploy do drop email file fill finish fix flag forward go invite land launch log make mark "
    "merge message move note notify open ping post promote publish push put raise record release remove rename "
    "reopen reply report request resolve respond restart retry run save send set share ship start store submit "
    "tag tick transition trigger update upload write".split()
)


def load_gate():
    spec = importlib.util.spec_from_file_location("consent_gate", os.path.join(HERE, "consent-gate.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def result_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


def action_key(gate, tool: str, label: str) -> str:
    """The verb list a blocked action is judged by: the MCP tool's verb words, or the command label."""
    if tool.startswith("mcp__"):
        part = tool.rsplit("__", 1)[1]
        words = [w for p in re.split(r"[_\-]+", part) for w in (gate.camel_words(p) or [p.lower()])]
        hits = [w for w in words if w in gate.MCP_VERBS]
        return "mcp " + "+".join(hits) if hits else tool
    return label


def typed_by_user(o: dict) -> bool:
    """A message the user typed (not a tool result, not a harness or meta line)."""
    if o.get("type") != "user" or o.get("isMeta"):
        return False
    origin = o.get("origin")
    if (origin.get("kind") if isinstance(origin, dict) else origin) not in (None, "human"):
        return False
    content = (o.get("message") or {}).get("content")
    if isinstance(content, str):
        return bool(content.strip())
    return isinstance(content, list) and not any(
        isinstance(c, dict) and c.get("type") == "tool_result" for c in content
    )


def scan(path: str, gate, cutoff: datetime | None) -> list[dict]:
    """Blocks in one transcript: action, quoted words, and whether the same action succeeded soon after.

    Approved means: the same tool (or, for Bash, the same command label) succeeded within WINDOW
    messages the user typed after the block, so the user did approve it once Claude asked again.
    """
    uses: dict[str, tuple[str, dict]] = {}
    blocks: list[dict] = []
    typed = 0
    session = os.path.basename(path)[:8]
    with open(path, errors="replace") as fh:
        for line in fh:
            if '"tool_use"' not in line and '"tool_result"' not in line and '"user"' not in line:
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if not isinstance(o, dict) or o.get("isSidechain"):
                continue
            if typed_by_user(o):
                typed += 1
                continue
            ts = o.get("timestamp") or ""
            if cutoff and ts:
                try:
                    if datetime.fromisoformat(ts.replace("Z", "+00:00")) < cutoff:
                        continue
                except ValueError:
                    pass
            content = (o.get("message") or {}).get("content")
            if not isinstance(content, list):
                continue
            for c in content:
                if not isinstance(c, dict):
                    continue
                if c.get("type") == "tool_use" and c.get("id"):
                    uses[c["id"]] = (c.get("name") or "", c.get("input") or {})
                elif c.get("type") == "tool_result" and c.get("tool_use_id") in uses:
                    tool, inp = uses[c["tool_use_id"]]
                    try:
                        actions = gate.outward_actions({"tool_name": tool, "tool_input": inp})
                    except Exception:  # an odd input must not stop the scan
                        actions = []
                    if not actions:
                        continue
                    text = result_text(c.get("content"))
                    keys = {action_key(gate, tool, label) for label, _ in actions}
                    exact = {(tool, label) for label, _ in actions}
                    if BLOCK_MARK in text:
                        if "bulk status change" in text:
                            continue  # blocked for a missing scope, not for a missing verb
                        quoted = QUOTED_RE.search(text)
                        blocks.append(
                            dict(
                                session=session,
                                ts=ts,
                                tool=tool,
                                keys=keys,
                                exact=exact,
                                at=typed,
                                families=[fam for _, fam in actions],
                                said=quoted.group(1) if quoted else None,
                                approved_later=False,
                            )
                        )
                    elif not c.get("is_error"):
                        for b in blocks:
                            if not b["approved_later"] and b["exact"] & exact and typed - b["at"] <= WINDOW:
                                b["approved_later"] = True
    return blocks


def candidate_words(gate, said: str, families: list, all_words: bool = False) -> list[str]:
    """Action verbs (or, with all_words, any words) of the user's message that the blocked action's lists miss."""
    words = []
    for w in dict.fromkeys(WORD_RE.findall(said.lower())):
        if w in FILLER or (not all_words and w not in ACTION_VERBS):
            continue
        if any(gate.names_action(w, fam) for fam in families if fam):
            continue
        words.append(w)
    return words


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=30, help="only blocks this recent (0: all)")
    ap.add_argument("--projects-root", default="~/.claude/projects")
    ap.add_argument("--min-count", type=int, default=1, help="hide words seen in fewer approved blocks")
    ap.add_argument("--examples", type=int, default=3)
    ap.add_argument("--all-words", action="store_true", help="propose any word, not only action verbs")
    a = ap.parse_args(argv)

    gate = load_gate()
    cutoff = datetime.now(timezone.utc) - timedelta(days=a.days) if a.days else None
    paths = sorted(glob.glob(os.path.join(os.path.expanduser(a.projects_root), "*", "*.jsonl")))
    blocks = []
    for p in paths:
        try:
            blocks += scan(p, gate, cutoff)
        except OSError:
            continue

    counts: dict[tuple[str, str], int] = Counter()
    examples: dict[tuple[str, str], list] = defaultdict(list)
    approved = [b for b in blocks if b["approved_later"]]
    for b in approved:
        if not b["said"]:
            continue
        for word in candidate_words(gate, b["said"], b["families"], a.all_words):
            for key in sorted(b["keys"]):
                counts[(key, word)] += 1
                if len(examples[(key, word)]) < a.examples:
                    examples[(key, word)].append(dict(session=b["session"], ts=b["ts"], said=b["said"]))
    proposals = [
        dict(action=key, word=word, count=n, examples=examples[(key, word)])
        for (key, word), n in counts.most_common()
        if n >= a.min_count
    ]
    by_action = Counter(k for b in blocks for k in b["keys"])
    print(
        json.dumps(
            dict(
                transcripts=len(paths),
                days=a.days or "all",
                blocks=len(blocks),
                approved_later=len(approved),
                no_quoted_words=sum(1 for b in approved if not b["said"]),
                blocks_by_action=dict(by_action.most_common()),
                proposals=proposals,
                note="Proposals only. Read the examples before adding a word to an action's verbs in "
                "consent-gate.py: a word that also appears in requests that are not approvals would let "
                "those through.",
            ),
            ensure_ascii=False,
            indent=1,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
