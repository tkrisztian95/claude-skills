"""Unit tests for wrap_scan.py. Run: python3 -m unittest discover -s <this dir> -v"""

import argparse
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wrap_scan  # noqa: E402


def iso(days_ago: int) -> str:
    return (wrap_scan.NOW - timedelta(days=days_ago)).isoformat().replace("+00:00", "Z")


def node(**over):
    base = {
        "number": 7,
        "title": "t",
        "url": "u",
        "isDraft": False,
        "createdAt": iso(1),
        "updatedAt": iso(1),
        "headRefName": "feat/x",
        "repository": {"nameWithOwner": "o/r"},
        "mergeable": "MERGEABLE",
        "mergeStateStatus": "CLEAN",
        "reviewDecision": None,
        "commits": {"nodes": [{"commit": {"statusCheckRollup": {"state": "SUCCESS"}}}]},
        "reviewThreads": {"nodes": []},
    }
    base.update(over)
    return base


class PrFlags(unittest.TestCase):
    def flags(self, **over):
        return wrap_scan.pr_flags(node(**over), draft_days=3, stale_days=14)["flags"]

    def test_clean_pr_has_no_flags(self):
        self.assertEqual(self.flags(), [])

    def test_draft_age_threshold(self):
        self.assertEqual(self.flags(isDraft=True, createdAt=iso(3)), [])
        self.assertIn("draft_stale", self.flags(isDraft=True, createdAt=iso(4)))

    def test_conflicting_failing_threads_stale(self):
        f = self.flags(
            mergeable="CONFLICTING",
            updatedAt=iso(20),
            commits={"nodes": [{"commit": {"statusCheckRollup": {"state": "FAILURE"}}}]},
            reviewThreads={"nodes": [{"isResolved": False}, {"isResolved": True}]},
        )
        self.assertEqual(f, ["stale", "conflicting", "checks_failing", "unresolved_threads"])

    def test_approved_draft_is_not_approved_unmerged(self):
        self.assertIn("approved_unmerged", self.flags(reviewDecision="APPROVED"))
        self.assertNotIn("approved_unmerged", self.flags(reviewDecision="APPROVED", isDraft=True))

    def test_missing_rollup_is_tolerated(self):
        rec = wrap_scan.pr_flags(node(commits={"nodes": []}), 3, 14)
        self.assertIsNone(rec["checks"])


class TicketKeys(unittest.TestCase):
    def test_extracts_and_dedupes(self):
        self.assertEqual(
            wrap_scan.ticket_keys("ABC-12: fix", "feat/abc-12", "Closes ABC-12, see PROJ-9"),
            ["ABC-12", "PROJ-9"],
        )

    def test_ignores_standards(self):
        self.assertEqual(wrap_scan.ticket_keys("UTF-8 and SHA-256 per RFC-9110"), [])


class PrTicketRecord(unittest.TestCase):
    def test_keys_from_title_and_lower_case_branch(self):
        rec = wrap_scan.pr_ticket_record(
            {
                "number": 4,
                "title": "Fix crash",
                "headRefName": "fix/abc-12-crash",
                "isDraft": True,
                "url": "u",
                "repository": {"nameWithOwner": "o/r"},
            }
        )
        self.assertEqual(
            rec, {"kind": "pr_ticket", "repo": "o/r", "number": 4, "url": "u", "draft": True, "tickets": ["ABC-12"]}
        )

    def test_no_keys_no_record(self):
        self.assertIsNone(wrap_scan.pr_ticket_record({"title": "Bump deps", "headRefName": "chore/deps"}))


class UntrackedTestItems(unittest.TestCase):
    BODY = "\n".join(
        [
            "## Summary",
            "- [ ] not in the test plan, ignored",
            "## Test plan",
            "- [x] unit tests pass",
            "- [ ] verify in production after deploy",
            "- [ ] check the nightly job — follow-up #42",
            "- [ ] alert fires in staging — https://example.com/issues/7",
            "- [ ] dashboard updated — PROJ-12",
            "- [ ] cross-repo check — owner/repo#9",
            "- [ ] escaped is not a link \\#3",
            "```",
            "- [ ] inside a code fence, ignored",
            "```",
            "* [ ] star bullet, still unticked",
            "---",
            "- [ ] after the footer rule, ignored",
        ]
    )

    def test_flags_only_unlinked_unticked_items_in_test_plan(self):
        self.assertEqual(
            wrap_scan.untracked_test_items(self.BODY),
            ["verify in production after deploy", "escaped is not a link \\#3", "star bullet, still unticked"],
        )

    def test_section_ends_at_next_heading(self):
        body = "### Test Plan\n- [ ] a\n## Notes\n- [ ] b\n"
        self.assertEqual(wrap_scan.untracked_test_items(body), ["a"])

    def test_bold_heading_and_empty_body(self):
        self.assertEqual(wrap_scan.untracked_test_items("**Test plan**\n- [ ] a\n"), ["a"])
        self.assertEqual(wrap_scan.untracked_test_items(None), [])
        self.assertEqual(wrap_scan.untracked_test_items("- [ ] no heading"), [])


