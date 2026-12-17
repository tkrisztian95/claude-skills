#!/usr/bin/env python3
"""Tests for followups_scan.py. Run: python3 -m unittest discover -s <this dir> -v

The CLI tests put a fake `gh` first on PATH. It answers `gh auth status`, and
for `gh api graphql` prints a canned response picked by what the query asks
for (labeled issues, merged PRs, the digest issue, or one PR's state).
"""

import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "followups_scan.py")
sys.path.insert(0, HERE)
import followups_scan as fs  # noqa: E402

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


def iso(days_ago: float) -> str:
    return (NOW - timedelta(days=days_ago)).isoformat().replace("+00:00", "Z")


class ParseTrigger(unittest.TestCase):
    def test_none(self):
        self.assertEqual(fs.parse_trigger("Verify the dashboard in prod"), {"type": "none"})

    def test_date(self):
        self.assertEqual(
            fs.parse_trigger("Re-run import (verify after: 2027-01-15)"), {"type": "date", "date": "2027-01-15"}
        )

    def test_bad_date_is_unknown(self):
        self.assertEqual(fs.parse_trigger("x (verify after: 2027-13-45)")["type"], "unknown")

    def test_merge_plus(self):
        self.assertEqual(fs.parse_trigger("x (Verify after: merge + 3d)"), {"type": "merge_plus", "days": 3})
        self.assertEqual(fs.parse_trigger("x — verify after: merge+10 days"), {"type": "merge_plus", "days": 10})
        self.assertEqual(fs.parse_trigger("x; verify after: 2 days after merge"), {"type": "merge_plus", "days": 2})

    def test_deploy(self):
        self.assertEqual(fs.parse_trigger("x (verify after: deploy)")["type"], "deploy")
        self.assertEqual(fs.parse_trigger("x (verify after: `release`)")["type"], "deploy")

    def test_stops_at_dash_link(self):
        t = fs.parse_trigger("Check metric (verify after: deploy) — tracked in ABC-12")
        self.assertEqual(t["type"], "deploy")

    def test_unknown(self):
        self.assertEqual(fs.parse_trigger("x (verify after: the moon is full)")["type"], "unknown")


class Classify(unittest.TestCase):
    def test_date_in_future_waits(self):
        v = fs.classify({"type": "date", "date": "2026-12-20"}, None, None, NOW, 14)
        self.assertEqual((v["state"], v["due_at"]), ("waiting", "2026-12-20"))

    def test_date_past_is_due(self):
        v = fs.classify({"type": "date", "date": "2026-12-10"}, None, None, NOW, 14)
        self.assertEqual((v["state"], v["days_overdue"], v["stale"]), ("due", 6, False))

    def test_stale_after_threshold(self):
        v = fs.classify({"type": "date", "date": "2026-11-01"}, None, None, NOW, 14)
        self.assertTrue(v["stale"])

    def test_merge_plus_counts_from_merge(self):
        v = fs.classify({"type": "merge_plus", "days": 3}, iso(1), "MERGED", NOW, 14)
        self.assertEqual(v["state"], "waiting")
        v = fs.classify({"type": "merge_plus", "days": 3}, iso(5), "MERGED", NOW, 14)
        self.assertEqual((v["state"], v["days_overdue"]), ("due", 2))

    def test_open_pr_waits(self):
        for kind in ({"type": "none"}, {"type": "deploy", "raw": "deploy"}, {"type": "merge_plus", "days": 1}):
            v = fs.classify(kind, None, "OPEN", NOW, 14)
            self.assertEqual(v["state"], "waiting", kind)
            self.assertIn("not merged", v["note"])

    def test_closed_pr_is_due_with_note(self):
        v = fs.classify({"type": "none"}, None, "CLOSED", NOW, 14)
        self.assertEqual(v["state"], "due")
        self.assertIn("closed without merge", v["note"])

    def test_deploy_after_merge_is_due_with_note(self):
        v = fs.classify({"type": "deploy", "raw": "deploy"}, iso(2), "MERGED", NOW, 14)
        self.assertEqual(v["state"], "due")
        self.assertIn("deployed", v["note"])

    def test_unknown_counts_as_due(self):
        v = fs.classify({"type": "unknown", "raw": "?"}, None, None, NOW, 14)
        self.assertEqual(v["state"], "due")


