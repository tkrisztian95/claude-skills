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


class Grouping(unittest.TestCase):
    def test_tfidf_vectors_have_length_one_and_empty_text_is_empty(self):
        a, b = bm25.tfidf(["login fails on safari", ""])
        self.assertAlmostEqual(sum(w * w for w in a.values()), 1.0)
        self.assertEqual(b, {})

    def test_cosine_of_same_and_disjoint_texts(self):
        a, b, c = bm25.tfidf(["login fails", "login fails", "export csv"])
        self.assertAlmostEqual(bm25.cosine(a, b), 1.0)
        self.assertEqual(bm25.cosine(a, c), 0.0)

    def test_cluster_groups_similar_texts_biggest_first(self):
        texts = [
            "timeout waiting for selector submit",
            "export csv columns",
            "timeout waiting for selector login",
            "timeout waiting for selector submit button",
            "export csv columns header",
            "unrelated one-off message",
        ]
        self.assertEqual(bm25.cluster(texts), [[0, 2, 3], [1, 4]])

    def test_cluster_threshold_min_size_and_determinism(self):
        texts = ["alpha beta gamma", "alpha beta delta", "zeta eta theta"]
        self.assertEqual(bm25.cluster(texts, threshold=0.99), [])
        self.assertEqual(bm25.cluster(texts, threshold=0.99, min_size=1), [[0], [1], [2]])
        self.assertEqual(bm25.cluster(texts), bm25.cluster(list(texts)))
        self.assertEqual(bm25.cluster([]), [])


class CommonWords(unittest.TestCase):
    def test_a_word_in_every_text_does_not_merge_unrelated_texts(self):
        texts = []
        for i in range(30):
            texts += [f"error alpha{i} beta{i} gamma{i}", f"error alpha{i} beta{i} delta{i}"]
        groups = bm25.cluster(texts)
        self.assertEqual(len(groups), 30)
        self.assertTrue(all(len(g) == 2 for g in groups))

    def test_texts_made_only_of_common_words_still_group(self):
        texts = ["error timeout", "error timeout", "error timeout", "error"]
        self.assertTrue(any({0, 1, 2} <= set(g) for g in bm25.cluster(texts)))


class Fusion(unittest.TestCase):
    def test_rrf_rewards_agreement(self):
        fused = bm25.rrf([[1, 2, 3], [2, 1, 4]])
        self.assertEqual({fused[0][0], fused[1][0]}, {1, 2})
        self.assertEqual([d for d, _ in fused][-2:], [3, 4])


if __name__ == "__main__":
    unittest.main()
