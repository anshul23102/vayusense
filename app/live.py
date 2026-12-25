"""Request-time OpenAQ v3 'latest' fetcher with a per-city TTL cache.

Returns latest concentrations for a city or None (no key, no stations, HTTP
failure, or nothing fresher than MAX_AGE_HOURS). Callers fall back to the
archive; the app must never error because OpenAQ is unavailable."""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import httpx

from vayudata.limits import IMPOSSIBLE_ABOVE
from vayudata.units import CO_LOOKS_LIKE_MILLIGRAMS, UnknownUnit, factor

log = logging.getLogger("vayusense.live")
ROOT = Path(__file__).resolve().parent.parent
API = "https://api.openaq.org/v3"
TTL_SECONDS = 2700          # 45 min
MAX_AGE_HOURS = 24
_cache: dict[str, tuple[float, dict | None]] = {}

# OpenAQ allows 60 requests a minute and 2,000 an hour per key. Stay a little under,
# and keep the background sweep lower still so a city someone opens is not kept waiting.
PER_MINUTE, PER_HOUR = 55, 1900
SWEEP_PER_MINUTE = 40
_sent: deque[float] = deque()      # when each request of the last hour was made
_blocked_until = 0.0
_budget_lock = threading.Lock()
_city_locks: dict[str, threading.Lock] = {}
_sweeper: threading.Thread | None = None


class RateLimited(Exception):
    """No room for these requests right now: ask again later, cache nothing."""


def _now() -> float:
    return time.time()


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def reset() -> None:
    global _blocked_until
    _cache.clear()
    _sent.clear()
    _blocked_until = 0.0


def _reserve(n: int, per_minute: int = PER_MINUTE) -> None:
    """Take n requests out of the budget, all or none."""
    with _budget_lock:
        now = _now()
        while _sent and now - _sent[0] >= 3600:
            _sent.popleft()
        last_minute = sum(1 for t in _sent if now - t < 60)
        if now < _blocked_until or last_minute + n > per_minute or len(_sent) + n > PER_HOUR:
            raise RateLimited
        _sent.extend([now] * n)


def _told_to_wait(response: httpx.Response) -> None:
    global _blocked_until
    try:
        seconds = float(response.headers.get("x-ratelimit-reset", 60))
    except ValueError:
        seconds = 60.0
    _blocked_until = _now() + min(max(seconds, 1.0), 3600.0)


def _api_key() -> str:
    return os.getenv("OPENAQ_API_KEY", "")


@lru_cache(maxsize=1)
def _locations_raw() -> dict:
    return json.loads((ROOT / "ingest" / "live_locations.json").read_text())


def _locations() -> dict:
    return _locations_raw()


def _get_json(url: str) -> dict:
    with httpx.Client(timeout=6, headers={"X-API-Key": _api_key()}) as cli:
        r = cli.get(url)
        r.raise_for_status()
        return r.json()


def _fetch(city: str, per_minute: int = PER_MINUTE) -> dict | None:
    locs = _locations().get(city, [])
    if not locs or not _api_key():
        return None
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS)
    per_param: dict[str, list[float]] = {}
    oldest: datetime | None = None
    stations = 0
    _reserve(len(locs[:5]), per_minute)
    for loc in locs[:5]:
        try:
            data = _get_json(f"{API}/locations/{loc['location_id']}/latest")
        except Exception as e:
            if isinstance(e, httpx.HTTPStatusError) and e.response.status_code == 429:
                _told_to_wait(e.response)
                log.warning("OpenAQ asked us to wait; %s will be tried again", city)
                raise RateLimited from e
            log.warning("live fetch failed for %s/location %s: %s", city, loc["location_id"], e)
            continue
        hit = False
        for row in data.get("results", []):
            meta = loc["sensors"].get(str(row.get("sensorsId")))
            if not meta:
                continue
            ts_raw = (row.get("datetime") or {}).get("utc")
            val = row.get("value")
            if ts_raw is None or val is None or val < 0:
                continue
            ts = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
            if ts < cutoff:
                continue
            parameter = meta["parameter"]
            unit = meta["unit"]
            if parameter == "co" and unit in ("µg/m³", "ug/m3") and float(val) < CO_LOOKS_LIKE_MILLIGRAMS:
                unit = "mg/m³"
            try:
                value = float(val) * factor(parameter, unit)
            except UnknownUnit as e:
                log.warning("live reading ignored: %s", e)
                continue
            if value > IMPOSSIBLE_ABOVE.get(parameter, float("inf")):
                log.warning("live %s reading %s %s ignored as impossible", parameter, val, meta["unit"])
                continue
            per_param.setdefault(parameter, []).append(value)
            oldest = ts if oldest is None or ts < oldest else oldest
            hit = True
        stations += 1 if hit else 0
    if not per_param:
        return None
    return {
        "concs": {p: {"value": round(sum(v) / len(v), 3),
                      "unit": "mg/m³" if p == "co" else "µg/m³"}
                  for p, v in per_param.items()},
        # the oldest reading behind these values, so the time never flatters them
        "last_updated": oldest.isoformat(),
        "stations": stations,
    }


def _fresh(city: str) -> bool:
    hit = _cache.get(city)
    return bool(hit) and _now() - hit[0] < TTL_SECONDS


def _last_known(city: str) -> dict | None:
    """An expired reading, if it is still young enough to be called live."""
    hit = _cache.get(city)
    if not hit or not hit[1]:
        return None
    age = datetime.now(timezone.utc) - datetime.fromisoformat(hit[1]["last_updated"])
    return hit[1] if age <= timedelta(hours=MAX_AGE_HOURS) else None


def _refresh(city: str, per_minute: int) -> dict | None:
    """Fetch one city unless it is fresh. Raises RateLimited, caching nothing."""
    with _city_locks.setdefault(city, threading.Lock()):   # one fetch per city at a time
        if _fresh(city):
            return _cache[city][1]
        try:
            result = _fetch(city, per_minute)
        except RateLimited:
            raise
        except Exception as e:
            log.warning("get_live_city(%s) failed, falling back to archive: %s", city, e)
            result = None
        _cache[city] = (_now(), result)   # cache None too: no hammering on failure
        return result


def get_live_city(city: str) -> dict | None:
    if city not in _locations():
        return None  # nothing to ask, and nothing to remember for a name a visitor made up
    try:
        return _refresh(city, PER_MINUTE)
    except RateLimited:
        return _last_known(city)


def peek_live_city(city: str) -> dict | None:
    """Cached value only, never triggers a fetch (used for cheap rankings)."""
    return _cache[city][1] if _fresh(city) else _last_known(city)


def pending(cities: list[str]) -> int:
    """How many of these cities the sweep has still to read."""
    if not _api_key():
        return 0
    return sum(1 for c in cities if c in _locations() and not _fresh(c))


def _sweep(cities: list[str]) -> None:
    for city in cities:
        # an hour of being refused is long enough to give up on this round
        for _ in range(720):
            try:
                _refresh(city, SWEEP_PER_MINUTE)
                break
            except RateLimited:
                _sleep(5)


def refresh_in_background(cities: list[str]) -> None:
    """Read the stale cities at a pace OpenAQ accepts, then stop. Runs only when a
    page asked, so nothing keeps calling OpenAQ while nobody is looking."""
    global _sweeper
    if not pending(cities) or (_sweeper and _sweeper.is_alive()):
        return
    _sweeper = threading.Thread(target=_sweep, args=(list(cities),), daemon=True)
    _sweeper.start()
