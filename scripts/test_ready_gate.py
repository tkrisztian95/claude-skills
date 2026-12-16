#!/usr/bin/env python3
"""Tests for ready-gate.py. Run: python3 -m unittest discover -s scripts -p 'test_*.py'

Each test puts a fake `gh` first on PATH. It answers `gh pr view` and
`gh pr checks` from a JSON spec the test writes, and logs every call, so a test
can assert that a non-gated command never reaches `gh`. A fake transcript holds
the user's latest message for the override. Exit codes: 0 = allow, 2 = block,
1 = fail open with a visible notice.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GATE = os.path.join(HERE, "ready-gate.py")
HOOKS_JSON = os.path.join(ROOT, "hooks", "hooks.json")
OFF_LINE = re.compile(r"^ready gate: .+, gate is OFF for this call$")

FAKE_GH = r"""#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_CALLS"], "a") as fh:
    fh.write(json.dumps(args) + "\n")
with open(os.environ["FAKE_SPEC"]) as fh:
    spec = json.load(fh)
def answer(key):
    a = spec.get(key)
    if a is None:
        sys.exit(3)
    if a.get("stderr"):
        sys.stderr.write(a["stderr"])
    if "stdout" in a:
        out = a["stdout"]
        print(out if isinstance(out, str) else json.dumps(out))
    sys.exit(a.get("exit", 0))
if args[:2] == ["pr", "view"]:
    fields = args[args.index("--json") + 1] if "--json" in args else ""
    if fields == "number,url":
        print(json.dumps({"number": 12, "url": "https://github.com/o/r/pull/12"}))
        sys.exit(0)
    answer("view")
elif args[:2] == ["pr", "checks"]:
    answer("checks")
else:
    sys.exit(3)
