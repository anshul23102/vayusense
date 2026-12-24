"""Measure retrieval: `python -m vayurag.evaluate` writes benchmark/retrieval.json.

Odd-numbered questions were used to choose settings; even-numbered ones are
reported. hit@3: an answering passage is in the top three. MRR: mean of
1 / rank of the first answering passage in the top ten."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from . import store, tables
from .questions import QUESTIONS

OUT = Path(__file__).resolve().parents[1] / "benchmark" / "retrieval.json"
MODES = ["keyword", "dense", "hybrid"]


def score(index, questions, mode: str) -> dict:
    ranks = []
    for question, pattern in questions:
        found = index.search(question, k=10, mode=mode)
        ranks.append(next((n for n, d in enumerate(found, 1) if re.search(pattern, d["text"], re.I | re.S)), None))
    return {"hit_at_3": round(sum(r is not None and r <= 3 for r in ranks) / len(ranks), 3),
            "mrr": round(sum(1 / r for r in ranks if r) / len(ranks), 3), "n": len(ranks)}


def main() -> None:
    index = store.index()
    if index.vectors is None:
        raise SystemExit("no embeddings: run python -m vayurag.build --embed")
    vectors = {}
    for question, _ in QUESTIONS:
        for wait in (0, 65, 65):
            time.sleep(wait)
            try:
                vectors[question] = index.embed(question)
                break
            except Exception as error:
                print(str(error)[:120], flush=True)
        else:
            raise SystemExit("could not embed the questions")
    index.embed = vectors.__getitem__
    dev, test = QUESTIONS[0::2], QUESTIONS[1::2]
    old = [e["text"] for e in tables.CORPUS]
    report = {
        "passages": len(index.docs),
        "dev": {m: score(index, dev, m) for m in MODES},
        "test": {m: score(index, test, m) for m in MODES},
        "answerable_from_the_old_18_passages": sum(
            any(re.search(p, t, re.I | re.S) for t in old) for _, p in QUESTIONS),
        "questions": len(QUESTIONS),
    }
    OUT.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
