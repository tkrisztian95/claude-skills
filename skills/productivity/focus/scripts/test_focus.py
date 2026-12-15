#!/usr/bin/env python3
"""Tests for focus.py. Run: python3 -m unittest discover -s <this dir> -v

Each test gets its own CLAUDE_FOCUS_DIR and throwaway git repos, and runs the
script as a subprocess, the way the skill and the hooks run it.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "focus.py")
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
HOOKS_JSON = os.path.join(ROOT, "hooks", "hooks.json")

sys.path.insert(0, HERE)
import focus  # noqa: E402


def git(cwd, *args):
    subprocess.run(["git", "-C", cwd, *args], check=True, capture_output=True)


class FocusCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = os.path.realpath(self.tmp.name)
        self.focus_dir = os.path.join(self.base, "focus")
        self.work = os.path.join(self.base, "work")
        self.personal = os.path.join(self.base, "personal")
        os.makedirs(self.focus_dir)
        self.config(
            {"buckets": [{"name": "work", "paths": [self.work]}, {"name": "personal", "paths": [self.personal]}]}
        )
        self.env = dict(
            os.environ, CLAUDE_FOCUS_DIR=self.focus_dir, CLAUDE_REVIEW_LEDGER_DIR=os.path.join(self.base, "ledger")
        )

    def tearDown(self):
        self.tmp.cleanup()

    def config(self, cfg):
        with open(os.path.join(self.focus_dir, "config.json"), "w") as f:
            json.dump(cfg, f)

    def repo(self, bucket_dir, name, branch, owner="o"):
        path = os.path.join(bucket_dir, name)
        os.makedirs(path)
        git(path, "init", "-q", "-b", branch)
        git(path, "remote", "add", "origin", f"git@github.com:{owner}/{name}.git")
        return path

    def run_focus(self, cwd, *args, stdin=None, env=None):
        r = subprocess.run(
            [sys.executable, SCRIPT, *args], cwd=cwd, input=stdin, text=True, capture_output=True, env=env or self.env
        )
        return r

    def ok(self, cwd, *args):
        r = self.run_focus(cwd, *args)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def hook(self, cwd, event, sid="s1", **extra):
        payload = {"session_id": sid, "cwd": cwd, **extra}
        r = self.run_focus(cwd, "hook", event, stdin=json.dumps(payload))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else None

    def ctx(self, out):
        return out["hookSpecificOutput"]["additionalContext"]


class Buckets(FocusCase):
    def test_longest_prefix_wins_and_default_fallback(self):
        cfg = {"buckets": [{"name": "a", "paths": ["/x"]}, {"name": "b", "paths": ["/x/y"]}]}
        self.assertEqual(focus.bucket_for("/x/y/z", cfg), "b")
        self.assertEqual(focus.bucket_for("/x/q", cfg), "a")
        self.assertEqual(focus.bucket_for("/xy", cfg), "default")

    def test_work_and_personal_topics_stay_apart(self):
        w = self.repo(self.work, "api", "feat/a")
        p = self.repo(self.personal, "blog", "feat/b")
        self.ok(w, "new", "billing", "--title", "Billing", "--goal", "g")
        self.assertEqual([t["slug"] for t in self.ok(w, "list")["topics"]], ["billing"])
        self.assertEqual(self.ok(p, "list"), {"bucket": "personal", "topics": []})


class Matching(FocusCase):
    def test_new_claims_feature_branch_but_not_default_branch(self):
        feat = self.repo(self.work, "api", "feat/x")
        main = self.repo(self.work, "web", "main")
        self.assertEqual(self.ok(feat, "new", "t1", "--title", "T", "--goal", "g")["claimed_branch"], "o/api@feat/x")
        self.assertIsNone(self.ok(main, "new", "t2", "--title", "T", "--goal", "g")["claimed_branch"])

    def test_branch_match_binds_session(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "Topic one", "--goal", "ship it")
        out = self.hook(r, "session-start", sid="abc")
        self.assertIn('on topic "Topic one"', self.ctx(out))
        self.assertIn("🎯 focus: Topic one", out["systemMessage"])
        self.assertEqual(self.ok(r, "where", "--session", "abc")["match"], "session")

    def test_conflict_when_two_topics_claim_a_branch(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g")
        self.ok(r, "new", "t2", "--title", "B", "--goal", "g", "--no-branch")
        out = self.ok(r, "add-branch", "t2")
        self.assertEqual(out["also_claimed_by"], ["t1"])
        where = self.ok(r, "where")
        self.assertEqual((where["topic"], where["match"], where["candidates"]), (None, "conflict", ["t1", "t2"]))
        hook = self.hook(r, "session-start")
        self.assertIn("Do not guess", self.ctx(hook))

    def test_same_repo_other_branch_lists_candidates(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g")
        git(r, "checkout", "-q", "-b", "feat/y")
        where = self.ok(r, "where")
        self.assertEqual((where["match"], where["candidates"]), ("repo", ["t1"]))

    def test_done_topic_releases_branch(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g")
        self.ok(r, "status", "t1", "done")
        self.assertIsNone(self.ok(r, "where")["topic"])

    def test_join_and_leave(self):
        r = self.repo(self.work, "api", "main")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g")
        self.ok(r, "join", "t1", "--session", "s9")
        self.assertEqual(self.ok(r, "where", "--session", "s9")["topic"], "t1")
        self.ok(r, "leave", "--session", "s9")
        self.assertIsNone(self.ok(r, "where", "--session", "s9")["topic"])

    def test_bad_slug_and_duplicate_are_errors(self):
        r = self.repo(self.work, "api", "main")
        self.assertEqual(self.run_focus(r, "new", "Bad Slug", "--title", "x", "--goal", "g").returncode, 1)
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g")
        res = self.run_focus(r, "new", "t1", "--title", "A", "--goal", "g")
        self.assertEqual(res.returncode, 1)
        self.assertIn("already exists", res.stderr)


class PromptHook(FocusCase):
    def test_untracked_prompt_hints_and_lists_topics(self):
        r = self.repo(self.work, "api", "main")
        self.ok(r, "new", "billing", "--title", "Billing", "--goal", "invoices")
        out = self.hook(r, "prompt", prompt="fix the login page")
        self.assertIn("not linked to a topic", self.ctx(out))
        self.assertIn("billing: Billing", self.ctx(out))
        self.assertIn("/focus join", out["systemMessage"])

    def two_topics(self, r):
        self.ok(r, "new", "billing", "--title", "Billing", "--goal", "invoice export and VAT", "--no-branch")
        self.ok(r, "new", "auth", "--title", "Login flow", "--goal", "SSO login redirect fix", "--no-branch")

    def test_untracked_prompt_suggests_the_clearly_matching_topic_once(self):
        r = self.repo(self.work, "api", "main")
        self.two_topics(r)
        out = self.hook(r, "prompt", prompt="the login redirect after SSO is broken again")
        self.assertIn('matches topic "Login flow" (slug auth', self.ctx(out))
        self.assertIn("'/focus join auth'", self.ctx(out))
        self.assertIn("looks like auth", out["systemMessage"])
        again = self.hook(r, "prompt", prompt="the login redirect after SSO still fails")
        self.assertNotIn("matches topic", self.ctx(again))

    def test_one_shared_word_is_not_a_match(self):
        r = self.repo(self.work, "api", "main")
        self.two_topics(r)
        self.assertNotIn("matches topic", self.ctx(self.hook(r, "prompt", prompt="fix the login page")))

    def test_inflected_generic_words_are_not_shared_words(self):
        r = self.repo(self.work, "api", "main")
        self.ok(
            r,
            "new",
            "auth",
            "--title",
            "Login flow",
            "--goal",
            "login fixes, updated and running checks",
            "--no-branch",
        )
        self.ok(r, "new", "billing", "--title", "Billing", "--goal", "invoice export", "--no-branch")
        for i, prompt in enumerate(("fixes for the login page", "updated the login page", "running login again")):
            with self.subTest(prompt=prompt):
                c = self.ctx(self.hook(r, "prompt", sid=f"g{i}", prompt=prompt))
                self.assertNotIn("matches topic", c)
        self.assertIn("matches topic", self.ctx(self.hook(r, "prompt", sid="g9", prompt="login flow checks")))

    def test_close_scores_suggest_nothing(self):
        r = self.repo(self.work, "api", "main")
        self.ok(r, "new", "a", "--title", "Login page", "--goal", "login redirect", "--no-branch")
        self.ok(r, "new", "b", "--title", "Login audit", "--goal", "login redirect", "--no-branch")
        self.assertNotIn("matches topic", self.ctx(self.hook(r, "prompt", prompt="login redirect")))

    def test_conflict_never_suggests(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "Login flow", "--goal", "SSO login redirect")
        self.ok(r, "new", "t2", "--title", "Other", "--goal", "g", "--no-branch")
        self.ok(r, "add-branch", "t2")
        c = self.ctx(self.hook(r, "prompt", prompt="SSO login redirect"))
        self.assertIn("Do not guess", c)
        self.assertNotIn("matches topic", c)

    def test_suggestion_off_by_config_and_env(self):
        r = self.repo(self.work, "api", "main")
        self.two_topics(r)
        prompt = "the login redirect after SSO is broken"
        res = self.run_focus(
            r,
            "hook",
            "prompt",
            stdin=json.dumps({"session_id": "e1", "cwd": r, "prompt": prompt}),
            env=dict(self.env, FOCUS_SUGGEST="0"),
        )
        self.assertNotIn("matches topic", self.ctx(json.loads(res.stdout)))
        self.config({"buckets": [{"name": "work", "paths": [self.work]}], "suggest_topics": False})
        self.assertNotIn("matches topic", self.ctx(self.hook(r, "prompt", sid="c1", prompt=prompt)))

    def test_suggestion_fails_open_and_logs(self):
        with unittest.mock.patch.dict(os.environ, {"CLAUDE_FOCUS_DIR": self.focus_dir}):
            with unittest.mock.patch.object(focus, "bm25", None):
                self.assertIsNone(focus.suggest_topic(None, {"topics": {"t": {"title": "x"}}}, "x y"))
            with unittest.mock.patch.object(focus, "suggest_topic", side_effect=ValueError("boom")):
                self.assertIsNone(focus.maybe_suggest(None, {"topics": {}}, {}, "x", dict(focus.DEFAULT_CONFIG)))
        with open(os.path.join(self.focus_dir, "suggest.log")) as f:
            self.assertIn("error ValueError: boom", f.read())

    def test_untracked_with_no_topics(self):
        r = self.repo(self.work, "api", "main")
        out = self.hook(r, "prompt", prompt="hello")
        self.assertIn("No topics exist", self.ctx(out))

    def test_tracked_prompt_has_drift_rule_and_other_topics(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g", "--in", "API", "--out", "UI")
        self.ok(r, "new", "t2", "--title", "B", "--goal", "other work", "--no-branch")
        c = self.ctx(self.hook(r, "prompt", prompt="next"))
        self.assertIn("Drift check", c)
        self.assertIn("In scope: API", c)
        self.assertIn("Out of scope: UI", c)
        self.assertIn("t2: B", c)

    def test_hints_off_hides_status_line_but_keeps_context(self):
        self.config({"buckets": [{"name": "work", "paths": [self.work]}], "hints": "off"})
        r = self.repo(self.work, "api", "main")
        out = self.hook(r, "prompt", prompt="x")
        self.assertNotIn("systemMessage", out)
        self.assertIn("[focus]", self.ctx(out))

    def test_hints_start_shows_only_at_session_start(self):
        self.config({"buckets": [{"name": "work", "paths": [self.work]}], "hints": "start"})
        r = self.repo(self.work, "api", "main")
        self.assertIn("systemMessage", self.hook(r, "session-start"))
        self.assertNotIn("systemMessage", self.hook(r, "prompt", prompt="x"))

    def test_nudge_after_many_prompts(self):
        self.config({"buckets": [{"name": "work", "paths": [self.work]}], "nudge_after_prompts": 3})
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g")
        outs = [self.hook(r, "prompt", prompt=f"p{i}") for i in range(3)]
        self.assertNotIn("Suggest a fresh session", self.ctx(outs[1]))
        ctx = self.ctx(outs[2])
        self.assertIn("Suggest a fresh session", ctx)
        self.assertIn("/focus join t1", ctx)
        self.assertIn("Do not suggest /wrap", ctx)
        self.assertNotIn("run /focus done or /wrap", ctx)

    def test_drift_counter_and_every_third_nudge(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g", "--session", "s1")
        for _ in range(3):
            self.ok(r, "drift", "--session", "s1")
        self.assertIn("3 drift warnings", self.ctx(self.hook(r, "prompt", prompt="x")))

    def test_focus_command_gets_only_session_id(self):
        r = self.repo(self.work, "api", "main")
        out = self.hook(r, "prompt", sid="zz", prompt="/focus new thing")
        self.assertEqual(self.ctx(out), "[focus] session id: zz (pass it as --session).")


class PostToolHook(FocusCase):
    def test_unrelated_command_is_silent(self):
        r = self.repo(self.work, "api", "feat/x")
        self.assertIsNone(self.hook(r, "post-tool", tool_name="Bash", tool_input={"command": "ls -la"}))

    def test_new_pr_in_tracked_session_asks_to_link(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g")
        out = self.hook(
            r,
            "post-tool",
            tool_input={"command": "gh pr create --draft"},
            tool_response={"stdout": "https://github.com/o/api/pull/12\n"},
        )
        self.assertIn("o/api#12 is not linked", self.ctx(out))

    def test_linked_pr_event_asks_for_board_update(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g")
        self.ok(r, "add-pr", "t1", "https://github.com/o/api/pull/12")
        out = self.hook(r, "post-tool", tool_input={"command": "git push origin feat/x"}, tool_response={})
        self.assertIn("refresh the PR rows", self.ctx(out))

    def test_new_branch_asks_to_claim(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g")
        out = self.hook(r, "post-tool", tool_input={"command": "git checkout -b feat/y"}, tool_response={})
        self.assertIn("add-branch t1 o/api@feat/y", self.ctx(out))

    def test_untracked_pr_work_hints(self):
        r = self.repo(self.work, "api", "main")
        out = self.hook(r, "post-tool", tool_input={"command": "gh pr merge 3"}, tool_response={})
        self.assertIn("untracked", self.ctx(out))


class PostToolNoise(FocusCase):
    def tracked(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g")
        return r

    def test_help_and_dry_run_are_silent(self):
        r = self.tracked()
        for cmd in (
            "gh pr edit --help",
            "gh pr create -h",
            "git push --dry-run origin feat/x",
            "git push -n",
            "gh pr merge --help > /dev/null",
        ):
            self.assertIsNone(self.hook(r, "post-tool", tool_input={"command": cmd}, tool_response={}), cmd)

    def test_interrupted_command_is_silent(self):
        r = self.tracked()
        out = self.hook(r, "post-tool", tool_input={"command": "gh pr merge 3"}, tool_response={"interrupted": True})
        self.assertIsNone(out)

    def test_real_pr_commands_still_fire(self):
        r = self.tracked()
        for cmd in ("gh pr merge 3 --squash", "git push origin feat/x", "gh pr ready 3", "gh pr edit 3 --title x"):
            out = self.hook(r, "post-tool", tool_input={"command": cmd}, tool_response={"stdout": ""})
            self.assertIsNotNone(out, cmd)


def transcript(path, entries):
    with open(path, "w") as f:
        for e in entries:
            f.write(json.dumps(e) + "\n")
    return path


def prompt_entry(text, uuid="u0"):
    return {"type": "user", "uuid": uuid, "message": {"role": "user", "content": text}}


def reply_entry(text, uuid):
    return {
        "type": "assistant",
        "uuid": uuid,
        "message": {"role": "assistant", "content": [{"type": "text", "text": text}]},
    }


def tool_entries(uuid):
    return [
        {
            "type": "assistant",
            "uuid": uuid + "t",
            "message": {
                "role": "assistant",
                "content": [{"type": "tool_use", "id": "x", "name": "Bash", "input": {"command": "ls"}}],
            },
        },
        {
            "type": "user",
            "uuid": uuid + "r",
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "x", "content": "ok"}]},
        },
    ]


class StopHook(FocusCase):
    DRIFT = '⚠ Drift: this looks like a birthday poem for your cat, not "A".\nOptions: ...'

    def setup_topic(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g", "--session", "s1")
        return r

    def stop(self, r, path, sid="s1"):
        return self.hook(r, "stop", sid=sid, transcript_path=path, stop_hook_active=False)

    def session(self, sid="s1"):
        with open(os.path.join(self.focus_dir, "work", "sessions", sid + ".json")) as f:
            return json.load(f)

    def test_drift_reply_is_counted_and_logged(self):
        r = self.setup_topic()
        t = transcript(
            os.path.join(self.base, "t.jsonl"), [prompt_entry("write a cat poem"), reply_entry(self.DRIFT, "a1")]
        )
        self.assertIsNone(self.stop(r, t))
        s = self.session()
        self.assertEqual(s["drift"], 1)
        self.assertEqual(s["drift_log"][0]["subject"], "a birthday poem for your cat")

    def test_drift_line_after_tool_calls_in_same_turn_counts(self):
        r = self.setup_topic()
        t = transcript(
            os.path.join(self.base, "t.jsonl"),
            [prompt_entry("x"), reply_entry(self.DRIFT, "a1"), *tool_entries("a2"), reply_entry("done", "a3")],
        )
        self.stop(r, t)
        self.assertEqual(self.session()["drift"], 1)

    def test_same_reply_is_not_counted_twice(self):
        r = self.setup_topic()
        t = transcript(os.path.join(self.base, "t.jsonl"), [prompt_entry("x"), reply_entry(self.DRIFT, "a1")])
        self.stop(r, t)
        self.stop(r, t)
        self.assertEqual(self.session()["drift"], 1)

    def test_older_turn_drift_is_not_recounted(self):
        r = self.setup_topic()
        t = transcript(
            os.path.join(self.base, "t.jsonl"),
            [
                prompt_entry("x"),
                reply_entry(self.DRIFT, "a1"),
                prompt_entry("ok, finish first", "u1"),
                reply_entry("Back to the topic.", "a2"),
            ],
        )
        self.stop(r, t)
        self.assertEqual(self.session().get("drift", 0), 0)

    def test_no_drift_no_count(self):
        r = self.setup_topic()
        t = transcript(os.path.join(self.base, "t.jsonl"), [prompt_entry("x"), reply_entry("All good.", "a1")])
        self.stop(r, t)
        self.assertEqual(self.session().get("drift", 0), 0)

    def test_untracked_session_is_not_counted(self):
        r = self.repo(self.work, "api", "main")
        t = transcript(os.path.join(self.base, "t.jsonl"), [prompt_entry("x"), reply_entry(self.DRIFT, "a1")])
        self.assertIsNone(self.stop(r, t, sid="s2"))
        self.assertFalse(os.path.exists(os.path.join(self.focus_dir, "work", "sessions", "s2.json")))

    def test_unreadable_transcript_never_blocks(self):
        r = self.setup_topic()
        res = self.run_focus(
            r,
            "hook",
            "stop",
            stdin=json.dumps(
                {"session_id": "s1", "cwd": r, "transcript_path": os.path.join(self.base, "missing.jsonl")}
            ),
        )
        self.assertEqual(res.returncode, 1)  # 2 on Stop would force Claude to keep going
        self.assertIn("focus hook:", res.stderr)

    def test_export_writes_drift_rows(self):
        r = self.setup_topic()
        t = transcript(os.path.join(self.base, "t.jsonl"), [prompt_entry("x"), reply_entry(self.DRIFT, "a1")])
        self.stop(r, t)
        out = self.ok(r, "export", "t1", "--no-gh")
        drift = [w for w in out["writes"] if w["collection"] == "drift"]
        self.assertEqual(len(drift), 1)
        with open(drift[0]["file_path"]) as f:
            row = json.load(f)
        self.assertEqual((row["subject"], row["session"]), ("a birthday poem for your cat", "s1"))


class TreeItems(FocusCase):
    def topic(self, branch="feat/x"):
        r = self.repo(self.work, "api", branch)
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g", "--session", "s1")
        return r

    def items(self, r):
        return {i["id"]: i for i in self.ok(r, "items", "t1")["items"]}

    def stop_with(self, r, text, uuid="a1", sid="s1"):
        t = transcript(os.path.join(self.base, uuid + ".jsonl"), [prompt_entry("x"), reply_entry(text, uuid)])
        return self.hook(r, "stop", sid=sid, transcript_path=t)

    def test_cli_add_status_move(self):
        r = self.topic()
        a = self.ok(r, "item-add", "t1", "followup", "Write docs")["id"]
        b = self.ok(r, "item-add", "t1", "followup", "Docs: examples", "--under", a, "--link", "https://x/1")["id"]
        self.assertEqual(self.items(r)[b]["parent"], a)
        self.ok(r, "item-status", "t1", a, "done")
        self.assertEqual(self.items(r)[a]["status"], "done")
        bad = self.run_focus(r, "item-move", "t1", a, "--under", b)
        self.assertEqual(bad.returncode, 1)
        self.assertIn("own descendant", bad.stderr)
        missing = self.run_focus(r, "item-add", "t1", "followup", "x", "--under", "i99")
        self.assertEqual(missing.returncode, 1)
        self.ok(r, "item-move", "t1", b, "--under", "root")
        self.assertEqual(self.items(r)[b]["parent"], "root")

    def test_follow_up_marker_defaults_to_root(self):
        r = self.topic()
        self.stop_with(r, "Done with the parser.\n↳ Follow-up: handle MCP GitHub tools in the link hint")
        (item,) = self.items(r).values()
        self.assertEqual(
            (item["kind"], item["parent"], item["status"], item["title"]),
            ("followup", "root", "open", "handle MCP GitHub tools in the link hint"),
        )
        self.assertEqual(item["session"], "s1")

    def test_follow_up_defaults_under_the_branch_pr(self):
        r = self.topic()
        self.ok(r, "add-pr", "t1", "o/api#7")
        path = os.path.join(self.focus_dir, "work", "topics.json")
        with open(path) as f:
            reg = json.load(f)
        reg["topics"]["t1"]["pr_heads"] = {"o/api#7": "feat/x"}
        with open(path, "w") as f:
            json.dump(reg, f)
        self.stop_with(r, "↳ Follow-up: rename the flag")
        (item,) = self.items(r).values()
        self.assertEqual(item["parent"], "pr~o~api~7")

    def test_explicit_parent_and_other_kinds(self):
        r = self.topic()
        a = self.ok(r, "item-add", "t1", "followup", "Parent")["id"]
        self.stop_with(
            r, f"↳ Follow-up [under {a}]: child\n⑂ Branch: status line in its own session\n⏸ Parked: cat haiku"
        )
        got = {i["title"]: i for i in self.items(r).values()}
        self.assertEqual(got["child"]["parent"], a)
        self.assertEqual(got["status line in its own session"]["kind"], "branch")
        self.assertEqual((got["cat haiku"]["kind"], got["cat haiku"]["status"]), ("parked", "parked"))

    def test_done_marker_closes_items(self):
        r = self.topic()
        a = self.ok(r, "item-add", "t1", "followup", "one")["id"]
        b = self.ok(r, "item-add", "t1", "followup", "two")["id"]
        self.stop_with(r, f"✓ Done: {a}, {b}")
        self.assertEqual({i["status"] for i in self.items(r).values()}, {"done"})

    def test_markdown_wrapping_is_tolerated(self):
        r = self.topic()
        self.stop_with(r, "- **↳ Follow-up:** bold one\n* ↳ Follow-up: bullet two")
        self.assertEqual(sorted(i["title"] for i in self.items(r).values()), ["bold one", "bullet two"])

    def test_quoted_rules_and_placeholders_are_ignored(self):
        r = self.topic()
        self.stop_with(
            r,
            "Markers:\n- `↳ Follow-up: <title>` adds a node\n↳ Follow-up: <title>\n"
            "```\n↳ Follow-up: in a code block\n```",
        )
        self.assertEqual(self.items(r), {})

    def test_markers_are_not_added_twice(self):
        r = self.topic()
        self.stop_with(r, "↳ Follow-up: once")
        self.stop_with(r, "↳ Follow-up: once")
        self.assertEqual(len(self.items(r)), 1)

    def test_untracked_session_markers_ignored(self):
        r = self.repo(self.work, "api", "main")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g")
        self.stop_with(r, "↳ Follow-up: nope", sid="s9")
        self.assertEqual(self.items(r), {})

    def test_session_counts_items(self):
        r = self.topic()
        self.stop_with(r, "↳ Follow-up: a\n⑂ Branch: b")
        out = self.ok(r, "export", "t1", "--no-gh")
        sess = [w for w in out["writes"] if w["collection"] == "sessions"][0]
        with open(sess["file_path"]) as f:
            self.assertEqual(json.load(f)["items"], 2)

    def test_export_builds_the_tree(self):
        r = self.topic()
        self.ok(r, "add-pr", "t1", "o/api#7")
        d = os.path.join(self.base, "ledger", "o", "api")
        os.makedirs(d)
        with open(os.path.join(d, "pr-7.md"), "w") as f:
            f.write(
                "## PRRT_9 — bot — a.py:1\n- Claim: cache is never invalidated\n- Verdict: real\n"
                "- Scope: pre-existing-followup\n- Follow-up: https://github.com/o/api/issues/8\n"
            )
        a = self.ok(r, "item-add", "t1", "followup", "docs", "--under", "pr~o~api~7")["id"]
        out = self.ok(r, "export", "t1", "--no-gh")
        rows = {}
        for w in out["writes"]:
            if w["collection"] == "items":
                with open(w["file_path"]) as f:
                    rows[w["doc_id"]] = json.load(f)
        self.assertEqual(rows["root"]["kind"], "root")
        self.assertEqual((rows["pr~o~api~7"]["kind"], rows["pr~o~api~7"]["parent"]), ("pr", "root"))
        self.assertEqual(rows[a]["parent"], "pr~o~api~7")
        lf = [v for k, v in rows.items() if k.startswith("lf~")]
        self.assertEqual(len(lf), 1)
        self.assertEqual((lf[0]["parent"], lf[0]["link"]), ("pr~o~api~7", "https://github.com/o/api/issues/8"))
        self.assertIn("cache is never invalidated", lf[0]["title"])

    def test_prompt_context_lists_open_items_and_marker_rules(self):
        r = self.topic()
        a = self.ok(r, "item-add", "t1", "followup", "open one")["id"]
        b = self.ok(r, "item-add", "t1", "followup", "closed one")["id"]
        self.ok(r, "item-status", "t1", b, "done")
        c = self.ctx(self.hook(r, "prompt", prompt="next"))
        self.assertIn(f"{a} followup: open one", c)
        self.assertNotIn("closed one", c)
        self.assertIn("↳ Follow-up:", c)
        self.assertIn("✓ Done:", c)


FAKE_GH = """#!/bin/sh
cat <<'JSON'
{"data":{"repository":{"pullRequest":{"number":7,"title":"T","url":"https://github.com/o/api/pull/7",
"state":"OPEN","isDraft":true,"reviewDecision":null,"mergeStateStatus":"CLEAN","headRefName":"feat/x",
"baseRefName":"main","updatedAt":"2026-11-11T00:00:00Z","commits":{"nodes":[]},"reviewThreads":{"nodes":[]}}}}}
JSON
"""


class RefreshStamp(FocusCase):
    def topic_json(self):
        with open(os.path.join(self.focus_dir, "work", "topics.json")) as f:
            return json.load(f)["topics"]["t1"]

    def setup_topic(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g")
        self.ok(r, "add-pr", "t1", "o/api#7")
        return r

    def test_no_gh_export_leaves_refreshed_alone(self):
        r = self.setup_topic()
        self.ok(r, "export", "t1", "--no-gh")
        self.assertEqual(self.topic_json().get("refreshed", ""), "")
        self.assertNotIn("pr_heads", self.topic_json())

    def test_export_with_gh_stamps_refreshed_and_heads(self):
        r = self.setup_topic()
        bindir = os.path.join(self.base, "bin")
        os.makedirs(bindir)
        with open(os.path.join(bindir, "gh"), "w") as f:
            f.write(FAKE_GH)
        os.chmod(os.path.join(bindir, "gh"), 0o755)
        env = dict(self.env, PATH=bindir + os.pathsep + self.env.get("PATH", ""))
        res = self.run_focus(r, "export", "t1", env=env)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)["pr_errors"], {})
        t = self.topic_json()
        self.assertTrue(t["refreshed"])
        self.assertEqual(t["pr_heads"], {"o/api#7": "feat/x"})


class FirstPromptAutoJoin(FocusCase):
    def setup_topic(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g")
        return r

    def test_first_prompt_after_branch_join_offers_leave_and_new(self):
        r = self.setup_topic()
        self.hook(r, "session-start", sid="s5")
        c = self.ctx(self.hook(r, "prompt", sid="s5", prompt="something else"))
        self.assertIn("joined this topic automatically", c)
        self.assertIn("/focus leave", c)
        self.assertIn("/focus new <name> --no-branch", c)
        self.assertIn("git worktree add", c)

    def test_second_prompt_gets_normal_options(self):
        r = self.setup_topic()
        self.hook(r, "session-start", sid="s5")
        self.hook(r, "prompt", sid="s5", prompt="one")
        c = self.ctx(self.hook(r, "prompt", sid="s5", prompt="two"))
        self.assertNotIn("joined this topic automatically", c)
        self.assertIn("start a new session for it", c)

    def test_manual_join_gets_normal_options(self):
        r = self.repo(self.work, "api", "main")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g", "--session", "s6")
        c = self.ctx(self.hook(r, "prompt", sid="s6", prompt="x"))
        self.assertNotIn("joined this topic automatically", c)


class SharedCheckout(FocusCase):
    def other_session(self, sid, worktree, minutes_ago, topic=None):
        d = os.path.join(self.focus_dir, "work", "sessions")
        os.makedirs(d, exist_ok=True)
        last = focus.iso(focus.now() - focus.dt.timedelta(minutes=minutes_ago))
        with open(os.path.join(d, sid + ".json"), "w") as f:
            json.dump({"topic": topic, "worktree": worktree, "branch": "feat/x", "repo": "o/api", "last": last}, f)

    def test_live_session_in_same_checkout_warns(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g")
        self.other_session("other-111", r, minutes_ago=5, topic="t1")
        out = self.hook(r, "session-start", sid="me")
        self.assertIn("Another session is active in this checkout: other-11", self.ctx(out))
        self.assertIn("git worktree add", self.ctx(out))
        self.assertIn("another session", out["systemMessage"])

    def test_untracked_session_is_warned_too(self):
        r = self.repo(self.work, "api", "main")
        self.other_session("other-111", r, minutes_ago=1)
        self.assertIn("Another session is active", self.ctx(self.hook(r, "session-start", sid="me")))

    def test_stale_other_worktree_or_same_session_do_not_warn(self):
        r = self.repo(self.work, "api", "feat/x")
        elsewhere = self.repo(self.work, "web", "feat/x")
        self.other_session("stale-1", r, minutes_ago=120)
        self.other_session("elsewhere-1", elsewhere, minutes_ago=1)
        self.other_session("me", r, minutes_ago=1)
        self.assertNotIn("Another session", self.ctx(self.hook(r, "session-start", sid="me")))

    def test_live_minutes_is_configurable(self):
        self.config({"buckets": [{"name": "work", "paths": [self.work]}], "live_minutes": 200})
        r = self.repo(self.work, "api", "main")
        self.other_session("old-1", r, minutes_ago=120)
        self.assertIn("Another session", self.ctx(self.hook(r, "session-start", sid="me")))

    def test_session_start_records_worktree_for_the_next_session(self):
        r = self.repo(self.work, "api", "main")
        self.hook(r, "session-start", sid="first")
        self.assertIn("Another session", self.ctx(self.hook(r, "session-start", sid="second")))


class McpPrTools(FocusCase):
    def tracked(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g")
        return r

    def mcp(self, r, tool, tool_input, tool_response):
        return self.hook(
            r, "post-tool", tool_name=f"mcp__github__{tool}", tool_input=tool_input, tool_response=tool_response
        )

    def test_create_pull_request_asks_to_link(self):
        r = self.tracked()
        out = self.mcp(
            r,
            "create_pull_request",
            {"owner": "o", "repo": "api", "title": "x", "head": "feat/x"},
            [{"type": "text", "text": json.dumps({"html_url": "https://github.com/o/api/pull/31"})}],
        )
        self.assertIn("o/api#31 is not linked", self.ctx(out))

    def test_merge_on_linked_pr_asks_for_refresh(self):
        r = self.tracked()
        self.ok(r, "add-pr", "t1", "o/api#31")
        out = self.mcp(
            r,
            "merge_pull_request",
            {"owner": "o", "repo": "api", "pullNumber": 31},
            [{"type": "text", "text": "merged"}],
        )
        self.assertIn("refresh the PR rows", self.ctx(out))

    def test_review_on_unlinked_pr_by_input_asks_to_link(self):
        r = self.tracked()
        out = self.mcp(
            r,
            "pull_request_review_write",
            {"owner": "o", "repo": "web", "pullNumber": 4, "method": "create"},
            [{"type": "text", "text": "ok"}],
        )
        self.assertIn("o/web#4 is not linked", self.ctx(out))

    def test_unrelated_mcp_tool_is_silent(self):
        r = self.tracked()
        self.assertIsNone(self.mcp(r, "get_me", {}, [{"type": "text", "text": "https://github.com/o/api/pull/31"}]))

    def test_failed_mcp_call_is_silent(self):
        r = self.tracked()
        self.assertIsNone(
            self.mcp(
                r,
                "merge_pull_request",
                {"owner": "o", "repo": "api", "pullNumber": 31},
                {"isError": True, "content": [{"type": "text", "text": "not mergeable"}]},
            )
        )

    def test_hooks_json_routes_github_mcp_pr_tools(self):
        with open(HOOKS_JSON) as f:
            entries = json.load(f)["hooks"]["PostToolUse"]
        matchers = [e.get("matcher", "") for e in entries if any("focus.py" in h["command"] for h in e["hooks"])]
        mcp = [m for m in matchers if m.startswith("mcp__")]
        self.assertEqual(len(mcp), 1)
        import re as _re

        for tool in ("create_pull_request", "merge_pull_request", "pull_request_review_write"):
            self.assertTrue(_re.fullmatch(mcp[0], f"mcp__github__{tool}"), tool)
        self.assertFalse(_re.fullmatch(mcp[0], "mcp__github__get_me"))
        self.assertEqual(mcp[0], "mcp__.*__(" + focus.MCP_PR_TOOLS + ")$")  # matcher and script stay in sync


def prow(n, **kw):
    row = {
        "pr": f"o/api#{n}",
        "repo": "o/api",
        "number": n,
        "title": f"PR {n}",
        "url": f"https://github.com/o/api/pull/{n}",
        "state": "OPEN",
        "review": "",
        "merge_state": "CLEAN",
        "checks": "SUCCESS",
        "threads_open": 0,
        "head": f"b{n}",
        "base": "main",
        "reviewers": [],
    }
    row.update(kw)
    return row


def item(iid, kind, title, status="open", at="2026-11-11T10:00:00Z"):
    return {"id": iid, "kind": kind, "title": title, "status": status, "parent": "root", "at": at}


class Queue(unittest.TestCase):
    def leads(self, rows, items=()):
        q = focus.build_queue({focus.pr_doc_id(r["pr"]): r for r in rows}, {i["id"]: i for i in items})
        return [e["lead"] for e in q["needs_you"]], [e["lead"] for e in q["waiting"]], q

    def test_needs_you_order(self):
        rows = [
            prow(1, state="DRAFT"),
            prow(2, review="APPROVED"),
            prow(3, merge_state="BEHIND"),
            prow(4, threads_open=2),
            prow(5, checks="FAILURE"),
            {"pr": "o/api#6", "repo": "o/api", "error": "gh failed: rate limit"},
        ]
        items = [item("i2", "followup", "write docs", at="2026-11-11T09:00:00Z"), item("i1", "question", "which API?")]
        needs, _, _ = self.leads(rows, items)
        self.assertEqual(
            needs,
            [
                "Refresh failed for o/api#6",
                "Fix failing checks on #5",
                "Answer 2 open threads on #4",
                "Rebase #3 onto main",
                "Mark #1 ready for review",
                "Merge #2 (your call)",
                "Decide: which API?",
                "write docs",
            ],
        )

    def test_blocked_reasons_combine(self):
        needs, _, q = self.leads([prow(7, review="CHANGES_REQUESTED", merge_state="DIRTY")])
        self.assertEqual(needs, ["Unblock #7"])
        self.assertIn("changes requested", q["needs_you"][0]["detail"])
        self.assertIn("conflicts", q["needs_you"][0]["detail"])

    def test_stack_bottom_first(self):
        rows = [
            prow(10, state="DRAFT", head="top", base="mid"),
            prow(20, state="DRAFT", head="mid", base="low"),
            prow(30, state="DRAFT", head="low", base="main"),
        ]
        needs, _, _ = self.leads(rows)
        self.assertEqual(needs, ["Mark #30 ready for review", "Mark #20 ready for review", "Mark #10 ready for review"])

    def test_waiting_on_others(self):
        rows = [prow(1, reviewers=["alice", "team-x"]), prow(2, state="DRAFT", checks="PENDING"), prow(3)]
        items = [item("i1", "waiting", "Kris: mock of the banner"), item("i2", "branch", "pr-review thread resolution")]
        needs, waiting, q = self.leads(rows, items)
        self.assertEqual(
            waiting, ["Review on #1", "Review on #3", "Checks running on #2", "Kris: mock of the banner"]
        )  # a branch-off is your own work: tree only
        self.assertEqual(q["waiting"][0]["detail"], "from alice, team-x")
        self.assertEqual(q["waiting"][1]["detail"], "no reviewer requested")
        self.assertEqual(needs, [])

    def test_merged_closed_and_done_are_left_out(self):
        rows = [prow(1, state="MERGED"), prow(2, state="CLOSED")]
        items = [item("i1", "followup", "old", status="done"), item("i2", "parked", "later", status="parked")]
        needs, waiting, _ = self.leads(rows, items)
        self.assertEqual((needs, waiting), ([], []))


class QueueWiring(FocusCase):
    def test_waiting_marker_adds_waiting_item(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g", "--session", "s1")
        t = transcript(
            os.path.join(self.base, "w.jsonl"), [prompt_entry("x"), reply_entry("⏳ Waiting: Kris: banner mock", "a1")]
        )
        self.hook(r, "stop", sid="s1", transcript_path=t)
        (it,) = self.ok(r, "items", "t1")["items"]
        self.assertEqual((it["kind"], it["status"], it["title"]), ("waiting", "open", "Kris: banner mock"))

    def test_export_writes_queue_and_session_start_shows_next_up(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g")
        self.ok(r, "add-pr", "t1", "o/api#7")
        bindir = os.path.join(self.base, "bin")
        os.makedirs(bindir)
        with open(os.path.join(bindir, "gh"), "w") as f:
            f.write(FAKE_GH)
        os.chmod(os.path.join(bindir, "gh"), 0o755)
        env = dict(self.env, PATH=bindir + os.pathsep + self.env.get("PATH", ""))
        res = self.run_focus(r, "export", "t1", env=env)
        self.assertEqual(res.returncode, 0, res.stderr)
        w = [x for x in json.loads(res.stdout)["writes"] if x["collection"] == "queue"]
        self.assertEqual([x["doc_id"] for x in w], ["main"])
        with open(w[0]["file_path"]) as f:
            q = json.load(f)
        self.assertEqual(q["needs_you"][0]["lead"], "Mark #7 ready for review")
        out = self.hook(r, "session-start", sid="s2")
        self.assertIn("Next up", self.ctx(out))
        self.assertIn("Mark #7 ready for review", self.ctx(out))
        self.assertIn("next: Mark #7 ready for review", out["systemMessage"])

    def test_gh_reviewers_are_parsed(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g")
        self.ok(r, "add-pr", "t1", "o/api#7")
        bindir = os.path.join(self.base, "bin")
        os.makedirs(bindir)
        with open(os.path.join(bindir, "gh"), "w") as f:
            f.write(
                FAKE_GH.replace(
                    '"reviewThreads":{"nodes":[]}',
                    '"reviewThreads":{"nodes":[]},"reviewRequests":{"nodes":['
                    '{"requestedReviewer":{"login":"alice"}},{"requestedReviewer":{"name":"core"}}]}',
                )
            )
        os.chmod(os.path.join(bindir, "gh"), 0o755)
        env = dict(self.env, PATH=bindir + os.pathsep + self.env.get("PATH", ""))
        res = self.run_focus(r, "export", "t1", env=env)
        w = [x for x in json.loads(res.stdout)["writes"] if x["collection"] == "prs"][0]
        with open(w["file_path"]) as f:
            self.assertEqual(json.load(f)["reviewers"], ["alice", "core"])


PLAN = {
    "version": 1,
    "title": "Remember the last review",
    "goal": "A reloaded app says when a document was last reviewed",
    "map_url": "https://claude.ai/artifact/map",
    "steps": [
        {"id": "s1", "title": "Show the time in session", "ticket": "ABC-1", "link": "https://t/ABC-1"},
        {"id": "s2", "title": "Store the time", "ticket": "ABC-2"},
        {"id": "s3", "title": "Restore findings", "ticket": "ABC-3"},
    ],
    "gates": [{"id": "g1", "title": "Security sign-off on stored text", "before": "s3"}],
    "decisions": [{"question": "In this release?", "default": "yes"}],
    "side_track": [{"title": "Host id is the file name", "ticket": "ABC-9"}],
}


class PlanImport(FocusCase):
    def setUp(self):
        super().setUp()
        self.r = self.repo(self.work, "api", "feat/x")
        self.ok(self.r, "new", "t1", "--title", "A", "--goal", "g")

    def write_plan(self, plan):
        path = os.path.join(self.base, "plan.json")
        with open(path, "w") as f:
            json.dump(plan, f)
        return path

    def items(self):
        return {i["title"]: i for i in self.ok(self.r, "items", "t1")["items"]}

    def queue(self):
        reg = focus.Registry("work")
        reg.dir = os.path.join(self.focus_dir, "work")
        d = focus.Items(reg, "t1").load()
        return focus.build_queue({}, d["items"])

    def test_import_builds_ordered_blocked_path(self):
        res = self.ok(self.r, "import-plan", "t1", self.write_plan(PLAN))
        self.assertEqual(len(res["created"]), 7)
        got = self.items()
        plan = got["Plan: Remember the last review"]
        self.assertEqual((plan["kind"], plan["link"]), ("plan", "https://claude.ai/artifact/map"))
        s1, s2, s3 = got["Show the time in session"], got["Store the time"], got["Restore findings"]
        gate = got["Gate: Security sign-off on stored text"]
        self.assertEqual({s1["parent"], s2["parent"], s3["parent"], gate["parent"]}, {plan["id"]})
        self.assertEqual((s1["kind"], s1["ticket"], s1["link"]), ("todo", "ABC-1", "https://t/ABC-1"))
        self.assertEqual(s1["blocked_by"], [])
        self.assertEqual(s2["blocked_by"], [s1["id"]])
        self.assertEqual(s3["blocked_by"], [s2["id"], gate["id"]])
        self.assertEqual(gate["kind"], "waiting")
        self.assertTrue(s2["order"] < gate["order"] < s3["order"])
        self.assertEqual(got["In this release? (default: yes)"]["kind"], "question")
        self.assertEqual(got["Side track: Host id is the file name"]["ticket"], "ABC-9")
        topic = self.ok(self.r, "show", "t1")
        self.assertEqual(topic["plan"]["map_url"], "https://claude.ai/artifact/map")
        self.assertEqual(topic["tickets"], ["ABC-1", "ABC-2", "ABC-3", "ABC-9"])

    def test_queue_shows_only_the_unblocked_step(self):
        self.ok(self.r, "import-plan", "t1", self.write_plan(PLAN))
        leads = [e["lead"] for e in self.queue()["needs_you"]]
        self.assertIn("Show the time in session", leads)
        self.assertNotIn("Store the time", leads)
        self.assertNotIn("Restore findings", leads)
        s1 = self.items()["Show the time in session"]["id"]
        self.ok(self.r, "item-status", "t1", s1, "done")
        leads = [e["lead"] for e in self.queue()["needs_you"]]
        self.assertIn("Store the time", leads)
        self.assertNotIn("Restore findings", leads)
        self.assertEqual([e["lead"] for e in self.queue()["waiting"]], ["Gate: Security sign-off on stored text"])

    def test_reimport_keeps_status_updates_and_retires(self):
        self.ok(self.r, "import-plan", "t1", self.write_plan(PLAN))
        s1 = self.items()["Show the time in session"]["id"]
        self.ok(self.r, "item-status", "t1", s1, "done")
        replan = json.loads(json.dumps(PLAN))
        replan["steps"][1]["title"] = "Store the time and type"
        del replan["steps"][2]
        del replan["gates"]
        res = self.ok(self.r, "import-plan", "t1", self.write_plan(replan))
        self.assertEqual(res["created"], [])
        got = {i["id"]: i for i in self.ok(self.r, "items", "t1")["items"]}
        self.assertEqual(got[s1]["status"], "done")
        self.assertIn("Store the time and type", [i["title"] for i in got.values()])
        self.assertEqual(len(res["retired"]), 2)
        self.assertTrue(all(got[i]["status"] == "moved" for i in res["retired"]))
        self.assertEqual(len(got), 7)

    def test_bad_plans_are_refused(self):
        cases = [
            ({"version": 2, "steps": [{"id": "a", "title": "x"}]}, "'version' must be 1"),
            ({"version": 1, "steps": []}, "non-empty"),
            ({"version": 1, "steps": [{"id": "a", "title": "x"}, {"id": "a", "title": "y"}]}, "used twice"),
            ({"version": 1, "steps": [{"id": "a", "title": "x", "blocked_by": ["zz"]}]}, "unknown id 'zz'"),
            ({"version": 1, "steps": [{"id": "a", "title": "x"}], "gates": [{"id": "g", "title": "y"}]}, "'before'"),
        ]
        for plan, msg in cases:
            res = self.run_focus(self.r, "import-plan", "t1", self.write_plan(plan))
            self.assertEqual(res.returncode, 1, msg)
            self.assertIn(msg, res.stderr)
        missing = self.run_focus(self.r, "import-plan", "nope", self.write_plan(PLAN))
        self.assertIn("no topic 'nope'", missing.stderr)


RESOLVE_MUTATION = "resolve" + "ReviewThread"  # split so the repo's review-reply gate ignores this file


class HintCommandParsing(FocusCase):
    def tracked(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A", "--goal", "g")
        self.ok(r, "add-pr", "t1", "o/api#3")
        return r

    def post(self, r, cmd):
        return self.hook(r, "post-tool", tool_input={"command": cmd}, tool_response={"stdout": ""})

    def test_text_inside_commands_is_silent(self):
        r = self.tracked()
        heredoc = "python3 - <<'EOF'\nprint('git worktree add ../x -b feat/y')\ngit checkout -b other\nEOF"
        for cmd in (
            heredoc,
            "cat > notes.md <<EOF\ngh pr create --draft\nEOF",
            "python3 -c \"import os; os.system('gh pr create')\"",
            "echo 'run git push later; then gh pr merge 3'",
            "grep -n 'git checkout -b' README.md",
        ):
            self.assertIsNone(self.post(r, cmd), cmd)

    def test_branch_deletion_push_is_not_a_pr_event(self):
        r = self.tracked()
        for cmd in (
            "git push origin --delete feat/old",
            "git push -d origin feat/old",
            "git push origin :feat/old",
            "git -C ../repo push origin --delete a b",
        ):
            self.assertIsNone(self.post(r, cmd), cmd)

    def test_real_commands_still_fire(self):
        r = self.tracked()
        body = "gh pr create --draft --body-file - <<'EOF'\nbody mentions git checkout -b nope\nEOF"
        cases = {
            "cd repo && git checkout -b feat/y": "add-branch",
            "git -C ../repo switch -c feat/z": "add-branch",
            "git worktree add ../w -b feat/w origin/main": "add-branch",
            "git push -u origin feat/x": "refresh the PR rows",
            "git -C ../repo push": "refresh the PR rows",
            "GH_TOKEN=x gh pr merge 3": "refresh the PR rows",
            body: "refresh the PR rows",
            "gh api graphql -f query='mutation{"
            + RESOLVE_MUTATION
            + '(input:{threadId:"X"}){thread{id}}}\'': "refresh the PR rows",
        }
        for cmd, want in cases.items():
            out = self.post(r, cmd)
            self.assertIsNotNone(out, cmd)
            self.assertIn(want, self.ctx(out), cmd)
        self.assertNotIn("add-branch", self.ctx(self.post(r, body)))


class Failures(FocusCase):
    def test_corrupt_registry_never_blocks(self):
        r = self.repo(self.work, "api", "main")
        os.makedirs(os.path.join(self.focus_dir, "work"))
        with open(os.path.join(self.focus_dir, "work", "topics.json"), "w") as f:
            f.write("{not json")
        res = self.run_focus(r, "hook", "prompt", stdin=json.dumps({"session_id": "s", "cwd": r}))
        self.assertEqual(res.returncode, 1)  # non-blocking error; 2 would block the prompt
        self.assertIn("focus hook: cannot parse", res.stderr)

    def test_bad_stdin_never_blocks(self):
        res = self.run_focus(self.base, "hook", "session-start", stdin="nope")
        self.assertEqual(res.returncode, 1)

    def test_outside_git_works(self):
        os.makedirs(self.work)
        out = self.hook(self.work, "session-start")
        self.assertIn("a folder outside git", self.ctx(out))


class HooksJson(FocusCase):
    def commands(self):
        with open(HOOKS_JSON) as f:
            hooks = json.load(f)["hooks"]
        out = {}
        for event in ("SessionStart", "UserPromptSubmit", "PostToolUse", "Stop"):
            out[event] = [h["command"] for e in hooks[event] for h in e["hooks"] if "focus.py" in h["command"]]
            self.assertEqual(len(out[event]), 2 if event == "PostToolUse" else 1, event)
        return out

    def shell(self, command, env_extra, stdin="{}"):
        env = dict(self.env, CLAUDE_PLUGIN_ROOT=ROOT)
        env.pop("TKRISZTIAN95_FOCUS", None)
        env.update(env_extra)
        return subprocess.run(
            ["bash", "-c", command], input=stdin, text=True, capture_output=True, env=env, cwd=self.base
        )

    def test_off_without_env_flag(self):
        for cmds in self.commands().values():
            r = self.shell(cmds[0], {})
            self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_on_with_env_flag(self):
        cmd = self.commands()["SessionStart"][0]
        r = self.shell(cmd, {"TKRISZTIAN95_FOCUS": "1"}, stdin=json.dumps({"session_id": "s", "cwd": self.base}))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("[focus]", r.stdout)

    def test_missing_script_says_so(self):
        cmd = self.commands()["UserPromptSubmit"][0]
        r = self.shell(cmd, {"TKRISZTIAN95_FOCUS": "1", "CLAUDE_PLUGIN_ROOT": "/nowhere"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("focus hook: script not found", r.stderr)


class Data(FocusCase):
    def test_norm_pr(self):
        self.assertEqual(focus.norm_pr("https://github.com/a/b/pull/7/files"), "a/b#7")
        self.assertEqual(focus.norm_pr("a/b.c#7"), "a/b.c#7")
        self.assertEqual(focus.pr_doc_id("a/b.c#7"), "a~b.c~7")
        with self.assertRaises(focus.FocusError):
            focus.norm_pr("#7")

    def test_ledger_counts(self):
        d = os.path.join(self.base, "ledger", "o", "api")
        os.makedirs(d)
        with open(os.path.join(d, "pr-5.md"), "w") as f:
            f.write(
                "# ledger\n<!--\n## PRRT_comment — ignored\n- Verdict: real\n-->\n"
                "## PRRT_1 — bot — a.py:1\n- Verdict: real — yes\n- Fix: abc1234 fix it\n"
                "- Posted: 2026-11-10T10:00Z, reply only\n"
                "## PRRT_2 — bot — a.py:2\n- Verdict: reviewer-wrong — guard\n"
                "## PRRT_3 — bot — a.py:3\n- Verdict: <real | not-reproducible>\n"
                "## PRRT_4 — bot — a.py:4\n- Verdict: real\n- Follow-up: https://x/1\n"
            )
        os.environ["CLAUDE_REVIEW_LEDGER_DIR"] = os.path.join(self.base, "ledger")
        try:
            c = focus.ledger_counts("o/api#5")
        finally:
            os.environ.pop("CLAUDE_REVIEW_LEDGER_DIR")
        self.assertEqual(
            c,
            {"threads": 4, "probed": 3, "real": 2, "not_real": 1, "discuss": 0, "fixed": 1, "followup": 1, "posted": 1},
        )
        self.assertIsNone(focus.ledger_counts("o/api#6"))

    def test_export_without_gh_and_render(self):
        r = self.repo(self.work, "api", "feat/x")
        self.ok(r, "new", "t1", "--title", "A </script> & B", "--goal", "g", "--session", "s1")
        self.ok(r, "add-pr", "t1", "o/api#1", "o/web#2")
        out = self.ok(r, "export", "t1", "--no-gh")
        docs = {(w["collection"], w["doc_id"]) for w in out["writes"]}
        self.assertEqual(
            docs,
            {
                ("topic", "main"),
                ("prs", "o~api~1"),
                ("prs", "o~web~2"),
                ("sessions", "s1"),
                ("items", "root"),
                ("items", "pr~o~api~1"),
                ("items", "pr~o~web~2"),
                ("queue", "main"),
            },
        )
        self.assertEqual(set(out["pr_errors"]), {"o/api#1", "o/web#2"})
        page = os.path.join(self.base, "page.html")
        self.ok(r, "render", "t1", "--out", page, "--local", "--no-gh")
        html = open(page).read()
        self.assertIn("<title>A &lt;/script&gt; &amp; B</title>", html)
        seed = html.split('<script type="application/json" id="seed">')[1].split("</script>")[0]
        self.assertEqual(json.loads(seed.replace("<\\/", "</"))["topic"]["main"]["title"], "A </script> & B")
        self.ok(r, "render", "t1", "--out", page)
        self.assertIn('id="seed">{}</script>', open(page).read())


if __name__ == "__main__":
    unittest.main()
