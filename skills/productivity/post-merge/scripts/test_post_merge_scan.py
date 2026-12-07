#!/usr/bin/env python3
"""Tests for post_merge_scan.py. Run: python3 -m unittest discover -s <this dir> -v

The CLI tests build a real origin (bare repo), a clone with a worktree on the
PR branch, and a fake `gh` first on PATH that prints canned PR JSON.
"""

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "post_merge_scan.py")
sys.path.insert(0, HERE)
import post_merge_scan as pms  # noqa: E402

FAKE_GH = """#!/bin/sh
if [ -n "$FAKE_GH_FAIL" ]; then echo "$FAKE_GH_FAIL" >&2; exit 1; fi
cat "$FAKE_GH_JSON"
"""

BODY = """## Summary
Adds X.

## Test plan
- [x] unit tests pass
- [ ] verify the dashboard in prod after deploy
- [ ] check the nightly run, tracked in #12
- [ ] smoke test on staging (ABC-7)
- [ ] see https://example.com/runbook

## Notes
- [ ] not a test item
"""


class Pure(unittest.TestCase):
    def test_untracked_items_skip_ticked_and_linked_lines(self):
        self.assertEqual(pms.untracked_test_items(BODY), ["verify the dashboard in prod after deploy"])

    def test_untracked_items_ignore_fenced_blocks_and_other_sections(self):
        body = "## Test plan\n```\n- [ ] in a fence\n```\n- [ ] real one\n"
        self.assertEqual(pms.untracked_test_items(body), ["real one"])
        self.assertEqual(pms.untracked_test_items(None), [])

    def test_escaped_hash_is_not_a_link(self):
        self.assertEqual(pms.untracked_test_items("## Test plan\n- [ ] option \\#2 works\n"), ["option \\#2 works"])

    def test_ticket_keys_skip_standards(self):
        self.assertEqual(pms.ticket_keys("ABC-12 fix", "feat/abc-12", "UTF-8 and ABC-12, XY-3"), ["ABC-12", "XY-3"])

    def test_parse_worktrees(self):
        trees = pms.parse_worktrees(
            "worktree /a\nHEAD 1\nbranch refs/heads/main\n\nworktree /b\nHEAD 2\nbranch refs/heads/feat/x\nlocked\n"
        )
        self.assertEqual([(t["path"], t["branch"]) for t in trees], [("/a", "main"), ("/b", "feat/x")])
        self.assertTrue(trees[1]["locked"])


class Plugin(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "repo")
        self.cfg = os.path.join(self.tmp.name, "claude")
        os.makedirs(os.path.join(self.root, ".claude-plugin"))
        os.makedirs(os.path.join(self.cfg, "plugins"))

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, path, obj):
        with open(path, "w") as fh:
            json.dump(obj, fh)

    def test_not_a_plugin(self):
        os.rmdir(os.path.join(self.root, ".claude-plugin"))
        res = pms.plugin_state(self.root, self.cfg)
        self.assertFalse(res["is_plugin"])
        self.assertIsNone(res["update_command"])

    def test_marketplace_not_added_gives_no_update_command(self):
        self.write(
            os.path.join(self.root, ".claude-plugin", "marketplace.json"),
            {"name": "acme", "plugins": [{"name": "acme-skills", "source": "./"}]},
        )
        res = pms.plugin_state(self.root, self.cfg)
        self.assertEqual((res["is_plugin"], res["marketplace"], res["plugins"]), (True, "acme", ["acme-skills"]))
        self.assertFalse(res["marketplace_added"])
        self.assertIsNone(res["update_command"])

    def test_installed_marketplace_gives_the_update_command(self):
        self.write(
            os.path.join(self.root, ".claude-plugin", "marketplace.json"),
            {"name": "acme", "plugins": [{"name": "acme-skills", "source": "./"}]},
        )
        self.write(
            os.path.join(self.root, ".claude-plugin", "plugin.json"), {"name": "acme-skills", "version": "1.2.0"}
        )
        self.write(os.path.join(self.cfg, "plugins", "known_marketplaces.json"), {"acme": {}, "other": {}})
        self.write(
            os.path.join(self.cfg, "plugins", "installed_plugins.json"),
            {
                "version": 2,
                "plugins": {
                    "acme-skills@acme": [{"scope": "user", "version": "1.1.0"}],
                    "x@other": [{"scope": "user"}],
                },
            },
        )
        res = pms.plugin_state(self.root, self.cfg)
        self.assertTrue(res["marketplace_added"])
        self.assertEqual(
            res["installed"], [{"plugin": "acme-skills", "scope": "user", "version": "1.1.0", "project": None}]
        )
        self.assertEqual((res["version"], res["update_command"]), ("1.2.0", "/plugin marketplace update acme"))


def sh(cwd, *cmd):
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True)


