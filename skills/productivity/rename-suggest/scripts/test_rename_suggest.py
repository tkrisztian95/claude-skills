#!/usr/bin/env python3
"""Tests for rename_suggest.py. Run: python3 -m unittest discover -s skills/productivity/rename-suggest/scripts -v

Each test builds a throwaway git repo (so the project name and branch are known)
and a fake transcript, then runs the script as a subprocess: `hook` with a
PostToolUse payload on stdin, or `suggest` / `apply` with --status so no `gh`
call is made. Review tests put a fake `gh` first on PATH; it answers
`gh pr view` from FAKE_GH_PR, `gh api user` from FAKE_GH_LOGIN,
`gh pr list` without --head from FAKE_GH_OPEN_PRS, and the PRs that hold a commit
from FAKE_GH_HOLDING.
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
if os.environ.get("FAKE_GH_ERROR"):
    sys.exit(os.environ["FAKE_GH_ERROR"])
if args[:2] == ["pr", "list"] and "--head" not in args:
    print(os.environ.get("FAKE_GH_OPEN_PRS", "[]"))
elif args[:2] == ["pr", "list"]:
    head = args[args.index("--head") + 1] if "--head" in args else None
    ok = os.environ.get("FAKE_GH_PR_LIST") and head == os.environ.get("FAKE_GH_HEAD")
    print(os.environ["FAKE_GH_PR_LIST"] if ok else "[]")
elif args[:2] == ["pr", "view"] and args[2].startswith("--") and os.environ.get("FAKE_GH_NO_CURRENT"):
    sys.exit("no pull requests found for branch")
elif args[:2] == ["pr", "view"] and os.environ.get("FAKE_GH_PR"):
    print(os.environ["FAKE_GH_PR"])
elif args[:1] == ["api"] and args[1].endswith("/pulls"):
    print(os.environ.get("FAKE_GH_HOLDING", ""))
elif args[:2] == ["api", "user"] and os.environ.get("FAKE_GH_LOGIN"):
    print(os.environ["FAKE_GH_LOGIN"])
else:
    sys.exit("no pull requests found for branch")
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
        self.focus = os.path.join(self.tmp.name, "focus")  # no config: no bucket, whatever the real one says
        self.env = dict(
            os.environ, CLAUDE_PROJECTS_DIR=self.projects, CLAUDE_CODE_SESSION_ID=SID, CLAUDE_FOCUS_DIR=self.focus
        )
        self.env.pop("TKRISZTIAN95_RENAME_SUGGEST", None)
        self.env.pop("TKRISZTIAN95_RENAME_BUCKET", None)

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
            hook_event_name="UserPromptSubmit" if "prompt" in payload else "PostToolUse",
        )
        proc = self.run_script("hook", stdin=json.dumps(payload), env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        if not proc.stdout.strip():
            return ""
        out = json.loads(proc.stdout)
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], payload["hook_event_name"])
        return out["hookSpecificOutput"]["additionalContext"]


class HookTest(Base):
    def test_draft_pr_create_suggests_draft_status_with_key_from_title(self):
        hint = self.hook(
            bash('gh pr create --draft --title "ABC-12 add login" --body x', "https://github.com/o/r/pull/77\n")
        )
        self.assertIn("`/rename shop-api - ABC-12 <task> (<phase>, draft PR #77)`", hint)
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
        self.assertIn("`/rename shop-api - ABC-130 <task> (<phase>, no PR)`", hint)

    def test_branch_prefix_words_are_not_keys(self):
        hint = self.hook(bash("git switch -c fix-12-typo"))
        self.assertIn("`/rename shop-api - <task> (<phase>, no PR)`", hint)

    def test_github_issue_branch(self):
        hint = self.hook(bash("git switch -c issue-17-dark-mode"))
        self.assertIn("- #17 <task> (<phase>, no PR)", hint)

    def test_branch_start_quiet_while_the_named_work_is_open(self):
        for status in ("no PR", "draft PR #3", "PR #3 in review", "implementing, no PR, after #3"):
            self.set_name(f"shop-api - ABC-1 login ({status})")
            self.assertEqual(self.hook(bash("git checkout -b abc-2-next")), "", status)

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
        self.assertIn("ABC-9 <task> (<phase>, draft PR #9)", self.hook(create))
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
        self.assertIn("`/rename shop-api - ABC-44 <task> (<phase>, draft PR #9)`", hint)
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
        self.assertIn("`/rename shop-api - ABC-9 <task> (<phase>, no PR)`", hint)
        self.assertEqual(self.gh_calls(), [])

    def test_start_branch_without_open_pr_stays_no_pr(self):
        self.env["FAKE_GH_HEAD"] = "other"
        self.git("checkout", "-q", "-b", "fix-it", "origin/feat-x")
        self.assertIn("(no PR)", self.hook(bash("git checkout -b fix-it origin/feat-x"), env=self.env))
        self.assertIn("pr list --head feat-x --state open", " ".join(self.gh_calls()))

    def test_quiet_when_gh_fails_for_the_start_branch(self):
        self.git("checkout", "-q", "-b", "fix-it", "origin/feat-x")
        self.env["FAKE_GH_ERROR"] = 'Post "https://api.github.com/graphql": unexpected EOF'
        self.assertEqual(self.hook(bash("git checkout -b fix-it origin/feat-x"), env=self.env), "")

    def test_continued_pr_updates_a_work_name(self):
        self.set_name("shop-api - ABC-1 login (PR #3 merged)")
        self.git("checkout", "-q", "-b", "fix-it", "origin/feat-x")
        hint = self.hook(bash("git checkout -b fix-it origin/feat-x"), env=self.env)
        self.assertIn("(<phase>, draft PR #9, after #3)`", hint)

    def test_suggest_on_branch_tracking_a_pr_head(self):
        self.git("checkout", "-q", "-b", "rebase-pr-9", "origin/feat-x")
        proc = self.run_script("suggest", "--cwd", self.repo, "--task", "PR 9 rebase onto main", env=self.env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(out["name"], "shop-api - ABC-44 rebase onto main (draft PR #9)")
        self.assertEqual(out["kind"], "work")


class SomeoneElsesPrHookTest(Base):
    """Looking at a PR's code for a review is not the start of the user's own work.

    Review skills run `git worktree add --detach <dir> <PR head sha>`. The repo has a real remote; commit `sha`
    (not on main) is the head of PR #88, by alice unless a test says otherwise.
    """

    def setUp(self):
        super().setUp()
        bare = os.path.join(self.tmp.name, "remote.git")
        subprocess.run(["git", "init", "-q", "--bare", bare], check=True, capture_output=True)
        self.git("remote", "add", "origin", bare)
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", "-b", "cart")
        self.commit("cart")
        self.sha = self.rev("HEAD")
        self.git("push", "-q", "origin", "cart")
        self.git("checkout", "-q", "main")
        self.git("branch", "-q", "-D", "cart")
        bindir = os.path.join(self.tmp.name, "bin")
        os.makedirs(bindir)
        with open(os.path.join(bindir, "gh"), "w", encoding="utf-8") as fh:
            fh.write(FAKE_GH)
        os.chmod(os.path.join(bindir, "gh"), 0o755)
        self.log = os.path.join(self.tmp.name, "gh.log")
        self.env = dict(
            self.env, PATH=bindir + os.pathsep + self.env.get("PATH", ""), FAKE_GH_LOGIN="me", FAKE_GH_LOG=self.log
        )
        self.pr()

    def commit(self, msg):
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", msg)

    def rev(self, ref):
        r = subprocess.run(["git", "-C", self.repo, "rev-parse", ref], check=True, capture_output=True, text=True)
        return r.stdout.strip()

    def pr(self, author="alice", reviews=()):
        pr = {
            "number": 88,
            "state": "OPEN",
            "isDraft": False,
            "title": "ABC-77 cart totals",
            "headRefName": "cart",
            "author": {"login": author},
            "reviews": [{"author": {"login": who}, "state": st} for who, st in reviews],
        }
        self.env.update(
            FAKE_GH_PR=json.dumps(pr),
            FAKE_GH_PR_LIST=json.dumps([pr]),
            FAKE_GH_HEAD="cart",
            FAKE_GH_OPEN_PRS=json.dumps([dict(pr, headRefOid=self.sha)]),
        )

    def gh_calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log, encoding="utf-8") as fh:
            return fh.read().splitlines()

    def detach(self, ref=None, stdout=""):
        return self.hook(bash(f"git worktree add --detach /tmp/pr88 {ref or self.sha} 2>&1 | tail -1", stdout))

    def test_detached_worktree_at_someone_elses_pr_names_the_author(self):
        hint = self.detach()
        self.assertIn("`/rename shop-api - review ABC-77 <task> (alice's PR #88)`", hint)
        self.assertIn("--kind review --pr 88", hint)
        self.assertNotIn("(no PR)", hint)

    def test_detached_at_a_shell_variable_reads_the_sha_git_printed(self):
        hint = self.detach('"$head"', f"HEAD is now at {self.sha[:8]} cart\n")
        self.assertIn("(alice's PR #88)", hint)

    def test_head_and_base_worktrees_in_one_command(self):
        cmd = f"git worktree add --detach $V/head {self.sha}; git worktree add --detach $V/base origin/main"
        self.assertIn("(alice's PR #88)", self.hook(bash(cmd)))

    def test_sha_without_detach_flag(self):
        self.assertIn("(alice's PR #88)", self.hook(bash(f"git worktree add /tmp/pr88 {self.sha}")))

    def test_detached_worktree_shows_my_verdict(self):
        self.pr(reviews=[("me", "CHANGES_REQUESTED")])
        self.assertIn("(changes requested on alice's PR #88)", self.detach())

    def test_detached_on_main_or_unknown_is_quiet_without_gh_call(self):
        self.assertEqual(self.detach("origin/main"), "")
        self.assertEqual(self.hook(bash("git worktree add --detach /tmp/x")), "")
        self.assertEqual(self.detach("$head"), "")
        self.assertEqual(self.gh_calls(), [])

    def test_detached_at_my_own_pr_or_without_a_pr_is_quiet(self):
        self.pr(author="me")
        self.assertEqual(self.detach(), "")
        self.env["FAKE_GH_OPEN_PRS"] = "[]"
        self.assertEqual(self.detach(), "")

    def test_stacked_prs_pick_the_one_with_this_head(self):
        pr = json.loads(self.env["FAKE_GH_OPEN_PRS"])[0]
        self.env["FAKE_GH_OPEN_PRS"] = json.dumps([dict(pr, number=89, headRefOid="f" * 40), pr])
        self.env["FAKE_GH_HOLDING"] = "88\n89"
        self.assertIn("(alice's PR #88)", self.detach())

    def test_commit_the_author_has_pushed_past(self):
        pr = dict(json.loads(self.env["FAKE_GH_OPEN_PRS"])[0], headRefOid="e" * 40)
        self.env.update(FAKE_GH_OPEN_PRS=json.dumps([pr]), FAKE_GH_HOLDING="88")
        self.assertIn("(alice's PR #88)", self.detach())
        child = dict(pr, number=89, headRefOid="f" * 40)
        self.env.update(FAKE_GH_OPEN_PRS=json.dumps([child, pr]), FAKE_GH_HOLDING="88\n89")
        self.assertEqual(self.detach(), "")  # a stack: cannot tell which PR is meant

    def test_detached_is_quiet_when_the_name_already_fits(self):
        for name in (
            "shop-api - review ABC-77 cart totals (alice's PR #88)",
            "shop-api - review ABC-77 cart totals (reviewing PR #88)",
            "shop-api - ABC-1 login (draft PR #3)",
            "shop-api - game plan checkout redesign (planning)",
        ):
            with self.subTest(name=name):
                self.set_name(name)
                self.assertEqual(self.detach(), "")

    def test_detached_fixes_a_wrong_no_pr_name_and_a_review_of_another_pr(self):
        for name in ("shop-api - cart totals (no PR)", "shop-api - review login (approved bob's PR #8)"):
            with self.subTest(name=name):
                self.set_name(name)
                self.assertIn("(alice's PR #88)", self.detach())

    def test_detached_does_not_hide_a_real_milestone(self):
        cmd = f"gh pr merge 41 && git worktree add --detach /tmp/x {self.sha}"
        self.assertIn("(PR #41 merged)", self.hook(bash(cmd)))

    def test_branch_from_someone_elses_pr_is_a_review(self):
        self.git("checkout", "-q", "-b", "look", "origin/cart")
        hint = self.hook(bash("git checkout -b look origin/cart"))
        self.assertIn("`/rename shop-api - review ABC-77 <task> (alice's PR #88)`", hint)

    def test_branch_from_a_fetched_pull_ref_is_a_review(self):
        self.git("update-ref", "refs/heads/pr-88", self.sha)  # git fetch origin pull/88/head:pr-88
        self.assertIn("(alice's PR #88)", self.hook(bash("git worktree add /tmp/pr88 pr-88")))

    def test_enter_detached_worktree_by_path(self):
        wt = os.path.join(self.tmp.name, "pr88")
        self.git("worktree", "add", "-q", "--detach", wt, self.sha)
        payload = {"tool_name": "EnterWorktree", "tool_input": {"path": wt}, "tool_response": "ok"}
        self.assertIn("(alice's PR #88)", self.hook(payload))

    def test_submitted_review_names_the_author_and_ticket(self):
        hint = self.hook(bash("gh pr review 88 --approve"))
        self.assertIn("`/rename shop-api - review ABC-77 <task> (approved alice's PR #88)`", hint)

    def test_submitted_review_looks_in_the_repo_it_names(self):
        self.hook(bash("gh pr review 88 --approve -R o/other"))
        self.assertIn("pr view 88 --repo o/other", " ".join(self.gh_calls()))
        self.hook(
            {
                "tool_name": "mcp__github__create_pull_request_review",
                "tool_input": {"owner": "o", "repo": "third", "pullNumber": 88, "event": "APPROVE"},
                "tool_response": [],
            }
        )
        self.assertIn("pr view 88 --repo o/third", " ".join(self.gh_calls()))

    def test_merge_keeps_the_author_from_the_name(self):
        self.set_name("shop-api - review ABC-77 cart totals (approved alice's PR #88)")
        self.assertIn("review ABC-77 <task> (alice's PR #88 merged)", self.hook(bash("gh pr merge 88")))

    def test_suggest_in_a_detached_worktree(self):
        wt = os.path.join(self.tmp.name, "pr88")
        self.git("worktree", "add", "-q", "--detach", wt, self.sha)
        env = dict(self.env, FAKE_GH_NO_CURRENT="1")
        proc = self.run_script("suggest", "--cwd", wt, "--task", "alice's PR 88 cart totals", env=env)
        self.assertEqual(json.loads(proc.stdout)["name"], "shop-api - review ABC-77 cart totals (alice's PR #88)")


class ReviewRequestHookTest(Base):
    """A prompt that asks for a review and links the PR names the session at once, without guessing from commits."""

    URL = "https://github.com/o/shop-api/pull/88"
    REVIEW = "`/rename shop-api - review ABC-77 <task> (alice's PR #88)`"

    def setUp(self):
        super().setUp()
        self.git("remote", "add", "origin", "git@github.com:o/shop-api.git")
        bindir = os.path.join(self.tmp.name, "bin")
        os.makedirs(bindir)
        with open(os.path.join(bindir, "gh"), "w", encoding="utf-8") as fh:
            fh.write(FAKE_GH)
        os.chmod(os.path.join(bindir, "gh"), 0o755)
        self.log = os.path.join(self.tmp.name, "gh.log")
        pr = {"number": 88, "state": "OPEN", "isDraft": False, "title": "ABC-77 cart totals", "headRefName": "cart"}
        self.env = dict(
            self.env,
            PATH=bindir + os.pathsep + self.env.get("PATH", ""),
            FAKE_GH_LOG=self.log,
            FAKE_GH_LOGIN="me",
            FAKE_GH_PR=json.dumps(dict(pr, author={"login": "alice"}, reviews=[])),
        )

    def ask(self, prompt):
        return self.hook({"prompt": prompt})

    def test_review_request_with_a_link(self):
        for prompt in (
            f"/tkrisztian95-skills:pr-review {self.URL}",
            f"/pr-review {self.URL}/files",
            "/pr-review 88",
            "/pr-review #88",
            f"/pr-findings {self.URL}",
            f"/pr-quiz {self.URL}",
            f"/some-plugin:code-review {self.URL}",
            f"please review {self.URL}",
            f"{self.URL} can you do a review?",
        ):
            with self.subTest(prompt=prompt):
                hint = self.ask(prompt)
                self.assertIn(self.REVIEW, hint)
                self.assertIn("--kind review --pr 88", hint)

    def test_still_a_review_when_github_does_not_answer(self):
        self.env["FAKE_GH_ERROR"] = 'Post "https://api.github.com/graphql": unexpected EOF'
        hint = self.ask(f"/pr-review {self.URL}")
        self.assertIn("`/rename shop-api - review <task> (reviewing PR #88)`", hint)
        self.assertIn('--kind review --status "reviewing PR #88"', hint)

    def test_my_own_pr_is_not_a_review(self):
        self.env["FAKE_GH_LOGIN"] = "alice"
        self.assertEqual(self.ask(f"/pr-findings {self.URL}"), "")
        self.assertEqual(self.ask(f"review {self.URL}"), "")

    def test_other_prompts_are_quiet_without_gh_call(self):
        for prompt in (
            f"/tkrisztian95-skills:pr-ask-review {self.URL}",
            f"/address-review {self.URL}",
            f"/self-review {self.URL}",
            f"/pr-review-stats {self.URL}",
            f"self review {self.URL}",
            f"review my PR {self.URL}",
            f"what does {self.URL} change?",
            "review this",
            "/pr-review",
            f"review {self.URL} and https://github.com/o/shop-api/pull/89",
            "review https://github.com/o/other/pull/88",
            f"<task-notification><event>review: alice: {self.URL}</event></task-notification>",
            f"review {self.URL} " + "x " * 400,
        ):
            with self.subTest(prompt=prompt[:60]):
                self.assertEqual(self.ask(prompt), "")
        self.assertFalse(os.path.exists(self.log))

    def test_quiet_when_the_name_fits_or_the_session_holds_other_work(self):
        for name in (
            "shop-api - review ABC-77 cart totals (alice's PR #88)",
            "shop-api - ABC-1 login (implementing, draft PR #3)",
            "shop-api - game plan checkout redesign (planning)",
        ):
            with self.subTest(name=name):
                self.set_name(name)
                self.assertEqual(self.ask(f"/pr-review {self.URL}"), "")

    def test_renames_a_wrong_or_finished_name(self):
        for name in ("shop-api - cart totals (no PR)", "shop-api - ABC-1 login (PR #3 merged)"):
            with self.subTest(name=name):
                self.set_name(name)
                self.assertIn(self.REVIEW, self.ask(f"/pr-review {self.URL}"))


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


def tool(name):
    return {"tool_name": name, "tool_input": {}, "tool_response": {}}


class PhaseHookTest(Base):
    """A work name says what the session does now: `(planning, no PR)`, `(fixing review, draft PR #42)`.

    A fake gh says the checked-out branch holds draft PR #5, and logs each call.
    """

    def setUp(self):
        super().setUp()
        bindir = os.path.join(self.tmp.name, "bin")
        os.makedirs(bindir)
        with open(os.path.join(bindir, "gh"), "w", encoding="utf-8") as fh:
            fh.write(FAKE_GH)
        os.chmod(os.path.join(bindir, "gh"), 0o755)
        self.log = os.path.join(self.tmp.name, "gh.log")
        pr = {"number": 5, "state": "OPEN", "isDraft": True, "title": "ABC-5 cart", "headRefName": "abc-5-cart"}
        self.env = dict(
            self.env,
            PATH=bindir + os.pathsep + self.env.get("PATH", ""),
            FAKE_GH_LOG=self.log,
            FAKE_GH_LOGIN="me",
            FAKE_GH_PR=json.dumps(dict(pr, author={"login": "me"}, reviews=[])),
        )

    def gh_calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log, encoding="utf-8") as fh:
            return fh.read().splitlines()

    def test_plan_mode_on_default_branch_is_planning_no_pr_without_gh_call(self):
        hint = self.hook(tool("EnterPlanMode"))
        self.assertIn("`/rename shop-api - <task> (planning, no PR)`", hint)
        self.assertIn('--kind work --phase "planning" --status "no PR"', hint)
        self.assertEqual(self.gh_calls(), [])

    def test_exit_plan_mode_moves_to_implementing_and_keeps_pr_status(self):
        self.set_name("shop-api - ABC-690 agent access gate (planning, no PR)")
        hint = self.hook(tool("ExitPlanMode"))
        self.assertIn("`/rename shop-api - ABC-690 <task> (implementing, no PR)`", hint)
        self.assertIn("moved to the `implementing` phase", hint)
        self.assertEqual(self.gh_calls(), [])  # the PR status came from the name

    def test_skill_phase_on_a_branch_reads_pr_status_from_gh(self):
        self.git("checkout", "-q", "-b", "abc-5-cart")
        hint = self.hook(skill("tkrisztian95-skills:address-review"))
        self.assertIn("`/rename shop-api - ABC-5 <task> (fixing review, draft PR #5)`", hint)
        self.assertIn('--phase "fixing review" --status "draft PR #5"', hint)

    def test_quiet_when_gh_cannot_say_whether_there_is_a_pr(self):
        self.git("checkout", "-q", "-b", "abc-5-cart")
        self.env["FAKE_GH_ERROR"] = 'Post "https://api.github.com/graphql": unexpected EOF'
        self.assertEqual(self.hook(tool("ExitPlanMode")), "")
        self.assertEqual(len(self.gh_calls()), 1)  # no second wait on a connection that just failed
        self.set_name("shop-api - ABC-5 cart (planning, draft PR #5)")
        self.assertIn("(implementing, draft PR #5)", self.hook(tool("ExitPlanMode")))  # the name knows the PR

    def test_quiet_on_someone_elses_branch(self):
        self.git("checkout", "-q", "-b", "abc-5-cart")
        self.env["FAKE_GH_LOGIN"] = "bob"
        self.assertEqual(self.hook(skill("superpowers:systematic-debugging")), "")

    def test_no_pr_when_gh_says_so_or_cannot_be_asked(self):
        self.git("checkout", "-q", "-b", "abc-5-cart")
        for error in (
            'no pull requests found for branch "abc-5-cart"',
            "no git remotes found",
            "none of the git remotes configured for this repository point to a known GitHub host.",
            "To get started with GitHub CLI, please run:  gh auth login",
        ):
            with self.subTest(error=error):
                self.env["FAKE_GH_ERROR"] = error
                self.assertIn("(implementing, no PR)", self.hook(tool("ExitPlanMode")))

    def test_skill_names_map_to_phases(self):
        self.assertIn("(planning, no PR)", self.hook(skill("superpowers:brainstorming")))
        self.assertIn("(fixing CI, no PR)", self.hook(skill("ci-triage")))
        self.assertIn("(debugging, no PR)", self.hook(skill("superpowers:systematic-debugging")))
        self.assertIn("(self-review, no PR)", self.hook(skill("tkrisztian95-skills:self-review")))
        self.assertEqual(self.hook(skill("tkrisztian95-skills:open-pr")), "")

    def test_quiet_when_phase_already_named(self):
        self.set_name("shop-api - ABC-5 cart (fixing review, draft PR #5)")
        self.assertEqual(self.hook(skill("address-review")), "")

    def test_quiet_in_review_plan_and_investigate_sessions_and_after_merge(self):
        for name in (
            "shop-api - review ABC-7 cart totals (approved PR #88)",
            "shop-api - game plan ABC-300 checkout redesign (planning)",
            "shop-api - slow checkout (investigating)",
            "shop-api - ABC-5 cart (PR #5 merged)",
        ):
            self.set_name(name)
            self.assertEqual(self.hook(tool("EnterPlanMode")), "", name)

    def test_pr_event_keeps_phase_slot_and_names_current_phase(self):
        self.set_name("shop-api - ABC-12 add login (implementing, no PR)")
        hint = self.hook(bash("gh pr create --draft --title 'ABC-12 x'", "https://github.com/o/r/pull/77\n"))
        self.assertIn("`/rename shop-api - ABC-12 <task> (<phase>, draft PR #77)`", hint)
        self.assertIn("The current phase is `implementing`", hint)

    def test_pr_event_quiet_when_phased_name_already_has_status(self):
        self.set_name("shop-api - ABC-12 add login (self-review, draft PR #77)")
        self.assertEqual(
            self.hook(bash("gh pr create --draft --title 'ABC-12 x'", "https://github.com/o/r/pull/77\n")), ""
        )

    def test_merge_has_no_phase_slot(self):
        self.set_name("shop-api - ABC-12 add login (fixing review, PR #77 in review)")
        hint = self.hook(bash("gh pr merge 77"))
        self.assertIn("<task> (PR #77 merged)`", hint)
        self.assertNotIn("<phase>", hint)

    def test_new_branch_quiet_when_name_is_phased_work_name(self):
        self.set_name("shop-api - ABC-1 login (implementing, no PR)")
        self.assertEqual(self.hook(bash("git checkout -b abc-2-next")), "")


class EarlierPrsTest(Base):
    """A session that goes on after its PR keeps that PR in the name: `(draft PR #45, after #42)`."""

    def suggest(self, *args, env=None):
        proc = self.run_script("suggest", "--cwd", self.repo, *args, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def fake_gh(self, **extra):
        bindir = os.path.join(self.tmp.name, "bin")
        os.makedirs(bindir, exist_ok=True)
        with open(os.path.join(bindir, "gh"), "w", encoding="utf-8") as fh:
            fh.write(FAKE_GH)
        os.chmod(os.path.join(bindir, "gh"), 0o755)
        return dict(self.env, PATH=bindir + os.pathsep + self.env.get("PATH", ""), FAKE_GH_LOGIN="me", **extra)

    def test_branch_after_a_merge_is_a_follow_up(self):
        self.set_name("shop-api - ABC-1 login (PR #42 merged)")
        hint = self.hook(bash("git checkout -b abc-2-next"))
        self.assertIn("`/rename shop-api - ABC-2 <task> (<phase>, no PR, after #42)`", hint)
        self.assertIn('--kind work --status "no PR"', hint)

    def test_next_pr_folds_the_one_in_the_name(self):
        created = bash("gh pr create --draft --title 'ABC-1 x'", "https://github.com/o/r/pull/45\n")
        for name, shown in (
            ("shop-api - ABC-1 login (PR #42 merged)", "draft PR #45, after #42"),
            ("shop-api - ABC-1 login (self-review, draft PR #42)", "draft PR #45, after #42"),
            ("shop-api - ABC-1 login (implementing, no PR, after #42)", "draft PR #45, after #42"),
            ("[work] shop-api - login (PR #43 closed, after #41, #42)", "draft PR #45, after #41, #42, #43"),
        ):
            self.set_name(name)
            self.assertIn(f"(<phase>, {shown})`", self.hook(created), name)

    def test_later_events_keep_the_trail_and_repeat_nothing(self):
        self.set_name("shop-api - ABC-1 login (self-review, draft PR #45, after #42)")
        self.assertIn("(<phase>, PR #45 in review, after #42)`", self.hook(bash("gh pr ready 45")))
        self.assertIn("<task> (PR #45 merged, after #42)`", self.hook(bash("gh pr merge 45")))
        self.assertIn("(PR #N merged, after #42)`", self.hook(bash("gh pr merge --squash")))
        self.assertEqual(self.hook(bash("gh pr ready 45 --undo")), "")

    def test_merge_hint_applies_the_pr_it_shows(self):
        # The second PR never made it into the name, and the merge deleted its branch.
        self.set_name("shop-api - ABC-1 login (draft PR #42)")
        hint = self.hook(bash("gh pr merge 45 --squash --delete-branch"))
        self.assertIn("<task> (PR #45 merged, after #42)`", hint)
        self.assertIn('--kind work --status "PR #45 merged"`', hint)

    def test_event_on_an_earlier_pr_does_not_replace_the_newest(self):
        for status in ("draft PR #45, after #42", "planning, no PR, after #42", "PR #45 merged, after #42"):
            self.set_name(f"shop-api - ABC-1 login ({status})")
            self.assertEqual(self.hook(bash("gh pr merge 42")), "", status)

    def test_back_to_an_earlier_pr_once_the_newest_is_done(self):
        self.set_name("shop-api - ABC-1 login (PR #45 merged, after #42)")
        self.assertIn("PR #42 in review, after #45)`", self.hook(bash("gh pr ready 42")))

    def test_phase_change_keeps_the_trail(self):
        self.set_name("shop-api - ABC-1 login (planning, no PR, after #42)")
        hint = self.hook(tool("ExitPlanMode"))
        self.assertIn("`/rename shop-api - ABC-1 <task> (implementing, no PR, after #42)`", hint)
        self.assertIn('--phase "implementing" --status "no PR"', hint)
        self.assertEqual(self.hook(tool("EnterPlanMode")), "")

    def test_numbers_of_another_repo_or_a_review_are_not_folded(self):
        for name in ("docs-site - ABC-1 login (PR #42 merged)", "shop-api - review cart (PR #42 merged)"):
            self.set_name(name)
            hint = self.hook(bash("gh pr create -d", "https://github.com/o/r/pull/45\n"))
            self.assertIn("(<phase>, draft PR #45)`", hint, name)

    def test_suggest_folds_the_pr_in_the_name(self):
        self.set_name("shop-api - login (PR #42 merged)")
        out = self.suggest("--task", "login rate limit", "--phase", "planning", "--status", "no PR")
        self.assertEqual(out["name"], "shop-api - login rate limit (planning, no PR, after #42)")
        self.assertEqual((out["status"], out["earlier_prs"]), ("no PR", [42]))
        self.set_name(out["name"])
        out = self.suggest("--task", "login rate limit", "--status", "draft PR #45")
        self.assertEqual(out["name"], "shop-api - login rate limit (planning, draft PR #45, after #42)")
        self.set_name(out["name"])
        out = self.suggest("--task", out["name"].split(" - ")[1], "--status", "PR #45 merged")
        self.assertEqual(out["name"], "shop-api - login rate limit (PR #45 merged, after #42)")
        self.set_name(out["name"])
        self.assertTrue(self.suggest("--task", "login rate limit", "--status", "PR #45 merged")["up_to_date"])

    def test_after_flag_and_after_in_the_status(self):
        out = self.suggest("--task", "login", "--status", "draft PR #45", "--after", "#41, 42 45 42")
        self.assertEqual(out["name"], "shop-api - login (draft PR #45, after #41, #42)")
        out = self.suggest("--task", "login", "--status", "testing, draft PR #45, after #42")
        self.assertEqual(out["name"], "shop-api - login (testing, draft PR #45, after #42)")
        self.set_name(out["name"])
        out = self.suggest("--task", "login", "--status", "draft PR #45", "--after", "none")
        self.assertEqual(out["name"], "shop-api - login (testing, draft PR #45)")

    def test_default_branch_after_cleanup_keeps_the_pr_of_the_name(self):
        self.set_name("shop-api - login (draft PR #42, after #40)")
        pr = {"number": 42, "state": "MERGED", "title": "login", "author": {"login": "me"}, "reviews": []}
        env = self.fake_gh(FAKE_GH_PR=json.dumps(pr), FAKE_GH_NO_CURRENT="1")
        self.assertEqual(
            self.suggest("--task", "login", env=env)["name"], "shop-api - login (PR #42 merged, after #40)"
        )

    def test_no_answer_from_github_keeps_the_status_of_the_name(self):
        self.git("checkout", "-q", "-b", "login")
        self.set_name("shop-api - login (draft PR #42)")
        env = self.fake_gh(FAKE_GH_ERROR="unexpected EOF")
        self.assertEqual(self.suggest("--task", "login", env=env)["name"], "shop-api - login (draft PR #42)")

    def test_new_branch_without_a_pr_folds_the_pr_of_the_name(self):
        self.git("checkout", "-q", "-b", "login-tests")
        self.set_name("shop-api - login (PR #42 merged)")
        out = self.suggest("--task", "login tests", env=self.fake_gh())
        self.assertEqual(out["name"], "shop-api - login tests (no PR, after #42)")


class BucketTest(Base):
    """With TKRISZTIAN95_RENAME_BUCKET=1, the focus skill's bucket rules tag the name: `[work] shop-api - ...`."""

    def setUp(self):
        super().setUp()
        self.env["TKRISZTIAN95_RENAME_BUCKET"] = "1"

    def test_off_by_default(self):
        self.set_buckets([{"name": "work", "paths": [self.tmp.name]}])
        del self.env["TKRISZTIAN95_RENAME_BUCKET"]
        out = self.suggest("--task", "cart", "--status", "no PR")
        self.assertEqual(out["name"], "shop-api - cart (no PR)")
        self.assertIsNone(out["bucket"])
        self.assertIn("`/rename shop-api - <task> (planning, no PR)`", self.hook(tool("EnterPlanMode")))
        out = self.suggest("--task", "cart", "--status", "no PR", "--bucket", "work")
        self.assertEqual(out["name"], "[work] shop-api - cart (no PR)")  # the flag still sets it

    def set_buckets(self, buckets):
        os.makedirs(self.focus, exist_ok=True)
        with open(os.path.join(self.focus, "config.json"), "w", encoding="utf-8") as fh:
            json.dump({"buckets": buckets}, fh)

    def suggest(self, *args, cwd=None):
        proc = self.run_script("suggest", "--cwd", cwd or self.repo, *args)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_no_config_no_tag(self):
        out = self.suggest("--task", "cart", "--status", "no PR")
        self.assertEqual(out["name"], "shop-api - cart (no PR)")
        self.assertIsNone(out["bucket"])

    def test_longest_matching_bucket_tags_the_name(self):
        self.set_buckets(
            [
                {"name": "other", "paths": ["/nowhere"]},
                {"name": "work", "paths": [self.tmp.name]},
                {"name": "personal", "paths": [self.repo + "-not"]},
            ]
        )
        out = self.suggest("--task", "cart", "--phase", "planning", "--status", "no PR")
        self.assertEqual(out["name"], "[work] shop-api - cart (planning, no PR)")
        self.assertEqual(out["bucket"], "work")
        self.assertEqual(out["project"], "shop-api")

    def test_worktree_elsewhere_takes_the_main_checkouts_bucket(self):
        self.set_buckets([{"name": "personal", "paths": [self.repo]}])
        wt = os.path.join(self.tmp.name, "wt-abc-5")
        self.git("worktree", "add", "-q", wt, "-b", "abc-5-thing")
        out = self.suggest("--task", "thing", "--status", "no PR", cwd=wt)
        self.assertEqual(out["name"], "[personal] shop-api - ABC-5 thing (no PR)")

    def test_bucket_flag_overrides_and_none_hides(self):
        self.set_buckets([{"name": "work", "paths": [self.tmp.name]}])
        self.assertEqual(
            self.suggest("--task", "cart", "--status", "no PR", "--bucket", "personal")["name"],
            "[personal] shop-api - cart (no PR)",
        )
        self.assertEqual(
            self.suggest("--task", "cart", "--status", "no PR", "--bucket", "none")["name"], "shop-api - cart (no PR)"
        )

    def test_review_and_plan_names_keep_their_lead_word(self):
        self.set_buckets([{"name": "work", "paths": [self.tmp.name]}])
        out = self.suggest("--kind", "plan", "--task", "checkout redesign", "--status", "planning")
        self.assertEqual(out["name"], "[work] shop-api - game plan checkout redesign (planning)")

    def test_hook_suggestion_carries_the_tag(self):
        self.set_buckets([{"name": "work", "paths": [self.tmp.name]}])
        hint = self.hook(bash("git checkout -b abc-130-rate-limit"))
        self.assertIn("`/rename [work] shop-api - ABC-130 <task> (<phase>, no PR)`", hint)
        self.assertIn("`/rename [work] shop-api - <task> (planning, no PR)`", self.hook(tool("EnterPlanMode")))

    def test_short_style_uses_one_char_or_the_shortest_unique_prefix(self):
        self.env["TKRISZTIAN95_RENAME_BUCKET"] = "short"
        self.set_buckets([{"name": "work", "paths": [self.tmp.name]}, {"name": "personal", "paths": ["/nowhere"]}])
        out = self.suggest("--task", "cart", "--phase", "planning", "--status", "no PR")
        self.assertEqual(out["name"], "[w] shop-api - cart (planning, no PR)")
        self.assertEqual(out["bucket"], "work")  # the JSON keeps the full name
        self.assertIn("`/rename [w] shop-api - <task> (planning, no PR)`", self.hook(tool("EnterPlanMode")))
        self.set_buckets([{"name": "work", "paths": [self.tmp.name]}, {"name": "writing", "paths": ["/nowhere"]}])
        self.assertEqual(self.suggest("--task", "cart", "--status", "no PR")["name"], "[wo] shop-api - cart (no PR)")

    def test_full_style_and_unknown_value(self):
        self.set_buckets([{"name": "work", "paths": [self.tmp.name]}])
        self.env["TKRISZTIAN95_RENAME_BUCKET"] = "full"
        self.assertEqual(self.suggest("--task", "cart", "--status", "no PR")["name"], "[work] shop-api - cart (no PR)")
        self.env["TKRISZTIAN95_RENAME_BUCKET"] = "yes-please"
        self.assertEqual(self.suggest("--task", "cart", "--status", "no PR")["name"], "shop-api - cart (no PR)")

    def test_bad_config_is_no_tag(self):
        os.makedirs(self.focus, exist_ok=True)
        with open(os.path.join(self.focus, "config.json"), "w", encoding="utf-8") as fh:
            fh.write("{not json")
        self.assertEqual(self.suggest("--task", "cart", "--status", "no PR")["name"], "shop-api - cart (no PR)")


