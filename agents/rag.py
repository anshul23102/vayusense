"""Retrieval for Ask VayuSense: passages from official air quality documents
(WHO, CPCB, India's Health Ministry and clean air programme, CAQM, US EPA), so
the advisor can cite a real source. The corpus and search live in vayurag/.

Separate from agents/health_guidance.py's rule-based panel, which stays
LLM-free by design."""
from __future__ import annotations

from vayurag import store

MAX_PASSAGES = 5


def retrieve_guidelines(query: str, top_k: int = 3) -> str:
    """Find passages in official air quality documents: WHO 2021 guidelines, India's
    standards, Health Ministry advice (masks, exercise, indoor smoke), the National
    Clean Air Programme, Delhi's action plan (GRAP) and US EPA AQI guidance.

    Args:
        query: What to look up, e.g. "when should I wear an N95 mask" or "why is
            India's PM2.5 standard higher than WHO's".
        top_k: How many passages to return (default 3, at most 5).
    """
    found = store.index().search(query, k=max(1, min(int(top_k), MAX_PASSAGES)))
    if not found:
        return "No matching passage found."
    return "\n".join(
        f'- "{d["text"]}" (source: {d["title"]}' + (f', page {d["page"]})' if d["page"] else ")")
        for d in found)
