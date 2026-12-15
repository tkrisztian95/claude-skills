#!/usr/bin/env python3
"""Tests for rename_suggest.py. Run: python3 -m unittest discover -s skills/productivity/rename-suggest/scripts -v

Each test builds a throwaway git repo (so the project name and branch are known)
and a fake transcript, then runs the script as a subprocess: `hook` with a
PostToolUse payload on stdin, or `suggest` / `apply` with --status so no `gh`
call is made. Review tests put a fake `gh` first on PATH; it answers
`gh pr view` from FAKE_GH_PR and `gh api user` from FAKE_GH_LOGIN.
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
FAKE_GH = """#!/usr/bin/env python3
import os, sys
args = sys.argv[1:]
if os.environ.get("FAKE_GH_LOG"):
    with open(os.environ["FAKE_GH_LOG"], "a") as fh:
        fh.write(" ".join(args) + "\\n")
if args[:2] == ["pr", "list"]:
    head = args[args.index("--head") + 1] if "--head" in args else None
    ok = os.environ.get("FAKE_GH_PR_LIST") and head == os.environ.get("FAKE_GH_HEAD")
    print(os.environ["FAKE_GH_PR_LIST"] if ok else "[]")
elif args[:2] == ["pr", "view"] and os.environ.get("FAKE_GH_PR"):
    print(os.environ["FAKE_GH_PR"])
elif args[:2] == ["api", "user"] and os.environ.get("FAKE_GH_LOGIN"):
    print(os.environ["FAKE_GH_LOGIN"])
else:
    sys.exit(1)
