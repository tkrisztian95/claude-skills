"""Unit tests for pr_ask_review_scan.py. Run: python3 -m unittest discover -s <this dir> -v"""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pr_ask_review_scan as rr  # noqa: E402


def iso(hours_ago: float) -> str:
    return (rr.NOW - timedelta(hours=hours_ago)).isoformat().replace("+00:00", "Z")


def human(text, h, cwd="/w/bucket/repo", branch="main"):
    return {
        "type": "user",
        "origin": {"kind": "human"},
        "message": {"role": "user", "content": text},
        "timestamp": iso(h),
        "cwd": cwd,
        "gitBranch": branch,
    }


def assistant(text, h, cwd="/w/bucket/repo", branch="main"):
    return {
        "type": "assistant",
        "message": {"role": "assistant", "content": [{"type": "text", "text": text}]},
        "timestamp": iso(h),
        "cwd": cwd,
        "gitBranch": branch,
    }


def pr_link(repo, n, h):
    return {
        "type": "pr-link",
        "prNumber": n,
        "prRepository": repo,
        "prUrl": f"https://github.com/{repo}/pull/{n}",
        "timestamp": iso(h),
    }


class Fixture:
    """A fake ~/.claude with transcripts and focus files."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.projects = os.path.join(self.root, "projects")
        self.focus = os.path.join(self.root, "focus")
        self.sessions = os.path.join(self.root, "sessions")
        for d in (self.projects, self.focus, self.sessions):
            os.makedirs(d)

    def transcript(self, sid, events, folder="-w-bucket-repo"):
        d = os.path.join(self.projects, folder)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, sid + ".jsonl"), "w") as fh:
            for e in events:
                fh.write(json.dumps(e) + "\n")

    def topic(self, bucket, slug, prs, sessions=()):
        d = os.path.join(self.focus, bucket)
        os.makedirs(os.path.join(d, "sessions"), exist_ok=True)
        path = os.path.join(d, "topics.json")
        data = {"version": 1, "topics": {}}
        if os.path.exists(path):
            with open(path) as fh:
                data = json.load(fh)
        data["topics"][slug] = {"title": slug, "prs": list(prs)}
        with open(path, "w") as fh:
            json.dump(data, fh)
        for sid in sessions:
            with open(os.path.join(d, "sessions", sid + ".json"), "w") as fh:
                json.dump({"topic": slug}, fh)

    def run(self, *argv, env_session=None):
        out = io.StringIO()
        env = {"CLAUDE_CODE_SESSION_ID": env_session} if env_session else {}
        with mock.patch.dict(os.environ, env, clear=False), contextlib.redirect_stdout(out):
            if not env_session:
                os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            rr.main(
                [
                    "collect",
                    "--no-gh",
                    "--scope",
                    "all",
                    "--projects-root",
                    self.projects,
                    "--focus-dir",
                    self.focus,
                    "--sessions-dir",
                    self.sessions,
                    *argv,
                ]
            )
        return [json.loads(ln) for ln in out.getvalue().splitlines()]

    def close(self):
        self.tmp.cleanup()


class HelperTests(unittest.TestCase):
    def test_pr_ref_from_url_and_ref(self):
        self.assertEqual(rr.pr_ref("https://github.com/o/r/pull/12"), "o/r#12")
        self.assertEqual(rr.pr_ref("see https://github.com/o/r/pull/12/files"), "o/r#12")
        self.assertEqual(rr.pr_ref("o/r#7"), "o/r#7")
        self.assertIsNone(rr.pr_ref("#7"))
        self.assertIsNone(rr.pr_ref("nonsense"))

    def test_ticket_keys_skip_noise(self):
        self.assertEqual(rr.ticket_keys("feat/abc-12-login", "UTF-8 and PROJ-3"), ["ABC-12", "PROJ-3"])

    def test_summary_prefers_summary_section(self):
        body = (
            "<!-- template -->\n## Summary\n\nAdds the login redirect.\nKeeps the return URL.\n\n## Test plan\n- [ ] x"
        )
        self.assertEqual(rr.summary_of(body), "Adds the login redirect. Keeps the return URL.")

    def test_summary_falls_back_to_first_paragraph(self):
        self.assertEqual(rr.summary_of("First para here.\n\nSecond."), "First para here.")
        self.assertIsNone(rr.summary_of(""))

    def test_summary_is_clipped(self):
        self.assertTrue((rr.summary_of("x " * 400, n=50) or "").endswith("…"))

    def test_size_label_by_files_and_lines(self):
        self.assertEqual(rr.size_label(1, 10, 5), "tiny")
        self.assertEqual(rr.size_label(2, 30, 20), "tiny")
        self.assertEqual(rr.size_label(3, 10, 5), "small")
        self.assertEqual(rr.size_label(5, 200, 100), "small")
        self.assertEqual(rr.size_label(6, 10, 5), "medium")
        self.assertEqual(rr.size_label(2, 300, 50), "medium")
        self.assertEqual(rr.size_label(29, 1000, 400), "medium")
        self.assertEqual(rr.size_label(30, 10, 5), "big")
        self.assertEqual(rr.size_label(10, 1200, 400), "big")

    def test_size_label_unknown_without_counts(self):
        self.assertIsNone(rr.size_label(None, 10, 5))
        self.assertIsNone(rr.size_label(3, None, None))


class StackTests(unittest.TestCase):
    def rows(self, *specs):
        return {f"o/r#{n}": {"base": base, "head": head} for n, base, head in specs}

    def test_attention_flags_draft_and_no_reviewers(self):
        p = dict(state="OPEN", isDraft=True, reviewRequests=[], latestReviews=[], author={"login": "me"})
        self.assertEqual(rr.attention_of(p), ["draft", "no_reviewers"])

    def test_attention_requested_user_or_team_counts_as_reviewer(self):
        for req in ({"login": "ana"}, {"slug": "web-team"}, {"name": "Web Team"}):
            p = dict(state="OPEN", isDraft=False, reviewRequests=[req], latestReviews=[])
            self.assertEqual(rr.attention_of(p), [], req)

    def test_attention_past_reviewer_counts_but_self_review_does_not(self):
        base = dict(state="OPEN", isDraft=False, reviewRequests=[], author={"login": "me"})
        other = dict(base, latestReviews=[{"author": {"login": "ana"}, "state": "COMMENTED"}])
        self.assertEqual(rr.attention_of(other), [])
        own = dict(base, latestReviews=[{"author": {"login": "me"}, "state": "COMMENTED"}])
        self.assertEqual(rr.attention_of(own), ["no_reviewers"])

    def test_attention_skips_merged_and_closed(self):
        for state in ("MERGED", "CLOSED"):
            p = dict(state=state, isDraft=True, reviewRequests=[], latestReviews=[])
            self.assertEqual(rr.attention_of(p), [])

    def test_openspec_changes_skip_archive_and_find_nested_roots(self):
        paths = [
            "openspec/changes/add-login/tasks.md",
            "openspec/changes/add-login/specs/auth/spec.md",
            "openspec/changes/archive/2026-01-02-old/tasks.md",
            "web/openspec/changes/fix-nav/proposal.md",
            "src/openspec_changes.py",
        ]
        self.assertEqual(
            rr.openspec_changes(paths),
            {"add-login": "openspec/changes/add-login", "fix-nav": "web/openspec/changes/fix-nav"},
        )

    def test_tasks_progress_counts_checkboxes(self):
        text = "## 1. Setup\n- [x] 1.1 a\n- [X] 1.2 b\n  * [ ] 1.3 c\nnot - [ ] a task\n"
        self.assertEqual(rr.tasks_progress(text), (2, 3))
        self.assertEqual(rr.tasks_progress("no tasks"), (0, 0))

    def test_linear_stack_bottom_first(self):
        prs = self.rows((3, "feat/b", "feat/c"), (1, "main", "feat/a"), (2, "feat/a", "feat/b"))
        stacks = rr.build_stacks(prs)
        self.assertEqual(len(stacks), 1)
        self.assertEqual(stacks[0]["order"], ["o/r#1", "o/r#2", "o/r#3"])
        self.assertEqual(stacks[0]["base"], "main")
        self.assertFalse(stacks[0]["forked"])

    def test_standalone_prs_are_not_stacks(self):
        prs = self.rows((1, "main", "feat/a"), (2, "main", "feat/b"))
        self.assertEqual(rr.build_stacks(prs), [])

    def test_fork_keeps_both_children(self):
        prs = self.rows((1, "main", "a"), (2, "a", "b"), (3, "a", "c"))
        st = rr.build_stacks(prs)[0]
        self.assertEqual(st["order"], ["o/r#1", "o/r#2", "o/r#3"])
        self.assertTrue(st["forked"])

    def test_same_branch_names_in_other_repos_do_not_chain(self):
        prs = {"o/x#1": {"base": "main", "head": "a"}, "o/y#2": {"base": "a", "head": "b"}}
        self.assertEqual(rr.build_stacks(prs), [])

    def test_closure_walks_up_and_down(self):
        open_prs = {
            "o/r": [
                {"number": 1, "baseRefName": "main", "headRefName": "a"},
                {"number": 2, "baseRefName": "a", "headRefName": "b"},
                {"number": 3, "baseRefName": "b", "headRefName": "c"},
                {"number": 9, "baseRefName": "main", "headRefName": "z"},
            ]
        }
        self.assertEqual(sorted(rr.stack_closure(["o/r#2"], open_prs)), ["o/r#1", "o/r#3"])
        self.assertEqual(rr.stack_closure(["o/r#9"], open_prs), [])


class CollectTests(unittest.TestCase):
    def setUp(self):
        self.f = Fixture()

    def tearDown(self):
        self.f.close()

    def kinds(self, recs, kind):
        return [r for r in recs if r["kind"] == kind]

    def test_current_session_linked_and_mentioned(self):
        self.f.transcript(
            "aaaa1111",
            [
                human("open the PRs", 2, branch="feat/a"),
                pr_link("o/r", 1, 1.9),
                assistant("Opened https://github.com/o/r/pull/1, builds on https://github.com/o/r/pull/5", 1.8),
            ],
        )
        recs = self.f.run(env_session="aaaa1111")
        prs = {p["ref"]: p for p in self.kinds(recs, "pr")}
        self.assertFalse(prs["o/r#1"]["mentioned_only"])
        self.assertTrue(prs["o/r#5"]["mentioned_only"])
        self.assertFalse(prs["o/r#1"]["read"])  # --no-gh
        self.assertTrue(any(r.get("check") == "gh" and not r["ok"] for r in recs))

    def test_no_current_session_is_reported(self):
        recs = self.f.run()
        self.assertTrue(any(r.get("check") == "current" and not r["ok"] for r in recs))

    def test_related_by_branch_ticket_pr_and_topic(self):
        self.f.transcript("seed0001", [human("work", 3, branch="feat/proj-12-a"), pr_link("o/r", 1, 2.9)])
        self.f.transcript("sameb002", [human("more", 2, branch="feat/proj-12-a"), pr_link("o/r", 2, 1.9)])
        self.f.transcript("ticket03", [human("b part", 2, branch="feat/proj-12-b"), pr_link("o/r", 3, 1.9)])
        self.f.transcript("sharepr4", [human("review", 2, branch="other"), pr_link("o/r", 1, 1.9)])
        self.f.transcript("topic005", [human("x", 2, branch="t"), pr_link("o/r", 4, 1.9)])
        self.f.transcript("unrel006", [human("y", 2, branch="u"), pr_link("o/r", 8, 1.9)])
        self.f.topic("work", "login", ["o/r#1", "o/q#7"], sessions=["seed0001", "topic005"])
        recs = self.f.run("--related", env_session="seed0001")
        related = {s["id"]: s["why"] for s in self.kinds(recs, "session") if not s["seed"]}
        self.assertIn("same branch feat/proj-12-a", related["sameb002"])
        self.assertIn("same ticket PROJ-12", related["ticket03"])
        self.assertIn("shares PR o/r#1", related["sharepr4"])
        self.assertIn("same topic login", related["topic005"])
        self.assertNotIn("unrel006", related)
        refs = {p["ref"] for p in self.kinds(recs, "pr")}
        self.assertEqual(refs, {"o/r#1", "o/r#2", "o/r#3", "o/r#4", "o/q#7"})

    def test_without_related_only_seed_prs(self):
        self.f.transcript("seed0001", [human("work", 3, branch="feat/a"), pr_link("o/r", 1, 2.9)])
        self.f.transcript("sameb002", [human("more", 2, branch="feat/a"), pr_link("o/r", 2, 1.9)])
        recs = self.f.run(env_session="seed0001")
        self.assertEqual({p["ref"] for p in self.kinds(recs, "pr")}, {"o/r#1"})

    def test_old_sessions_fall_outside_since(self):
        self.f.transcript("seed0001", [human("work", 3, branch="feat/a"), pr_link("o/r", 1, 2.9)])
        self.f.transcript("old00002", [human("more", 24 * 30, branch="feat/a"), pr_link("o/r", 2, 24 * 30)])
        recs = self.f.run("--related", "--since", "7d", env_session="seed0001")
        self.assertEqual({p["ref"] for p in self.kinds(recs, "pr")}, {"o/r#1"})

    def test_named_pr_and_topic_seed(self):
        self.f.topic("work", "login", ["o/r#1"])
        recs = self.f.run("--pr", "https://github.com/o/r/pull/9", "--topic", "login")
        self.assertEqual({p["ref"] for p in self.kinds(recs, "pr")}, {"o/r#1", "o/r#9"})

    def test_with_gh_related_uses_pr_heads_and_open_prs_only(self):
        # Seed sits on a shared checkout branch "local/verify"; its PR's head is feat/a.
        self.f.transcript("seed0001", [human("work", 3, branch="local/verify"), pr_link("o/r", 1, 2.9)])
        # Same checkout branch, unrelated work: must not match.
        self.f.transcript("noise002", [human("x", 2, branch="local/verify"), pr_link("o/r", 8, 1.9)])
        # Worked on the seed PR's head branch: matches; its merged PR is not a candidate.
        self.f.transcript("onhead03", [human("y", 2, branch="feat/a"), pr_link("o/r", 7, 1.9)])
        # Open PR with the same ticket in its title: matches.
        self.f.transcript("ticket04", [human("z", 2, branch="feat/z"), pr_link("o/r", 3, 1.9)])
        views = {
            1: dict(
                number=1,
                title="PROJ-5 login",
                state="OPEN",
                isDraft=False,
                baseRefName="main",
                headRefName="feat/a",
                body="## Summary\nLogin fix.",
                reviewRequests=[{"login": "ana"}],
                headRefOid="sha1",
                files=[{"path": "openspec/changes/add-login/tasks.md"}, {"path": "src/login.py"}],
            ),
            3: dict(
                number=3,
                title="PROJ-5 docs",
                state="OPEN",
                isDraft=True,
                baseRefName="main",
                headRefName="feat/z",
                body="",
                headRefOid="sha3",
                files=[{"path": "openspec/changes/archive/2026-01-02-docs/tasks.md"}],
            ),
            2: dict(
                number=2,
                title="on top",
                state="OPEN",
                isDraft=False,
                baseRefName="feat/a",
                headRefName="feat/b",
                body="",
                headRefOid="sha2",
                files=[{"path": "openspec/changes/add-logout/proposal.md"}],
            ),
        }
        open_list = [
            dict(number=1, title="PROJ-5 login", baseRefName="main", headRefName="feat/a"),
            dict(number=2, title="on top", baseRefName="feat/a", headRefName="feat/b"),
            dict(number=3, title="PROJ-5 docs", baseRefName="main", headRefName="feat/z"),
            dict(number=8, title="other thing", baseRefName="main", headRefName="feat/other"),
        ]

        def fake_pr(ref):
            n = rr.split_ref(ref)[1]
            return (views[n], None) if n in views else (None, "not found")

        tasks = {
            ("sha1", "openspec/changes/add-login/tasks.md"): "- [x] 1.1 a\n- [x] 1.2 b\n",
            ("sha2", "openspec/changes/add-logout/tasks.md"): "- [x] 1.1 a\n- [ ] 1.2 b\n",
        }

        def fake_file(repo, path, ref):
            return tasks.get((ref, path)), None

        out = io.StringIO()
        with (
            mock.patch.object(rr, "gh_ready", return_value=(True, "ok")),
            mock.patch.object(rr, "gh_pr", side_effect=fake_pr),
            mock.patch.object(rr, "gh_open_prs", return_value=(open_list, None)),
            mock.patch.object(rr, "gh_file", side_effect=fake_file),
            mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "seed0001"}),
            contextlib.redirect_stdout(out),
        ):
            rr.main(
                [
                    "collect",
                    "--related",
                    "--scope",
                    "all",
                    "--projects-root",
                    self.f.projects,
                    "--focus-dir",
                    self.f.focus,
                    "--sessions-dir",
                    self.f.sessions,
                ]
            )
        recs = [json.loads(ln) for ln in out.getvalue().splitlines()]
        related = {s["id"]: s["why"] for s in self.kinds(recs, "session") if not s["seed"]}
        self.assertNotIn("noise002", related)
        self.assertIn("same branch feat/a", related["onhead03"])
        self.assertIn("same ticket PROJ-5", related["ticket04"])
        prs = {p["ref"]: p for p in self.kinds(recs, "pr")}
        self.assertEqual(set(prs), {"o/r#1", "o/r#2", "o/r#3"})  # #2 joins as the stack above #1
        self.assertIn("stack", prs["o/r#2"]["sources"])
        self.assertEqual(prs["o/r#3"]["attention"], ["draft", "no_reviewers"])
        self.assertEqual(prs["o/r#1"]["attention"], ["spec_not_archived"])
        self.assertEqual(
            prs["o/r#1"]["openspec"],
            [{"change": "add-login", "dir": "openspec/changes/add-login", "done": 2, "total": 2}],
        )
        self.assertEqual(prs["o/r#2"]["attention"], ["no_reviewers"])  # 1 of 2 tasks done
        self.assertEqual(prs["o/r#3"]["openspec"], [])  # already archived
        self.assertEqual(prs["o/r#1"]["reviewers"], ["ana"])
        summary = self.kinds(recs, "summary")[0]
        self.assertEqual(summary["drafts"], ["o/r#3"])
        self.assertEqual(summary["no_reviewers"], ["o/r#2", "o/r#3"])
        self.assertEqual(summary["spec_not_archived"], ["o/r#1"])
        self.assertEqual((prs["o/r#1"]["stack_pos"], prs["o/r#2"]["stack_pos"]), (1, 2))
        self.assertEqual(prs["o/r#1"]["summary"], "Login fix.")
        self.assertNotIn("stack", prs["o/r#3"])

    def test_unknown_topic_is_reported(self):
        recs = self.f.run("--topic", "nope")
        self.assertTrue(any(r.get("check") == "topic" and not r["ok"] for r in recs))

    def test_ambiguous_session_prefix_is_reported(self):
        self.f.transcript("abc00001", [human("a", 1)])
        self.f.transcript("abc00002", [human("b", 1)])
        recs = self.f.run("--session", "abc")
        self.assertTrue(any(r.get("check") == "session" and not r["ok"] for r in recs))


if __name__ == "__main__":
    unittest.main()