class Checkboxes(unittest.TestCase):
    def test_counts_and_skips_fences_and_comments(self):
        body = "- [ ] a\n- [x] b\n* [X] c\n1. [ ] d\n```\n- [ ] in fence\n```\n<!-- - [ ] hidden -->\n"
        self.assertEqual(fs.checkboxes(body), (["a", "d"], 2))

    def test_untracked_test_items(self):
        body = (
            "## Summary\n- [ ] not in plan\n\n## Test plan\n- [x] done\n- [ ] verify in prod\n"
            "- [ ] tracked — o/r#12\n- [ ] tracked ABC-3\n- [ ] url https://x.y/1\n\n## Notes\n- [ ] after\n"
        )
        self.assertEqual(fs.untracked_test_items(body), ["verify in prod"])


class PrRefs(unittest.TestCase):
    def test_refs(self):
        text = "from o/r#41, see #7 and https://github.com/a/b/pull/9, not \\#3 or x&#39;"
        self.assertEqual(fs.pr_refs(text, "d/e"), [("a/b", 9), ("o/r", 41), ("d/e", 7)])

    def test_no_default_repo_skips_bare(self):
        self.assertEqual(fs.pr_refs("see #7", None), [])


class FakeLookup:
    def __init__(self, table):
        self.table = table

    def get(self, repo, number):
        return self.table.get((repo, number), (None, None))


class IssueChecks(unittest.TestCase):
    def issue(self, body, comments=(), created=10):
        return {
            "number": 50,
            "title": "Verify X after deploy",
            "url": "https://github.com/o/r/issues/50",
            "createdAt": iso(created),
            "updatedAt": iso(1),
            "body": body,
            "repository": {"nameWithOwner": "o/r"},
            "comments": {"nodes": [{"body": c} for c in comments]},
        }

    def test_one_record_per_unticked_box_with_pr_merge_date(self):
        body = "From o/r#41.\n\n- [ ] dashboard (verify after: merge + 3d)\n- [x] logs\n- [ ] alert (verify after: 2027-01-01)"
        lookup = FakeLookup({("o/r", 41): ("MERGED", iso(5))})
        recs = fs.issue_checks(self.issue(body), lookup, 14, NOW)
        self.assertEqual([r["state"] for r in recs], ["due", "waiting"])
        self.assertEqual(recs[0]["pr"]["number"], 41)
        self.assertEqual(recs[0]["days_overdue"], 2)

    def test_boxes_in_comments_count(self):
        recs = fs.issue_checks(self.issue("plain body", comments=["- [ ] from comment"]), FakeLookup({}), 14, NOW)
        self.assertEqual([r["text"] for r in recs], ["from comment"])

    def test_all_ticked_open_issue(self):
        recs = fs.issue_checks(self.issue("- [x] a\n- [x] b"), FakeLookup({}), 14, NOW)
        self.assertEqual([r["state"] for r in recs], ["all_ticked"])

    def test_no_boxes_uses_title_and_creation_date(self):
        recs = fs.issue_checks(self.issue("check it", created=20), FakeLookup({}), 14, NOW)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["text"], "Verify X after deploy")
        self.assertTrue(recs[0]["stale"])

    def test_open_pr_makes_it_wait(self):
        lookup = FakeLookup({("o/r", 41): ("OPEN", None)})
        recs = fs.issue_checks(self.issue("from o/r#41\n- [ ] x"), lookup, 14, NOW)
        self.assertEqual(recs[0]["state"], "waiting")

    def test_issue_level_trigger_applies_to_items(self):
        recs = fs.issue_checks(self.issue("verify after: 2027-02-01\n- [ ] x"), FakeLookup({}), 14, NOW)
        self.assertEqual((recs[0]["state"], recs[0]["due_at"]), ("waiting", "2027-02-01"))

    def test_self_reference_is_not_the_pr(self):
        lookup = FakeLookup({("o/r", 50): ("MERGED", iso(1))})
        recs = fs.issue_checks(self.issue("see #50\n- [ ] x"), lookup, 14, NOW)
        self.assertIsNone(recs[0]["pr"])


class MergedPrChecks(unittest.TestCase):
    def test_untracked_items_become_checks(self):
        pr = {
            "number": 41,
            "title": "Add X",
            "url": "https://github.com/o/r/pull/41",
            "mergedAt": iso(30),
            "body": "## Test plan\n- [ ] verify in prod\n- [ ] later (verify after: 2027-03-01)\n",
            "repository": {"nameWithOwner": "o/r"},
        }
        recs = fs.merged_pr_checks(pr, 14, NOW)
        self.assertEqual([(r["state"], r["stale"]) for r in recs], [("due", True), ("waiting", False)])
        self.assertTrue(all(r["untracked"] for r in recs))


