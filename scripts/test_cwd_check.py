#!/usr/bin/env python3
"""Tests for cwd-check.py. Run: python3 -m unittest discover -s scripts -p 'test_*.py'

Each test makes a throwaway git repo with GitHub remotes, feeds UserPromptSubmit
payloads for one session to the hook (state in a temp dir), and checks the
additionalContext it prints, or that it prints nothing.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
HOOK = os.path.join(HERE, "cwd-check.py")
HOOKS_JSON = os.path.join(ROOT, "hooks", "hooks.json")


def git(cwd, *args):
    subprocess.run(["git", "-C", cwd] + list(args), check=True, capture_output=True)


class CwdCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = os.path.join(self.tmp.name, "state")
        self.repo = os.path.join(self.tmp.name, "here")
        os.makedirs(self.repo)
        git(self.repo, "init", "-q")
        git(self.repo, "remote", "add", "origin", "https://github.com/me/here.git")
        self.env = {k: v for k, v in os.environ.items() if k != "TKRISZTIAN95_CWD_CHECK"}
        self.env["CWD_CHECK_DIR"] = self.state

    def tearDown(self):
        self.tmp.cleanup()

    def run_hook(self, prompt, sid="s1", cwd=None, env=None):
        payload = {
            "session_id": sid,
            "cwd": cwd or self.repo,
            "prompt": prompt,
            "hook_event_name": "UserPromptSubmit",
            "transcript_path": os.path.join(self.tmp.name, "t.jsonl"),
        }
        proc = subprocess.run(
            [sys.executable, HOOK],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=env or self.env,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        if not proc.stdout.strip():
            return ""
        out = json.loads(proc.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "UserPromptSubmit")
        return out["additionalContext"]

    def test_foreign_pr_url_warns(self):
        ctx = self.run_hook("review https://github.com/acme/widgets/pull/42 please")
        self.assertIn("acme/widgets", ctx)
        self.assertIn("me/here", ctx)
        self.assertIn("Warn the user once", ctx)
        self.assertIn("worktree", ctx)

    def test_cross_ref_warns(self):
        self.assertIn("acme/widgets", self.run_hook("what's the status of acme/widgets#7?"))

    def test_same_repo_is_quiet(self):
        for prompt in (
            "look at https://github.com/me/here/pull/3",
            "fix me/here#4",
            "see https://github.com/ME/Here/issues/1",
            "clone https://github.com/me/here.git",
        ):
            with self.subTest(prompt=prompt):
                self.assertEqual(self.run_hook(prompt), "")

    def test_warns_once_per_repo_per_session(self):
        self.assertIn("acme/widgets", self.run_hook("https://github.com/acme/widgets/pull/42"))
        self.assertEqual(self.run_hook("and https://github.com/acme/widgets/issues/9"), "")
        ctx = self.run_hook("also acme/widgets#1 and https://github.com/acme/gears/pull/2")
        self.assertIn("acme/gears", ctx)
        self.assertNotIn("acme/widgets", ctx)
        self.assertIn("acme/widgets", self.run_hook("https://github.com/acme/widgets/pull/42", sid="s2"))

    def test_no_repo_named_is_quiet(self):
        for prompt in (
            "fix the failing test",
            "see https://github.com/orgs/acme/projects/1",
            "https://github.com/settings/tokens",
            "see #12",
            "https://gitlab.com/acme/widgets/-/merge_requests/1",
        ):
            with self.subTest(prompt=prompt):
                self.assertEqual(self.run_hook(prompt), "")

    def test_not_a_git_repo_is_quiet(self):
        plain = os.path.join(self.tmp.name, "plain")
        os.makedirs(plain)
        self.assertEqual(self.run_hook("https://github.com/acme/widgets/pull/42", cwd=plain), "")

    def test_no_github_remote_is_quiet(self):
        git(self.repo, "remote", "set-url", "origin", "https://gitlab.com/me/here.git")
        self.assertEqual(self.run_hook("https://github.com/acme/widgets/pull/42"), "")

    def test_ssh_remote_and_fork_upstream(self):
        git(self.repo, "remote", "set-url", "origin", "git@github.com:me/widgets.git")
        git(self.repo, "remote", "add", "upstream", "ssh://git@github.com/acme/widgets.git")
        self.assertEqual(self.run_hook("https://github.com/acme/widgets/pull/42"), "")
        self.assertEqual(self.run_hook("me/widgets#3"), "")
        self.assertIn("me/widgets", self.run_hook("https://github.com/acme/gears/pull/1"))

    def test_env_zero_turns_it_off(self):
        env = dict(self.env, TKRISZTIAN95_CWD_CHECK="0")
        self.assertEqual(self.run_hook("https://github.com/acme/widgets/pull/42", env=env), "")

    def test_bad_input_is_quiet(self):
        proc = subprocess.run([sys.executable, HOOK], input="[]", capture_output=True, text=True, env=self.env)
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "", ""))

    def test_state_error_fails_open_with_a_notice(self):
        blocker = os.path.join(self.tmp.name, "file")
        open(blocker, "w").close()
        payload = {"session_id": "s1", "cwd": self.repo, "prompt": "https://github.com/acme/widgets/pull/42"}
        proc = subprocess.run(
            [sys.executable, HOOK],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=dict(self.env, CWD_CHECK_DIR=os.path.join(blocker, "sub")),
            timeout=30,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertRegex(proc.stderr.splitlines()[0], r"^cwd check: .+, check is OFF for this call$")


class HookWiringTest(unittest.TestCase):
    """Runs the exact cwd-check command in hooks/hooks.json through sh, as Claude Code does."""

    def setUp(self):
        with open(HOOKS_JSON, encoding="utf-8") as fh:
            config = json.load(fh)
        self.hooks = [
            h for g in config["hooks"]["UserPromptSubmit"] for h in g["hooks"] if "cwd-check.py" in h["command"]
        ]
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = os.path.join(self.tmp.name, "here")
        os.makedirs(self.repo)
        git(self.repo, "init", "-q")
        git(self.repo, "remote", "add", "origin", "https://github.com/me/here.git")

    def tearDown(self):
        self.tmp.cleanup()

    def run_hook(self, prompt, root=ROOT, **extra):
        env = {k: v for k, v in os.environ.items() if k != "TKRISZTIAN95_CWD_CHECK"}
        env.update(CLAUDE_PLUGIN_ROOT=root, CWD_CHECK_DIR=os.path.join(self.tmp.name, "state"), **extra)
        payload = {"session_id": "s1", "cwd": self.repo, "prompt": prompt, "hook_event_name": "UserPromptSubmit"}
        (hook,) = self.hooks
        return subprocess.run(
            ["sh", "-c", hook["command"].replace("${CLAUDE_PLUGIN_ROOT}", root)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
        )

    def test_registered_once_with_a_short_timeout(self):
        self.assertEqual(len(self.hooks), 1)
        self.assertLessEqual(self.hooks[0]["timeout"], 10)

    def test_hook_command(self):
        proc = self.run_hook("https://github.com/acme/widgets/pull/42")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("acme/widgets", proc.stdout)
        self.assertEqual(self.run_hook("https://github.com/acme/gears/pull/1", TKRISZTIAN95_CWD_CHECK="0").stdout, "")

    def test_prompt_without_a_repo_exits_before_python(self):
        missing = os.path.join(self.tmp.name, "no-such-plugin")
        proc = self.run_hook("fix the failing test", root=missing)
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "", ""))

    def test_missing_script_says_so(self):
        missing = os.path.join(self.tmp.name, "no-such-plugin")
        proc = self.run_hook("https://github.com/acme/widgets/pull/42", root=missing)
        self.assertEqual(proc.returncode, 1)
        self.assertTrue(proc.stderr.startswith("cwd check: script not found at "), proc.stderr)
        self.assertIn("check is OFF", proc.stderr)


if __name__ == "__main__":
    unittest.main()
