"""Unit tests for recap_scan.py. Run: python3 -m unittest discover -s <this dir> -v"""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import recap_scan  # noqa: E402

DEAD_PID = 999_999_999  # no process has this pid


def iso(hours_ago: float) -> str:
    return (recap_scan.NOW - timedelta(hours=hours_ago)).isoformat().replace("+00:00", "Z")


def human(text, h, cwd="/w/bucket/repo", branch="main", **extra):
    return {
        "type": "user",
        "origin": {"kind": "human"},
        "message": {"role": "user", "content": text},
        "timestamp": iso(h),
        "cwd": cwd,
        "gitBranch": branch,
        **extra,
    }


def assistant(h, text=None, tools=(), cwd="/w/bucket/repo", branch="main"):
    content = [{"type": "text", "text": text}] if text else []
    content += [{"type": "tool_use", "id": f"t{i}", "name": n, "input": inp} for i, (n, inp) in enumerate(tools)]
    return {
        "type": "assistant",
        "message": {"role": "assistant", "content": content},
        "timestamp": iso(h),
        "cwd": cwd,
        "gitBranch": branch,
    }


def tool_result(h):
    return {
        "type": "user",
        "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t0", "content": "ok"}]},
        "timestamp": iso(h),
    }


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "projects")
        self.sessions = os.path.join(self.tmp.name, "sessions")
        os.makedirs(self.sessions)

    def tearDown(self):
        self.tmp.cleanup()

    def transcript(self, sid, records, folder="-w-bucket-repo", raw_lines=()):
        d = os.path.join(self.root, folder)
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, sid + ".jsonl")
        with open(p, "w") as fh:
            for r in records:
                fh.write(json.dumps(r) + "\n")
            for line in raw_lines:
                fh.write(line + "\n")
        return p

    def register(self, sid, pid, status="idle", name=None):
        with open(os.path.join(self.sessions, f"{sid}.json"), "w") as fh:
            json.dump({"pid": pid, "sessionId": sid, "status": status, "name": name, "kind": "bg"}, fh)

    def run_cmd(self, *argv, env_session=None):
        buf = io.StringIO()
        env = {"CLAUDE_CODE_SESSION_ID": env_session} if env_session else {}
        with mock.patch.dict(os.environ, env, clear=False), contextlib.redirect_stdout(buf):
            if not env_session:
                os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            with mock.patch.object(recap_scan, "scope_root", side_effect=self.fake_scope):
                recap_scan.main([*argv, "--projects-root", self.root, "--sessions-dir", self.sessions])
        return [json.loads(line) for line in buf.getvalue().splitlines()]

    @staticmethod
    def fake_scope(scope, path):
        return {"all": None, "repo": "/w/bucket/repo", "bucket": "/w/bucket"}[scope]

    @staticmethod
    def kinds(recs, kind):
        return [r for r in recs if r["kind"] == kind]


