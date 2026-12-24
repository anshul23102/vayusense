"""Gemini text embeddings, shared by the build and by query time."""
from __future__ import annotations

from functools import lru_cache

MODEL = "gemini-embedding-001"
SIZE = 768


@lru_cache(maxsize=1)
def _client():
    # One client for the process: building a fresh one per call failed in
    # production with "Cannot send a request, as the client has been closed."
    from google import genai
    return genai.Client()


def embed(texts: list[str], task_type: str) -> list[list[float]]:
    from google.genai import types
    result = _client().models.embed_content(
        model=MODEL, contents=texts,
        config=types.EmbedContentConfig(task_type=task_type, output_dimensionality=SIZE),
    )
    return [e.values for e in result.embeddings]
