"""CPCB's hourly station feed on data.gov.in.

It publishes a sub-index per pollutant (the index scale), not a concentration. One
request returns every station in the country, so it is cached for all cities. A
city gets a figure only from stations that could carry an index by themselves.
Never raises: without a key, or when the feed is down or old, callers carry on."""
from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone

import httpx

from agents.aqi import MIN_POLLUTANTS

log = logging.getLogger("vayusense.cpcb_feed")
URL = "https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"
NAMES = {"PM2.5": "pm25", "PM10": "pm10", "NO2": "no2", "OZONE": "o3", "CO": "co", "SO2": "so2"}
IST = timezone(timedelta(hours=5, minutes=30))
TTL_SECONDS, RETRY_SECONDS, MAX_AGE_HOURS = 600, 300, 6
WAIT_WITH_READINGS, WAIT_WITHOUT = 3, 12     # seconds a request waits for a download
_lock = threading.Lock()
_worker: threading.Thread | None = None
_rows: list[dict] = []
_next_try = 0.0


def reset() -> None:
    global _rows, _next_try
    _rows, _next_try = [], 0.0


def _download(key: str) -> list[dict]:
    # the server never answers httpx's own User-Agent, so name the app
    r = httpx.get(URL, params={"api-key": key, "format": "json", "limit": 6000}, timeout=15,
                  headers={"User-Agent": "VayuSense/1.0"})
    r.raise_for_status()
    return r.json()["records"]


def _at(row: dict) -> datetime | None:
    try:
        return datetime.strptime(row["last_update"], "%d-%m-%Y %H:%M:%S").replace(tzinfo=IST)
    except (KeyError, ValueError):
        return None


def _merge(old: list[dict], new: list[dict]) -> list[dict]:
    """A new hour is published in pieces, so keep each station's last value for a
    pollutant until a newer one arrives or it passes the age limit."""
    cutoff = datetime.now(IST) - timedelta(hours=MAX_AGE_HOURS)
    kept = {}
    for row in old + new:
        at = _at(row)
        if at and at >= cutoff and row.get("avg_value") not in (None, "", "NA"):
            kept[(row.get("city"), row.get("station"), row.get("pollutant_id"))] = row
    return list(kept.values())


def _refresh(key: str) -> None:
    global _rows, _next_try
    try:
        _rows = _merge(_rows, _download(key))
        _next_try = time.time() + TTL_SECONDS
    except Exception as e:  # the message can carry the URL, and so the key
        log.warning("government feed unavailable (%s)", type(e).__name__)
        _next_try = time.time() + RETRY_SECONDS


def _load(allow_fetch: bool) -> list[dict]:
    """The download runs beside the request, which waits only so long for it: the feed
    sometimes stalls, and readings already held are at most a few hours old."""
    global _worker
    key = os.getenv("DATA_GOV_IN_API_KEY", "").strip()
    if not key:
        return []
    if allow_fetch:
        with _lock:
            running = _worker is not None and _worker.is_alive()
            if not running and time.time() >= _next_try:
                _worker = threading.Thread(target=_refresh, args=(key,), daemon=True)
                _worker.start()
                running = True
            worker = _worker
        if running:
            worker.join(WAIT_WITH_READINGS if _rows else WAIT_WITHOUT)
    return _rows


_grouped: tuple[list, dict] = ([], {})


def _rows_for(city: str, records: list[dict]) -> list[dict]:
    """A page asks for all 36 cities, so sort the 4,000 rows by city once per download."""
    global _grouped
    grouped = _grouped
    if grouped[0] is not records:
        by_city: dict[str, list[dict]] = {}
        for row in records:
            by_city.setdefault(str(row.get("city", "")).lower(), []).append(row)
        grouped = _grouped = (records, by_city)
    return grouped[1].get(city.lower(), [])


def _stations(city: str, records: list[dict]) -> dict[str, tuple[datetime, dict[str, float]]]:
    cutoff = datetime.now(IST) - timedelta(hours=MAX_AGE_HOURS)
    found: dict[str, tuple[datetime, dict[str, float]]] = {}
    for row in _rows_for(city, records):
        if row.get("pollutant_id") not in NAMES:
            continue
        try:
            value = float(row["avg_value"])
        except (KeyError, ValueError):
            continue  # "NA" means the station sent nothing for this pollutant
        at = _at(row)
        if at is None or at < cutoff or not 0 <= value <= 500:
            continue
        first, subs = found.get(row["station"], (at, {}))
        subs[NAMES[row["pollutant_id"]]] = value
        found[row["station"]] = (min(first, at), subs)
    return {s: v for s, v in found.items()
            if len(v[1]) >= MIN_POLLUTANTS and {"pm25", "pm10"} & set(v[1])}


def get_city(city: str, allow_fetch: bool = True) -> dict | None:
    stations = _stations(city, _load(allow_fetch))
    if not stations:
        return None
    values: dict[str, list[float]] = {}
    for _at, subs in stations.values():
        for p, v in subs.items():
            values.setdefault(p, []).append(v)
    return {"subs": {p: round(sum(v) / len(v)) for p, v in values.items()},
            "last_updated": min(at for at, _ in stations.values()).isoformat(),
            "stations": len(stations)}
