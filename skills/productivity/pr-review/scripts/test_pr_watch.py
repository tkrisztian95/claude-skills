"""Tests for pr-watch.py: snapshot normalization, event diffing, arguments."""

import copy
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "pr-watch.py")
COPY = os.path.join(HERE, "..", "..", "address-review", "scripts", "pr-watch.py")

spec = importlib.util.spec_from_file_location("pr_watch", SCRIPT)
assert spec and spec.loader
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)

SHA_A = "a" * 40
SHA_B = "b" * 40


def gql(**over):
    pr = {
        "url": "https://github.com/o/r/pull/7",
        "state": "OPEN",
        "isDraft": True,
        "mergeable": "MERGEABLE",
        "mergeStateStatus": "CLEAN",
        "reviewDecision": None,
        "headRefOid": SHA_A,
        "commits": {
            "nodes": [
                {
                    "commit": {
                        "oid": SHA_A,
                        "author": {"name": "Me", "user": {"login": "me"}},
                        "statusCheckRollup": {"state": "PENDING"},
                    }
                }
            ]
        },
        "reviews": {
            "nodes": [
                {"id": "R1", "state": "CHANGES_REQUESTED", "body": "pls fix", "url": "r1", "author": {"login": "bob"}},
                {"id": "R2", "state": "COMMENTED", "body": "", "url": "r2", "author": {"login": "bob"}},
                {"id": "R3", "state": "PENDING", "body": "x", "url": "r3", "author": {"login": "bob"}},
            ]
        },
        "comments": {
            "nodes": [
                {"id": "I1", "updatedAt": "t1", "url": "i1", "author": {"login": "sonarqubecloud"}},
            ]
        },
        "reviewThreads": {
            "nodes": [
                {
                    "id": "T1",
                    "isResolved": False,
                    "path": "a.py",
                    "resolvedBy": None,
                    "comments": {"nodes": [{"id": "C1", "updatedAt": "t1", "url": "c1", "author": {"login": "bob"}}]},
                },
            ]
        },
    }
    pr.update(over)
    return {"data": {"repository": {"pullRequest": pr}}}


class Normalize(unittest.TestCase):
    def test_flattens_the_response(self):
        s = w.normalize(gql())
        self.assertEqual(s["head"], {"oid": SHA_A, "author": "me"})
        self.assertEqual(s["checks"], "PENDING")
        self.assertEqual(s["reviewDecision"], "NONE")
        self.assertEqual(s["threadComments"]["C1"]["thread"], "T1")
        self.assertEqual(s["threadComments"]["C1"]["path"], "a.py")

    def test_skips_pending_and_empty_commented_reviews(self):
        self.assertEqual(set(w.normalize(gql())["reviews"]), {"R1"})

    def test_deleted_user_and_no_rollup(self):
        data = gql()
        pr = data["data"]["repository"]["pullRequest"]
        pr["comments"]["nodes"][0]["author"] = None
        pr["commits"]["nodes"][0]["commit"]["statusCheckRollup"] = None
        pr["commits"]["nodes"][0]["commit"]["author"] = {"name": "Anon", "user": None}
        s = w.normalize(data)
        self.assertEqual(s["comments"]["I1"]["author"], "ghost")
        self.assertEqual(s["checks"], "NONE")
        self.assertEqual(s["head"]["author"], "Anon")


