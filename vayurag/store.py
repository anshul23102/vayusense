"""The built corpus, loaded once."""
from __future__ import annotations

import json
from functools import lru_cache

import numpy as np

from .build import CORPUS, VECTORS
from .embed import embed
from .search import Index


@lru_cache(maxsize=1)
def index() -> Index:
    docs = [json.loads(line) for line in CORPUS.read_text().splitlines()]
    vectors = None
    if VECTORS.exists():
        saved = np.load(VECTORS)
        by_id = dict(zip(saved["ids"].tolist(), saved["vectors"].astype(float)))
        if all(d["id"] in by_id for d in docs):  # never pair passages with the wrong vectors
            vectors = np.array([by_id[d["id"]] for d in docs])
    return Index(docs, vectors, embed=lambda q: embed([q], "RETRIEVAL_QUERY")[0])