"""

CLEAN_BODY = "## Summary\nx\n\n## Test plan\n- [x] unit tests\n- [x] ran it from the branch\n"
GREEN = [
    {"name": "test", "state": "SUCCESS", "bucket": "pass", "link": "https://ci/1"},
    {"name": "docs", "state": "SKIPPED", "bucket": "skipping", "link": ""},
]


def human(text):
    return {
        "type": "user",
        "message": {"role": "user", "content": text},
        "origin": {"kind": "human"},
        "promptSource": "typed",
    }


def said(text):
    return {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}


def bash(command):
    return {"tool_name": "Bash", "tool_input": {"command": command}}


def mcp(name, **tool_input):
    return {"tool_name": name, "tool_input": tool_input}


class Env:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bin = os.path.join(self.tmp.name, "bin")
        os.makedirs(self.bin)
        gh = os.path.join(self.bin, "gh")
        with open(gh, "w") as fh:
            fh.write(FAKE_GH.replace("#!/usr/bin/env python3", "#!" + sys.executable, 1))
        os.chmod(gh, 0o755)
        self.calls = os.path.join(self.tmp.name, "calls.jsonl")
        self.spec = os.path.join(self.tmp.name, "spec.json")
        self.transcript = os.path.join(self.tmp.name, "t.jsonl")
        self.answer(body=CLEAN_BODY, checks=GREEN)
        self.talk(human("let's finish this"))

    def close(self):
        self.tmp.cleanup()

    def answer(self, body=None, checks=None, view=None, checks_raw=None):
        spec = {"view": view or {"stdout": {"body": body}}, "checks": checks_raw or {"stdout": checks, "exit": 0}}
        with open(self.spec, "w") as fh:
            json.dump(spec, fh)

    def talk(self, *entries):
        with open(self.transcript, "w") as fh:
            for e in entries:
                fh.write(json.dumps(e) + "\n")

    def gh_calls(self):
        if not os.path.exists(self.calls):
            return []
        with open(self.calls) as fh:
            return [json.loads(line) for line in fh]

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items() if k != "TKRISZTIAN95_READY_GATE"}
        env.update(PATH=self.bin + os.pathsep + env.get("PATH", ""), FAKE_CALLS=self.calls, FAKE_SPEC=self.spec)
        env.update(extra)
        return env


class GateTest(unittest.TestCase):
    def setUp(self):
        self.e = Env()

    def tearDown(self):
        self.e.close()

    def run_gate(self, payload, **env):
        payload = dict(payload, cwd=self.e.tmp.name, transcript_path=self.e.transcript, hook_event_name="PreToolUse")
        return subprocess.run(
            [sys.executable, GATE],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=self.e.env(**env),
            timeout=30,
        )

    def assertAllowed(self, proc):
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))

    def assertBlocked(self, proc, *needles):
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertTrue(proc.stderr.startswith("ready gate: blocked "), proc.stderr)
        for n in needles:
            self.assertIn(n, proc.stderr)

    def assertFailOpen(self, proc):
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertRegex(proc.stderr.splitlines()[0], OFF_LINE)

    # --- not gated ---------------------------------------------------------------

    def test_other_commands_never_call_gh(self):
        for command in (
            "ls -la",
            "gh pr view 12",
            "gh pr ready 12 --undo",
            "gh pr review 12 --comment -b x",
            "gh pr create --fill",
            "git push",
        ):
            with self.subTest(command=command):
                self.assertAllowed(self.run_gate(bash(command)))
        self.assertAllowed(
            self.run_gate(mcp("mcp__github__update_pull_request", owner="o", repo="r", pullNumber=12, title="x"))
        )
        self.assertEqual(self.e.gh_calls(), [])

    def test_env_zero_turns_it_off(self):
        self.e.answer(body="- [ ] run it from the branch", checks=GREEN)
        self.assertAllowed(self.run_gate(bash("gh pr ready 12 -R o/r"), TKRISZTIAN95_READY_GATE="0"))
        self.assertEqual(self.e.gh_calls(), [])

    # --- clean PR ----------------------------------------------------------------

    def test_clean_pr_allows(self):
        for command in (
            "gh pr ready 12 -R o/r",
            "gh pr ready",
            "gh pr review 12 --approve",
            "gh pr ready https://github.com/o/r/pull/12",
        ):
            with self.subTest(command=command):
                self.assertAllowed(self.run_gate(bash(command)))

    # --- test-plan checkboxes ------------------------------------------------------

    def test_unticked_pre_merge_item_blocks(self):
        self.e.answer(body="## Test plan\n- [x] unit tests\n- [ ] run it from the branch against stg\n", checks=GREEN)
        proc = self.run_gate(bash("gh pr ready 12 -R o/r"))
        self.assertBlocked(proc, "`gh pr ready` on o/r PR 12", "- [ ] run it from the branch against stg", "anyway")
        self.assertNotIn("unit tests", proc.stderr)

    def test_post_merge_and_tracked_items_pass(self):
        body = (
            "## Test plan\n- [x] unit tests\n- [ ] after deploy: watch the error dashboard\n"
            "- [ ] post-merge: check the cron run\n- [ ] verify in prod once it ships\n"
            "- [ ] load test (tracked in ABC-123)\n- [ ] smoke test, see #45\n"
            "- [ ] check the rollout, o/r#7\n- [ ] e2e https://github.com/o/r/issues/9\n"
            "\n## Post-merge checks\n- [ ] the nightly job is green\n"
        )
        self.e.answer(body=body, checks=GREEN)
        self.assertAllowed(self.run_gate(bash("gh pr ready 12 -R o/r")))

    def test_verify_after_trigger_marks_post_merge(self):
        body = "## Test plan\n- [x] unit tests\n- [ ] error rate stays low (verify after: merge + 3d)\n"
        self.e.answer(body=body, checks=GREEN)
        self.assertAllowed(self.run_gate(bash("gh pr ready 12 -R o/r")))

    def test_boxes_in_code_and_comments_are_ignored(self):
        body = (
            "## Test plan\n- [x] done\n```\n- [ ] example in a fence\n```\n<!-- template:\n- [ ] a template hint\n-->\n"
        )
        self.e.answer(body=body, checks=GREEN)
        self.assertAllowed(self.run_gate(bash("gh pr ready 12 -R o/r")))

    def test_heading_after_post_merge_section_counts_again(self):
        body = "## Post-merge\n- [ ] watch logs\n## Before merge\n- [ ] run from the branch\n"
        self.e.answer(body=body, checks=GREEN)
        proc = self.run_gate(bash("gh pr ready 12 -R o/r"))
        self.assertBlocked(proc, "run from the branch")
        self.assertNotIn("watch logs", proc.stderr)

    # --- CI --------------------------------------------------------------------------

    def test_failing_and_pending_checks_block(self):
        checks = GREEN + [
            {"name": "lint", "state": "FAILURE", "bucket": "fail", "link": "x"},
            {"name": "e2e", "state": "IN_PROGRESS", "bucket": "pending", "link": "y"},
            {"name": "deploy-preview", "state": "CANCELLED", "bucket": "cancel", "link": "z"},
        ]
        self.e.answer(body=CLEAN_BODY, checks_raw={"stdout": checks, "exit": 8})
        proc = self.run_gate(bash("gh pr ready 12 -R o/r"))
        self.assertBlocked(proc, "CI failing: lint, deploy-preview", "CI pending: e2e")
        self.assertNotIn("Unticked", proc.stderr)

    def test_no_checks_reported_is_not_a_failure(self):
        self.e.answer(body=CLEAN_BODY, checks_raw={"stderr": "no checks reported on the 'feat/x' branch\n", "exit": 1})
        self.assertAllowed(self.run_gate(bash("gh pr ready 12 -R o/r")))

    # --- the user's override -----------------------------------------------------------

    def blocked_setup(self):
        self.e.answer(
            body="- [ ] run it from the branch",
            checks_raw={"stdout": [{"name": "ci", "state": "PENDING", "bucket": "pending"}], "exit": 8},
        )

    def test_explicit_override_allows(self):
        self.blocked_setup()
        for command, reply in (
            ("gh pr ready 12 -R o/r", "mark it ready anyway"),
            ("gh pr ready 12 -R o/r", "CI is slow, mark ready regardless"),
            ("gh pr review 12 --approve", "approve anyway"),
            ("gh pr review 12 --approve", "ignore the pending check and approve it"),
        ):
            with self.subTest(reply=reply):
                self.e.talk(said("Done."), human(reply))
                self.assertAllowed(self.run_gate(bash(command)))

    def test_plain_consent_is_not_an_override(self):
        self.blocked_setup()
        for reply in (
            "mark it ready",
            "approve it anyway",
            "can you mark it ready anyway?",
            "don't mark it ready anyway",
            "ok",
        ):
            with self.subTest(reply=reply):
                self.e.talk(said("Done."), human(reply))
                self.assertBlocked(
                    self.run_gate(bash("gh pr ready 12 -R o/r")), "run it from the branch", "CI pending: ci"
                )

    def test_yes_to_an_anyway_question_allows(self):
        self.blocked_setup()
        self.e.talk(said("CI is pending and 1 test-plan item is unticked. Mark PR 12 ready anyway?"), human("yes"))
        self.assertAllowed(self.run_gate(bash("gh pr ready 12 -R o/r")))
        self.e.talk(said("CI is pending. Mark PR 12 ready?"), human("yes"))
        self.assertBlocked(self.run_gate(bash("gh pr ready 12 -R o/r")))
        self.e.talk(said("CI is pending. Mark PR 12 ready anyway?"), human("no, wait"))
        self.assertBlocked(self.run_gate(bash("gh pr ready 12 -R o/r")))

    def test_yes_to_an_anyway_question_with_a_colon_in_a_quoted_title_allows(self):
        # The colon in "feat(x): y" must not split the question away from its verb.
        self.blocked_setup()
        self.e.talk(said('CI is pending. Mark PR 12 ready anyway, "feat(gate): watch the PR"?'), human("yes"))
        self.assertAllowed(self.run_gate(bash("gh pr ready 12 -R o/r")))

    # --- MCP ------------------------------------------------------------------------------

    def test_mcp_ready_and_approve_are_gated(self):
        self.blocked_setup()
        for payload in (
            mcp("mcp__github__update_pull_request", owner="o", repo="r", pullNumber=12, draft=False),
            mcp(
                "mcp__github__pull_request_review_write",
                owner="o",
                repo="r",
                pullNumber=12,
                method="create",
                event="APPROVE",
            ),
        ):
            with self.subTest(tool=payload["tool_name"]):
                self.assertBlocked(self.run_gate(payload), "on o/r PR 12")

    # --- fail open -------------------------------------------------------------------------

    def test_gh_failure_fails_open_with_a_notice(self):
        self.e.answer(
            view={"stderr": "error connecting to api.github.com\n", "exit": 1},
            checks_raw={"stderr": "error connecting to api.github.com\n", "exit": 1},
        )
        proc = self.run_gate(bash("gh pr ready 12 -R o/r"))
        self.assertFailOpen(proc)
        self.assertIn("error connecting", proc.stderr)

    def test_one_check_failing_still_runs_the_other(self):
        self.e.answer(body="- [ ] run it from the branch", checks_raw={"stderr": "unknown flag: --json\n", "exit": 1})
        proc = self.run_gate(bash("gh pr ready 12 -R o/r"))
        self.assertBlocked(proc, "run it from the branch", "Not checked: CI status")

    def test_bad_input_fails_open(self):
        proc = subprocess.run(
            [sys.executable, GATE], input="not json", capture_output=True, text=True, env=self.e.env(), timeout=30
        )
        self.assertFailOpen(proc)

    def test_missing_gh_fails_open(self):
        proc = self.run_gate(bash("gh pr ready 12 -R o/r"), PATH="/nonexistent")
        self.assertFailOpen(proc)


class HookWiringTest(unittest.TestCase):
    """Runs the exact ready-gate commands in hooks/hooks.json through sh, as Claude Code does."""

    def setUp(self):
        with open(HOOKS_JSON, encoding="utf-8") as fh:
            config = json.load(fh)
        self.groups = [
            g for g in config["hooks"]["PreToolUse"] if any("ready-gate.py" in h["command"] for h in g["hooks"])
        ]
        self.e = Env()
        self.e.answer(body="- [ ] run it from the branch", checks=GREEN)

    def tearDown(self):
        self.e.close()

    def run_hook(self, command, payload, root=ROOT, **env):
        command = command.replace("${CLAUDE_PLUGIN_ROOT}", root)
        payload = dict(payload, cwd=self.e.tmp.name, transcript_path=self.e.transcript, hook_event_name="PreToolUse")
        return subprocess.run(
            ["sh", "-c", command],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=self.e.env(CLAUDE_PLUGIN_ROOT=root, **env),
            timeout=60,
        )

    def hooks(self):
        for group in self.groups:
            for hook in group["hooks"]:
                payload = (
                    bash("gh pr ready 12 -R o/r")
                    if group["matcher"] == "Bash"
                    else mcp("mcp__github__update_pull_request", owner="o", repo="r", pullNumber=12, draft=False)
                )
                yield group["matcher"], hook, payload

    def test_matchers(self):
        self.assertEqual(len(self.groups), 2)
        matchers = {g["matcher"] for g in self.groups}
        self.assertIn("Bash", matchers)
        (mcp_matcher,) = matchers - {"Bash"}
        for name in (
            "mcp__github__update_pull_request",
            "mcp__github__pull_request_review_write",
            "mcp__x__create_pull_request_review",
            "mcp__x__submit_pending_pull_request_review",
        ):
            self.assertRegex(name, mcp_matcher)
        for name in ("mcp__github__get_pull_request", "mcp__linear__save_issue"):
            self.assertNotRegex(name, mcp_matcher)

    def test_timeout_at_most_15s(self):
        for _, hook, _ in self.hooks():
            self.assertLessEqual(hook["timeout"], 15)

    def test_hook_commands_block_and_allow(self):
        for matcher, hook, payload in self.hooks():
            with self.subTest(matcher=matcher):
                proc = self.run_hook(hook["command"], payload)
                self.assertEqual(proc.returncode, 2, proc.stderr)
                self.assertIn("run it from the branch", proc.stderr)
                self.assertEqual(self.run_hook(hook["command"], payload, TKRISZTIAN95_READY_GATE="0").returncode, 0)

    def test_non_gh_command_exits_before_python(self):
        missing = os.path.join(self.e.tmp.name, "no-such-plugin")
        for matcher, hook, _ in self.hooks():
            with self.subTest(matcher=matcher):
                proc = self.run_hook(hook["command"], bash("ls -la && make test"), missing)
                self.assertEqual((proc.returncode, proc.stderr), (0, ""))

    def test_missing_script_fails_open_and_says_so(self):
        missing = os.path.join(self.e.tmp.name, "no-such-plugin")
        for matcher, hook, payload in self.hooks():
            with self.subTest(matcher=matcher):
                proc = self.run_hook(hook["command"], payload, missing)
                self.assertEqual(proc.returncode, 1)
                self.assertTrue(proc.stderr.startswith("ready gate: script not found at "), proc.stderr)
                self.assertRegex(proc.stderr.splitlines()[0], OFF_LINE)


if __name__ == "__main__":
    unittest.main()
