#!/usr/bin/env python3
"""Tests for pr-quiz-gate.py. Run: python3 -m unittest discover -s scripts -p 'test_*.py'

Each test builds a temp plugin root holding a copy of the gate (and the
consent-gate.py parser it imports, and the py.sh interpreter picker the hook
commands run it through), a fake `gh` on PATH and a fake
pr_quiz.py resolver that prints a canned `status` / `mode` answer. Both fakes
record their calls, so a test can assert that a non-gated command never reaches
`gh`. Exit codes: 0 = allow, 2 = block, 1 = fail open with a visible notice.

The end-to-end class runs the real resolver
(skills/productivity/pr-quiz/scripts/pr_quiz.py, or $PR_QUIZ_RESOLVER_UNDER_TEST)
against the fake `gh` and a real quiz log; it is skipped when the resolver is
not in the tree yet.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GATE = os.path.join(HERE, "pr-quiz-gate.py")
PARSER = os.path.join(HERE, "consent-gate.py")
PY_SH = os.path.join(HERE, "py.sh")
HOOKS_JSON = os.path.join(ROOT, "hooks", "hooks.json")
RESOLVER_REL = os.path.join("skills", "productivity", "pr-quiz", "scripts", "pr_quiz.py")
REAL_RESOLVER = os.environ.get("PR_QUIZ_RESOLVER_UNDER_TEST") or os.path.join(ROOT, RESOLVER_REL)
HEAD = "a" * 40
OLD_HEAD = "b" * 40
OFF_LINE = re.compile(r"^pr-quiz gate: .+, gate is OFF for this call$")

FAKE_GH = r"""#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_CALLS"], "a") as fh:
    fh.write(json.dumps({"prog": "gh", "argv": args, "cwd": os.getcwd()}) + "\n")
mode = os.environ.get("FAKE_GH", "ok")
if mode == "fail":
    sys.stderr.write("error connecting to api.github.com\n")
    sys.exit(1)
if mode == "badjson":
    print("<html>not json</html>")
    sys.exit(0)
if args[:2] == ["pr", "view"]:
    fields = args[args.index("--json") + 1] if "--json" in args else ""
    if fields == "number,url":
        print(json.dumps({"number": 12, "url": "https://github.com/o/r/pull/12"}))
    else:
        print(json.dumps({"additions": 600, "deletions": 12, "changedFiles": 2,
                          "files": [{"path": "src/auth/login.py"}, {"path": "README.md"}],
                          "labels": [], "baseRefName": "main", "headRefOid": os.environ["FAKE_HEAD"]}))
elif args[:2] == ["repo", "view"]:
    print("o/r")
elif args[:2] == ["api", "graphql"]:
    print(json.dumps({"data": {"node": {"number": 12, "repository": {"nameWithOwner": "o/r"}}}}))
else:
    sys.exit(3)
"""

FAKE_RESOLVER = r"""#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FAKE_CALLS"], "a") as fh:
    fh.write(json.dumps({"prog": "pr_quiz.py", "argv": sys.argv[1:], "cwd": os.getcwd()}) + "\n")
with open(os.environ["FAKE_QUIZ"]) as fh:
    spec = json.load(fh)
answer = spec.get(sys.argv[1])
if isinstance(answer, str):
    print(answer)
else:
    print(json.dumps(answer))
