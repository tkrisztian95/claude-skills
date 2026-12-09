#!/usr/bin/env python3
"""Tests for rename_suggest.py. Run: python3 -m unittest discover -s skills/productivity/rename-suggest/scripts -v

Each test builds a throwaway git repo (so the project name and branch are known)
and a fake transcript, then runs the script as a subprocess: `hook` with a
PostToolUse payload on stdin, or `suggest` / `apply` with --status so no `gh`
call is made.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "rename_suggest.py")
SID = "0f0e0d0c-1111-2222-3333-444455556666"


def bash(command, stdout=""):
    return {
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "tool_response": {"stdout": stdout, "stderr": "", "interrupted": False},
    }


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = os.path.join(self.tmp.name, "shop-api")
        os.makedirs(self.repo)
        self.git("init", "-q", "-b", "main")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "init")
        self.projects = os.path.join(self.tmp.name, "projects")
        os.makedirs(os.path.join(self.projects, "-tmp-shop-api"))
        self.transcript = os.path.join(self.projects, "-tmp-shop-api", SID + ".jsonl")
        with open(self.transcript, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "ai-title", "aiTitle": "auto title"}) + "\n")
        self.env = dict(os.environ, CLAUDE_PROJECTS_DIR=self.projects, CLAUDE_CODE_SESSION_ID=SID)
        self.env.pop("TKRISZTIAN95_RENAME_SUGGEST", None)

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        subprocess.run(["git", "-C", self.repo, *args], check=True, capture_output=True)

    def set_name(self, name):
        with open(self.transcript, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "custom-title", "customTitle": name, "sessionId": SID}) + "\n")

    def run_script(self, *args, stdin="", env=None):
        proc = subprocess.run(
            [sys.executable, SCRIPT, *args],
            input=stdin,
            capture_output=True,
            text=True,
            env=env or self.env,
            timeout=30,
        )
        return proc

    def hook(self, payload, env=None):
        payload = dict(
            payload,
            session_id=SID,
            cwd=self.repo,
            transcript_path=self.transcript,
            hook_event_name="PostToolUse",
        )
        proc = self.run_script("hook", stdin=json.dumps(payload), env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        if not proc.stdout.strip():
            return ""
        out = json.loads(proc.stdout)
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "PostToolUse")
        return out["hookSpecificOutput"]["additionalContext"]


class HookTest(Base):
    def test_draft_pr_create_suggests_draft_status_with_key_from_title(self):
        hint = self.hook(
            bash('gh pr create --draft --title "ABC-12 add login" --body x', "https://github.com/o/r/pull/77\n")
        )
        self.assertIn("`/rename shop-api - ABC-12 <task> (draft PR #77)`", hint)
        self.assertIn("apply", hint)

    def test_pr_create_without_draft_is_in_review(self):
        hint = self.hook(bash("gh pr create --fill", "https://github.com/o/r/pull/5\n"))
        self.assertIn("(PR #5 in review)", hint)

    def test_merge_and_close_and_ready(self):
        self.assertIn("(PR #41 merged)", self.hook(bash("gh pr merge 41 --squash")))
        self.assertIn("(PR #41 closed)", self.hook(bash("gh pr close 41")))
        self.assertIn("(PR #41 in review)", self.hook(bash("gh pr ready 41")))
        self.assertIn("(draft PR #41)", self.hook(bash("gh pr ready 41 --undo")))

    def test_auto_merge_is_not_merged_yet(self):
        self.assertEqual(self.hook(bash("gh pr merge 41 --auto --squash")), "")

    def test_branch_start_reads_key_from_branch(self):
        hint = self.hook(bash("git checkout -b feat/abc-130-rate-limit"))
        self.assertIn("`/rename shop-api - ABC-130 <task> (no PR)`", hint)

    def test_branch_prefix_words_are_not_keys(self):
        hint = self.hook(bash("git switch -c fix-12-typo"))
        self.assertIn("`/rename shop-api - <task> (no PR)`", hint)

    def test_github_issue_branch(self):
        hint = self.hook(bash("git switch -c issue-17-dark-mode"))
        self.assertIn("- #17 <task> (no PR)", hint)

    def test_branch_start_quiet_when_name_already_follows_format(self):
        self.set_name("shop-api - ABC-1 login (PR #3 merged)")
        self.assertEqual(self.hook(bash("git checkout -b abc-2-next")), "")

    def test_quiet_when_name_already_has_status(self):
        self.set_name("shop-api - ABC-12 add login (draft PR #77)")
        self.assertEqual(
            self.hook(bash("gh pr create --draft --title 'ABC-12 x'", "https://github.com/o/r/pull/77\n")), ""
        )

    def test_current_name_is_quoted_and_kept(self):
        self.set_name("shop-api - ABC-12 add login (draft PR #77)")
        hint = self.hook(bash("gh pr merge 77"))
        self.assertIn('current name is "shop-api - ABC-12 add login (draft PR #77)"', hint)
        self.assertIn("keep them", hint)

    def test_mcp_tools(self):
        create = {
            "tool_name": "mcp__github__create_pull_request",
            "tool_input": {"title": "ABC-9 x", "head": "abc-9", "draft": True},
            "tool_response": [{"type": "text", "text": json.dumps({"number": 9, "html_url": "x"})}],
        }
        self.assertIn("ABC-9 <task> (draft PR #9)", self.hook(create))
        merge = {"tool_name": "mcp__github__merge_pull_request", "tool_input": {"pullNumber": 9}, "tool_response": []}
        self.assertIn("(PR #9 merged)", self.hook(merge))
        close = {
            "tool_name": "mcp__github__update_pull_request",
            "tool_input": {"pullNumber": 9, "state": "closed"},
            "tool_response": [],
        }
        self.assertIn("(PR #9 closed)", self.hook(close))
        error = dict(merge, tool_response={"isError": True})
        self.assertEqual(self.hook(error), "")

    def test_unrelated_commands_and_help_are_quiet(self):
        self.assertEqual(self.hook(bash("ls -la && git status")), "")
        self.assertEqual(self.hook(bash("gh pr create --help")), "")
        self.assertEqual(self.hook(bash("gh pr view 3")), "")
        self.assertEqual(self.hook(bash("echo 'gh pr merge 3'")), "")

    def test_off_switch(self):
        env = dict(self.env, TKRISZTIAN95_RENAME_SUGGEST="0")
        self.assertEqual(self.hook(bash("gh pr merge 3"), env=env), "")

    def test_bad_payload_is_a_non_blocking_error(self):
        proc = self.run_script("hook", stdin="not json")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("rename-suggest hook:", proc.stderr)
        self.assertIn("hint is OFF for this call", proc.stderr)


class SuggestApplyTest(Base):
    def suggest(self, *args):
        proc = self.run_script("suggest", "--cwd", self.repo, *args)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_suggest_builds_the_format(self):
        self.git("checkout", "-q", "-b", "feat/abc-123-login")
        out = self.suggest("--task", "feat(auth): ABC-123 fix login redirect", "--status", "draft PR #42")
        self.assertEqual(out["name"], "shop-api - ABC-123 fix login redirect (draft PR #42)")
        self.assertEqual(out["rename"], "/rename " + out["name"])
        self.assertIsNone(out["current"])
        self.assertFalse(out["up_to_date"])

    def test_suggest_without_ticket(self):
        out = self.suggest("--task", "  zsh   startup cleanup  ", "--status", "no PR")
        self.assertEqual(out["name"], "shop-api - zsh startup cleanup (no PR)")

    def test_suggest_project_is_main_checkout_from_worktree(self):
        wt = os.path.join(self.tmp.name, "wt-abc-5")
        self.git("worktree", "add", "-q", wt, "-b", "abc-5-thing")
        proc = self.run_script("suggest", "--cwd", wt, "--task", "thing", "--status", "no PR")
        self.assertEqual(json.loads(proc.stdout)["name"], "shop-api - ABC-5 thing (no PR)")

    def test_task_is_capped_and_status_stripped(self):
        out = self.suggest("--task", "one two three four five six seven (PR #3 merged)", "--status", "no PR")
        self.assertEqual(out["task"], "one two three four five six")

    def test_up_to_date_when_name_matches(self):
        self.set_name("shop-api - zsh cleanup (no PR)")
        out = self.suggest("--task", "zsh cleanup", "--status", "no PR")
        self.assertTrue(out["up_to_date"])

    def test_apply_appends_custom_title_record(self):
        proc = self.run_script("apply", "--cwd", self.repo, "--task", "zsh cleanup", "--status", "PR #9 merged")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(out["applied_to"], self.transcript)
        with open(self.transcript, encoding="utf-8") as fh:
            last = json.loads(fh.read().splitlines()[-1])
        self.assertEqual(
            last, {"type": "custom-title", "customTitle": "shop-api - zsh cleanup (PR #9 merged)", "sessionId": SID}
        )
        self.assertTrue(out["up_to_date"])

    def test_apply_needs_task_and_session(self):
        proc = self.run_script("apply", "--cwd", self.repo, "--status", "no PR")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("--task", proc.stderr)
        env = dict(self.env)
        env.pop("CLAUDE_CODE_SESSION_ID")
        proc = self.run_script("apply", "--cwd", self.repo, "--task", "x", "--status", "no PR", env=env)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("no session id", proc.stderr)

    def test_apply_refuses_odd_session_id(self):
        proc = self.run_script("apply", "--cwd", self.repo, "--task", "x", "--status", "no PR", "--session", "../etc")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("no transcript found", proc.stderr)


if __name__ == "__main__":
    unittest.main()
