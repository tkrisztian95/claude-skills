#!/usr/bin/env python3
"""Tests for ticket-start.py. Run: python3 -m unittest discover -s scripts -p 'test_*.py'

Each test feeds PostToolUse payloads for one session to the hook, with its state
in a temp dir, and checks the additionalContext hint it prints (or that it
prints nothing). The consent-gate class feeds PreToolUse payloads to
consent-gate.py with the same state dir, to check that only the nudged start
move passes without a named verb.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
HOOK = os.path.join(HERE, "ticket-start.py")
GATE = os.path.join(HERE, "consent-gate.py")
HOOKS_JSON = os.path.join(ROOT, "hooks", "hooks.json")
SID = "sess-1"


def mcp_text(obj):
    return [{"type": "text", "text": json.dumps(obj)}]


def linear_create(key="ABC-12", state="Backlog", **extra):
    tin = {"team": "Eng", "title": "Fix the thing", **extra}
    return {
        "tool_name": "mcp__linear__save_issue",
        "tool_input": tin,
        "tool_response": mcp_text(
            {
                "id": key,
                "uuid": "u-1",
                "title": "Fix the thing",
                "status": state,
                "description": "Found while working on XYZ-9.",
                "url": f"https://linear.app/acme/issue/{key}/fix-the-thing",
            }
        ),
    }


def bash(command, stdout=""):
    return {
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "tool_response": {"stdout": stdout, "stderr": "", "interrupted": False},
    }


class HookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = dict(os.environ, TICKET_START_DIR=self.tmp.name)
        self.env.pop("TKRISZTIAN95_TICKET_START", None)

    def tearDown(self):
        self.tmp.cleanup()

    def run_hook(self, payload, sid=SID, env=None):
        payload = dict(payload, session_id=sid, cwd=self.tmp.name, hook_event_name="PostToolUse")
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
        out = json.loads(proc.stdout)
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "PostToolUse")
        return out["hookSpecificOutput"]["additionalContext"]

    def state(self, sid=SID):
        with open(os.path.join(self.tmp.name, sid + ".json"), encoding="utf-8") as fh:
            return json.load(fh)["tickets"]

    # --- the ENG-370 pattern: create in Backlog, then work on it -------------------

    def test_branch_after_create_nudges_once(self):
        self.assertEqual(self.run_hook(linear_create()), "")
        hint = self.run_hook(bash("git checkout -b fix/abc-12-the-thing"))
        self.assertIn("[ticket-start] Work on ABC-12 just started (branch)", hint)
        self.assertIn("“Backlog”", hint)
        self.assertIn("Do not ask first", hint)
        self.assertIn("Read its current state first", hint)
        self.assertEqual(self.run_hook(bash('git commit -m "ABC-12 fix"')), "")
        self.assertEqual(self.run_hook(bash("gh pr create --title 'ABC-12 fix'")), "")

    def test_repeated_create_does_not_reset_the_ticket(self):
        self.run_hook(linear_create())
        self.assertIn("ABC-12", self.run_hook(bash("git checkout -b abc-12")))
        self.run_hook(linear_create())
        self.assertEqual(self.run_hook(bash('git commit -m "ABC-12 more"')), "")

    def test_each_work_event_kind_names_the_key(self):
        cases = [
            (bash("git switch -c abc-12-x"), "branch"),
            (bash("git -C /repo worktree add ../wt-abc-12 -b feat/abc-12"), "worktree"),
            (bash('git add -A && git commit -m "fix(x): ABC-12 thing"'), "commit"),
            (bash('gh pr create --draft --title "ABC-12: thing" --body-file /tmp/b.md'), "PR"),
            ({"tool_name": "EnterWorktree", "tool_input": {"name": "abc-12-thing"}}, "worktree"),
            ({"tool_name": "mcp__github__create_pull_request", "tool_input": {"title": "ABC-12 thing"}}, "PR"),
        ]
        for i, (payload, label) in enumerate(cases):
            with self.subTest(label=label, i=i):
                sid = f"s{i}"
                self.run_hook(linear_create(), sid=sid)
                self.assertIn(f"Work on ABC-12 just started ({label})", self.run_hook(payload, sid=sid))

    def test_create_without_state_counts_as_not_started(self):
        payload = linear_create()
        payload["tool_response"] = mcp_text({"id": "ABC-12", "title": "x"})
        self.run_hook(payload)
        self.assertIn("its default (not started) state", self.run_hook(bash("git checkout -b abc-12")))

    # --- no nudge ------------------------------------------------------------------

    def test_created_started_is_not_nudged(self):
        self.run_hook(linear_create(state="In Progress"))
        self.assertEqual(self.run_hook(bash("git checkout -b abc-12")), "")

    def test_moved_after_create_is_not_nudged(self):
        self.run_hook(linear_create())
        self.run_hook(
            {
                "tool_name": "mcp__linear__save_issue",
                "tool_input": {"id": "ABC-12", "state": "In Progress"},
                "tool_response": mcp_text({"id": "ABC-12", "status": "In Progress"}),
            }
        )
        self.assertEqual(self.run_hook(bash("git checkout -b abc-12")), "")
        self.assertTrue(self.state()["ABC-12"]["moved"])

    def test_edit_without_state_is_not_a_move(self):
        self.run_hook(linear_create())
        self.run_hook({"tool_name": "mcp__linear__save_issue", "tool_input": {"id": "ABC-12", "description": "x"}})
        self.assertIn("ABC-12", self.run_hook(bash("git checkout -b abc-12")))

    def test_moved_back_to_backlog_is_still_pending(self):
        self.run_hook(linear_create(state="In Progress"))
        self.run_hook({"tool_name": "mcp__linear__save_issue", "tool_input": {"id": "ABC-12", "state": "Backlog"}})
        self.assertIn("ABC-12", self.run_hook(bash("git checkout -b abc-12")))

    def test_cli_transition_is_a_move(self):
        self.run_hook(
            bash(
                "acli jira workitem create --project PROJ --type Task --summary x --json",
                stdout='{"key": "PROJ-7", "fields": {"status": {"name": "To Do"}}}',
            )
        )
        self.run_hook(bash('acli jira workitem transition --key "PROJ-7" --status "In Progress" --yes'))
        self.assertEqual(self.run_hook(bash("git checkout -b proj-7")), "")

    def test_no_session_state_and_no_create_writes_nothing(self):
        self.assertEqual(self.run_hook(bash("git checkout -b abc-12")), "")
        self.assertEqual(os.listdir(self.tmp.name), [])

    def test_sessions_are_separate(self):
        self.run_hook(linear_create(), sid="a")
        self.assertEqual(self.run_hook(bash("git checkout -b abc-12"), sid="b"), "")

    def test_words_in_quotes_or_heredocs_are_not_work(self):
        self.run_hook(linear_create())
        self.assertEqual(self.run_hook(bash('echo "git checkout -b abc-12"')), "")
        self.assertEqual(self.run_hook(bash("cat > notes.md <<'EOF'\ngit commit -m ABC-12\nEOF")), "")
        self.assertEqual(self.run_hook(bash("git checkout -b abc-12 --help")), "")

    def test_reads_and_comments_are_not_creates(self):
        for name in ("mcp__linear__get_issue", "mcp__linear__list_issues", "mcp__linear__save_comment"):
            with self.subTest(name=name):
                self.run_hook({"tool_name": name, "tool_input": {}, "tool_response": mcp_text({"id": "ABC-12"})})
        self.assertEqual(self.run_hook(bash("git checkout -b abc-12")), "")

    def test_opt_out(self):
        env = dict(self.env, TKRISZTIAN95_TICKET_START="0")
        self.run_hook(linear_create(), env=env)
        self.assertEqual(self.run_hook(bash("git checkout -b abc-12"), env=env), "")
        self.assertEqual(os.listdir(self.tmp.name), [])

    # --- which ticket ---------------------------------------------------------------

    def test_one_pending_ticket_unnamed_work_gets_a_conditional_hint(self):
        self.run_hook(linear_create())
        hint = self.run_hook(bash('git commit -m "fix the thing"'))
        self.assertIn("If this work is for ABC-12", hint)
        self.assertIn("ignore this", hint)

    def test_several_pending_tickets_unnamed_work_is_ambiguous(self):
        self.run_hook(linear_create("ABC-12"))
        self.run_hook(linear_create("ABC-13"))
        self.assertEqual(self.run_hook(bash('git commit -m "fix the thing"')), "")
        hint = self.run_hook(bash("git checkout -b feat/abc-13-x"))
        self.assertIn("ABC-13", hint)
        self.assertNotIn("ABC-12", hint)

    def test_work_for_another_ticket_is_not_this_one(self):
        self.run_hook(linear_create())
        self.assertEqual(self.run_hook(bash("git checkout -b feat/xyz-9-other")), "")

    def test_key_match_is_exact(self):
        self.run_hook(linear_create("ABC-1"))
        self.assertEqual(self.run_hook(bash("git checkout -b abc-12-x")), "")

    # --- trackers -------------------------------------------------------------------

    def test_jira_mcp_create(self):
        self.run_hook(
            {
                "tool_name": "mcp__atlassian__createJiraIssue",
                "tool_input": {"cloudId": "c", "projectKey": "PROJ", "summary": "x"},
                "tool_response": mcp_text({"key": "PROJ-41", "self": "https://x/rest/api/3/issue/1"}),
            }
        )
        self.assertIn("PROJ-41", self.run_hook(bash("git checkout -b PROJ-41-x")))

    def test_jira_cli_create_reads_the_browse_url(self):
        self.run_hook(
            bash(
                "acli jira workitem create --project PROJ --summary 'x' --description 'see ABC-1'",
                stdout="✓ Work item PROJ-8 created: https://acme.atlassian.net/browse/PROJ-8",
            )
        )
        self.assertIn("PROJ-8", self.run_hook(bash("git checkout -b proj-8")))

    def test_github_issue_cli_create(self):
        self.run_hook(bash("gh issue create --title x --body y", stdout="https://github.com/o/r/issues/12\n"))
        hint = self.run_hook(bash("git checkout -b 12-fix-thing"))
        self.assertIn("o/r#12", hint)
        self.assertIn("assign it to the user", hint)

    def test_github_mcp_issue_create(self):
        self.run_hook(
            {
                "tool_name": "mcp__github__create_issue",
                "tool_input": {"owner": "o", "repo": "r", "title": "x"},
                "tool_response": mcp_text(
                    {"number": 5, "state": "open", "html_url": "https://github.com/o/r/issues/5"}
                ),
            }
        )
        self.assertIn("o/r#5", self.run_hook(bash('git commit -m "Fix crash (#5)"')))

    def test_failed_create_tracks_nothing(self):
        self.run_hook(
            {
                "tool_name": "mcp__linear__save_issue",
                "tool_input": {"title": "x"},
                "tool_response": mcp_text({"error": "team not found"}),
            }
        )
        self.assertEqual(self.run_hook(bash("git checkout -b abc-12")), "")


class HooksJsonTest(unittest.TestCase):
    def test_wired_for_bash_mcp_and_worktrees(self):
        with open(HOOKS_JSON, encoding="utf-8") as fh:
            hooks = json.load(fh)["hooks"]["PostToolUse"]
        entries = [h for h in hooks if any("ticket-start.py" in x["command"] for x in h["hooks"])]
        matchers = {h["matcher"] for h in entries}
        self.assertIn("Bash", matchers)
        self.assertIn("EnterWorktree", matchers)
        import re

        mcp = [m for m in matchers if m.startswith("mcp__")]
        self.assertEqual(len(mcp), 1)
        for tool in (
            "mcp__linear__save_issue",
            "mcp__atlassian__createJiraIssue",
            "mcp__github__create_issue",
            "mcp__github__create_pull_request",
            "mcp__atlassian__transitionJiraIssue",
        ):
            with self.subTest(tool=tool):
                self.assertTrue(re.fullmatch(mcp[0], tool), tool)
        self.assertFalse(re.fullmatch(mcp[0], "mcp__slack__send_message"))


class ConsentGateTest(unittest.TestCase):
    """With TKRISZTIAN95_CONSENT_GATE=1, only the nudged start move passes on a bare "ok"."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.transcript = os.path.join(self.tmp.name, "t.jsonl")
        with open(self.transcript, "w", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {
                        "type": "user",
                        "message": {"role": "user", "content": "ok, go on"},
                        "origin": {"kind": "human"},
                        "promptSource": "typed",
                    }
                )
                + "\n"
            )
        self.env = dict(os.environ, TICKET_START_DIR=self.tmp.name, TKRISZTIAN95_CONSENT_GATE="1")
        self.env.pop("TKRISZTIAN95_TICKET_START", None)

    def tearDown(self):
        self.tmp.cleanup()

    def post(self, payload):
        payload = dict(payload, session_id=SID, hook_event_name="PostToolUse")
        return subprocess.run(
            [sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True, env=self.env, timeout=30
        )

    def gate(self, payload, env=None):
        payload = dict(
            payload, session_id=SID, transcript_path=self.transcript, cwd=self.tmp.name, hook_event_name="PreToolUse"
        )
        return subprocess.run(
            [sys.executable, GATE],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=env or self.env,
            timeout=30,
        ).returncode

    def nudge(self):
        self.post(linear_create())
        self.assertIn(
            "ABC-12",
            json.loads(self.post(bash("git checkout -b abc-12")).stdout)["hookSpecificOutput"]["additionalContext"],
        )

    def save(self, **tin):
        return {"tool_name": "mcp__linear__save_issue", "tool_input": tin}

    def test_nudged_start_move_passes(self):
        self.nudge()
        self.assertEqual(self.gate(self.save(id="ABC-12", state="In Progress")), 0)
        self.assertEqual(self.gate(self.save(id="ABC-12", state="In Progress", assignee="me")), 0)

    def test_without_a_nudge_it_is_blocked(self):
        self.post(linear_create())  # created, but no work yet
        self.assertEqual(self.gate(self.save(id="ABC-12", state="In Progress")), 2)

    def test_other_writes_stay_blocked(self):
        self.nudge()
        for payload in (
            self.save(id="ABC-12", state="Done"),
            self.save(id="ABC-12", state="Canceled"),
            self.save(id="ABC-12", state="In Progress", title="new title"),
            self.save(id="ABC-99", state="In Progress"),
            {"tool_name": "mcp__linear__save_comment", "tool_input": {"issueId": "ABC-12", "body": "x"}},
            {"tool_name": "mcp__linear__delete_issue", "tool_input": {"id": "ABC-12"}},
            bash('acli jira workitem transition --key ABC-12 --status "Done" --yes'),
            bash('acli jira workitem transition --key ABC-12 --status "In Progress" --yes && gh pr merge 3'),
        ):
            with self.subTest(payload=payload):
                self.assertEqual(self.gate(payload), 2)

    def test_cli_start_move_passes(self):
        self.nudge()
        self.assertEqual(
            self.gate(bash('acli jira workitem transition --key "ABC-12" --status "In Progress" --yes')), 0
        )

    def test_after_the_move_the_pass_is_used_up(self):
        self.nudge()
        self.post(self.save(id="ABC-12", state="In Progress"))
        self.assertEqual(self.gate(self.save(id="ABC-12", state="In Progress")), 2)

    def test_opt_out_removes_the_pass(self):
        self.nudge()
        env = dict(self.env, TKRISZTIAN95_TICKET_START="0")
        self.assertEqual(self.gate(self.save(id="ABC-12", state="In Progress"), env=env), 2)


if __name__ == "__main__":
    unittest.main()