class Digest(Fixture):
    def test_extracts_prompts_title_markers_and_actions(self):
        p = self.transcript(
            "aaaa1111",
            [
                {"type": "ai-title", "aiTitle": "auto title"},
                {"type": "agent-name", "agentName": "named by user"},
                human("Add a <pasted_content id=x>secret stuff</pasted_content> login page", 5),
                {
                    "type": "user",
                    "isMeta": True,
                    "message": {"content": "<system-reminder>x</system-reminder>"},
                    "timestamp": iso(5),
                },
                assistant(
                    4.9,
                    "Working on it.",
                    tools=[
                        ("Edit", {"file_path": "/w/bucket/repo/a.py"}),
                        ("Bash", {"command": 'git commit -m "feat: add login page"'}),
                        ("Bash", {"command": "git push -u origin feat/login"}),
                        ("mcp__tracker__save_issue", {"title": "x"}),
                    ],
                ),
                tool_result(4.8),
                {
                    "type": "system",
                    "subtype": "away_summary",
                    "timestamp": iso(4.7),
                    "content": "Login page is done; next is the PR. (turn off recaps in /config)",
                },
                {"type": "system", "subtype": "compact_boundary", "timestamp": iso(4.6)},
                human(
                    "<command-name>/open-pr</command-name><command-args>draft</command-args>", 4.5, branch="feat/login"
                ),
                assistant(
                    4.4,
                    "Opened https://github.com/o/r/pull/12 as a draft. "
                    "The docs update is a follow-up for later.\n\nresult: draft PR o/r#12 opened",
                ),
                {
                    "type": "user",
                    "isSidechain": True,
                    "origin": {"kind": "human"},
                    "message": {"content": "subagent prompt"},
                    "timestamp": iso(4.3),
                },
            ],
            raw_lines=["{not json"],
        )
        s = recap_scan.scan(p)
        assert s is not None
        self.assertEqual(s["title"], "named by user")
        self.assertEqual(s["prompts"], 2)
        self.assertEqual(s["first_prompt"], "Add a [pasted 12 chars] login page")
        self.assertEqual(s["last_prompt"]["text"], "/open-pr draft")
        self.assertEqual(s["branches"], ["main", "feat/login"])
        self.assertEqual(s["commits"], ["feat: add login page"])
        self.assertEqual(s["outward"], ["git push -u origin feat/login", "mcp__tracker__save_issue"])
        self.assertEqual(s["edits"], 1)
        self.assertEqual(s["prs"], ["https://github.com/o/r/pull/12"])
        self.assertEqual(s["marker"]["kind"], "result")
        self.assertEqual(s["away_summary"]["text"], "Login page is done; next is the PR.")
        self.assertEqual(s["compactions"], 1)
        self.assertEqual(s["unparsed"], 1)
        self.assertTrue(any("follow-up" in d["text"] for d in s["deferrals"]))
        self.assertNotIn("secret stuff", json.dumps(s))

    def test_task_notification_is_not_a_prompt(self):
        p = self.transcript(
            "bbbb3333",
            [
                human("real prompt", 3),
                human(
                    "<task-notification>\n<task-id>x1</task-id>\n<status>completed</status>\n</task-notification>", 2
                ),
            ],
        )
        s = recap_scan.scan(p)
        assert s is not None
        self.assertEqual(s["prompts"], 1)

    def test_transcript_without_typed_prompt_is_skipped(self):
        p = self.transcript("bbbb2222", [tool_result(1), assistant(1, "hi")])
        self.assertIsNone(recap_scan.scan(p))

    def test_queued_prompt_logged_twice_counts_once(self):
        p = self.transcript(
            "cccc3333",
            [
                human("first", 3),
                {
                    "type": "attachment",
                    "timestamp": iso(2.9),
                    "attachment": {"type": "queued_command", "prompt": "also do this"},
                },
                human("also do this", 2.8),
            ],
        )
        s = recap_scan.scan(p)
        assert s is not None
        self.assertEqual(s["prompts"], 2)

    def test_ends_with_question(self):
        p = self.transcript(
            "dddd4444", [human("plan it", 2), assistant(1.9, "Plan above. Which option should I build?")]
        )
        s = recap_scan.scan(p)
        assert s is not None
        self.assertTrue(s["ends_with_question"])

    def test_question_followed_by_a_hint_line_still_counts(self):
        p = self.transcript(
            "dddd5555",
            [
                human("go", 2),
                assistant(1.9, 'Done.\n\nWhich should I do? Numbers, or "none".\n\n(hint: a footer line)'),
            ],
        )
        s = recap_scan.scan(p)
        assert s is not None
        self.assertTrue(s["ends_with_question"])
        p = self.transcript("dddd6666", [human("go", 2), assistant(1.9, "Is it ok?\n\na\n\nb\n\nc")])
        s = recap_scan.scan(p)
        assert s is not None
        self.assertFalse(s["ends_with_question"])

    def test_deferrals_skip_quotes_code_and_progress_notes(self):
        p = self.transcript(
            "ffff7777",
            [
                human("ship it", 3),
                assistant(2.9, "Progress: will do the docs later."),
                assistant(2.8, "PR body:\n> follow-up to an older PR\n```\nTODO in code\n```\nAll done, nothing left."),
                human("now the docs", 2),
                assistant(1.9, "Docs updated. The screenshot is a follow-up: no ticket yet."),
            ],
        )
        s = recap_scan.scan(p)
        assert s is not None
        self.assertEqual([d["by"] for d in s["deferrals"]], ["claude"])
        self.assertIn("screenshot is a follow-up", s["deferrals"][0]["text"])