class Diff(unittest.TestCase):
    def setUp(self):
        self.old = w.normalize(gql())
        self.new = copy.deepcopy(self.old)

    def events(self, me="me"):
        return w.diff(self.old, self.new, me)

    def test_no_change_no_events(self):
        self.assertEqual(self.events(), ([], False))

    def test_thread_reply_and_new_thread(self):
        self.new["threadComments"]["C2"] = {
            "author": "bob",
            "updatedAt": "t2",
            "url": "c2",
            "path": "a.py",
            "thread": "T1",
        }
        self.new["threads"]["T2"] = {"resolved": False, "resolvedBy": "", "path": "b.py"}
        self.new["threadComments"]["C3"] = {
            "author": "copilot",
            "updatedAt": "t2",
            "url": "c3",
            "path": "b.py",
            "thread": "T2",
        }
        ev, done = self.events()
        self.assertIn("thread-reply: bob on a.py c2", ev)
        self.assertIn("new-thread: copilot on b.py c3", ev)
        self.assertFalse(done)

    def test_own_activity_is_skipped(self):
        self.new["threadComments"]["C2"] = {
            "author": "Me",
            "updatedAt": "t2",
            "url": "c2",
            "path": "a.py",
            "thread": "T1",
        }
        self.new["comments"]["I2"] = {"author": "me", "updatedAt": "t2", "url": "i2"}
        self.new["head"] = {"oid": SHA_B, "author": "me"}
        self.new["threads"]["T1"] = {"resolved": True, "resolvedBy": "me", "path": "a.py"}
        self.assertEqual(self.events(), ([], False))

    def test_include_self_reports_own_activity(self):
        self.new["comments"]["I2"] = {"author": "me", "updatedAt": "t2", "url": "i2"}
        self.assertEqual(self.events(me=""), (["comment: me i2"], False))

    def test_push_by_someone_else(self):
        self.new["head"] = {"oid": SHA_B, "author": "bob"}
        ev, _ = self.events()
        self.assertEqual(ev, [f"push: bbbbbbb by bob https://github.com/o/r/pull/7/commits/{SHA_B}"])

    def test_bot_edits_its_comment_in_place(self):
        self.new["comments"]["I1"] = {"author": "sonarqubecloud", "updatedAt": "t9", "url": "i1"}
        self.assertEqual(self.events()[0], ["edited: sonarqubecloud i1"])

    def test_new_review(self):
        self.new["reviews"]["R9"] = {"author": "alice", "state": "APPROVED", "url": "r9"}
        self.assertEqual(self.events()[0], ["review: alice APPROVED r9"])

    def test_resolved_and_unresolved(self):
        self.new["threads"]["T1"] = {"resolved": True, "resolvedBy": "bob", "path": "a.py"}
        self.assertEqual(self.events()[0], ["resolved: thread on a.py by bob"])
        self.old, self.new = self.new, copy.deepcopy(self.old)
        self.assertEqual(self.events()[0], ["unresolved: thread on a.py"])

    def test_checks_report_terminal_states_only(self):
        self.new["checks"] = "FAILURE"
        self.assertEqual(
            self.events()[0], ["checks: PENDING -> FAILURE on aaaaaaa https://github.com/o/r/pull/7/checks"]
        )
        self.old, self.new = self.new, copy.deepcopy(self.new)
        self.new["checks"] = "PENDING"  # a re-run starting is not news
        self.assertEqual(self.events()[0], [])

    def test_conflicts_ignore_unknown(self):
        self.new["mergeable"] = "UNKNOWN"
        self.assertEqual(self.events()[0], [])
        self.new["mergeable"] = "CONFLICTING"
        self.assertEqual(
            self.events()[0], ["conflicts: the PR now conflicts with its base https://github.com/o/r/pull/7"]
        )
        self.old, self.new = self.new, copy.deepcopy(self.new)
        self.new["mergeable"] = "MERGEABLE"
        self.assertEqual(self.events()[0], ["conflicts: cleared"])

    def test_behind_base(self):
        # A base that moved on, with branch protection requiring an up-to-date
        # branch: GitHub shows "Update branch" while mergeable stays MERGEABLE.
        self.new["mergeState"] = "BEHIND"
        self.assertEqual(
            self.events()[0],
            ["behind: the PR is behind its base, update the branch https://github.com/o/r/pull/7"],
        )
        self.old, self.new = self.new, copy.deepcopy(self.new)
        self.new["mergeState"] = "CLEAN"
        self.assertEqual(self.events()[0], ["behind: cleared, up to date with its base"])

    def test_behind_ignores_unknown(self):
        # GitHub computes the merge state lazily; UNKNOWN in between is not news.
        self.new["mergeState"] = "UNKNOWN"
        self.assertEqual(self.events()[0], [])
        self.old, self.new = self.new, copy.deepcopy(self.new)
        self.new["mergeState"] = "BEHIND"
        self.assertEqual(self.events()[0], [])

    def test_behind_to_conflicts_is_not_cleared(self):
        self.old["mergeState"] = "BEHIND"
        self.new["mergeState"] = "DIRTY"
        self.new["mergeable"] = "CONFLICTING"
        self.assertEqual(
            self.events()[0], ["conflicts: the PR now conflicts with its base https://github.com/o/r/pull/7"]
        )

    def test_behind_after_upgrade_from_old_state(self):
        # A state file written before mergeState existed must not crash, and a
        # PR that is already behind is reported once.
        del self.old["mergeState"]
        self.assertEqual(self.events()[0], [])
        self.new["mergeState"] = "BEHIND"
        self.assertEqual(self.events()[0][0].split(":")[0], "behind")

    def test_summary_says_behind(self):
        self.new["mergeState"] = "BEHIND"
        self.assertIn("behind its base", w.summary(self.new))
        self.assertNotIn("behind", w.summary(self.old))

    def test_decision_and_draft(self):
        self.new["reviewDecision"] = "APPROVED"
        self.new["isDraft"] = False
        self.assertEqual(self.events()[0], ["decision: NONE -> APPROVED", "ready: marked ready for review"])

    def test_merged_ends_the_watch(self):
        self.new["state"] = "MERGED"
        ev, done = self.events()
        self.assertTrue(done)
        self.assertEqual(ev, ["merged: https://github.com/o/r/pull/7 (watcher stopped)"])

    def test_lines_carry_no_comment_text(self):
        s = w.normalize(gql())
        self.assertNotIn("body", s["reviews"]["R1"])
        self.assertNotIn("pls fix", repr(s))


class Args(unittest.TestCase):
    def test_number_only_and_repo(self):
        a = w.parse_args(["7"])
        self.assertEqual((a.repo, a.number, a.interval), (None, 7, 60))
        a = w.parse_args(["o/r", "#7", "--interval", "5"])
        self.assertEqual((a.repo, a.number, a.interval), ("o/r", 7, 15))

    def test_rejects_non_numbers(self):
        with self.assertRaises(SystemExit):
            w.parse_args(["o/r", "abc"])


class CopyInSync(unittest.TestCase):
    def test_address_review_copy_is_identical(self):
        # Each skill must work when installed on its own, so address-review
        # ships its own copy. This keeps the two from drifting.
        if not os.path.exists(COPY):
            self.skipTest("address-review copy not present")
        with open(SCRIPT, "rb") as a, open(COPY, "rb") as b:
            self.assertEqual(
                a.read(),
                b.read(),
                "run: cp skills/productivity/pr-review/scripts/pr-watch.py skills/productivity/address-review/scripts/",
            )


if __name__ == "__main__":
    unittest.main()
