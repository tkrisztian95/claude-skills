"""Small BM25 ranker for skill scripts. Standard library only.

Canonical copy: scripts/lib/bm25.py. Skills that use it keep an identical copy
next to their own scripts (a skill must work when it is linked on its own);
scripts/check-shared-files.sh fails CI when a copy differs. Edit this file,
then copy it over the others.

Documents are dicts of named text fields. Each field has a weight, so a word in
a title can count more than a word deep in a prompt (a light form of BM25F:
weighted term counts and lengths, one BM25 score per document).

    idx = Index(docs, {"title": 3, "body": 1})
    idx.search("login retry", k=10)            # [(doc index, score), ...]
    idx.search(["login retry", "auth flake"])  # variants: their words are pooled
    cluster(["login fails", "login failing again", "export csv"])  # [[0, 1]]
"""

from __future__ import annotations

import math
import re

STOPWORDS = frozenset(
    "a an and are as at be by did do does for from had has have how i in is it its me my of on or our so "
    "that the then this to was we were what when where which who why will with you your".split()
)

_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_KEY = re.compile(r"\b([a-z]{2,10})-?(\d+)\b")
_WORD = re.compile(r"[a-z0-9]+")


def stem(word: str) -> str:
    """Strip a plural or verb ending: views -> view, reviewed -> review. Keeps short words whole."""
    for suffix in ("ing", "ed", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3 and not word.endswith("ss"):
            return word[: -len(suffix)]
    return word


def tokenize(text: str) -> list[str]:
    """Lowercase words with camelCase, snake_case and kebab-case split.

    A ticket key keeps one token whichever way it is written (ABC-123, abc123 -> abc123)
    plus its number on its own (604). Stopwords are dropped.
    """
    if not text:
        return []
    text = _CAMEL.sub(" ", text).lower()
    tokens = []
    for letters, digits in _KEY.findall(text):
        tokens += [letters + digits, digits]
    text = _KEY.sub(" ", text)
    tokens += [stem(w) for w in _WORD.findall(text) if w not in STOPWORDS]
    return tokens


class Index:
    """BM25 over weighted fields. k1 and b are the usual BM25 constants."""

    def __init__(self, docs: list[dict[str, str]], weights: dict[str, float], k1: float = 1.2, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf: list[dict[str, float]] = []
        self.length: list[float] = []
        df: dict[str, int] = {}
        for doc in docs:
            counts: dict[str, float] = {}
            size = 0.0
            for field, weight in weights.items():
                for tok in tokenize(doc.get(field) or ""):
                    counts[tok] = counts.get(tok, 0.0) + weight
                    size += weight
            self.tf.append(counts)
            self.length.append(size)
            for tok in counts:
                df[tok] = df.get(tok, 0) + 1
        n = len(docs)
        self.avg = (sum(self.length) / n) if n else 0.0
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}

    def score(self, i: int, terms: list[str]) -> float:
        counts, total = self.tf[i], 0.0
        norm = self.k1 * (1 - self.b + self.b * (self.length[i] / self.avg if self.avg else 0.0))
        for t in terms:
            f = counts.get(t)
            if f:
                total += self.idf[t] * f * (self.k1 + 1) / (f + norm)
        return total

    def search(self, query: str | list[str], k: int | None = None) -> list[tuple[int, float]]:
        """Documents with a score above 0, best first. Ties keep the input order."""
        queries = [query] if isinstance(query, str) else list(query)
        terms = list(dict.fromkeys(t for q in queries for t in tokenize(q)))
        scored = [(i, self.score(i, terms)) for i in range(len(self.tf))]
        ranked = sorted((p for p in scored if p[1] > 0), key=lambda p: -p[1])
        return ranked if k is None else ranked[:k]


def tfidf(texts: list[str]) -> list[dict[str, float]]:
    """One TF-IDF vector per text (term -> weight), scaled to length 1. An empty text gives {}."""
    docs = [tokenize(t) for t in texts]
    df: dict[str, int] = {}
    for toks in docs:
        for t in set(toks):
            df[t] = df.get(t, 0) + 1
    n = len(docs)
    vectors = []
    for toks in docs:
        counts: dict[str, int] = {}
        for t in toks:
            counts[t] = counts.get(t, 0) + 1
        vec = {t: c * (math.log((1 + n) / (1 + df[t])) + 1) for t, c in counts.items()}
        norm = math.sqrt(sum(w * w for w in vec.values()))
        vectors.append({t: w / norm for t, w in vec.items()} if norm else {})
    return vectors


def cosine(a: dict[str, float], b: dict[str, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(w * b.get(t, 0.0) for t, w in a.items())


def cluster(texts: list[str], threshold: float = 0.5, min_size: int = 2) -> list[list[int]]:
    """Group texts that say much the same thing. Returns groups of indexes, biggest first.

    One pass in input order: each text joins the group whose centroid is most similar
    (cosine of TF-IDF vectors) when that similarity reaches threshold, else starts a group.
    Only groups centroids that share a word with the text are compared. Groups smaller than
    min_size are left out. The same input always gives the same groups.
    """
    vectors = tfidf(texts)
    sums: list[dict[str, float]] = []  # each group's summed vectors (its centroid, unscaled)
    squares: list[float] = []  # each sum's squared length, kept up to date as texts join
    members: list[list[int]] = []
    by_term: dict[str, set[int]] = {}
    for i, vec in enumerate(vectors):
        if not vec:
            continue
        best, best_sim = -1, threshold
        # Dot products with every group that shares a word, accumulated word by word: a word in
        # most texts ("error") costs one multiply per group, not a full vector walk per group.
        dots: dict[int, float] = {}
        for t, w in vec.items():
            for g in by_term.get(t, ()):
                dots[g] = dots.get(g, 0.0) + w * sums[g][t]
        for g in sorted(dots):
            sim = dots[g] / math.sqrt(squares[g])
            if sim >= best_sim:
                best, best_sim = g, sim
        if best < 0:
            sums.append({})
            squares.append(0.0)
            members.append([])
            best = len(sums) - 1
        s = sums[best]
        for t, w in vec.items():
            old = s.get(t, 0.0)
            s[t] = old + w
            squares[best] += (old + w) ** 2 - old**2
            by_term.setdefault(t, set()).add(best)
        members[best].append(i)
    groups = [m for m in members if len(m) >= min_size]
    return sorted(groups, key=lambda m: (-len(m), m[0]))


def rrf(rankings: list[list[int]], k: int = 60) -> list[tuple[int, float]]:
    """Reciprocal rank fusion: merge several rankings of the same documents, best first."""
    fused: dict[int, float] = {}
    for ranking in rankings:
        for rank, doc in enumerate(ranking):
            fused[doc] = fused.get(doc, 0.0) + 1.0 / (k + rank + 1)
    return sorted(fused.items(), key=lambda p: -p[1])
