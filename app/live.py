"""Request-time OpenAQ v3 'latest' fetcher with a per-city TTL cache.

Returns latest concentrations for a city or None (no key, no stations, HTTP
failure, or nothing fresher than MAX_AGE_HOURS). Callers fall back to the
archive; the app must never error because OpenAQ is unavailable."""
from __future__ import annotations

import json
import logging
import os
import time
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


def _now() -> float:
    return time.time()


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


def _fetch(city: str) -> dict | None:
    locs = _locations().get(city, [])
    if not locs or not _api_key():
        return None
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS)
    per_param: dict[str, list[float]] = {}
    newest: datetime | None = None
    stations = 0
    for loc in locs[:5]:
        try:
            data = _get_json(f"{API}/locations/{loc['location_id']}/latest")
        except Exception as e:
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
            newest = ts if newest is None or ts > newest else newest
            hit = True
        stations += 1 if hit else 0
    if not per_param:
        return None
    return {
        "concs": {p: {"value": round(sum(v) / len(v), 3),
                      "unit": "mg/m³" if p == "co" else "µg/m³"}
                  for p, v in per_param.items()},
        "last_updated": newest.isoformat(),
        "stations": stations,
    }


def get_live_city(city: str) -> dict | None:
    hit = _cache.get(city)
    if hit and _now() - hit[0] < TTL_SECONDS:
        return hit[1]
    try:
        result = _fetch(city)
    except Exception as e:
        log.warning("get_live_city(%s) failed, falling back to archive: %s", city, e)
        result = None
    _cache[city] = (_now(), result)   # cache None too: no hammering on failure
    return result


def peek_live_city(city: str) -> dict | None:
    """Cached value only — never triggers a fetch (used for cheap rankings)."""
    hit = _cache.get(city)
    if hit and _now() - hit[0] < TTL_SECONDS:
        return hit[1]
    return None
