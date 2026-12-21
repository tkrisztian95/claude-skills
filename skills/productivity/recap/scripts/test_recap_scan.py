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


class MatchFilter(Fixture):
    def test_ticket_key_found_in_any_prompt_branch_or_title(self):
        self.transcript("late0001", [human("start", 5), human("now pick up abc-123 please", 4)])
        self.transcript("brch0002", [human("go on", 3, branch="feat/ABC123-login")])
        self.transcript("titl0003", [{"type": "ai-title", "aiTitle": "ABC_123 plan"}, human("x", 2)])
        self.transcript("near0004", [human("work on ABC-1234 and XABC-123", 1)])
        self.transcript("none0005", [human("unrelated", 1)])
        self.register("brch0002", os.getpid(), status="busy")
        recs = self.run_cmd("list", "--since", "2d", "--match", "ABC-123")
        by_id = {r["id"]: r for r in self.kinds(recs, "session")}
        self.assertEqual(set(by_id), {"late0001", "brch0002", "titl0003"})
        self.assertEqual(by_id["late0001"]["matched"], {"ABC-123": ["prompts"]})
        self.assertIn("branches", by_id["brch0002"]["matched"]["ABC-123"])
        self.assertEqual(by_id["brch0002"]["state"], "running")
        self.assertNotIn("turns", by_id["late0001"])
        self.assertEqual(self.kinds(recs, "status")[0]["match"], ["ABC-123"])

    def test_any_term_counts_and_this_session_is_left_out(self):
        self.transcript("self0001", [human("/pickup https://github.com/o/r/issues/42", 1)])
        self.transcript("pr000002", [human("x", 2), assistant(1.5, "Opened https://github.com/o/r/pull/7")])
        self.transcript("iss00003", [human("fix issues/42 in o/r", 2)])
        recs = self.run_cmd(
            "list", "--since", "1d", "--match", "issues/42", "--match", "pull/7", env_session="self0001"
        )
        ids = {r["id"] for r in self.kinds(recs, "session")}
        self.assertEqual(ids, {"pr000002", "iss00003"})
        self.assertNotIn("current", {r["check"] for r in self.kinds(recs, "status")})

    def test_unknown_current_session_is_reported(self):
        self.transcript("self0001", [human("/pickup ABC-9", 1)])
        recs = self.run_cmd("list", "--since", "1d", "--match", "ABC-9")
        checks = {r["check"]: r for r in self.kinds(recs, "status")}
        self.assertFalse(checks["current"]["ok"])
        self.assertEqual([r["id"] for r in self.kinds(recs, "session")], ["self0001"])

    def test_without_match_list_is_unchanged(self):
        self.transcript("aaaa0001", [human("x", 1)])
        recs = self.run_cmd("list", "--since", "1d")
        self.assertNotIn("matched", self.kinds(recs, "session")[0])
        self.assertNotIn("match", self.kinds(recs, "status")[0])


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
