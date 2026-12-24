"""Passage search: keyword (BM25), embeddings, or the two fused."""
from __future__ import annotations

import logging
import math
import re
from collections import Counter

import numpy as np

log = logging.getLogger(__name__)
K1, B = 1.5, 0.75
RRF_K = 60        # reciprocal rank fusion: the usual constant
DEPTH = 60        # how far down each ranking to look when fusing
STOP = set("a an and are as at be but by can do does for from has have how i if in is it its of on or "
           "should than that the their there these this to was what when where which who why will with "
           "you your my me we they".split())


def tokens(s: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", s.lower()):
        if w in STOP:
            continue
        out.append(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return out


class Index:
    def __init__(self, docs: list[dict], vectors: np.ndarray | None = None, embed=None):
        self.docs, self.vectors, self.embed = docs, vectors, embed
        self.tf = [Counter(tokens(f"{d.get('title', '')} {d['text']}")) for d in docs]
        self.length = np.array([sum(c.values()) for c in self.tf], dtype=float)
        df = Counter(t for c in self.tf for t in c)
        self.idf = {t: math.log(1 + (len(docs) - n + 0.5) / (n + 0.5)) for t, n in df.items()}

    def keyword(self, query: str) -> list[int]:
        scores = np.zeros(len(self.docs))
        norm = K1 * (1 - B + B * self.length / max(self.length.mean(), 1))
        for term in set(tokens(query)):
            if term not in self.idf:
                continue
            f = np.array([c.get(term, 0) for c in self.tf], dtype=float)
            scores += self.idf[term] * f * (K1 + 1) / (f + norm)
        return [int(i) for i in np.argsort(-scores, kind="stable") if scores[i] > 0]

    def dense(self, query: str) -> list[int]:
        if self.vectors is None or self.embed is None:
            return []
        try:
            q = np.asarray(self.embed(query), dtype=float)
        except Exception:  # quota, no key, no network: keyword search still works
            log.warning("embedding the query failed; using keyword search only", exc_info=True)
            return []
        norms = np.linalg.norm(self.vectors, axis=1) * np.linalg.norm(q)
        sims = (self.vectors @ q) / np.where(norms == 0, 1, norms)
        return [int(i) for i in np.argsort(-sims, kind="stable")]

    def search(self, query: str, k: int = 3, mode: str = "dense") -> list[dict]:
        """`mode` is keyword, dense or hybrid (the two rankings fused). Dense is the
        default: it was the best on the tuning questions (benchmark/retrieval.json).
        Keyword search answers when the query cannot be embedded."""
        rankings = []
        if mode != "dense":
            rankings.append(self.keyword(query))
        if mode != "keyword":
            rankings.append(self.dense(query))
        if not any(rankings):
            rankings = [self.keyword(query)]
        fused: dict[int, float] = {}
        for ranking in rankings:
            for rank, i in enumerate(ranking[:DEPTH]):
                fused[i] = fused.get(i, 0.0) + 1.0 / (RRF_K + rank + 1)
        return [self.docs[i] for i, _ in sorted(fused.items(), key=lambda kv: -kv[1])[:k]]
