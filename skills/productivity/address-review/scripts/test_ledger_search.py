"""Unit tests for ledger_search.py. Run: python3 -m unittest discover -s <this dir> -v"""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ledger_search  # noqa: E402

PR_12 = """# acme/shop PR 12 — review ledger

## PRRT_xxxxxxxxxxxx — <reviewer> — <path/to/file.ts:42>
- Claim: <the reviewer's claim>

## PRRT_aaa111 — copilot — src/cart.ts:40
- Claim: total is wrong when the cart is empty, division by zero
- Probe (confirm): `npm test -- cart.test.ts -t empty` → FAIL (NaN total)
- Probe (disprove): no guard in callers of cartTotal
- Verdict: real — NaN reaches the checkout page
- Scope: introduced
- Fix: abc1234 guard empty cart

## PRRT_bbb222 — copilot — src/login.ts:10
- Claim: token may be undefined after logout
- Probe (confirm): ran logout flow, token cleared, no access after
- Probe (disprove): guard in useSession returns early when token is missing
- Verdict: reviewer-wrong — useSession guards it
"""

PR_30 = """# acme/shop PR 30 — review ledger

## PRRT_ccc333 — dana — src/cart.ts:88
- Claim: empty cart shows NaN in the total line
- Probe (confirm): storybook empty-cart story shows NaN
- Probe (disprove): none found
- Verdict: real — same NaN path
- Follow-up: acme/shop#31

## REVIEW-9 — dana — (review body)
- Claim: please add a changelog entry
- Verdict: needs-discussion — no changelog in this repo
"""


class Search(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "ledger")
        for name, text in (("pr-12.md", PR_12), ("pr-30.md", PR_30)):
            d = os.path.join(self.root, "acme", "shop")
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, name), "w") as fh:
                fh.write(text)

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self, *argv, root=None):
        buf = io.StringIO()
        with (
            mock.patch.dict(os.environ, {"CLAUDE_REVIEW_LEDGER_DIR": root or self.root}),
            contextlib.redirect_stdout(buf),
        ):
            code = ledger_search.main(["search", *argv])
        recs = [json.loads(line) for line in buf.getvalue().splitlines()]
        return code, recs

    def test_reads_records_skips_template_and_maps_pr(self):
        records, files, unsettled = ledger_search.read_ledger(self.root)
        self.assertEqual((files, unsettled), (2, 0))
        self.assertEqual(
            sorted((r["pr"], r["thread"]) for r in records),
            [
                ("acme/shop#12", "PRRT_aaa111"),
                ("acme/shop#12", "PRRT_bbb222"),
                ("acme/shop#30", "PRRT_ccc333"),
                ("acme/shop#30", "REVIEW-9"),
            ],
        )
        aaa = next(r for r in records if r["thread"] == "PRRT_aaa111")
        self.assertEqual((aaa["reviewer"], aaa["location"]), ("copilot", "src/cart.ts:40"))

    def test_similar_claims_rank_first_with_verdict_summary(self):
        code, recs = self.run_main("cart total NaN when empty", "--limit", "2")
        self.assertEqual(code, 0)
        status, hits, summary = recs[0], [r for r in recs if r["kind"] == "hit"], recs[-1]
        self.assertEqual((status["records"], status["hits"]), (4, 2))
        self.assertEqual({h["thread"] for h in hits}, {"PRRT_aaa111", "PRRT_ccc333"})
        self.assertEqual(summary["verdicts"], {"real": 2})
        aaa = next(h for h in hits if h["thread"] == "PRRT_aaa111")
        self.assertEqual(aaa["fix"], "abc1234 guard empty cart")
        self.assertIn("FAIL (NaN total)", aaa["probe_confirm"])

    def test_skip_pr_and_reviewer_filter(self):
        _, recs = self.run_main("cart total NaN when empty", "--skip-pr", "acme/shop#30")
        self.assertEqual([r["thread"] for r in recs if r["kind"] == "hit"], ["PRRT_aaa111"])
        _, recs = self.run_main("cart total NaN when empty", "--reviewer", "DANA")
        self.assertEqual([r["thread"] for r in recs if r["kind"] == "hit"], ["PRRT_ccc333"])

    def test_path_and_also_widen_the_query(self):
        _, recs = self.run_main("session expired", "--path", "src/login.ts")
        self.assertEqual(recs[1]["thread"], "PRRT_bbb222")
        _, recs = self.run_main("logged out user", "--also", "token undefined")
        self.assertEqual(recs[1]["thread"], "PRRT_bbb222")

    def test_placeholder_and_unsettled_records_are_not_past_cases(self):
        extra = """# other/app PR 5

## PRRT_ddd444 — copilot — src/cart.ts:1
- Claim: <the reviewer's claim, restated in your own words>
- Verdict: real

## PRRT_eee555 — copilot — src/cart.ts:2
- Claim: empty cart total shows NaN
- Verdict: <real | not-reproducible | reviewer-wrong | needs-discussion>

## PRRT_fff666 — copilot — src/cart.ts:3
- Claim: empty cart total NaN again
"""
        d = os.path.join(self.root, "other", "app")
        os.makedirs(d)
        with open(os.path.join(d, "pr-5.md"), "w") as fh:
            fh.write(extra)
        _, recs = self.run_main("cart total NaN when empty", "--limit", "10")
        threads = {r["thread"] for r in recs if r["kind"] == "hit"}
        self.assertEqual(threads, {"PRRT_aaa111", "PRRT_ccc333"})
        self.assertEqual(recs[-1]["verdicts"], {"real": 2})
        self.assertEqual(recs[0]["unsettled"], 3)

    def test_owner_filter_keeps_one_owner(self):
        d = os.path.join(self.root, "other", "app")
        os.makedirs(d)
        with open(os.path.join(d, "pr-5.md"), "w") as fh:
            fh.write("## PRRT_ggg777 — x — src/cart.ts:9\n- Claim: cart total NaN when empty\n- Verdict: real\n")
        _, recs = self.run_main("cart total NaN when empty", "--owner", "acme")
        self.assertEqual({r["pr"].split("/")[0] for r in recs if r["kind"] == "hit"}, {"acme"})
        _, recs = self.run_main("cart total NaN when empty")
        self.assertIn("other/app#5", {r["pr"] for r in recs if r["kind"] == "hit"})

    def test_no_ledger_folder_is_a_status_not_a_crash(self):
        code, recs = self.run_main("anything", root=os.path.join(self.tmp.name, "missing"))
        self.assertEqual(code, 0)
        self.assertEqual((recs[0]["ok"], recs[0]["records"], recs[0]["reason"]), (False, 0, "no ledger folder yet"))
        self.assertEqual(recs[-1], {"kind": "summary", "hits": 0, "verdicts": {}})


if __name__ == "__main__":
    unittest.main()
