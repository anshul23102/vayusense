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
# the last one is a name Google keeps pointing at a current model, for when the others are retired
FALLBACKS = [m.strip() for m in os.getenv("FALLBACK_MODELS", "gemini-3.5-flash-lite,gemini-flash-lite-latest").split(",") if m.strip()]
BUSY = {404, 429, 500, 502, 503, 504}     # 404: Google has retired the model
PATIENCE = 20            # seconds a model may take to start answering when another can step in
LONGEST_WAIT = 20        # seconds worth waiting for a per-minute quota to free up
LAST_PATIENCE = 45       # and when none can; also the longest pause allowed inside an answer


def key_refused(error: Exception) -> bool:
    """Google turned the API key down, or there is none. No other model would answer either."""
    if isinstance(error, errors.APIError):
        return error.code in (401, 403) or (error.code == 400 and "api key" in str(error).lower())
    return isinstance(error, ValueError) and "no api key" in str(error).lower()


def _says_something(response) -> bool:
    parts = (response.content and response.content.parts) or []
    return any(p.function_call or (p.text and not p.thought) for p in parts)


def _quota_wait(error) -> float | None:
    """Seconds until Google says a used-up quota is free again, or None when waiting now
    would not help: another fault, a daily quota, or a long wait."""
    if error.code != 429 or not isinstance(error.details, dict):
        return None
    details = [d for d in error.details.get("error", {}).get("details", []) if isinstance(d, dict)]
    if any("PerDay" in str(v.get("quotaId")) for d in details for v in d.get("violations", [])):
        return None
    for d in details:
        try:
            seconds = float(str(d["retryDelay"]).rstrip("s"))
        except (KeyError, ValueError):
            continue
        return seconds + 0.5 if seconds <= LONGEST_WAIT else None
    return None


_sleep = asyncio.sleep


class SteadyGemini(Gemini):
    fallbacks: list[str] = []

    async def _ask(self, llm_request, stream):
        async for response in super().generate_content_async(llm_request, stream):
            yield response

    async def generate_content_async(self, llm_request, stream=False):
        names = [self.model, *(m for m in self.fallbacks if m != self.model)]
        waits, waited = {}, False
        for i, name in enumerate(names):          # one more name is added after a wait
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
                if started or e.code not in BUSY:
                    raise
                if (wait := _quota_wait(e)) is not None:
                    waits[name] = wait
                if last:
                    if waited or not waits:
                        raise
                    waited, soonest = True, min(waits, key=waits.get)
                    log.warning("every model is out of quota, asking %s again in %.0f s", soonest, waits[soonest])
                    await _sleep(waits[soonest])
                    names.append(soonest)
                    continue
                log.warning("%s is unavailable (%s), trying %s", name, e.code, names[i + 1])
            except asyncio.TimeoutError:
                if started or last:
                    raise
                log.warning("%s took too long, trying %s", name, names[i + 1])
            finally:
                await replies.aclose()


def steady() -> SteadyGemini:
    return SteadyGemini(model=MODEL, fallbacks=FALLBACKS)
