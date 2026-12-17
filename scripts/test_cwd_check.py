#!/usr/bin/env python3
"""Tests for cwd-check.py. Run: python3 -m unittest discover -s scripts -p 'test_*.py'

Each test makes a throwaway git repo with GitHub remotes, feeds UserPromptSubmit
payloads for one session to the hook (state in a temp dir), and checks the
additionalContext it prints, or that it prints nothing. The command tests feed
PreToolUse Bash payloads, with a second repo beside the first and a fake
transcript, and check the exit code and the reason on stderr.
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


class PromptBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = os.path.join(self.tmp.name, "state")
        self.repo = os.path.join(self.tmp.name, "here")
        os.makedirs(self.repo)
        git(self.repo, "init", "-q")
        git(self.repo, "remote", "add", "origin", "https://github.com/me/here.git")
        self.env = {k: v for k, v in os.environ.items() if k not in ("TKRISZTIAN95_CWD_CHECK", "CLAUDE_PROJECT_DIR")}
        self.env["CWD_CHECK_DIR"] = self.state
        self.env["CLAUDE_FOCUS_DIR"] = os.path.join(self.tmp.name, "focus")  # no config, whatever the real one says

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


class CwdCheckTest(PromptBase):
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


class TicketTest(PromptBase):
    """A prompt that names only a ticket key, the case a repo link cannot catch."""

    def setUp(self):
        super().setUp()
        self.work = os.path.join(self.tmp.name, "work")
        os.makedirs(self.work)
        self.buckets(tickets=["ABC", "shop-"])

    def buckets(self, tickets, mine=()):
        os.makedirs(self.env["CLAUDE_FOCUS_DIR"], exist_ok=True)
        config = {
            "buckets": [
                {"name": "work", "paths": [self.work], "tickets": tickets},
                {"name": "personal", "paths": [self.repo], "tickets": list(mine)},
            ]
        }
        with open(os.path.join(self.env["CLAUDE_FOCUS_DIR"], "config.json"), "w", encoding="utf-8") as fh:
            json.dump(config, fh)

    def test_ticket_of_another_bucket_warns_once(self):
        ctx = self.run_hook("Check current status of ABC-603, what needs to be done")
        self.assertIn("ABC-603", ctx)
        self.assertIn("work bucket", ctx)
        self.assertIn("personal bucket", ctx)
        self.assertEqual(self.run_hook("and abc-604?"), "")
        self.assertIn("shop-7", self.run_hook("start shop-7", sid="s2"))

    def test_ticket_of_this_bucket_or_of_none_is_quiet(self):
        self.buckets(tickets=["ABC"], mine=["PERS", "ABC"])
        for prompt in ("do PERS-3", "do ABC-3", "use gpt-4 and utf-8", "fix XYZ-9"):
            with self.subTest(prompt=prompt):
                self.assertEqual(self.run_hook(prompt), "")

    def test_quiet_without_a_tickets_list_or_outside_every_bucket(self):
        self.buckets(tickets=[])
        self.assertEqual(self.run_hook("do ABC-3"), "")
        self.buckets(tickets=["ABC"])
        outside = os.path.join(self.tmp.name, "outside")
        os.makedirs(outside)
        self.assertEqual(self.run_hook("do ABC-3", cwd=outside), "")
        self.assertEqual(self.run_hook("do ABC-3", cwd=self.work), "")

    def test_a_repo_and_a_ticket_give_one_warning(self):
        ctx = self.run_hook("ABC-3 in https://github.com/acme/widgets/pull/42")
        self.assertIn("acme/widgets", ctx)
        self.assertNotIn("bucket", ctx)


class CommandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.make_repo("here", "git@github.com:me/here.git")
        self.other = self.make_repo("shop-api", "git@github.com:acme/shop-api.git")
        self.transcript = os.path.join(self.tmp.name, "t.jsonl")
        self.say("do the work")
        self.env = {k: v for k, v in os.environ.items() if k not in ("TKRISZTIAN95_CWD_CHECK", "CLAUDE_PROJECT_DIR")}
        self.env["CWD_CHECK_DIR"] = os.path.join(self.tmp.name, "state")

    def tearDown(self):
        self.tmp.cleanup()

    def make_repo(self, name, remote=None):
        path = os.path.join(self.tmp.name, name)
        os.makedirs(path)
        git(path, "init", "-q", "-b", "main")
        git(path, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "init")
        if remote:
            git(path, "remote", "add", "origin", remote)
        return path

    def record(self, entry):
        with open(self.transcript, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")

    def say(self, text):
        self.record({"type": "user", "origin": {"kind": "human"}, "message": {"role": "user", "content": text}})

    def run_command(self, command, cwd=None, sid="s1", env=None):
        payload = {
            "session_id": sid,
            "cwd": cwd or self.home,
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_input": {"command": command},
            "transcript_path": self.transcript,
        }
        return subprocess.run(
            [sys.executable, HOOK],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=env or self.env,
            timeout=30,
        )

    def assert_stopped(self, proc):
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("cwd check: stopped `", proc.stderr)
        self.assertEqual(proc.stdout, "")

    def assert_passes(self, proc):
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "", ""))

    def test_worktree_in_another_repo_is_stopped(self):
        command = (
            f"cd {self.other} && git fetch -q origin && git worktree add ../shop-api-ABC-603 -b feature/ABC-603 main"
        )
        proc = self.run_command(command)
        self.assert_stopped(proc)
        for part in ("acme/shop-api", "me/here", "handoff", "/rename OBSOLETE", self.other):
            self.assertIn(part, proc.stderr)

    def test_every_way_to_start_work_there(self):
        commands = (
            f"git -C {self.other} checkout -b x",
            f"git -C '{self.other}' switch -c x",
            "cd ../shop-api; git commit -m 'fix: x'",
            f'R={self.other}; cd "$R" && git commit -am x',
            f"(cd {self.other} && git worktree add ../w existing)",
            f"cd {self.other}\nGIT_EDITOR=true git commit --amend",
        )
        for i, command in enumerate(commands):
            with self.subTest(command=command):
                self.assert_stopped(self.run_command(command, sid=f"way-{i}"))

    def test_reading_the_other_repo_passes(self):
        commands = (
            f"cd {self.other} && git status && git log --oneline -5 && git fetch",
            f"git -C {self.other} worktree add --detach ../review main",
            f"git -C {self.other} worktree list",
            f"git -C {self.other} checkout main",
            f"git -C {self.other} commit --dry-run",
            f"echo 'cd {self.other} && git commit'",
            f"(cd {self.other} && ls) && git commit -m x",
            f"V=$(cd {self.other} && git rev-parse HEAD); git checkout -b y",
        )
        for command in commands:
            with self.subTest(command=command):
                self.assert_passes(self.run_command(command))

    def test_own_repo_passes(self):
        git(self.home, "worktree", "add", "-q", "../here-wt", "-b", "wt")
        clone = self.make_repo("here-clone", "https://github.com/me/here")
        nested = self.make_repo("here/packages", "git@github.com:acme/packages.git")
        scratch = self.make_repo("scratch")
        for folder in (self.home, os.path.join(self.tmp.name, "here-wt"), clone, nested, scratch):
            with self.subTest(folder=folder):
                self.assert_passes(self.run_command(f"cd {folder} && git commit -m x"))
        self.assert_passes(self.run_command('cd "$(mktemp -d)" && git init && git commit -m x'))
        self.assert_passes(self.run_command(f"cd {self.tmp.name}/not-there && git commit -m x"))

    def test_retry_waits_for_the_user(self):
        command = f"git -C {self.other} checkout -b x"
        self.assert_stopped(self.run_command(command))
        self.assert_stopped(self.run_command(command))  # Claude cannot wave itself through
        self.record({"type": "user", "origin": {"kind": "task-notification"}, "message": {"content": "task done"}})
        self.record({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "a"}]}})
        self.assert_stopped(self.run_command(command))
        self.say("go on here")
        self.assert_passes(self.run_command(command))
        self.assert_passes(self.run_command(f"cd {self.other} && git commit -m x"))  # not again for this repo
        third = self.make_repo("gears", "git@github.com:acme/gears.git")
        self.assert_stopped(self.run_command(f"git -C {third} checkout -b x"))
        self.assert_stopped(self.run_command(command, sid="s2"))

    def test_a_dialog_answer_lifts_the_stop(self):
        command = f"git -C {self.other} checkout -b x"
        self.assert_stopped(self.run_command(command))
        self.record(
            {
                "type": "user",
                "message": {"content": [{"type": "tool_result", "tool_use_id": "q1"}]},
                "toolUseResult": {"answers": {"Go on here?": "Yes"}},
            }
        )
        self.assert_passes(self.run_command(command))

    def test_headless_run_passes_on_the_second_try(self):
        open(self.transcript, "w").close()
        command = f"git -C {self.other} checkout -b x"
        self.assert_stopped(self.run_command(command))
        self.assert_passes(self.run_command(command))

    def test_session_folder_counts_after_a_cd_that_stuck(self):
        env = dict(self.env, CLAUDE_PROJECT_DIR=self.home)
        self.assert_stopped(self.run_command("git checkout -b x", cwd=self.other, env=env))

    def test_session_outside_git_passes(self):
        plain = os.path.join(self.tmp.name, "plain")
        os.makedirs(plain)
        self.assert_passes(self.run_command(f"git -C {self.other} checkout -b x", cwd=plain))

    def test_prompt_warning_and_stop_share_the_state_file(self):
        payload = {"session_id": "s1", "cwd": self.home, "prompt": "see acme/shop-api#1"}
        run = lambda: subprocess.run(  # noqa: E731
            [sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True, env=self.env
        )
        self.assertIn("acme/shop-api", run().stdout)
        command = f"git -C {self.other} checkout -b x"
        self.assert_stopped(self.run_command(command))
        self.assertEqual(run().stdout, "")
        self.say("go on")
        self.assert_passes(self.run_command(command))

    def test_off_and_errors_never_stop(self):
        command = f"git -C {self.other} checkout -b x"
        self.assert_passes(self.run_command(command, env=dict(self.env, TKRISZTIAN95_CWD_CHECK="0")))
        blocker = os.path.join(self.tmp.name, "file")
        open(blocker, "w").close()
        proc = self.run_command(command, env=dict(self.env, CWD_CHECK_DIR=os.path.join(blocker, "sub")))
        self.assertEqual(proc.returncode, 1)
        self.assertRegex(proc.stderr, r"^cwd check: .+, check is OFF for this call\n$")


class CommandWiringTest(unittest.TestCase):
    """Runs the PreToolUse cwd-check command in hooks/hooks.json through sh."""

    def setUp(self):
        with open(HOOKS_JSON, encoding="utf-8") as fh:
            groups = json.load(fh)["hooks"]["PreToolUse"]
        self.hooks = [h for g in groups if g["matcher"] == "Bash" for h in g["hooks"] if "cwd-check.py" in h["command"]]

    def run_hook(self, command, root):
        payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": "/tmp", "session_id": "s1"}
        (hook,) = self.hooks
        env = {k: v for k, v in os.environ.items() if k != "TKRISZTIAN95_CWD_CHECK"}
        return subprocess.run(
            ["sh", "-c", hook["command"]],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=dict(env, CLAUDE_PLUGIN_ROOT=root),
            timeout=30,
        )

    def test_stop_reaches_claude_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            git(tmp, "init", "-q")
            git(tmp, "remote", "add", "origin", "git@github.com:acme/shop-api.git")
            (hook,) = self.hooks
            payload = {"tool_name": "Bash", "tool_input": {"command": f"git -C {tmp} switch -c x"}, "cwd": ROOT}
            env = {k: v for k, v in os.environ.items() if k not in ("TKRISZTIAN95_CWD_CHECK", "CLAUDE_PROJECT_DIR")}
            env.update(CLAUDE_PLUGIN_ROOT=ROOT, CWD_CHECK_DIR=os.path.join(tmp, "state"))
            proc = subprocess.run(
                ["sh", "-c", hook["command"]],
                input=json.dumps(dict(payload, session_id="s1")),
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 2, proc.stderr)
            self.assertIn("acme/shop-api", proc.stderr)

    def test_other_commands_exit_before_python(self):
        self.assertEqual(self.run_hook("ls -la && git status", "/no-such-plugin").returncode, 0)

    def test_missing_script_says_so(self):
        proc = self.run_hook("git commit -m x", "/no-such-plugin")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("check is OFF", proc.stderr)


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
