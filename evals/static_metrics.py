#!/usr/bin/env python3
"""Static context-cost metrics for the shipped skills.

Prints the numbers the trigger eval cannot see: how many characters the
skills add to Claude Code's skill listing, and how many tokens a skill body
costs once it loads (it stays in context for every later turn).

Usage: python3 evals/static_metrics.py [--json]
"""

import json
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC_DESC_MAX = 1024  # Agent Skills spec
LISTING_CAP = 1536    # Claude Code: description + when_to_use, per skill
BODY_LINES_MAX = 500  # Agent Skills spec / Claude Code docs


def frontmatter(text):
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    fm, body = (m.group(1), text[m.end():]) if m else ("", text)
    fields, key = {}, None
    for line in fm.splitlines():
        mm = re.match(r"^([A-Za-z_-]+):\s*(.*)$", line)
        if mm:
            key = mm.group(1)
            fields[key] = mm.group(2)
        elif key:
            fields[key] += " " + line.strip()
    for k, v in fields.items():
        v = re.sub(r"^[>|]-?\s*", "", v.strip())
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1].replace('\\"', '"')
        fields[k] = " ".join(v.split())
    return fields, body


def main():
    manifest = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
    rows = []
    for rel in manifest["skills"]:
        d = ROOT / rel
        fields, body = frontmatter((d / "SKILL.md").read_text())
        listed = fields.get("disable-model-invocation") != "true"
        desc = fields.get("description", "")
        listing = len(desc) + len(fields.get("when_to_use", ""))
        rows.append({
            "skill": d.name,
            "listed": listed,
            "desc_chars": len(desc),
            "listing_chars": listing if listed else 0,
            "body_lines": len(body.splitlines()),
            "body_tokens_est": round(len(body) / 4),
        })
    listed = [r for r in rows if r["listed"]]
    summary = {
        "skills": len(rows),
        "listing_chars_total": sum(r["listing_chars"] for r in rows),
        "desc_chars_median": int(statistics.median(r["desc_chars"] for r in rows)),
        "desc_chars_max": max(r["desc_chars"] for r in rows),
        "desc_over_1024": [r["skill"] for r in rows if r["desc_chars"] > SPEC_DESC_MAX],
        "listing_over_1536": [r["skill"] for r in listed if r["listing_chars"] > LISTING_CAP],
        "body_lines_median": int(statistics.median(r["body_lines"] for r in rows)),
        "body_over_500_lines": [r["skill"] for r in rows if r["body_lines"] > BODY_LINES_MAX],
        "body_tokens_total_est": sum(r["body_tokens_est"] for r in rows),
    }
    if "--json" in sys.argv:
        print(json.dumps({"summary": summary, "skills": rows}, indent=2))
        return
    for k, v in summary.items():
        print(f"{k:24} {v}")
    print()
    for r in sorted(rows, key=lambda r: -r["desc_chars"]):
        print(f"{r['skill']:28} desc={r['desc_chars']:5} body={r['body_lines']:4} lines ~{r['body_tokens_est']:5} tok")


if __name__ == "__main__":
    main()