class ParseWorktrees(unittest.TestCase):
    def test_parse(self):
        out = (
            "worktree /a\nHEAD 1\nbranch refs/heads/main\n\n"
            "worktree /b\nHEAD 2\ndetached\n\n"
            "worktree /c\nHEAD 3\nbranch refs/heads/x\nprunable gitdir file points to non-existent location\n"
        )
        trees = wrap_scan.parse_worktrees(out)
        self.assertEqual([t["path"] for t in trees], ["/a", "/b", "/c"])
        self.assertEqual(trees[0]["branch"], "main")
        self.assertTrue(trees[1]["detached"])
        self.assertTrue(trees[2]["prunable"])


def sh(cwd, *cmd):
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True)


class ScanLocal(unittest.TestCase):
    """End to end against a throwaway repo; the PR lookup is faked."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.remote, self.repo = os.path.join(t, "remote.git"), os.path.join(t, "repo")
        env = {
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@e",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@e",
        }
        os.environ.update(env)
        sh(t, "git", "init", "-q", "--bare", "-b", "main", self.remote)
        sh(t, "git", "clone", "-q", self.remote, self.repo)
        r = self.repo
        sh(r, "git", "commit", "-q", "--allow-empty", "-m", "init")
        sh(r, "git", "push", "-q", "origin", "main")
        sh(r, "git", "remote", "set-head", "origin", "main")
        # merged-clean: pushed, PR merged, worktree clean -> safe removal
        sh(r, "git", "worktree", "add", "-q", "-b", "merged-clean", os.path.join(t, "wt-clean"))
        sh(os.path.join(t, "wt-clean"), "git", "commit", "-q", "--allow-empty", "-m", "a")
        sh(os.path.join(t, "wt-clean"), "git", "push", "-q", "-u", "origin", "merged-clean")
        # merged-dirty: PR merged, but a local-only commit and an uncommitted file
        sh(r, "git", "worktree", "add", "-q", "-b", "merged-dirty", os.path.join(t, "wt-dirty"))
        d = os.path.join(t, "wt-dirty")
        sh(d, "git", "commit", "-q", "--allow-empty", "-m", "b")
        sh(d, "git", "push", "-q", "-u", "origin", "merged-dirty")
        self.dirty_pr_head = subprocess.check_output(["git", "-C", d, "rev-parse", "HEAD"], text=True).strip()
        sh(d, "git", "commit", "-q", "--allow-empty", "-m", "local only")
        with open(os.path.join(d, "f.txt"), "w") as fh:
            fh.write("x")
        sh(d, "git", "add", "f.txt")
        # a stash in the main worktree
        with open(os.path.join(r, "s.txt"), "w") as fh:
            fh.write("s")
        sh(r, "git", "add", "s.txt")
        sh(r, "git", "stash", "-q")

    def tearDown(self):
        self.tmp.cleanup()

    def scan(self):
        clean_head = subprocess.check_output(["git", "-C", self.repo, "rev-parse", "merged-clean"], text=True).strip()
        prs = {
            "merged-clean": {"number": 1, "state": "MERGED", "url": "u1", "headRefOid": clean_head},
            "merged-dirty": {"number": 2, "state": "MERGED", "url": "u2", "headRefOid": self.dirty_pr_head},
        }
        orig = wrap_scan.pr_map
        wrap_scan.pr_map = lambda root, gh_ok: (prs, None)
        buf = io.StringIO()
        try:
            args = argparse.Namespace(path=self.repo, fetch=False, all=False)
            with contextlib.redirect_stdout(buf):
                wrap_scan.scan_local(args, gh_ok=True)
        finally:
            wrap_scan.pr_map = orig
        return [json.loads(line) for line in buf.getvalue().splitlines()]

    def test_removal_safety_and_stash(self):
        recs = self.scan()
        trees = {os.path.basename(r["path"]): r for r in recs if r["kind"] == "worktree"}
        self.assertTrue(trees["wt-clean"]["removal"]["safe"])
        dirty = trees["wt-dirty"]
        self.assertFalse(dirty["removal"]["safe"])
        self.assertIn("uncommitted", dirty["flags"])
        self.assertIn("unpushed", dirty["flags"])
        self.assertTrue(any("not on any remote" in r for r in dirty["removal"]["reasons"]))
        self.assertEqual(len([r for r in recs if r["kind"] == "stash"]), 1)


if __name__ == "__main__":
    unittest.main()
