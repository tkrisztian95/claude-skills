#!/usr/bin/env python3
"""Recall check: after moving text from SKILL.md into references/, does Claude
still find it?

Each question in questions.json can only be answered from text that moved. The
run loads only this plugin (no user settings, plugins or hooks), offers only
read-only tools, and grades the final answer against regex assertions.

Usage:
  python3 evals/recall/run_recall_eval.py --plugin-dir . --runs 2 --out /tmp/recall.json
"""

import argparse
import json
import os
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent


def ask(prompt, plugin_dir, model, timeout, cwd, approve_reads):
    cmd = [
        "claude", "-p", prompt, "--output-format", "json",
        "--no-session-persistence", "--setting-sources", "",
        "--plugin-dir", str(plugin_dir), "--tools", "Skill,Read,Glob,Grep",
    ]
    # claude -p denies a Read outside the working directory unless something
    # approves it. By default nothing does, as for an installed user: a skill
    # must pre-approve its own reads (allowed-tools: Read). --approve-reads
    # stands in for the user approving every read.
    if approve_reads:
        cmd += ["--add-dir", str(plugin_dir)]
    if model:
        cmd += ["--model", model]
    env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd, env=env).stdout
        d = json.loads(out)
        # A usage limit or API error comes back as a result too: never grade it.
        if d.get("is_error") or "hit your" in d.get("result", "")[:80]:
            return None
        return d.get("result", "")
    except (subprocess.TimeoutExpired, json.JSONDecodeError):
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plugin-dir", required=True)
    ap.add_argument("--questions", default=str(HERE / "questions.json"))
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--model", default=None)
    ap.add_argument("--approve-reads", action="store_true",
                    help="let Claude read the plugin dir without the skill pre-approving it")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    qs = json.loads(Path(a.questions).read_text())["questions"]
    plugin_dir = Path(a.plugin_dir).resolve()
    cwd = tempfile.mkdtemp(prefix="recall-eval-")
    jobs = [(q, r) for q in qs for r in range(a.runs)]
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        answers = list(ex.map(lambda j: ask(j[0]["prompt"], plugin_dir, a.model, a.timeout, cwd, a.approve_reads), jobs))

    results, errors = [], 0
    for (q, _), ans in zip(jobs, answers):
        if ans is None:  # usage limit, API error or timeout: not a recall miss
            errors += 1
            continue
        checks = [bool(re.search(rx, ans, re.I)) for rx in q["assert"]]
        results.append({"id": q["id"], "checks": checks, "passed": sum(checks), "total": len(checks), "answer": ans})
    by_q = {}
    for r in results:
        s = by_q.setdefault(r["id"], [0, 0])
        s[0] += r["passed"]
        s[1] += r["total"]
    summary = {
        "assertions_passed": sum(r["passed"] for r in results),
        "assertions_total": sum(r["total"] for r in results),
        "per_question": {k: f"{v[0]}/{v[1]}" for k, v in by_q.items()},
        "errors": errors,
    }
    Path(a.out).write_text(json.dumps({"summary": summary, "results": results}, indent=2))
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