sys.exit(spec.get("exit", 0))
"""

MODE_612 = {
    "mode": "hard",
    "base_mode": "soft",
    "matched_rules": [
        {"index": 1, "when": {"min_changed_lines": 400}, "mode": "hard"},
        {"index": 2, "when": {"paths": ["**/auth/**"]}, "mode": "hard"},
    ],
    "pr": {
        "additions": 600,
        "deletions": 12,
        "changed_lines": 612,
        "changed_files": 2,
        "files": ["src/auth/login.py", "README.md"],
        "labels": [],
        "base": "main",
        "head_sha": HEAD,
    },
}


def status(mode, satisfied, via=None, reason=None, passed=None, note=""):
    return {
        "mode": mode,
        "passed": bool(passed if passed is not None else via == "pass"),
        "pass": None,
        "head_sha": HEAD,
        "satisfied": satisfied,
        "via": via,
        "reason": reason,
        "note": note,
    }


NO_ENTRY = status("hard", False, note="no pass for this head SHA")
OLD_SHA = status("hard", False, note="the last pass was for an older head SHA; a new push needs a new quiz")
VALID_PASS = status("hard", True, via="pass")
SKIP_WITH_REASON = status("hard", True, via="skip", reason="pairing with the author right now, reviewed live")
SKIP_NO_REASON_FLAG_TRUE = status("hard", True, via="skip", reason=None)


def bash(command):
    return {"tool_name": "Bash", "tool_input": {"command": command}}


def mcp(name, **tool_input):
    return {"tool_name": name, "tool_input": tool_input}


GRAPHQL_READY = (
    "gh api graphql -f query='mutation { markPullRequestReadyForReview(input: "
    '{pullRequestId: "PR_kwDOabc"}) { pullRequest { isDraft } } }\''
)
GATED_BASH = [
    "gh pr ready 12 -R o/r",
    "gh pr ready https://github.com/o/r/pull/12",
    "gh pr ready",
    "gh pr ready 12",
    "gh pr ready feat/x",
    "gh pr review 12 --approve",
    "gh pr review -a -b 'lgtm'",
    "gh pr review https://github.com/o/r/pull/12 --approve --body ok",
    "cd sub && gh pr ready 12",
    "git push -u origin HEAD && gh pr ready",
    "bash -lc 'gh pr ready 12'",
    GRAPHQL_READY,
    "gh api graphql -f query='mutation($id: ID!) { markPullRequestReadyForReview(input: {pullRequestId: $id}) "
    "{ clientMutationId } }' -f id=PR_kwDOabc",
    'gh api graphql -f query=\'mutation { addPullRequestReview(input: {pullRequestId: "PR_kwDOabc", '
    "event: APPROVE}) { pullRequestReview { id } } }'",
    "gh api graphql -F query=@q.graphql -f pullRequestId=PR_kwDOabc -f event=APPROVE",
    "gh api repos/o/r/pulls/12/reviews -f event=APPROVE",
    "gh api -X POST repos/o/r/pulls/12/reviews/99/events -f event=APPROVE",
    "gh api 'repos/{owner}/{repo}/pulls/12/reviews' -f event=APPROVE",
    'gh api repos/o/r/pulls/12/reviews --input - <<\'EOF\'\n{"event": "APPROVE", "body": "ok"}\nEOF',
]
GATED_MCP = [
    mcp("mcp__github__pull_request_review_write", method="create", event="APPROVE", owner="o", repo="r", pullNumber=12),
    mcp(
        "mcp__plugin_github_github__pull_request_review_write",
        method="submit_pending",
        event="approve",
        owner="o",
        repo="r",
        pullNumber=12,
    ),
    mcp("mcp__github__create_and_submit_pull_request_review", event="APPROVE", owner="o", repo="r", pullNumber=12),
    mcp("mcp__github__submit_pending_pull_request_review", event="APPROVE", owner="o", repo="r", pullNumber=12),
    mcp("mcp__github__update_pull_request", draft=False, owner="o", repo="r", pullNumber=12),
]
NOT_GATED_BASH = [
    "ls -la",
    "gh pr view 12",
    "gh pr ready 12 --undo",
    "gh pr review 12 --comment -b 'nit'",
    "gh pr review 12 --request-changes -b 'fix it'",
    "gh pr merge 12",
    "gh pr create --draft --fill",
    "gh api repos/o/r/pulls/12/reviews",
    "gh api -X GET repos/o/r/pulls/12/reviews -f per_page=100",
    "gh api repos/o/r/pulls/12/reviews -f event=COMMENT -f body=x",
    "gh api graphql -f query='query { viewer { login } }'",
    "git commit -m 'docs: explain gh pr ready and --approve'",
    "echo gh pr ready 12",
]
NOT_GATED_MCP = [
    mcp("mcp__github__update_pull_request", title="x", owner="o", repo="r", pullNumber=12),
    mcp("mcp__github__update_pull_request", draft=True, owner="o", repo="r", pullNumber=12),
    mcp("mcp__github__pull_request_review_write", method="create", event="COMMENT", owner="o", repo="r", pullNumber=12),
    mcp(
        "mcp__github__pull_request_review_write",
        method="resolve_thread",
        threadId="PRRT_x",
        owner="o",
        repo="r",
        pullNumber=12,
    ),
    mcp("mcp__github__pull_request_read", method="get", owner="o", repo="r", pullNumber=12),
    {"tool_name": "Write", "tool_input": {"file_path": "/tmp/x", "content": "gh pr ready"}},
]


class Env:
    """A temp plugin root, home, repo and fakes."""

    def __init__(self, real_resolver=None):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.plugin = os.path.join(t, "plugin")
        os.makedirs(os.path.join(self.plugin, "scripts"))
        shutil.copy(GATE, os.path.join(self.plugin, "scripts", "pr-quiz-gate.py"))
        shutil.copy(PARSER, os.path.join(self.plugin, "scripts", "consent-gate.py"))
        shutil.copy(PY_SH, os.path.join(self.plugin, "scripts", "py.sh"))
        self.resolver = os.path.join(self.plugin, RESOLVER_REL)
        os.makedirs(os.path.dirname(self.resolver))
        if real_resolver:
            shutil.copy(real_resolver, self.resolver)
        else:
            self._write(self.resolver, FAKE_RESOLVER)
        self.bin = os.path.join(t, "bin")
        self._write(os.path.join(self.bin, "gh"), FAKE_GH, mode=0o755)
        self.home = os.path.join(t, "home")
        os.makedirs(os.path.join(self.home, ".claude"))
        self.repo = os.path.join(t, "repo")
        os.makedirs(os.path.join(self.repo, ".git"))
        os.makedirs(os.path.join(self.repo, "sub"))
        self._write(
            os.path.join(self.repo, "q.graphql"),
            "mutation($pullRequestId: ID!, $event: PullRequestReviewEvent) { addPullRequestReview("
            "input: {pullRequestId: $pullRequestId, event: $event}) { clientMutationId } }",
        )
        self.retro = os.path.join(t, "retros")
        self.calls = os.path.join(t, "calls.jsonl")
        self.quiz = os.path.join(t, "quiz-spec.json")
        self.user_config({"mode": "soft", "rules": [{"when": {"min_changed_lines": 400}, "mode": "hard"}]})
        self.answer(status=NO_ENTRY, mode=MODE_612)

    @staticmethod
    def _write(path, text, mode=None):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        if mode:
            os.chmod(path, mode)

    def user_config(self, cfg):
        path = os.path.join(self.home, ".claude", "pr-quiz.json")
        if cfg is None:
            if os.path.exists(path):
                os.remove(path)
        else:
            self._write(path, json.dumps(cfg))

    def project_config(self, cfg):
        self._write(os.path.join(self.repo, ".claude", "pr-quiz.json"), json.dumps(cfg))

    def answer(self, **spec):
        self._write(self.quiz, json.dumps(spec))

    def log(self, *entries):
        self._write(os.path.join(self.retro, "quiz.jsonl"), "".join(json.dumps(e) + "\n" for e in entries))

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items() if k not in ("PR_QUIZ_MODE", "GH_REPO", "CLAUDE_PLUGIN_ROOT")}
        env.update(
            HOME=self.home,
            PATH=self.bin + os.pathsep + env.get("PATH", ""),
            FAKE_CALLS=self.calls,
            FAKE_QUIZ=self.quiz,
            FAKE_HEAD=HEAD,
            SESSION_RETRO_DIR=self.retro,
        )
        env.update(extra)
        return env

    def run(self, payload, raw=None, **env):
        if payload is not None:
            payload = dict(
                payload,
                cwd=self.repo,
                hook_event_name="PreToolUse",
                session_id="s",
                transcript_path=os.path.join(self.tmp.name, "t.jsonl"),
            )
        data = raw if raw is not None else json.dumps(payload)
        return subprocess.run(
            [sys.executable, os.path.join(self.plugin, "scripts", "pr-quiz-gate.py")],
            input=data,
            capture_output=True,
            text=True,
            env=self.env(**env),
            timeout=60,
        )

    def recorded(self, prog=None):
        if not os.path.exists(self.calls):
            return []
        with open(self.calls, encoding="utf-8") as fh:
            calls = [json.loads(line) for line in fh if line.strip()]
        open(self.calls, "w").close()
        return [c for c in calls if prog is None or c["prog"] == prog]

    def close(self):
        self.tmp.cleanup()


class GateTest(unittest.TestCase):
    def setUp(self):
        self.e = Env()

    def tearDown(self):
        self.e.close()

    def assertAllowed(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")

    def assertBlocked(self, proc):
        self.assertEqual(proc.returncode, 2, f"expected a block, got {proc.returncode}: {proc.stderr}")
        self.assertTrue(proc.stderr.startswith("pr-quiz gate: blocked "), proc.stderr)
        self.assertIn("Mode is hard", proc.stderr)
        self.assertIn("Run /pr-quiz for o/r PR 12 first", proc.stderr)

    def assertFailOpen(self, proc, *needles):
        self.assertEqual(proc.returncode, 1, f"expected fail-open exit 1, got {proc.returncode}: {proc.stderr}")
        first = proc.stderr.splitlines()[0] if proc.stderr else ""
        self.assertRegex(first, OFF_LINE)
        for n in needles:
            self.assertIn(n, first)

    # --- not gated: no gh, no resolver -------------------------------------------

    def test_non_gated_commands_are_not_touched(self):
        for command in NOT_GATED_BASH:
            with self.subTest(command=command):
                self.assertAllowed(self.e.run(bash(command)))
                self.assertEqual(self.e.recorded(), [])

    def test_non_gated_tools_are_not_touched(self):
        for payload in NOT_GATED_MCP:
            with self.subTest(tool=payload["tool_name"], input=payload["tool_input"]):
                self.assertAllowed(self.e.run(payload))
                self.assertEqual(self.e.recorded(), [])

    def test_no_hard_anywhere_skips_gh(self):
        # Gated command, but no config can make the mode hard: no gh, no resolver.
        self.e.user_config(None)
        self.assertAllowed(self.e.run(bash("gh pr ready")))
        self.e.user_config({"mode": "soft", "rules": [{"when": {"max_changed_lines": 20}, "mode": "off"}]})
        self.assertAllowed(self.e.run(bash("gh pr ready")))
        self.assertAllowed(self.e.run(GATED_MCP[0]))
        self.assertAllowed(self.e.run(bash("gh pr ready"), PR_QUIZ_MODE="soft"))
        self.assertEqual(self.e.recorded(), [])

    def test_hard_from_env_or_project_config_reaches_the_resolver(self):
        self.e.user_config(None)
        self.assertBlocked(self.e.run(bash("gh pr ready 12 -R o/r"), PR_QUIZ_MODE="hard"))
        # status decides; config and mode only fill in the block message
        self.assertEqual([c["argv"][0] for c in self.e.recorded("pr_quiz.py")], ["status", "config", "mode"])
        self.e.project_config({"rules": [{"when": {"labels": ["risk:high"]}, "mode": "hard"}]})
        self.assertBlocked(self.e.run(bash("gh pr ready 12 -R o/r")))
        self.assertTrue(self.e.recorded("pr_quiz.py"))

    # --- hard: blocks -------------------------------------------------------------

    def test_hard_with_no_entry_blocks_every_gated_form(self):
        for payload in [bash(c) for c in GATED_BASH] + GATED_MCP:
            with self.subTest(payload=payload):
                proc = self.e.run(payload)
                self.assertBlocked(proc)
                self.assertIn("hard: 612 changed lines ≥ 400", proc.stderr)
                self.assertIn("hard: a changed file matches **/auth/**", proc.stderr)
                self.assertIn(HEAD[:7], proc.stderr)
                status_calls = [c for c in self.e.recorded("pr_quiz.py") if c["argv"][0] == "status"]
                self.assertEqual(status_calls[0]["argv"], ["status", "--repo", "o/r", "--pr", "12"])

    def test_command_args_avoid_the_gh_lookup(self):
        for command in (
            "gh pr ready 12 -R o/r",
            "gh pr ready https://github.com/o/r/pull/12",
            "gh api repos/o/r/pulls/12/reviews -f event=APPROVE",
        ):
            with self.subTest(command=command):
                self.assertBlocked(self.e.run(bash(command)))
                self.assertEqual(self.e.recorded("gh"), [])

    def test_missing_args_are_resolved_with_gh_in_the_command_cwd(self):
        self.assertBlocked(self.e.run(bash("cd sub && gh pr ready feat/x")))
        gh = self.e.recorded("gh")
        self.assertEqual(gh[0]["argv"], ["pr", "view", "feat/x", "--json", "number,url"])
        self.assertEqual(os.path.realpath(gh[0]["cwd"]), os.path.realpath(os.path.join(self.e.repo, "sub")))

    def test_hard_with_pass_for_an_old_head_sha_blocks(self):
        self.e.answer(status=OLD_SHA, mode=MODE_612)
        self.assertBlocked(self.e.run(bash("gh pr ready 12 -R o/r")))

    def test_base_mode_hard_without_rules(self):
        self.e.answer(status=NO_ENTRY, mode=dict(MODE_612, matched_rules=[]))
        proc = self.e.run(bash("gh pr ready 12 -R o/r"), PR_QUIZ_MODE="hard")
        self.assertBlocked(proc)
        self.assertIn("hard: base mode is hard (PR_QUIZ_MODE=hard)", proc.stderr)

    def test_block_survives_a_failing_mode_lookup(self):
        self.e.answer(status=NO_ENTRY, mode="not json")
        proc = self.e.run(bash("gh pr ready 12 -R o/r"))
        self.assertBlocked(proc)
        self.assertIn("matched rules unavailable", proc.stderr)

    # --- allows -------------------------------------------------------------------------

    def test_hard_with_a_valid_pass_allows(self):
        self.e.answer(status=VALID_PASS)
        for payload in [bash(c) for c in GATED_BASH] + GATED_MCP:
            with self.subTest(payload=payload):
                self.assertAllowed(self.e.run(payload))

    def test_soft_and_off_allow(self):
        for st in (status("soft", True), status("off", True), status("soft", False), status("off", False)):
            with self.subTest(status=st):
                self.e.answer(status=st)
                self.assertAllowed(self.e.run(bash("gh pr ready 12 -R o/r")))
                self.assertAllowed(self.e.run(GATED_MCP[0]))

    # --- skips: the resolver judges them, the gate reads satisfied/via -------------------

    def test_skip_with_reason_and_flag_false_allows_silently(self):
        self.e.answer(status=SKIP_WITH_REASON)
        self.assertAllowed(self.e.run(bash("gh pr review 12 -R o/r --approve")))

    def test_skip_without_reason_and_flag_true_allows_silently(self):
        self.e.answer(status=SKIP_NO_REASON_FLAG_TRUE)
        self.assertAllowed(self.e.run(bash("gh pr ready 12 -R o/r")))

    def test_no_entry_blocks(self):
        self.e.answer(status=NO_ENTRY, mode=MODE_612, config={"effective": {"allow_skip_in_hard": False}})
        proc = self.e.run(bash("gh pr ready 12 -R o/r"))
        self.assertBlocked(proc)
        self.assertIn("/pr-quiz logs the skip", proc.stderr)
        self.assertNotIn("Skipping is disabled", proc.stderr)

    def test_skip_logged_but_setting_never_blocks(self):
        # The resolver ignores every skip while allow_skip_in_hard is "never", so status is not satisfied.
        never = dict(NO_ENTRY, note="hard-mode skips are ignored: allow_skip_in_hard is never")
        self.e.answer(status=never, mode=MODE_612, config={"effective": {"allow_skip_in_hard": "never"}})
        proc = self.e.run(bash("gh pr ready 12 -R o/r"))
        self.assertBlocked(proc)
        self.assertIn('Skipping is disabled (allow_skip_in_hard is "never")', proc.stderr)
        self.assertNotIn("/pr-quiz logs the skip", proc.stderr)
        # Also when status itself reports the setting.
        self.e.answer(status=dict(never, allow_skip_in_hard="never"), mode=MODE_612)
        self.assertIn("Skipping is disabled", self.e.run(bash("gh pr ready 12 -R o/r")).stderr)

    def test_unreadable_skip_setting_still_blocks(self):
        self.e.answer(status=NO_ENTRY, mode=MODE_612, config="{broken")
        self.assertBlocked(self.e.run(bash("gh pr ready 12 -R o/r")))

    # --- status fields: newer resolvers report everything in `status` ---------------------

    NEW_STATUS = dict(NO_ENTRY, allow_skip_in_hard=False, matched_rules=MODE_612["matched_rules"], pr=MODE_612["pr"])

    def test_new_status_fields_skip_the_mode_and_config_calls(self):
        # No `mode` or `config` answer: a call to either would print null and lose the details.
        self.e.answer(status=self.NEW_STATUS)
        proc = self.e.run(bash("gh pr ready 12 -R o/r"))
        self.assertBlocked(proc)
        self.assertIn("hard: 612 changed lines \u2265 400", proc.stderr)
        self.assertIn("/pr-quiz logs the skip", proc.stderr)
        self.assertEqual([c["argv"][0] for c in self.e.recorded("pr_quiz.py")], ["status"])

    def test_new_status_never_skips_the_config_call(self):
        self.e.answer(status=dict(self.NEW_STATUS, allow_skip_in_hard="never"))
        proc = self.e.run(bash("gh pr ready 12 -R o/r"))
        self.assertBlocked(proc)
        self.assertIn('Skipping is disabled (allow_skip_in_hard is "never")', proc.stderr)
        self.assertEqual([c["argv"][0] for c in self.e.recorded("pr_quiz.py")], ["status"])

    def test_old_status_falls_back_to_mode_and_config(self):
        self.e.answer(status=NO_ENTRY, mode=MODE_612, config={"effective": {"allow_skip_in_hard": "never"}})
        proc = self.e.run(bash("gh pr ready 12 -R o/r"))
        self.assertBlocked(proc)
        self.assertIn("hard: 612 changed lines \u2265 400", proc.stderr)
        self.assertIn("Skipping is disabled", proc.stderr)
        calls = [c["argv"] for c in self.e.recorded("pr_quiz.py")]
        self.assertEqual([c[0] for c in calls], ["status", "config", "mode"])
        self.assertEqual(calls[2], ["mode", "--repo", "o/r", "--pr", "12", "--cwd", self.e.repo])

    def test_partial_status_fields_fall_back(self):
        # matched_rules without pr cannot describe "612 changed lines", so the gate asks `mode`.
        partial = dict(NO_ENTRY, allow_skip_in_hard=False, matched_rules=MODE_612["matched_rules"])
        self.e.answer(status=partial, mode=MODE_612)
        proc = self.e.run(bash("gh pr ready 12 -R o/r"))
        self.assertIn("hard: 612 changed lines \u2265 400", proc.stderr)
        self.assertEqual([c["argv"][0] for c in self.e.recorded("pr_quiz.py")], ["status", "mode"])

    def test_new_status_fields_do_not_change_an_allow(self):
        self.e.answer(status=dict(self.NEW_STATUS, satisfied=True, via="pass", passed=True))
        self.assertAllowed(self.e.run(bash("gh pr ready 12 -R o/r")))
        self.assertEqual([c["argv"][0] for c in self.e.recorded("pr_quiz.py")], ["status"])

    # --- fail open: exit 1 with a visible first line, never 2 ----------------------------

    def test_missing_resolver_fails_open(self):
        os.remove(self.e.resolver)
        self.assertFailOpen(self.e.run(bash("gh pr ready 12 -R o/r")), "pr-quiz resolver not found at ")

    def test_gh_failure_fails_open(self):
        self.assertFailOpen(
            self.e.run(bash("gh pr ready"), FAKE_GH="fail"), "gh pr view failed", "error connecting to api.github.com"
        )
        self.assertFailOpen(self.e.run(bash(GRAPHQL_READY), FAKE_GH="fail"), "gh api graphql")
        self.assertFailOpen(
            self.e.run(bash("gh api 'repos/{owner}/{repo}/pulls/12/reviews' -f event=APPROVE"), FAKE_GH="fail"),
            "gh repo view failed",
        )

    def test_resolver_error_fails_open(self):
        # pr_quiz.py prints {"error", "message"} on stdout and exits 1 when its own gh call fails.
        self.e.answer(status={"error": "gh_failed", "message": "`gh pr view 12 --repo o/r` failed: no network"}, exit=1)
        self.assertFailOpen(self.e.run(bash("gh pr ready 12 -R o/r")), "pr_quiz.py status failed", "no network")

    def test_bad_json_fails_open(self):
        self.assertFailOpen(self.e.run(bash("gh pr ready"), FAKE_GH="badjson"), "gh pr view printed unparsable")
        self.e.answer(status="{not json")
        self.assertFailOpen(self.e.run(bash("gh pr ready 12 -R o/r")), "pr_quiz.py status printed unparsable")
        self.e.answer(status={"mode": "hard", "passed": False})  # no "satisfied": contract mismatch
        self.assertFailOpen(self.e.run(bash("gh pr ready 12 -R o/r")), "satisfied")
        self.e.answer(status={"mode": "strict", "satisfied": False})
        self.assertFailOpen(self.e.run(bash("gh pr ready 12 -R o/r")), "no valid mode")
        self.assertFailOpen(self.e.run(None, raw="not json"), "hook input is not JSON")
        self.assertFailOpen(self.e.run(None, raw="[]"), "not a JSON object")

    def test_unresolvable_graphql_id_fails_open(self):
        cmd = "gh api graphql -f query='mutation { markPullRequestReadyForReview(input: {}) { clientMutationId } }'"
        self.assertFailOpen(self.e.run(bash(cmd)), "cannot find the pull request id")

    def test_mcp_without_pr_number_fails_open(self):
        self.assertFailOpen(
            self.e.run(mcp("mcp__github__update_pull_request", draft=False, owner="o", repo="r")), "no pullNumber"
        )


@unittest.skipUnless(os.path.isfile(REAL_RESOLVER), "pr-quiz resolver not in the tree yet")
class RealResolverTest(unittest.TestCase):
    """The gate against the real pr_quiz.py: config, rules, log and head SHA judged by the resolver."""

    def setUp(self):
        self.e = Env(real_resolver=REAL_RESOLVER)
        self.now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def tearDown(self):
        self.e.close()

    def entry(self, **kw):
        e = {
            "ts": self.now,
            "repo": "o/r",
            "pr": 12,
            "head_sha": HEAD,
            "mode": "hard",
            "kind": "author",
            "result": "pass",
            "rounds": 3,
            "missed": [],
            "answer_seconds": 40,
            "reason": None,
            "allow_skip_in_hard": False,
        }
        e.update(kw)
        return e

    def gate(self):
        return self.e.run(bash("gh pr ready 12 -R o/r"))

    def test_no_entry_blocks_with_the_matched_rule(self):
        proc = self.gate()
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("hard: 612 changed lines ≥ 400", proc.stderr)

    def test_pass_for_old_head_blocks(self):
        self.e.log(self.entry(head_sha=OLD_HEAD))
        self.assertEqual(self.gate().returncode, 2)

    def test_expired_pass_blocks(self):
        old = (datetime.now(timezone.utc) - timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.e.log(self.entry(ts=old))
        self.assertEqual(self.gate().returncode, 2)

    def test_valid_pass_allows(self):
        self.e.log(self.entry())
        proc = self.gate()
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))

    def test_skip_with_reason_flag_false_allows(self):
        self.e.log(self.entry(result="skip", rounds=0, reason="pairing with the author, we walked the diff live"))
        proc = self.gate()
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))

    def test_skip_without_reason_flag_true_allows(self):
        self.e.log(self.entry(result="skip", rounds=0, reason=None, allow_skip_in_hard=True))
        proc = self.gate()
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))

    def test_skip_without_reason_flag_false_blocks(self):
        self.e.log(self.entry(result="skip", rounds=0, reason=None, allow_skip_in_hard=False))
        self.assertEqual(self.gate().returncode, 2)

    def test_skip_logged_but_setting_never_blocks(self):
        self.e.user_config(
            {
                "mode": "soft",
                "allow_skip_in_hard": "never",
                "rules": [{"when": {"min_changed_lines": 400}, "mode": "hard"}],
            }
        )
        self.e.log(self.entry(result="skip", rounds=0, reason="pairing with the author, we walked the diff live"))
        proc = self.gate()
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("Skipping is disabled", proc.stderr)

    def test_soft_config_allows(self):
        self.e.user_config({"mode": "soft", "rules": [{"when": {"min_changed_lines": 4000}, "mode": "hard"}]})
        proc = self.gate()
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))

    def test_gh_failure_in_resolver_fails_open(self):
        proc = self.e.run(bash("gh pr ready 12 -R o/r"), FAKE_GH="fail")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertRegex(proc.stderr.splitlines()[0], OFF_LINE)


class HookWiringTest(unittest.TestCase):
    """Runs the exact pr-quiz commands in hooks/hooks.json through sh, as Claude Code does."""

    def setUp(self):
        with open(HOOKS_JSON, encoding="utf-8") as fh:
            config = json.load(fh)
        self.groups = [
            g for g in config["hooks"]["PreToolUse"] if any("pr-quiz-gate.py" in h["command"] for h in g["hooks"])
        ]
        self.e = Env()

    def tearDown(self):
        self.e.close()

    def run_hook(self, command, payload, root):
        command = command.replace("${CLAUDE_PLUGIN_ROOT}", root)
        payload = dict(payload, cwd=self.e.repo, hook_event_name="PreToolUse")
        return subprocess.run(
            ["sh", "-c", command],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=self.e.env(CLAUDE_PLUGIN_ROOT=root),
            timeout=60,
        )

    def hooks(self):
        for group in self.groups:
            for hook in group["hooks"]:
                yield group["matcher"], hook

    def test_matchers(self):
        self.assertEqual(len(self.groups), 2)
        matchers = {g["matcher"] for g in self.groups}
        self.assertIn("Bash", matchers)
        (mcp_matcher,) = matchers - {"Bash"}
        for p in GATED_MCP:
            self.assertRegex(p["tool_name"], mcp_matcher)
        for name in ("mcp__github__pull_request_read", "mcp__github__get_pull_request", "Bash", "Write"):
            self.assertNotRegex(name, mcp_matcher)

    def test_timeout_at_most_15s(self):
        for _, hook in self.hooks():
            self.assertLessEqual(hook["timeout"], 15)

    def test_hook_commands_block_and_allow(self):
        payloads = {"Bash": bash("gh pr ready 12 -R o/r")}
        for matcher, hook in self.hooks():
            payload = payloads.get(matcher, GATED_MCP[0])
            with self.subTest(matcher=matcher):
                self.e.answer(status=NO_ENTRY, mode=MODE_612)
                proc = self.run_hook(hook["command"], payload, self.e.plugin)
                self.assertEqual(proc.returncode, 2, proc.stderr)
                self.assertIn("Run /pr-quiz for o/r PR 12 first", proc.stderr)
                self.e.answer(status=VALID_PASS)
                self.assertEqual(self.run_hook(hook["command"], payload, self.e.plugin).returncode, 0)

    def test_non_gh_command_exits_before_python(self):
        # The sh prefilter returns 0 even when the plugin is gone, so python never starts.
        missing = os.path.join(self.e.tmp.name, "no-such-plugin")
        for matcher, hook in self.hooks():
            with self.subTest(matcher=matcher):
                proc = self.run_hook(hook["command"], bash("ls -la && make test"), missing)
                self.assertEqual((proc.returncode, proc.stderr), (0, ""))

    def test_missing_script_fails_open_and_says_so(self):
        missing = os.path.join(self.e.tmp.name, "no-such-plugin")
        for matcher, hook in self.hooks():
            payload = bash("gh pr ready 12") if matcher == "Bash" else GATED_MCP[0]
            with self.subTest(matcher=matcher):
                proc = self.run_hook(hook["command"], payload, missing)
                self.assertEqual(proc.returncode, 1)
                self.assertTrue(proc.stderr.startswith("pr-quiz gate: script not found at "), proc.stderr)
                self.assertRegex(proc.stderr.splitlines()[0], OFF_LINE)


if __name__ == "__main__":
    unittest.main()
