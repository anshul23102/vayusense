"""Is the public site working? Run once a day by GitHub, which emails the owner when it fails.

    python -m vayudata.watch

Needs only `requests`."""
from __future__ import annotations

import os
import sys
import time

import requests

SITE = os.getenv("SITE", "https://vayusense-kggf.onrender.com")
OLDEST_DAYS = 12        # the archive usually runs 4 to 6 days behind
TRIES, PAUSE = 4, 75    # the free server sleeps when idle, and Gemini's quota is per minute


def _ask(path: str, question: str | None = None) -> tuple[int, dict]:
    try:
        r = (requests.get(SITE + path, timeout=120) if question is None
             else requests.post(SITE + path, json={"question": question}, timeout=180))
        return r.status_code, r.json()
    except (requests.RequestException, ValueError):
        return 0, {}


def _until(good, call, sleep) -> tuple[bool, dict]:
    body = {}
    for attempt in range(TRIES):
        code, body = call()
        if code == 200 and good(body):
            return True, body
        if attempt < TRIES - 1:
            sleep(PAUSE)
    return False, body


def problems(ask=_ask, sleep=time.sleep) -> list[str]:
    if not _until(lambda b: True, lambda: ask("/healthz"), sleep)[0]:
        return ["the site is not answering"]
    found = []
    ok, body = _until(lambda b: b.get("data_age_days", 999) <= OLDEST_DAYS, lambda: ask("/api/snapshot?city=Delhi"), sleep)
    if not ok:
        found.append(f"the archive data is {body.get('data_age_days', 'an unknown number of')} days old: "
                     "is the daily refresh running?")
    if not _until(lambda b: b.get("source") == "live", lambda: ask("/api/aqi?city=Delhi"), sleep)[0]:
        found.append("no live readings for Delhi: is DATA_GOV_IN_API_KEY still valid on Render?")
    if not _until(lambda b: b.get("answer") and not b.get("plain"),
                  lambda: ask("/api/ask", "Will Delhi be better tomorrow?"), sleep)[0]:
        found.append("the chat is not getting answers from Gemini: is GOOGLE_API_KEY still valid on Render, "
                     "and has the model been retired?")
    return found


if __name__ == "__main__":
    found = problems()
    for problem in found:
        print(f"::error::{problem}")
    if found:
        sys.exit(1)
    print("the site, the data, the live readings and the chat all work")