class ListCommand(Fixture):
    def test_state_scope_and_window(self):
        self.transcript("live0001", [human("running work", 1), assistant(0.5, "busy")])
        self.transcript("idle0002", [human("idle work", 2, cwd="/w/bucket/other")], folder="-w-bucket-other")
        self.transcript("dead0003", [human("ended work", 3)])
        self.transcript("away0004", [human("other bucket", 1, cwd="/elsewhere/repo")], folder="-elsewhere-repo")
        self.transcript("old00005", [human("old work", 24 * 5)])
        self.register("live0001", os.getpid(), status="busy")
        self.register("idle0002", os.getpid(), status="idle", name="registry name")
        self.register("dead0003", DEAD_PID, status="idle")

        recs = self.run_cmd("list", "--since", "2d", env_session="dead0003")
        by_id = {r["id"]: r for r in self.kinds(recs, "session")}
        self.assertEqual(set(by_id), {"live0001", "idle0002", "dead0003"})
        self.assertEqual(by_id["live0001"]["state"], "running")
        self.assertEqual(by_id["idle0002"]["state"], "idle")
        self.assertEqual(by_id["idle0002"]["title"], "registry name")
        self.assertEqual(by_id["dead0003"]["state"], "ended")
        self.assertTrue(by_id["dead0003"]["current"])
        self.assertIn("claude --resume dead0003", by_id["dead0003"]["resume"])
        self.assertNotIn("turns", by_id["dead0003"])
        summary = self.kinds(recs, "summary")[0]
        self.assertEqual((summary["running"], summary["idle"], summary["ended"]), (1, 1, 1))

        repo_only = {r["id"] for r in self.kinds(self.run_cmd("list", "--since", "2d", "--scope", "repo"), "session")}
        self.assertEqual(repo_only, {"live0001", "dead0003"})
        everything = {r["id"] for r in self.kinds(self.run_cmd("list", "--since", "2d", "--scope", "all"), "session")}
        self.assertIn("away0004", everything)

    def test_no_registry_and_unparsed_lines_are_reported(self):
        self.transcript("eeee5555", [human("x", 1)], raw_lines=["oops"])
        recs = self.run_cmd("list", "--since", "1d")
        checks = {r["check"]: r for r in self.kinds(recs, "status")}
        self.assertFalse(checks["registry"]["ok"])
        self.assertFalse(checks["parse"]["ok"])
        self.assertIn("1 transcript lines", checks["parse"]["reason"])

    def test_bad_since_is_a_status_not_a_crash(self):
        recs = self.run_cmd("list", "--since", "whenever")
        self.assertEqual(recs[0]["check"], "args")
        self.assertFalse(recs[0]["ok"])