class Digest(unittest.TestCase):
    def test_render_groups_and_escapes(self):
        recs = [
            {"kind": "status", "check": "merged_prs", "ok": False, "reason": "boom"},
            {
                "kind": "check",
                "state": "due",
                "stale": False,
                "repo": "o/r",
                "number": 50,
                "url": "u",
                "text": "see #3",
                "due_at": "2026-12-10",
                "note": None,
            },
            {
                "kind": "check",
                "state": "waiting",
                "stale": False,
                "repo": "o/r",
                "number": 51,
                "url": "u2",
                "text": "later",
                "due_at": "2027-01-01",
                "note": None,
                "untracked": True,
            },
            {"kind": "summary", "due": 1, "stale": 0, "waiting": 1, "all_ticked": 0},
        ]
        md = fs.render_digest(recs, NOW)
        self.assertIn("### Due now (1)", md)
        self.assertIn("### Not due yet (1)", md)
        self.assertIn("see \\#3", md)
        self.assertIn("merged_prs: boom", md)
        self.assertIn("untracked", md)
        self.assertNotIn("Stale", md.split("Totals")[0].split("8 days")[1])

    def test_digest_record_staleness(self):
        rec = fs.digest_record({"updatedAt": iso(9), "number": 1, "url": "u", "repository": {}}, 8, NOW)
        self.assertTrue(rec["stale"])
        rec = fs.digest_record({"updatedAt": iso(2), "number": 1, "url": "u", "repository": {}}, 8, NOW)
        self.assertFalse(rec["stale"])


class Hook(unittest.TestCase):
    def test_repo_from_remote(self):
        self.assertEqual(fs.repo_from_remote("git@github.com:o/r.git\n"), "o/r")
        self.assertEqual(fs.repo_from_remote("https://github.com/o/r-x.y"), "o/r-x.y")
        self.assertIsNone(fs.repo_from_remote("git@gitlab.com:o/r.git"))

    def test_hint_only_when_due(self):
        self.assertIsNone(fs.hint_text({"ok": True, "due": 0, "all_ticked": 0}, "o/r"))
        h = fs.hint_text({"ok": True, "due": 2, "stale": 1, "all_ticked": 1}, "o/r")
        self.assertIn("o/r: 2 tracked post-merge checks due", h)
        self.assertIn("due (1 stale)", h)
        self.assertIn("/followups", h)

    def test_hint_splits_untracked(self):
        h = fs.hint_text({"ok": True, "due": 5, "untracked_due": 4, "stale": 0, "all_ticked": 0}, "o/r")
        self.assertIn("1 tracked post-merge check due", h)
        self.assertIn("4 unticked test-plan boxes on merged PRs, never tracked", h)
        h = fs.hint_text({"ok": True, "due": 3, "untracked_due": 3, "stale": 0, "all_ticked": 0}, "o/r")
        self.assertNotIn("tracked post-merge", h)

    def test_hint_reports_failure(self):
        h = fs.hint_text({"ok": False, "reason": "gh not authenticated"}, "o/r")
        self.assertIn("followups hook: gh not authenticated", h)


FAKE_GH = """#!/bin/sh
case "$1" in
  auth) [ -n "$FAKE_GH_NOAUTH" ] && exit 1; exit 0 ;;
  api)
    all="$*"
    case "$all" in
      *issueOrPullRequest*) cat "$FAKE_DIR/pr.json" ;;
      *post-merge-digest*) cat "$FAKE_DIR/digest.json" ;;
      *is:merged*) cat "$FAKE_DIR/merged.json" ;;
      *is:issue*) cat "$FAKE_DIR/issues.json" ;;
      *) echo "unexpected: $all" >&2; exit 1 ;;
    esac ;;
  *) echo "unexpected gh $*" >&2; exit 1 ;;
esac
"""


def search(nodes):
    return {"data": {"search": {"issueCount": len(nodes), "pageInfo": {"hasNextPage": False}, "nodes": nodes}}}


