#!/usr/bin/env python3
"""Routing eval for this plugin's skills: which skill (if any) does Claude pick?

skill-creator's run_eval.py tests one skill at a time as a temporary command,
with whatever plugins the user has installed. That breaks for this repo: an
installed copy of this same plugin competes with the temporary command, and it
cannot show two of our skills competing with each other. This harness loads
the whole plugin from a directory and records which skill Claude invokes for
each query.

Each query runs `claude -p` and is killed at the first tool call, before the
tool runs, so no query can push, post or edit anything. Only read-only tools
are offered as a second guard.

Scenarios:
  isolated  only this plugin (user settings, plugins and hooks not loaded)
  crowded   the user's real setup (all installed plugins), with the installed
            copy of this plugin disabled so the --plugin-dir copy is the only one

Usage:
  python3 evals/trigger/run_trigger_eval.py --plugin-dir . \
      --eval-set evals/trigger/eval_set.json --scenario isolated --runs 2 \
      --out /tmp/round.json
"""

import argparse
import json
import os
import select
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

PLUGIN = "tkrisztian95-skills"
INSTALLED_ID = "tkrisztian95-skills@tkrisztian95"
READ_ONLY_TOOLS = "Skill,Read,Glob,Grep"


def build_cmd(query, plugin_dir, scenario, model):
    cmd = [
        "claude", "-p", query,
        "--output-format", "stream-json", "--verbose",
        "--include-partial-messages",
        "--no-session-persistence",
        "--plugin-dir", str(plugin_dir),
        "--tools", READ_ONLY_TOOLS,
    ]
    if scenario == "isolated":
        # No user/project/local settings: no installed plugins, no user hooks.
        cmd += ["--setting-sources", ""]
    elif scenario == "crowded":
        cmd += ["--settings", json.dumps({"enabledPlugins": {INSTALLED_ID: False}})]
    else:
        raise ValueError(scenario)
    if model:
        cmd += ["--model", model]
    return cmd


def normalize(skill):
    skill = skill.strip().lstrip("/")
    if skill.startswith(PLUGIN + ":"):
        return skill.split(":", 1)[1]
    return "other:" + skill


def run_one(query, plugin_dir, scenario, model, timeout, cwd):
    """Return the routing decision: our skill name, 'other:<skill>',
    'tool:<name>' (a non-Skill tool came first), 'none' or 'timeout'."""
    env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
    proc = subprocess.Popen(
        build_cmd(query, plugin_dir, scenario, model),
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=cwd, env=env,
    )
    out = proc.stdout
    assert out is not None
    buf, tool, args = "", None, ""
    start = time.time()
    try:
        while time.time() - start < timeout:
            if proc.poll() is not None and not select.select([out], [], [], 0)[0]:
                return "none"
            ready, _, _ = select.select([out], [], [], 1.0)
            if not ready:
                continue
            chunk = os.read(out.fileno(), 65536)
            if not chunk:
                return "none"
            buf += chunk.decode("utf-8", errors="replace")
            while "\n" in buf:
                line, buf = buf.split("\n", 1)
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if ev.get("type") == "result":
                    # A usage limit or API error ends the run too: not a routing decision.
                    return "error:api" if ev.get("is_error") else "none"
                if ev.get("type") != "stream_event":
                    continue
                se = ev.get("event", {})
                t = se.get("type")
                if t == "content_block_start":
                    cb = se.get("content_block", {})
                    if cb.get("type") == "tool_use":
                        tool, args = cb.get("name", ""), ""
                elif t == "content_block_delta" and tool:
                    d = se.get("delta", {})
                    if d.get("type") == "input_json_delta":
                        args += d.get("partial_json", "")
                elif t == "content_block_stop" and tool:
                    if tool != "Skill":
                        return "tool:" + tool
                    try:
                        return normalize(json.loads(args or "{}").get("skill", ""))
                    except json.JSONDecodeError:
                        return "other:unparsed"
                elif t == "message_stop" and not tool:
                    return "none"
        return "timeout"
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plugin-dir", required=True)
    ap.add_argument("--eval-set", required=True)
    ap.add_argument("--scenario", choices=["isolated", "crowded"], required=True)
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--model", default=None)
    ap.add_argument("--cwd", default=None, help="directory claude runs in (default: an empty temp dir)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    items = json.loads(Path(a.eval_set).read_text())["queries"]
    plugin_dir = Path(a.plugin_dir).resolve()
    cwd = a.cwd or tempfile.mkdtemp(prefix="trigger-eval-")

    picks = {i: [] for i in range(len(items))}
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = {
            ex.submit(run_one, it["query"], plugin_dir, a.scenario, a.model, a.timeout, cwd): i
            for i, it in enumerate(items) for _ in range(a.runs)
        }
        for n, f in enumerate(as_completed(futs), 1):
            i = futs[f]
            try:
                picks[i].append(f.result())
            except Exception as e:  # keep going; count as a miss
                picks[i].append("error:" + type(e).__name__)
            print(f"\r{n}/{len(futs)}", end="", file=sys.stderr, flush=True)
    print(file=sys.stderr)

    results = []
    for i, it in enumerate(items):
        expect = it["expect"]  # a skill name of this plugin, or "none"
        valid = [p for p in picks[i] if not p.startswith(("error:", "timeout"))]
        ok = [p == expect if expect != "none" else p not in OUR_SKILLS(plugin_dir) for p in valid]
        rate = sum(ok) / len(ok) if ok else None  # None: every run errored
        results.append({**it, "picks": picks[i], "pass_rate": rate})

    errors = sum(p.startswith(("error:", "timeout")) for r in results for p in r["picks"])
    graded = [r for r in results if r["pass_rate"] is not None]
    pos = [r for r in graded if r["expect"] != "none"]
    neg = [r for r in graded if r["expect"] == "none"]
    summary = {
        "scenario": a.scenario,
        "runs": a.runs,
        "model": a.model or "default",
        "routing_accuracy": round(sum(r["pass_rate"] for r in pos) / max(len(pos), 1), 3),
        "false_trigger_rate": round(1 - sum(r["pass_rate"] for r in neg) / max(len(neg), 1), 3),
        "overall": round(sum(r["pass_rate"] for r in graded) / max(len(graded), 1), 3),
        "errors": errors,
    }
    Path(a.out).write_text(json.dumps({"summary": summary, "results": results}, indent=2))
    print(json.dumps(summary))


_SKILLS = None


def OUR_SKILLS(plugin_dir):
    global _SKILLS
    if _SKILLS is None:
        manifest = json.loads((plugin_dir / ".claude-plugin" / "plugin.json").read_text())
        _SKILLS = {Path(p).name for p in manifest["skills"]}
    return _SKILLS


if __name__ == "__main__":
    main()