class OtherRepoTest(Base):
    """Work started in another repo from this session, and a session that turns out to be the wrong one."""

    def setUp(self):
        super().setUp()
        self.other = os.path.join(self.tmp.name, "docs-site")
        os.makedirs(self.other)
        subprocess.run(["git", "-C", self.other, "init", "-q", "-b", "main"], check=True)

    def test_worktree_in_another_repo_is_named_after_that_repo(self):
        for command in (
            f"cd {self.other} && git worktree add ../docs-site-ABC-603 -b feature/ABC-603-states",
            f"git -C {self.other} checkout -b feature/ABC-603-states",
        ):
            with self.subTest(command=command):
                hint = self.hook(bash(command))
                self.assertIn("`/rename docs-site - ABC-603 <task> (<phase>, no PR)`", hint)
                self.assertIn(f"--ticket 'ABC-603' --cwd {self.other}", hint)
                self.assertNotIn("shop-api", hint.split("apply")[0])

    def test_own_repo_keeps_its_name_after_a_look_elsewhere(self):
        for command in (
            f"cd {self.other} && git status; cd {self.repo} && git checkout -b abc-1-x",
            f"(cd {self.other} && ls); git checkout -b abc-1-x",
            "cd /no/such/folder && git checkout -b abc-1-x",
        ):
            with self.subTest(command=command):
                hint = self.hook(bash(command))
                self.assertIn("`/rename shop-api - ABC-1 <task>", hint)
                self.assertNotIn("--cwd", hint)

    def test_wrong_session_prompt_suggests_the_obsolete_name(self):
        for prompt in (
            "wrong session, give me a handoff",
            "oh, Wrong repo",
            "why didn't the gate catch that I'm in the wrong place?",
            "why the gate didnt catch this im in wrong place?",
        ):
            with self.subTest(prompt=prompt):
                hint = self.hook({"prompt": prompt})
                self.assertIn("`/rename OBSOLETE - <TICKET> <task> (now in <repo>)`", hint)
                self.assertIn("--kind obsolete", hint)

    def test_other_prompts_are_quiet(self):
        for prompt in (
            "the file is in the wrong folder",
            "this is wrong, fix it",
            "wrong session " + "x" * 400,
            "<task-notification>wrong session</task-notification>",
        ):
            with self.subTest(prompt=prompt):
                self.assertEqual(self.hook({"prompt": prompt}), "")

    def test_quiet_once_the_session_is_marked(self):
        for name in ("OBSOLETE - ABC-603 error states (now in docs-site)", "obsolete"):
            self.set_name(name)
            self.assertEqual(self.hook({"prompt": "wrong session"}), "", name)
            self.assertEqual(self.hook({"tool_name": "EnterPlanMode", "tool_input": {}}), "", name)

    def test_new_work_in_an_obsolete_session_does_not_keep_its_words(self):
        self.set_name("OBSOLETE - ABC-603 error states (now in docs-site)")
        hint = self.hook(bash("git checkout -b abc-9-other"))
        self.assertIn("`/rename shop-api - ABC-9 <task> (<phase>, no PR)`", hint)
        self.assertNotIn("keep them", hint)

    def suggest(self, *args):
        proc = self.run_script("suggest", "--kind", "obsolete", "--cwd", self.repo, *args)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_obsolete_kind(self):
        out = self.suggest("--task", "ABC-603 editorial error states", "--ticket", "ABC-603", "--to", "~/x/docs-site/")
        self.assertEqual(out["rename"], "/rename OBSOLETE - ABC-603 editorial error states (now in docs-site)")
        self.assertEqual(self.suggest("--task", "try things")["name"], "OBSOLETE - try things")
        self.assertEqual(self.suggest()["name"], "OBSOLETE")

    def test_obsolete_kind_reuses_the_current_name(self):
        self.set_name("[p] shop-api - ABC-603 error states (planning, no PR)")
        self.assertEqual(
            self.suggest("--to", "docs-site")["name"], "OBSOLETE - ABC-603 error states (now in docs-site)"
        )
        self.set_name("shop-api - game plan ABC-7 checkout redesign (plan published)")
        self.assertEqual(self.suggest()["name"], "OBSOLETE - ABC-7 checkout redesign")

    def test_apply_obsolete(self):
        proc = self.run_script("apply", "--kind", "obsolete", "--task", "error states", "--to", "docs-site")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["current"], "OBSOLETE - error states (now in docs-site)")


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

    def test_phase_leads_the_status(self):
        self.git("checkout", "-q", "-b", "abc-690-gate")
        out = self.suggest("--task", "agent access gate", "--phase", "planning", "--status", "no PR")
        self.assertEqual(out["name"], "shop-api - ABC-690 agent access gate (planning, no PR)")
        self.assertEqual(out["phase"], "planning")
        self.assertEqual(out["status"], "no PR")

    def test_phase_inside_status_is_split(self):
        out = self.suggest("--task", "cart", "--status", "fixing review, draft PR #5")
        self.assertEqual(out["name"], "shop-api - cart (fixing review, draft PR #5)")
        self.assertEqual(out["phase"], "fixing review")

    def test_phase_kept_from_current_name_and_dropped_with_none(self):
        self.set_name("shop-api - cart (implementing, no PR)")
        out = self.suggest("--task", "cart", "--status", "draft PR #5")
        self.assertEqual(out["name"], "shop-api - cart (implementing, draft PR #5)")
        out = self.suggest("--task", "cart", "--status", "no PR", "--phase", "none")
        self.assertEqual(out["name"], "shop-api - cart (no PR)")

    def test_phase_dropped_after_merge_and_for_other_kinds(self):
        out = self.suggest("--task", "cart", "--phase", "testing", "--status", "PR #5 merged")
        self.assertEqual(out["name"], "shop-api - cart (PR #5 merged)")
        out = self.suggest("--kind", "investigate", "--task", "slow checkout", "--phase", "debugging")
        self.assertEqual(out["name"], "shop-api - slow checkout (investigating)")

    def test_phase_is_cleaned(self):
        out = self.suggest("--task", "cart", "--phase", "fixing (review), now please", "--status", "no PR")
        self.assertEqual(out["phase"], "fixing review now")

    def test_task_strips_a_phased_status(self):
        out = self.suggest("--task", "cart totals (planning, no PR)", "--status", "no PR")
        self.assertEqual(out["task"], "cart totals")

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
        self.assertEqual(out["name"], "shop-api - review ABC-61 resize the image grid (alice's PR #512)")

    def test_review_status_follows_my_latest_verdict(self):
        cases = [
            ([("me", "COMMENTED")], "commented on alice's PR #512"),
            ([("me", "CHANGES_REQUESTED"), ("me", "COMMENTED")], "changes requested on alice's PR #512"),
            ([("me", "CHANGES_REQUESTED"), ("me", "APPROVED")], "approved alice's PR #512"),
            ([("me", "APPROVED"), ("me", "DISMISSED")], "alice's PR #512"),
            ([("bob", "APPROVED")], "alice's PR #512"),
        ]
        for reviews, status in cases:
            with self.subTest(reviews=reviews):
                self.pr(reviews=reviews)
                self.assertEqual(self.suggest("--pr", "512", "--task", "image grid")["status"], status)

    def test_merged_review_target(self):
        self.pr(state="MERGED", reviews=[("me", "APPROVED")])
        self.assertEqual(self.suggest("--pr", "512", "--task", "image grid")["status"], "alice's PR #512 merged")

    def test_checked_out_pr_of_someone_else_is_a_review(self):
        self.pr()
        out = self.suggest("--task", "image grid resize")
        self.assertEqual(out["name"], "shop-api - review ABC-61 image grid resize (alice's PR #512)")

    def test_bot_author_reads_as_a_plain_name(self):
        for login in ("app/dependabot", "dependabot[bot]"):
            with self.subTest(login=login):
                self.pr(author=login)
                self.assertEqual(self.suggest("--pr", "512", "--task", "bumps")["status"], "dependabot's PR #512")

    def test_forced_review_of_my_own_pr_names_no_author(self):
        self.pr(author="me")
        out = self.suggest("--kind", "review", "--pr", "512", "--task", "image grid")
        self.assertEqual(out["status"], "reviewing PR #512")

    def test_own_pr_stays_work(self):
        self.pr(author="me", isDraft=True)
        out = self.suggest("--task", "image grid resize")
        self.assertEqual(out["kind"], "work")
        self.assertEqual(out["name"], "shop-api - ABC-61 image grid resize (draft PR #512)")

    def test_own_pr_with_capitals_in_the_login_stays_work(self):
        self.env["FAKE_GH_LOGIN"] = "MeMyself"
        self.pr(author="MeMyself")
        self.assertEqual(self.suggest("--task", "image grid resize")["kind"], "work")

    def test_review_without_gh_falls_back_to_reviewing(self):
        self.env.pop("FAKE_GH_PR", None)
        out = self.suggest("--pr", "512", "--task", "image grid resize")
        self.assertEqual(out["name"], "shop-api - review image grid resize (reviewing PR #512)")


if __name__ == "__main__":
    unittest.main()
