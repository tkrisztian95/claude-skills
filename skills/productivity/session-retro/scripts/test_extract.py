"""Unit tests for extract.py. Run: python3 -m unittest discover -s <this dir> -v"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract  # noqa: E402


class BaseMerge(unittest.TestCase):
    def hit(self, cmd, branch="feat/x"):
        return extract.base_merge(cmd, branch) is not None

    def test_merging_the_base_into_a_feature_branch_counts(self):
        self.assertTrue(self.hit("git merge origin/main"))
        self.assertTrue(self.hit("git merge main"))
        self.assertTrue(self.hit("git fetch && git merge --no-edit origin/master"))
        self.assertTrue(self.hit("git pull origin main"))
        self.assertTrue(self.hit("git pull --no-rebase origin develop"))
        self.assertTrue(self.hit("git -C ../wt merge upstream/main"))

    def test_rebases_and_fast_forwards_do_not_count(self):
        self.assertFalse(self.hit("git rebase origin/main"))
        self.assertFalse(self.hit("git pull --rebase origin main"))
        self.assertFalse(self.hit("git pull -r origin main"))
        self.assertFalse(self.hit("git pull --ff-only origin main"))
        self.assertFalse(self.hit("git pull"))
        self.assertFalse(self.hit("git merge --abort"))
        self.assertFalse(self.hit("git merge feat/other"))
        self.assertFalse(self.hit("git merge mainline-fix"))

    def test_updating_the_base_itself_does_not_count(self):
        self.assertFalse(self.hit("git switch main && git merge origin/main"))
        self.assertFalse(self.hit("git merge origin/main", branch="main"))
        self.assertFalse(self.hit("git merge origin/main", branch="HEAD"))
        self.assertFalse(self.hit("git merge origin/main", branch=None))


class QuizGated(unittest.TestCase):
    def test_finds_ready_and_approve_with_the_pr(self):
        self.assertEqual(extract.quiz_gated("gh pr ready 12"), [dict(action="ready", repo=None, pr=12)])
        self.assertEqual(
            extract.quiz_gated("gh pr review 7 --repo octo/demo --approve -b 'LGTM 99'"),
            [dict(action="approve", repo="octo/demo", pr=7)],
        )
        self.assertEqual(
            extract.quiz_gated("cd x && gh pr review https://github.com/o/n/pull/5 -a"),
            [dict(action="approve", repo="o/n", pr=5)],
        )
        self.assertEqual(extract.quiz_gated("gh pr ready"), [dict(action="ready", repo=None, pr=None)])

    def test_ignores_other_review_events_and_undo(self):
        self.assertEqual(extract.quiz_gated("gh pr review 7 --comment -b 'see 12'"), [])
        self.assertEqual(extract.quiz_gated("gh pr review 7 --request-changes"), [])
        self.assertEqual(extract.quiz_gated("gh pr ready 7 --undo"), [])
        self.assertEqual(extract.quiz_gated("gh pr view 7"), [])


def entry(ts, result, pr=7, repo="octo/demo", mode="soft", missed=(), secs: "int | None" = 30, **kw):
    return dict(
        ts=ts,
        repo=repo,
        pr=pr,
        head_sha="a" * 40,
        mode=mode,
        kind="author",
        result=result,
        rounds=1,
        missed=list(missed),
        answer_seconds=secs,
        **kw,
    )


class QuizStats(unittest.TestCase):
    cutoff = datetime(2026, 11, 1, tzinfo=timezone.utc)

    def stats(self, entries, gated=()):
        return extract.quiz_stats(entries, list(gated), self.cutoff)

    def test_counts_rates_speed_and_most_missed_in_the_window(self):
        q = self.stats(
            [
                entry("2026-10-01T00:00:00Z", "fail", missed=["behaviour"]),  # before the window
                entry("2026-11-02T00:00:00Z", "pass", secs=10),
                entry("2026-11-03T00:00:00Z", "fail", missed=["decisions", "verification"], secs=50),
                entry("2026-11-04T00:00:00Z", "fail", missed=["decisions"], secs=30),
                entry("2026-11-05T00:00:00Z", "skip", secs=None),
            ]
        )
        self.assertEqual((q["logged"], q["passes"], q["fails"], q["skips"]), (4, 1, 2, 1))
        self.assertEqual((q["pass_rate_pct"], q["skip_pct"]), (33.3, 25.0))
        self.assertEqual(q["answer_seconds"], dict(mean=30.0, median=30))
        self.assertEqual(q["most_missed"], "decisions")
        self.assertFalse(q["too_easy"])

    def test_too_easy_after_ten_straight_passes(self):
        nine = [entry(f"2026-11-0{d}T00:00:00Z", "pass") for d in range(1, 10)]
        self.assertFalse(self.stats(nine)["too_easy"])
        self.assertTrue(self.stats(nine + [entry("2026-11-09T01:00:00Z", "pass")])["too_easy"])
        self.assertFalse(self.stats(nine + [entry("2026-11-09T01:00:00Z", "fail", missed=["behaviour"])])["too_easy"])

    def test_flags_a_fail_with_no_category(self):
        q = self.stats([entry("2026-11-02T00:00:00Z", "fail"), entry("2026-11-02T00:00:00Z", "fail", missed=["style"])])
        self.assertEqual(q["broken_entries"], 2)

    def test_lists_every_hard_skip_with_its_reason(self):
        q = self.stats(
            [
                entry("2026-11-02T00:00:00Z", "skip", mode="hard", reason="paired on it with the author"),
                entry("2026-11-03T00:00:00Z", "skip", mode="hard", reason=None, allow_skip_in_hard=True),
                entry("2026-11-04T00:00:00Z", "skip", mode="soft"),
            ]
        )
        self.assertEqual(
            [h["reason"] for h in q["hard_skips"]],
            ["paired on it with the author", "(no reason, allow_skip_in_hard=true)"],
        )

    def test_lists_soft_skips_without_a_reason(self):
        q = self.stats(
            [
                entry("2026-11-02T00:00:00Z", "skip", mode="soft", reason="docs only"),
                entry("2026-11-03T00:00:00Z", "skip", mode="soft", reason="none given"),
                entry("2026-11-04T00:00:00Z", "skip", mode="soft"),
                entry("2026-11-05T00:00:00Z", "skip", mode="hard", reason=None, allow_skip_in_hard=True),
            ]
        )
        self.assertEqual(
            [(s["ts"][:10], s["reason"]) for s in q["soft_skips_no_reason"]],
            [("2026-11-03", "none given"), ("2026-11-04", "(no reason)")],
        )

    def test_gated_actions_without_a_prior_pass(self):
        log = [
            entry("2026-11-02T10:00:00Z", "pass", pr=1),
            entry("2026-11-02T12:00:00Z", "pass", pr=2, repo="other/repo"),
        ]
        gated = [
            dict(ts="2026-11-02T11:00:00Z", action="ready", repo="octo/demo", pr=1, title="t"),  # passed
            dict(ts="2026-11-02T09:00:00Z", action="ready", repo=None, pr=1, title="t"),  # pass came later
            dict(ts="2026-11-02T13:00:00Z", action="approve", repo="octo/demo", pr=2, title="t"),  # other repo
            dict(ts="2026-11-02T13:00:00Z", action="approve", repo=None, pr=2, title="t"),  # pr-only match
            dict(ts="2026-11-02T13:00:00Z", action="ready", repo=None, pr=None, title="t"),
        ]  # no PR named
        g = self.stats(log, gated)["gated_actions"]
        self.assertEqual((g["count"], g["with_pr"], g["without_quiz_pass"], g["no_pr_named"]), (5, 4, 2, 1))
        self.assertEqual([(e["pr"], e["matched_by"]) for e in g["examples"]], [(1, "pr"), (2, "repo+pr")])

    def test_reads_the_log_and_skips_broken_lines(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "quiz.jsonl"), "w") as fh:
                fh.write(json.dumps(entry("2026-11-02T00:00:00Z", "pass")) + "\nnot json\n{}\n")
            self.assertEqual(len(extract.read_quiz_log(d)), 1)
            self.assertEqual(extract.read_quiz_log(os.path.join(d, "missing")), [])


if __name__ == "__main__":
    unittest.main()


class NextStepQuestions(unittest.TestCase):
    def test_next_step_questions_match(self):
        for text in [
            "merged, what now?",
            "what's next",
            "What is next?",
            "ok now what",
            "what should we do next?",
            "what do I do now",
            "next steps?",
            "both merged, what are next",
        ]:
            with self.subTest(text=text):
                self.assertTrue(extract.NEXT_Q.search(text))

    def test_other_what_questions_do_not_match(self):
        for text in [
            "what nowadays works",
            "whatever, next file",
            "what does this do",
            "add the next step to the plan",
            "what is the next.js version",
        ]:
            with self.subTest(text=text):
                self.assertFalse(extract.NEXT_Q.search(text))

    def test_post_merge_housekeeping_counts_as_acting(self):
        for cmd in [
            "git pull -q --ff-only",
            "git worktree remove ../wt",
            "git branch -d feat/x",
            "git -C ../wt rebase origin/main",
            "git stash drop stash@{0}",
            "claude plugin update tkrisztian95-skills@tkrisztian95",
            "claude plugin marketplace update tkrisztian95",
        ]:
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(extract.build({"name": "Bash", "input": {"command": cmd}}))

    def test_read_only_commands_do_not_count(self):
        for cmd in [
            "git status",
            "git log --oneline -3",
            "gh issue list",
            "claude plugin list",
            "git worktree list",
            "git branch --merged main",
        ]:
            with self.subTest(cmd=cmd):
                self.assertIsNone(extract.build({"name": "Bash", "input": {"command": cmd}}))


def session(sid, title, *texts):
    return {
        "session": sid,
        "title": title,
        "human": [{"ts": f"2026-12-0{i + 1}T10:00:00Z", "text": t} for i, t in enumerate(texts)],
    }


class Clusters(unittest.TestCase):
    def test_groups_similar_messages_across_sessions(self):
        sessions = [
            session("a", "A", "open the draft PR for this branch", "fix the login redirect bug"),
            session("b", "B", "open a draft PR for the branch please", "update the changelog wording"),
            session("c", "C", "open the draft PR on this branch", "rename the export button label"),
        ]
        got = extract.build_clusters(sessions)
        self.assertEqual(got["messages"], 6)
        self.assertEqual(len(got["groups"]), 1)
        g = got["groups"][0]
        self.assertEqual((g["messages"], g["sessions"]), (3, 3))
        self.assertIn("draft", g["words"])
        self.assertEqual({e["title"] for e in g["examples"]}, {"A", "B", "C"})

    def test_one_session_repeats_and_short_messages_are_left_out(self):
        sessions = [
            session("a", "A", "rerun the flaky checkout test", "rerun the flaky checkout test again", "yes"),
            session("b", "B", "ok push", "yes"),
        ]
        got = extract.build_clusters(sessions)
        self.assertEqual(got["messages"], 2)
        self.assertEqual(got["groups"], [])

    def test_cluster_flag_writes_clusters_json_under_isolated_python(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, out = os.path.join(tmp, "projects"), os.path.join(tmp, "out")
            os.makedirs(root)
            script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "extract.py")
            r = subprocess.run(
                [sys.executable, "-I", script, "--projects-root", root, "--out-dir", out, "--cluster"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(os.path.join(out, "clusters.json")) as fh:
                self.assertEqual(json.load(fh)["groups"], [])
            self.assertIn("clusters.json", r.stdout)
