"""Gemini with a stand-in: when the chosen model is overloaded, out of quota or returns nothing,
the same request goes to the next model, as long as no part of an answer was sent yet."""
from __future__ import annotations

import asyncio
import logging
import os

from google.adk.models import Gemini
from google.genai import errors

log = logging.getLogger("vayusense.model")

MODEL = os.getenv("MODEL", "gemini-2.5-flash")
FALLBACKS = [m.strip() for m in os.getenv("FALLBACK_MODELS", "gemini-3.5-flash-lite").split(",") if m.strip()]
BUSY = {404, 429, 500, 502, 503, 504}     # 404: Google has retired the model
PATIENCE = 20            # seconds a model may take to start answering when another can step in
LAST_PATIENCE = 45       # and when none can; also the longest pause allowed inside an answer


def _says_something(response) -> bool:
    parts = (response.content and response.content.parts) or []
    return any(p.function_call or (p.text and not p.thought) for p in parts)


class SteadyGemini(Gemini):
    fallbacks: list[str] = []

    async def _ask(self, llm_request, stream):
        async for response in super().generate_content_async(llm_request, stream):
            yield response

    async def generate_content_async(self, llm_request, stream=False):
        names = [self.model, *(m for m in self.fallbacks if m != self.model)]
        for i, name in enumerate(names):
            last, started, held = i == len(names) - 1, False, []
            llm_request.model = name
            replies = self._ask(llm_request, stream)
            try:
                while True:
                    try:
                        response = await asyncio.wait_for(anext(replies), LAST_PATIENCE if started or last else PATIENCE)
                    except StopAsyncIteration:
                        break
                    if not started and not _says_something(response):
                        held.append(response)          # may turn out to be an empty reply
                        continue
                    started = True
                    for earlier in held:
                        yield earlier
                    held = []
                    yield response
                if started or last:
                    for response in held:
                        yield response
                    return
                log.warning("%s returned nothing, trying %s", name, names[i + 1])
            except errors.APIError as e:
                if started or last or e.code not in BUSY:
                    raise
                log.warning("%s is unavailable (%s), trying %s", name, e.code, names[i + 1])
            except asyncio.TimeoutError:
                if started or last:
                    raise
                log.warning("%s took too long, trying %s", name, names[i + 1])
            finally:
                await replies.aclose()


def steady() -> SteadyGemini:
    return SteadyGemini(model=MODEL, fallbacks=FALLBACKS)