class ShowCommand(Fixture):
    def test_query_by_title_words_and_id_prefix(self):
        self.transcript("abcd0001", [{"type": "ai-title", "aiTitle": "Fix login redirect"}, human("x", 1)])
        self.transcript("ef010002", [{"type": "ai-title", "aiTitle": "Docs cleanup"}, human("y", 1)])
        recs = self.run_cmd("show", "login redirect")
        self.assertEqual(self.kinds(recs, "session")[0]["id"], "abcd0001")
        recs = self.run_cmd("show", "ef01")
        self.assertEqual(self.kinds(recs, "session")[0]["id"], "ef010002")

    def test_ambiguous_query_lists_candidates(self):
        self.transcript("abcd0001", [{"type": "ai-title", "aiTitle": "login A"}, human("x", 1)])
        self.transcript("abcd0002", [{"type": "ai-title", "aiTitle": "login B"}, human("y", 1)])
        recs = self.run_cmd("show", "login")
        self.assertEqual(len(self.kinds(recs, "candidate")), 2)
        self.assertEqual(self.kinds(recs, "session"), [])

    def two_sessions(self):
        self.transcript(
            "abcd0001",
            [{"type": "ai-title", "aiTitle": "Fix login redirect"}, human("the auth cookie is dropped after SSO", 1)],
        )
        self.transcript("ef010002", [{"type": "ai-title", "aiTitle": "Docs cleanup"}, human("tidy the README", 1)])

    def test_ranked_search_finds_what_the_exact_rule_misses(self):
        # "bug" appears nowhere, so the exact rule finds nothing; the ranked search still finds the session.
        self.two_sessions()
        recs = self.run_cmd("show", "login cookie bug")
        self.assertEqual(self.kinds(recs, "session")[0]["id"], "abcd0001")
        search = [r for r in self.kinds(recs, "status") if r["check"] == "search"][0]
        self.assertEqual((search["method"], search["hits"], search["ok"]), ("bm25", 1, True))

    def test_exact_flag_and_env_keep_the_old_rule(self):
        self.two_sessions()
        for argv, env in ((["--exact"], {}), ([], {"RECAP_SEARCH": "exact"})):
            with mock.patch.dict(os.environ, env):
                recs = self.run_cmd("show", "login cookie bug", *argv)
            self.assertEqual(self.kinds(recs, "session"), [])
            search = [r for r in self.kinds(recs, "status") if r["check"] == "search"][0]
            self.assertEqual((search["method"], search["ok"]), ("all-words", False))

    def test_also_wordings_are_pooled(self):
        self.two_sessions()
        self.assertEqual(self.kinds(self.run_cmd("show", "authentication"), "session"), [])
        recs = self.run_cmd("show", "authentication", "--also", "auth sso")
        self.assertEqual(self.kinds(recs, "session")[0]["id"], "abcd0001")

    def test_close_scores_list_ranked_candidates(self):
        self.transcript("abcd0001", [{"type": "ai-title", "aiTitle": "login page A"}, human("x", 1)])
        self.transcript("abcd0002", [{"type": "ai-title", "aiTitle": "login page B"}, human("y", 2)])
        self.transcript("abcd0003", [{"type": "ai-title", "aiTitle": "billing"}, human("z", 3)])
        recs = self.run_cmd("show", "login screen")
        cands = self.kinds(recs, "candidate")
        self.assertEqual([c["rank"] for c in cands], [1, 2])
        self.assertEqual({c["id"] for c in cands}, {"abcd0001", "abcd0002"})
        self.assertGreater(cands[0]["score"], 0)
        self.assertEqual(self.kinds(recs, "session"), [])

    def test_ticket_key_matches_with_or_without_dash(self):
        self.transcript("abcd0001", [{"type": "ai-title", "aiTitle": "ABC-123 checkout review views"}, human("x", 1)])
        self.transcript("abcd0002", [{"type": "ai-title", "aiTitle": "ABC-124 other work"}, human("y", 1)])
        recs = self.run_cmd("show", "App / ABC123 (checkout views)")
        self.assertEqual(self.kinds(recs, "session")[0]["id"], "abcd0001")

    def test_the_session_running_recap_is_never_the_answer(self):
        # Its own "/recap <words>" prompt holds every query word, so it must be left out.
        self.transcript("abcd0001", [human("/recap login retry flaky", 1)])
        self.transcript(
            "ef010002",
            [{"type": "ai-title", "aiTitle": "Docs"}, human("start", 3), human("the login retry is flaky again", 2)],
        )
        recs = self.run_cmd("show", "login retry flaky", env_session="abcd0001")
        self.assertEqual(self.kinds(recs, "session")[0]["id"], "ef010002")

    def test_partial_word_still_lists_the_all_words_matches(self):
        # "auth" is inside "authentication" (all-words rule) but is no whole word for the ranking.
        self.transcript("abcd0001", [{"type": "ai-title", "aiTitle": "authentication fix A"}, human("x", 1)])
        self.transcript("abcd0002", [{"type": "ai-title", "aiTitle": "authentication fix B"}, human("y", 2)])
        recs = self.run_cmd("show", "auth")
        self.assertEqual({c["id"] for c in self.kinds(recs, "candidate")}, {"abcd0001", "abcd0002"})
        search = [r for r in self.kinds(recs, "status") if r["check"] == "search"][0]
        self.assertEqual((search["method"], search["hits"]), ("all-words", 2))

    def test_hex_looking_words_are_ranked_not_treated_as_an_id(self):
        self.transcript("abcd0001", [{"type": "ai-title", "aiTitle": "ABC-123 fix login"}, human("x", 1)])
        self.transcript("abcd0002", [{"type": "ai-title", "aiTitle": "ABC-123 docs"}, human("y", 2)])
        recs = self.run_cmd("show", "abc-123 login")
        self.assertEqual(self.kinds(recs, "session")[0]["id"], "abcd0001")
        recs = self.run_cmd("show", "abc-123")
        search = [r for r in self.kinds(recs, "status") if r["check"] == "search"][0]
        self.assertEqual(search["method"], "bm25")

    def test_current_needs_the_env_variable(self):
        self.transcript("abcd0001", [human("x", 1)])
        recs = self.run_cmd("show", "current")
        self.assertFalse(self.kinds(recs, "status")[-1]["ok"])
        recs = self.run_cmd("show", "current", env_session="abcd0001")
        self.assertEqual(self.kinds(recs, "session")[0]["id"], "abcd0001")

    def test_long_session_keeps_goal_and_recent_turns(self):
        records = []
        for i in range(40):
            records += [human(f"prompt {i} " + "x" * 300, 40 - i), assistant(40 - i - 0.1, f"reply {i} " + "y" * 300)]
        self.transcript("long0001", [{"type": "ai-title", "aiTitle": "long session"}] + records)
        recs = self.run_cmd("show", "long", "--max-chars", "6000")
        turns = self.kinds(recs, "turn")
        self.assertTrue(turns[0]["prompt"].startswith("prompt 0"))
        self.assertTrue(turns[1]["prompt"].startswith("prompt 1"))
        self.assertTrue(turns[-1]["prompt"].startswith("prompt 39"))
        elided = self.kinds(recs, "elided")[0]["turns"]
        self.assertEqual(len(turns) + elided, 40)
        self.assertLess(sum(len(json.dumps(t)) for t in turns), 6000)