def out(cwd, *cmd):
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = os.path.realpath(self.tmp.name)
        self.bin = os.path.join(t, "bin")
        self.home = os.path.join(t, "home")
        os.makedirs(self.bin)
        os.makedirs(self.home)
        gh = os.path.join(self.bin, "gh")
        with open(gh, "w") as fh:
            fh.write(FAKE_GH)
        os.chmod(gh, os.stat(gh).st_mode | stat.S_IEXEC)
        self.gh_json = os.path.join(t, "gh.json")
        git_env = ["-c", "user.name=T", "-c", "user.email=t@example.com", "-c", "init.defaultBranch=main"]
        self.git = ["git", *git_env]
        self.origin = os.path.join(t, "origin.git")
        self.clone = os.path.join(t, "clone")
        self.wt = os.path.join(t, "wt-feat")
        sh(t, *self.git, "init", "--bare", "-q", self.origin)
        sh(t, *self.git, "clone", "-q", self.origin, self.clone)
        sh(self.clone, *self.git, "commit", "-q", "--allow-empty", "-m", "init")
        sh(self.clone, *self.git, "push", "-q", "origin", "main")
        sh(self.clone, *self.git, "worktree", "add", "-q", "-b", "feat/x", self.wt)
        sh(self.wt, *self.git, "commit", "-q", "--allow-empty", "-m", "feature")
        sh(self.wt, *self.git, "push", "-q", "origin", "feat/x")
        self.head_oid = out(self.wt, "git", "rev-parse", "HEAD")
        self.set_pr()

    def tearDown(self):
        self.tmp.cleanup()

    def set_pr(self, state="MERGED", head_oid=None):
        with open(self.gh_json, "w") as fh:
            json.dump(
                {
                    "number": 5,
                    "url": "https://github.com/o/r/pull/5",
                    "title": "feat: X for ABC-9",
                    "state": state,
                    "mergedAt": "2026-12-01T10:00:00Z" if state == "MERGED" else None,
                    "headRefName": "feat/x",
                    "headRefOid": head_oid or self.head_oid,
                    "baseRefName": "main",
                    "author": {"login": "me"},
                    "body": BODY,
                    "closingIssuesReferences": [
                        {"number": 3, "url": "https://github.com/o/r/issues/3", "repository": {"nameWithOwner": "o/r"}}
                    ],
                },
                fh,
            )

    def scan(self, cwd=None, **env):
        e = {
            "HOME": self.home,
            "PATH": self.bin + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin"),
            "FAKE_GH_JSON": self.gh_json,
            "CLAUDE_CONFIG_DIR": os.path.join(self.home, ".claude"),
        }
        e.update(env)
        p = subprocess.run(
            [sys.executable, SCRIPT, "scan", "--pr", "5"], cwd=cwd or self.clone, capture_output=True, text=True, env=e
        )
        return p.returncode, json.loads(p.stdout)

    def test_merged_pr_with_clean_worktree_is_safe_to_clean_up(self):
        code, res = self.scan()
        self.assertEqual(code, 0, res)
        self.assertTrue(res["merged"])
        self.assertEqual(res["tickets"], ["ABC-9", "ABC-7"])
        self.assertEqual(res["post_merge_items"], ["verify the dashboard in prod after deploy"])
        self.assertEqual(res["pr"]["closing_issues"][0]["number"], 3)
        self.assertIs(res["remote_branch"]["exists"], True)
        lb = res["local_branch"]
        self.assertEqual((lb["exists"], lb["matches_pr_head"], lb["contained_in_pr"]), (True, True, True))
        wt = res["worktree"]
        self.assertEqual(os.path.realpath(wt["path"]), os.path.realpath(self.wt))
        self.assertEqual((wt["removal_safe"], wt["is_main"], wt["dirty_count"]), (True, False, 0))
        self.assertEqual((res["base"]["checked_out_in"] is not None, res["base"]["behind"]), (True, 0))
        self.assertFalse(res["plugin"]["is_plugin"])

    def test_dirty_worktree_is_never_safe(self):
        with open(os.path.join(self.wt, "notes.txt"), "w") as fh:
            fh.write("wip")
        res = self.scan()[1]
        self.assertFalse(res["worktree"]["removal_safe"])
        self.assertEqual(res["worktree"]["dirty"], ["?? notes.txt"])

    def test_session_inside_the_worktree_is_not_safe(self):
        res = self.scan(cwd=self.wt)[1]
        self.assertFalse(res["worktree"]["removal_safe"])
        self.assertIn("this session runs inside it", res["worktree"]["reasons"])

    def test_local_commit_not_in_the_pr_is_reported(self):
        sh(self.wt, *self.git, "commit", "-q", "--allow-empty", "-m", "unpushed")
        lb = self.scan()[1]["local_branch"]
        self.assertEqual((lb["matches_pr_head"], lb["contained_in_pr"], lb["commits_not_in_pr"]), (False, False, 1))

    def test_deleted_remote_branch_and_behind_base(self):
        other = os.path.join(self.tmp.name, "other")
        sh(self.tmp.name, *self.git, "clone", "-q", self.origin, other)
        sh(other, *self.git, "commit", "-q", "--allow-empty", "-m", "merge commit")
        sh(other, *self.git, "push", "-q", "origin", "main", ":feat/x")
        sh(self.clone, "git", "fetch", "-q", "--prune")
        res = self.scan()[1]
        self.assertIs(res["remote_branch"]["exists"], False)
        self.assertEqual((res["base"]["behind"], res["base"]["ahead"], res["base"]["ff_possible"]), (1, 0, True))

    def test_open_pr_is_not_merged(self):
        self.set_pr(state="OPEN")
        self.assertFalse(self.scan()[1]["merged"])

    def test_gh_failure_is_a_json_error(self):
        code, res = self.scan(FAKE_GH_FAIL="no pull requests found")
        self.assertEqual((code, res["error"]), (1, "gh_failed"))
        self.assertIn("no pull requests found", res["message"])


if __name__ == "__main__":
    unittest.main()