"""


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


class ReviewHookTest(Base):
    def test_gh_pr_review_flags_give_review_status(self):
        self.assertIn(
            "`/rename shop-api - review <task> (approved PR #88)`", self.hook(bash("gh pr review 88 --approve"))
        )
        self.assertIn("(changes requested on PR #88)", self.hook(bash("gh pr review 88 -r -b 'see notes'")))
        self.assertIn("(commented on PR #88)", self.hook(bash("gh pr review 88 --comment --body x")))

    def test_hint_apply_command_keeps_review_kind(self):
        hint = self.hook(bash("gh pr review 88 --approve"))
        self.assertIn('--kind review --status "approved PR #88"', hint)

    def test_interactive_gh_pr_review_is_quiet(self):
        self.assertEqual(self.hook(bash("gh pr review 88")), "")

    def test_mcp_review_tools(self):
        write = {
            "tool_name": "mcp__github__pull_request_review_write",
            "tool_input": {"method": "create", "pullNumber": 88, "event": "REQUEST_CHANGES"},
            "tool_response": [],
        }
        self.assertIn("- review <task> (changes requested on PR #88)", self.hook(write))
        pending = dict(write, tool_input={"method": "create", "pullNumber": 88})
        self.assertEqual(self.hook(pending), "")  # a pending review is not submitted yet
        submit = {
            "tool_name": "mcp__github__submit_pending_pull_request_review",
            "tool_input": {"pullNumber": 88, "event": "APPROVE"},
            "tool_response": [],
        }
        self.assertIn("(approved PR #88)", self.hook(submit))

    def test_merge_in_a_review_session_keeps_review_word(self):
        self.set_name("shop-api - review ABC-7 cart totals (approved PR #88)")
        hint = self.hook(bash("gh pr merge 88"))
        self.assertIn("`/rename shop-api - review ABC-7 <task> (PR #88 merged)`", hint)

    def test_branch_start_after_investigation_suggests_work_name(self):
        self.set_name("shop-api - slow checkout (investigating)")
        self.assertIn("(no PR)", self.hook(bash("git checkout -b abc-9-fix-checkout")))

    def test_branch_start_after_review_suggests_work_name(self):
        self.set_name("shop-api - review cart totals (approved PR #88)")
        self.assertIn("(no PR)", self.hook(bash("git switch -c abc-9-follow-up")))


class ContinuedPrTest(Base):
    """A new branch made from another branch's PR head (to rebase or fix that PR) is not `no PR`.

    The repo gets a real bare remote with branch feat-x; a fake gh says feat-x is the head of draft PR #9.
    """

    def setUp(self):
        super().setUp()
        bare = os.path.join(self.tmp.name, "remote.git")
        subprocess.run(["git", "init", "-q", "--bare", bare], check=True, capture_output=True)
        self.git("remote", "add", "origin", bare)
        self.git("branch", "feat-x")
        self.git("push", "-q", "origin", "main", "feat-x")
        self.git("fetch", "-q", "origin")
        self.git("branch", "-D", "feat-x")
        bindir = os.path.join(self.tmp.name, "bin")
        os.makedirs(bindir)
        with open(os.path.join(bindir, "gh"), "w", encoding="utf-8") as fh:
            fh.write(FAKE_GH)
        os.chmod(os.path.join(bindir, "gh"), 0o755)
        self.log = os.path.join(self.tmp.name, "gh.log")
        pr = {
            "number": 9,
            "state": "OPEN",
            "isDraft": True,
            "title": "ABC-44 tidy imports",
            "headRefName": "feat-x",
            "author": {"login": "me"},
            "reviews": [],
        }
        self.env = dict(
            self.env,
            PATH=bindir + os.pathsep + self.env.get("PATH", ""),
            FAKE_GH_PR_LIST=json.dumps([pr]),
            FAKE_GH_HEAD="feat-x",
            FAKE_GH_LOGIN="me",
            FAKE_GH_LOG=self.log,
        )

    def gh_calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log, encoding="utf-8") as fh:
            return fh.read().splitlines()

    def test_worktree_from_pr_head_takes_that_prs_status(self):
        wt = os.path.join(self.tmp.name, "rebase-pr-9")
        cmd = f"cd {self.repo} && git worktree add -q {wt} -b rebase-pr-9 origin/feat-x && cd {wt} && git rebase origin/main"
        self.git("worktree", "add", "-q", wt, "-b", "rebase-pr-9", "origin/feat-x")
        hint = self.hook(bash(cmd), env=self.env)
        self.assertIn("`/rename shop-api - ABC-44 <task> (draft PR #9)`", hint)
        self.assertNotIn("(no PR)", hint)
        self.assertIn("continues open PR #9", hint)
        self.assertIn('--kind work --status "draft PR #9"', hint)
        self.assertIn("Keep PR numbers and the status out of <task>", hint)

    def test_checkout_start_point_without_upstream(self):
        self.git("-c", "branch.autoSetupMerge=false", "checkout", "-q", "-b", "fix-it", "origin/feat-x")
        hint = self.hook(bash("git checkout -b fix-it origin/feat-x"), env=self.env)
        self.assertIn("(draft PR #9)", hint)

    def test_worktree_on_existing_branch(self):
        self.git("branch", "-q", "feat-x", "origin/feat-x")
        wt = os.path.join(self.tmp.name, "feat-x-wt")
        self.git("worktree", "add", "-q", wt, "feat-x")
        self.assertIn("(draft PR #9)", self.hook(bash(f"git worktree add {wt} feat-x"), env=self.env))

    def test_enter_existing_worktree_by_path(self):
        wt = os.path.join(self.tmp.name, "rebase-pr-9")
        self.git("worktree", "add", "-q", wt, "-b", "rebase-pr-9", "origin/feat-x")
        payload = {"tool_name": "EnterWorktree", "tool_input": {"path": wt}, "tool_response": "ok"}
        self.assertIn("(draft PR #9)", self.hook(payload, env=self.env))

    def test_branch_off_default_branch_is_no_pr_without_gh_call(self):
        self.git("checkout", "-q", "-b", "abc-9-thing", "origin/main")
        hint = self.hook(bash("git checkout -b abc-9-thing origin/main"), env=self.env)
        self.assertIn("`/rename shop-api - ABC-9 <task> (no PR)`", hint)
        self.assertEqual(self.gh_calls(), [])

    def test_start_branch_without_open_pr_stays_no_pr(self):
        self.env["FAKE_GH_HEAD"] = "other"
        self.git("checkout", "-q", "-b", "fix-it", "origin/feat-x")
        self.assertIn("(no PR)", self.hook(bash("git checkout -b fix-it origin/feat-x"), env=self.env))
        self.assertIn("pr list --head feat-x --state open", " ".join(self.gh_calls()))

    def test_continued_pr_updates_a_work_name(self):
        self.set_name("shop-api - ABC-1 login (PR #3 merged)")
        self.git("checkout", "-q", "-b", "fix-it", "origin/feat-x")
        self.assertIn("(draft PR #9)", self.hook(bash("git checkout -b fix-it origin/feat-x"), env=self.env))

    def test_suggest_on_branch_tracking_a_pr_head(self):
        self.git("checkout", "-q", "-b", "rebase-pr-9", "origin/feat-x")
        proc = self.run_script("suggest", "--cwd", self.repo, "--task", "PR 9 rebase onto main", env=self.env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(out["name"], "shop-api - ABC-44 rebase onto main (draft PR #9)")
        self.assertEqual(out["kind"], "work")


def skill(name, args=""):
    return {"tool_name": "Skill", "tool_input": {"skill": name, "args": args}, "tool_response": "loaded"}


def publish(tool="publish_version"):
    return {
        "tool_name": f"mcp__claude-artifacts__{tool}",
        "tool_input": {"content": "<!DOCTYPE html>"},
        "tool_response": [{"type": "text", "text": json.dumps({"slug": "x", "version": "v2"})}],
    }


class PlanHookTest(Base):
    def test_game_plan_skill_suggests_a_plan_name(self):
        hint = self.hook(skill("tkrisztian95-skills:game-plan", "checkout redesign"))
        self.assertIn("`/rename shop-api - game plan <task> (planning)`", hint)
        self.assertIn('--kind plan --status "planning"', hint)
        self.assertIn("name the goal it plans", hint)

    def test_unprefixed_skill_name_and_ticket_in_args(self):
        hint = self.hook(skill("game-plan", "ABC-300 checkout redesign"))
        self.assertIn("`/rename shop-api - game plan ABC-300 <task> (planning)`", hint)

    def test_watch_pass_and_other_skills_are_quiet(self):
        self.assertEqual(self.hook(skill("game-plan", "watch checkout")), "")
        self.assertEqual(self.hook(skill("tkrisztian95-skills:open-pr")), "")
        self.assertEqual(self.hook(skill("not-game-plan")), "")

    def test_game_plan_quiet_when_name_already_a_plan(self):
        self.set_name("shop-api - game plan checkout redesign (plan published)")
        self.assertEqual(self.hook(skill("game-plan", "replan")), "")

    def test_publish_in_plan_session_suggests_plan_published(self):
        self.set_name("shop-api - game plan ABC-300 checkout redesign (planning)")
        hint = self.hook(publish())
        self.assertIn("`/rename shop-api - game plan ABC-300 <task> (plan published)`", hint)
        self.assertIn('--kind plan --status "plan published"', hint)
        self.assertIn("(plan published)", self.hook(publish("publish_files")))

    def test_publish_outside_plan_session_is_quiet(self):
        self.assertEqual(self.hook(publish()), "")
        self.set_name("shop-api - ABC-1 login (draft PR #3)")
        self.assertEqual(self.hook(publish()), "")

    def test_publish_quiet_when_already_published(self):
        self.set_name("shop-api - game plan checkout redesign (plan published)")
        self.assertEqual(self.hook(publish()), "")

    def test_branch_start_after_plan_suggests_work_name(self):
        self.set_name("shop-api - game plan checkout redesign (plan published)")
        self.assertIn("(no PR)", self.hook(bash("git checkout -b abc-301-step-one")))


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

    def test_investigate_kind(self):
        self.git("checkout", "-q", "-b", "abc-40-slow-checkout")
        out = self.suggest("--kind", "investigate", "--task", "why checkout is slow")
        self.assertEqual(out["name"], "shop-api - ABC-40 why checkout is slow (investigating)")
        out = self.suggest("--kind", "investigate", "--task", "why checkout is slow", "--status", "done")
        self.assertEqual(out["name"], "shop-api - ABC-40 why checkout is slow (done)")

    def test_plan_kind(self):
        out = self.suggest("--kind", "plan", "--task", "game plan for checkout redesign", "--ticket", "ABC-300")
        self.assertEqual(out["name"], "shop-api - game plan ABC-300 checkout redesign (planning)")
        self.assertEqual(out["kind"], "plan")
        for status in ("plan published", "watching", "done"):
            out = self.suggest("--kind", "plan", "--task", "Planning: checkout redesign", "--status", status)
            self.assertEqual(out["name"], f"shop-api - game plan checkout redesign ({status})")

    def test_plan_name_stays_a_plan_under_auto_and_keeps_status_and_key(self):
        self.set_name("shop-api - game plan ABC-300 checkout redesign (plan published)")
        bindir = os.path.join(self.tmp.name, "bin")
        os.makedirs(bindir)
        with open(os.path.join(bindir, "gh"), "w", encoding="utf-8") as fh:
            fh.write(FAKE_GH)  # FAKE_GH_PR unset: `gh pr view` fails, so the branch has no PR
        os.chmod(os.path.join(bindir, "gh"), 0o755)
        env = dict(self.env, PATH=bindir + os.pathsep + self.env.get("PATH", ""))
        env.pop("FAKE_GH_PR", None)
        proc = self.run_script("suggest", "--cwd", self.repo, "--task", "checkout redesign", env=env)
        out = json.loads(proc.stdout)
        self.assertEqual(out["kind"], "plan")
        self.assertEqual(out["name"], "shop-api - game plan ABC-300 checkout redesign (plan published)")
        self.assertTrue(out["up_to_date"])

    def test_apply_plan_name(self):
        proc = self.run_script(
            "apply", "--cwd", self.repo, "--kind", "plan", "--task", "checkout redesign", "--status", "watching"
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["current"], "shop-api - game plan checkout redesign (watching)")

    def test_review_kind_with_status_override_needs_no_gh(self):
        out = self.suggest("--kind", "review", "--task", "Review PR #88: cart totals", "--status", "reviewing PR #88")
        self.assertEqual(out["name"], "shop-api - review cart totals (reviewing PR #88)")

    def test_apply_refuses_odd_session_id(self):
        proc = self.run_script("apply", "--cwd", self.repo, "--task", "x", "--status", "no PR", "--session", "../etc")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("no transcript found", proc.stderr)


class ReviewSuggestTest(Base):
    """`suggest` against a fake gh: someone else's PR names a review session."""

    def setUp(self):
        super().setUp()
        bindir = os.path.join(self.tmp.name, "bin")
        os.makedirs(bindir)
        with open(os.path.join(bindir, "gh"), "w", encoding="utf-8") as fh:
            fh.write(FAKE_GH)
        os.chmod(os.path.join(bindir, "gh"), 0o755)
        self.env = dict(self.env, PATH=bindir + os.pathsep + self.env.get("PATH", ""), FAKE_GH_LOGIN="me")

    def pr(self, author="alice", state="OPEN", reviews=(), **extra):
        pr = {
            "number": 512,
            "state": state,
            "isDraft": False,
            "title": "ABC-61 resize the image grid",
            "headRefName": "alice/abc-61-image-grid",
            "author": {"login": author},
            "reviews": [{"author": {"login": who}, "state": st} for who, st in reviews],
        }
        pr.update(extra)
        self.env["FAKE_GH_PR"] = json.dumps(pr)

    def suggest(self, *args):
        proc = self.run_script("suggest", "--cwd", self.repo, *args)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_pr_arg_on_main_is_a_review_not_no_pr(self):
        self.pr()
        out = self.suggest("--pr", "512", "--task", "review PR 512")
        self.assertEqual(out["kind"], "review")
        self.assertEqual(out["name"], "shop-api - review ABC-61 resize the image grid (reviewing PR #512)")

    def test_review_status_follows_my_latest_verdict(self):
        cases = [
            ([("me", "COMMENTED")], "commented on PR #512"),
            ([("me", "CHANGES_REQUESTED"), ("me", "COMMENTED")], "changes requested on PR #512"),
            ([("me", "CHANGES_REQUESTED"), ("me", "APPROVED")], "approved PR #512"),
            ([("me", "APPROVED"), ("me", "DISMISSED")], "reviewing PR #512"),
            ([("bob", "APPROVED")], "reviewing PR #512"),
        ]
        for reviews, status in cases:
            with self.subTest(reviews=reviews):
                self.pr(reviews=reviews)
                self.assertEqual(self.suggest("--pr", "512", "--task", "image grid")["status"], status)

    def test_merged_review_target(self):
        self.pr(state="MERGED", reviews=[("me", "APPROVED")])
        self.assertEqual(self.suggest("--pr", "512", "--task", "image grid")["status"], "PR #512 merged")

    def test_checked_out_pr_of_someone_else_is_a_review(self):
        self.pr()
        out = self.suggest("--task", "image grid resize")
        self.assertEqual(out["name"], "shop-api - review ABC-61 image grid resize (reviewing PR #512)")

    def test_own_pr_stays_work(self):
        self.pr(author="me", isDraft=True)
        out = self.suggest("--task", "image grid resize")
        self.assertEqual(out["kind"], "work")
        self.assertEqual(out["name"], "shop-api - ABC-61 image grid resize (draft PR #512)")

    def test_review_without_gh_falls_back_to_reviewing(self):
        self.env.pop("FAKE_GH_PR", None)
        out = self.suggest("--pr", "512", "--task", "image grid resize")
        self.assertEqual(out["name"], "shop-api - review image grid resize (reviewing PR #512)")


if __name__ == "__main__":
    unittest.main()