class Quote(Fixture):
    LINE = "I missed the unticked item, which is for the reviewer, so I should have run that check."

    def thinking(self, h, text, **extra):
        rec = assistant(h, **extra)
        rec["message"]["content"] = [{"type": "thinking", "thinking": text}]
        return rec

    def hits(self, *argv, **kw):
        return self.kinds(self.run_cmd("quote", *argv, **kw), "quote")

    def test_finds_a_reply_a_prompt_and_thinking(self):
        self.transcript("aaaa0001", [human("go", 3), assistant(2, "Sure. " + self.LINE)])
        self.transcript("aaaa0002", [human(self.LINE, 1)])
        self.transcript("aaaa0003", [human("go", 5), self.thinking(4, self.LINE)])
        hits = self.hits(self.LINE)
        self.assertEqual(
            [(h["id"], h["by"]) for h in hits], [("aaaa0003", "thinking"), ("aaaa0001", "claude"), ("aaaa0002", "user")]
        )
        self.assertEqual({h["coverage"] for h in hits}, {1.0})
        self.assertIn("unticked item", hits[0]["text"])

    def test_case_punctuation_and_line_wraps_do_not_matter(self):
        self.transcript("aaaa0001", [human("go", 2), assistant(1, "I **missed** the `unticked`\nitem, which is for X")])
        self.assertEqual(len(self.hits("i missed the UNTICKED item which is for x")), 1)

    def test_an_altered_quote_still_finds_the_original_first(self):
        # The later session holds the altered text word for word; the original is older and comes first.
        altered = "PR review missed it, " + self.LINE
        self.transcript("aaaa0001", [human("go", 5), assistant(4, self.LINE)])
        self.transcript("aaaa0002", [human(altered, 1)])
        hits = self.hits(altered)
        self.assertEqual([h["id"] for h in hits], ["aaaa0001", "aaaa0002"])
        self.assertLess(hits[0]["coverage"], hits[1]["coverage"])

    def test_a_weak_match_never_outranks_the_real_one(self):
        self.transcript("aaaa0001", [human("go", 9), assistant(8, "which is for the reviewer, so I should have left")])
        self.transcript("aaaa0002", [human("go", 2), assistant(1, self.LINE)])
        self.assertEqual(self.hits(self.LINE)[0]["id"], "aaaa0002")

    def test_same_words_in_another_order_are_no_match(self):
        self.transcript("aaaa0001", [human("go", 2), assistant(1, " ".join(reversed(self.LINE.split())))])
        recs = self.run_cmd("quote", self.LINE)
        self.assertEqual(self.kinds(recs, "quote"), [])
        search = [r for r in self.kinds(recs, "status") if r["check"] == "quote"][0]
        self.assertFalse(search["ok"])

    def test_a_quote_split_over_two_replies_counts_once(self):
        a, b = "alpha beta gamma delta epsilon zeta eta", "one two three four five six seven"
        self.transcript("aaaa0001", [human("go", 3), assistant(2, a), assistant(1, b)])
        hits = self.hits(a + " " + b)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["coverage"], 0.6)

    def test_pasted_text_in_a_prompt_is_searched(self):
        self.transcript("aaaa0001", [human(f"why? <pasted_content id=x>{self.LINE}</pasted_content>", 1)])
        self.assertEqual(self.hits(self.LINE)[0]["by"], "user")

    def test_searches_every_folder_by_default(self):
        far = "/w/other/repo"
        self.transcript("aaaa0001", [human("go", 2, cwd=far), assistant(1, self.LINE, cwd=far)], folder="-w-other-repo")
        self.assertEqual(len(self.hits(self.LINE)), 1)
        self.assertEqual(self.hits(self.LINE, "--scope", "bucket"), [])

    def test_leaves_out_the_current_session_and_tool_results(self):
        self.transcript("aaaa0001", [human(self.LINE, 1)])
        rec = tool_result(1)
        rec["message"]["content"][0]["content"] = self.LINE
        self.transcript("aaaa0002", [human("go", 2), rec])
        self.assertEqual(self.hits(self.LINE, env_session="aaaa0001"), [])

    def test_short_quote_and_empty_quote(self):
        self.transcript("aaaa0001", [human("go", 2), assistant(1, "the late-name case is next")])
        self.assertEqual(len(self.hits("late-name case")), 1)
        recs = self.run_cmd("quote", "...")
        self.assertFalse(recs[-1]["ok"])


class Since(unittest.TestCase):
    def test_forms(self):
        now = datetime(2026, 12, 2, 15, 30, tzinfo=timezone.utc)
        self.assertEqual(recap_scan.parse_since("24h", now), now - timedelta(hours=24))
        self.assertEqual(recap_scan.parse_since("3d", now), now - timedelta(days=3))
        today = recap_scan.parse_since("today", now)
        self.assertEqual((today.hour, today.minute), (0, 0))
        self.assertEqual(today - recap_scan.parse_since("yesterday", now), timedelta(days=1))
        self.assertEqual(recap_scan.parse_since("2026-12-01", now).date().isoformat(), "2026-12-01")
        with self.assertRaises(ValueError):
            recap_scan.parse_since("whenever", now)


class Scope(unittest.TestCase):
    def test_in_scope_is_a_path_prefix_not_a_string_prefix(self):
        self.assertTrue(recap_scan.in_scope("/w/bucket/repo/sub", "/w/bucket"))
        self.assertFalse(recap_scan.in_scope("/w/bucket-other/repo", "/w/bucket"))
        self.assertFalse(recap_scan.in_scope(None, "/w/bucket"))
        self.assertTrue(recap_scan.in_scope(None, None))


if __name__ == "__main__":
    unittest.main()