class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        gh = os.path.join(d, "gh")
        with open(gh, "w") as fh:
            fh.write(FAKE_GH)
        os.chmod(gh, os.stat(gh).st_mode | stat.S_IEXEC)
        now = datetime.now(timezone.utc)

        def ago(days):
            return (now - timedelta(days=days)).isoformat().replace("+00:00", "Z")

        files = {
            "issues.json": search(
                [
                    {
                        "number": 50,
                        "title": "Verify dashboard",
                        "url": "https://github.com/o/r/issues/50",
                        "createdAt": ago(3),
                        "updatedAt": ago(3),
                        "body": "From o/r#41\n- [ ] dashboard in prod (verify after: deploy)",
                        "repository": {"nameWithOwner": "o/r"},
                        "comments": {"nodes": []},
                    }
                ]
            ),
            "merged.json": search(
                [
                    {
                        "number": 41,
                        "title": "Add X",
                        "url": "https://github.com/o/r/pull/41",
                        "mergedAt": ago(2),
                        "body": "## Test plan\n- [ ] untracked check (verify after: merge + 30d)\n",
                        "repository": {"nameWithOwner": "o/r"},
                    }
                ]
            ),
            "digest.json": search([]),
            "pr.json": {
                "data": {
                    "repository": {
                        "issueOrPullRequest": {"__typename": "PullRequest", "state": "MERGED", "mergedAt": ago(2)}
                    }
                }
            },
        }
        for name, data in files.items():
            with open(os.path.join(d, name), "w") as fh:
                json.dump(data, fh)
        self.env = {**os.environ, "PATH": d + os.pathsep + os.environ["PATH"], "FAKE_DIR": d, "XDG_CACHE_HOME": d}

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *argv, stdin="", env=None):
        return subprocess.run(
            [sys.executable, SCRIPT, *argv],
            capture_output=True,
            text=True,
            env=env or self.env,
            input=stdin,
            timeout=60,
        )

    def test_scan_end_to_end(self):
        p = self.run_cli("scan", "--repo", "o/r")
        self.assertEqual(p.returncode, 0, p.stderr)
        recs = [json.loads(ln) for ln in p.stdout.splitlines()]
        checks = [r for r in recs if r["kind"] == "check"]
        self.assertEqual([(c["source"], c["state"]) for c in checks], [("issue", "due"), ("merged_pr", "waiting")])
        self.assertEqual(checks[0]["pr"]["number"], 41)
        summary = recs[-1]
        self.assertEqual((summary["kind"], summary["due"], summary["waiting"], summary["ok"]), ("summary", 1, 1, True))
        self.assertTrue(any(r.get("check") == "digest" and "not set up" in r["reason"] for r in recs))

    def test_scan_without_auth_says_so(self):
        p = self.run_cli("scan", env={**self.env, "FAKE_GH_NOAUTH": "1"})
        recs = [json.loads(ln) for ln in p.stdout.splitlines()]
        self.assertFalse(recs[0]["ok"])
        self.assertIn("not authenticated", recs[0]["reason"])
        self.assertFalse(recs[-1]["ok"])

    def test_digest_markdown(self):
        p = self.run_cli("digest", "--repo", "o/r")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("### Due now (1)", p.stdout)

    def test_refresh_then_hook_prints_hint(self):
        repo_dir = os.path.join(self.tmp.name, "clone")
        subprocess.run(["git", "init", "-q", repo_dir], check=True)
        subprocess.run(["git", "-C", repo_dir, "remote", "add", "origin", "git@github.com:o/r.git"], check=True)
        p = self.run_cli("refresh", "--repo", "o/r")
        self.assertEqual(p.returncode, 0, p.stderr)
        p = self.run_cli("hook", "session-start", stdin=json.dumps({"cwd": repo_dir}))
        self.assertEqual(p.returncode, 0, p.stderr)
        out = json.loads(p.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "SessionStart")
        self.assertIn("o/r: 1 tracked post-merge check due", out["additionalContext"])

    def test_hook_silent_outside_github_repo(self):
        p = self.run_cli("hook", "session-start", stdin=json.dumps({"cwd": self.tmp.name}))
        self.assertEqual((p.returncode, p.stdout), (0, ""))

    def test_hook_with_no_cache_starts_refresh_and_stays_quiet(self):
        repo_dir = os.path.join(self.tmp.name, "clone2")
        subprocess.run(["git", "init", "-q", repo_dir], check=True)
        subprocess.run(["git", "-C", repo_dir, "remote", "add", "origin", "https://github.com/o/r"], check=True)
        p = self.run_cli("hook", "session-start", stdin=json.dumps({"cwd": repo_dir}))
        self.assertEqual((p.returncode, p.stdout), (0, ""))
        cache = os.path.join(self.tmp.name, "tkrisztian95-skills", "followups")
        for _ in range(100):  # the background refresh writes the cache
            if os.path.isdir(cache) and any(f.endswith(".json") for f in os.listdir(cache)):
                break
            time.sleep(0.1)
        self.assertTrue(any(f.endswith(".json") for f in os.listdir(cache)))


if __name__ == "__main__":
    unittest.main()
