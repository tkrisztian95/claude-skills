"""Unit tests for scripts/lib/bm25.py. Run: python3 -m unittest discover -s scripts -p 'test_*.py' -v"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
import bm25  # noqa: E402


class Tokenize(unittest.TestCase):
    def test_splits_case_styles(self):
        self.assertEqual(
            bm25.tokenize("recapScan snake_case kebab-case"), ["recap", "scan", "snake", "case", "kebab", "case"]
        )

    def test_ticket_key_one_token_either_spelling(self):
        self.assertEqual(bm25.tokenize("ABC-123"), ["abc123", "123"])
        self.assertEqual(bm25.tokenize("abc123"), ["abc123", "123"])
        self.assertEqual(bm25.tokenize("feature/ABC-123-checkout"), ["abc123", "123", "feature", "checkout"])

    def test_drops_stopwords_and_stems(self):
        self.assertEqual(bm25.tokenize("What was the reviewed views of this"), ["review", "view"])
        self.assertEqual(bm25.tokenize("class pass issues"), ["class", "pass", "issue"])

    def test_empty(self):
        self.assertEqual(bm25.tokenize(""), [])
        self.assertEqual(bm25.tokenize(None), [])


class Search(unittest.TestCase):
    docs = [
        {"title": "Fix login redirect", "body": "cookie dropped after sso"},
        {"title": "Docs cleanup", "body": "login page wording in the readme"},
        {"title": "Billing export", "body": "csv columns"},
        {"title": "Release 2.8.0", "body": "cut the release"},
        {"title": "Dashboard chevron", "body": "dropdown arrow"},
    ]

    def test_title_weight_ranks_title_hits_first(self):
        idx = bm25.Index(self.docs, {"title": 3, "body": 1})
        self.assertEqual([i for i, _ in idx.search("login")], [0, 1])

    def test_rarer_words_count_more(self):
        idx = bm25.Index(self.docs, {"title": 1, "body": 1})
        top = idx.search("login cookie")[0]
        self.assertEqual(top[0], 0)

    def test_no_hit_and_stopword_only_queries_return_nothing(self):
        idx = bm25.Index(self.docs, {"title": 1, "body": 1})
        self.assertEqual(idx.search("kubernetes"), [])
        self.assertEqual(idx.search("what was the"), [])

    def test_variants_are_pooled(self):
        idx = bm25.Index(self.docs, {"title": 1, "body": 1})
        self.assertEqual(idx.search("authentication"), [])
        self.assertEqual(idx.search(["authentication", "sso"])[0][0], 0)

    def test_ties_keep_input_order_and_k_limits(self):
        idx = bm25.Index([{"t": "same"}, {"t": "same"}, {"t": "same"}], {"t": 1})
        self.assertEqual([i for i, _ in idx.search("same")], [0, 1, 2])
        self.assertEqual(len(idx.search("same", k=2)), 2)

    def test_empty_index(self):
        self.assertEqual(bm25.Index([], {"t": 1}).search("x"), [])


class Fusion(unittest.TestCase):
    def test_rrf_rewards_agreement(self):
        fused = bm25.rrf([[1, 2, 3], [2, 1, 4]])
        self.assertEqual({fused[0][0], fused[1][0]}, {1, 2})
        self.assertEqual([d for d, _ in fused][-2:], [3, 4])


if __name__ == "__main__":
    unittest.main()
