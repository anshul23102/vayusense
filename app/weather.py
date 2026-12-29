"""Weather now, by the hour and for seven days (Open-Meteo, free, no API key), one call per
city with a TTL cache. When it fails (Open-Meteo often refuses shared servers), the day's
forecast stored by the data refresh stands in. Returns None without either; callers must never error
because the weather API is unavailable -- weather is a supporting context
signal, not the app's core data."""
from __future__ import annotations

import logging
import math
import threading
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import httpx
import pandas as pd

from vayucast.weather import hour_table

log = logging.getLogger("vayusense.weather")
API = "https://api.open-meteo.com/v1/forecast"
TTL_SECONDS = 1800          # 30 min
RETRY_SECONDS = 300         # after a refusal
DAYS = 7
STORED = Path(__file__).resolve().parent.parent / "data" / "processed" / "weather_days.parquet"
STORED_HOURS = STORED.with_name("weather_hours.parquet")
MAX_STORED_AGE = timedelta(days=3)      # an hourly rain forecast older than this says little
IST = timezone(timedelta(hours=5, minutes=30))
_cache: dict[str, tuple[float, dict | None]] = {}
_raw: dict[str, tuple[float, dict | None]] = {}
_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)
CURRENT = "temperature_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m,uv_index"
HOURLY = ("temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,wind_direction_10m,"
          "wind_gusts_10m,uv_index,precipitation,precipitation_probability,weather_code")

# Same city-center coordinates already used for OpenAQ station discovery
# (ingest/discover_live_locations.py, benchmark/expand_cities.py).
CITY_COORDS = {
    "Delhi": (28.6139, 77.2090),
    "Mumbai": (19.0760, 72.8777),
    "Kolkata": (22.5726, 88.3639),
    "Chennai": (13.0827, 80.2707),
    "Bengaluru": (12.9716, 77.5946),
    "Hyderabad": (17.3850, 78.4867),
    "Pune": (18.5204, 73.8567),
    "Ahmedabad": (23.0225, 72.5714),
    "Lucknow": (26.8467, 80.9462),
    "Patna": (25.5941, 85.1376),
    "Jaipur": (26.9124, 75.7873),
    "Surat": (21.1702, 72.8311),
    "Kanpur": (26.4499, 80.3319),
    "Nagpur": (21.1458, 79.0882),
    "Indore": (22.7196, 75.8577),
    "Bhopal": (23.2599, 77.4126),
    "Visakhapatnam": (17.6868, 83.2185),
    "Vadodara": (22.3072, 73.1812),
    "Coimbatore": (11.0168, 76.9558),
    "Nashik": (19.9975, 73.7898),
    # Added to give every state real coverage (Goa excluded: verified zero
    # OpenAQ stations anywhere in the state before deciding not to fake it).
    "Guwahati": (26.1445, 91.7362),
    "Raipur": (21.2514, 81.6296),
    "Faridabad": (28.4089, 77.3178),
    "Baddi": (30.9578, 76.7914),
    "Dhanbad": (23.7957, 86.4304),
    "Kochi": (9.9312, 76.2673),
    "Imphal": (24.8170, 93.9368),
    "Shillong": (25.5788, 91.8933),
    "Aizawl": (23.7271, 92.7176),
    "Kohima": (25.6751, 94.1086),
    "Bhubaneswar": (20.2961, 85.8245),
    "Ludhiana": (30.9010, 75.8573),
    "Gangtok": (27.3389, 88.6065),
    "Agartala": (23.8315, 91.2868),
    "Dehradun": (30.3165, 78.0322),
    "Itanagar": (27.0844, 93.6053),
}


def _now() -> float:
    return time.time()


def _download(city: str) -> dict | None:
    """Everything the app shows, in one request. The lock keeps the page's two weather calls
    from sending two."""
    if city not in CITY_COORDS:
        return None
    with _locks[city]:
        hit = _raw.get(city)
        if hit and _now() - hit[0] < (TTL_SECONDS if hit[1] else RETRY_SECONDS):
            return hit[1]
        data = _request(*CITY_COORDS[city], city)
        _raw[city] = (_now(), data)
        return data


def _request(lat: float, lon: float, city: str) -> dict | None:
    try:
        with httpx.Client(timeout=6) as cli:
            r = cli.get(API, params={
                "latitude": lat, "longitude": lon,
                "current": CURRENT, "hourly": HOURLY, "daily": "sunrise,sunset",
                "forecast_days": DAYS + 1,       # the last hour's rain is stamped the day after
                "timezone": "Asia/Kolkata",
            })
            r.raise_for_status()
            return r.json()
    except Exception as e:
        log.warning("weather fetch failed for %s: %s", city, e)
        return None


def _fetch(city: str) -> dict | None:
    cur = (_download(city) or {}).get("current")
    if not cur:
        return None
    return {
        "temp_c": cur.get("temperature_2m"),
        "humidity_pct": cur.get("relative_humidity_2m"),
        "wind_kmh": cur.get("wind_speed_10m"),
        "wind_deg": cur.get("wind_direction_10m"),
        "uv_index": cur.get("uv_index"),
        "observed_at": cur.get("time"),
        "source": "live",
    }


def _today() -> date:
    return datetime.now(IST).date()


@lru_cache(maxsize=1)
def _stored_table() -> pd.DataFrame:
    return pd.read_parquet(STORED)


def _stored(city: str) -> dict | None:
    """Today's average from the last stored forecast, or None when it does not cover today."""
    if not STORED.exists():
        return None
    table = _stored_table()
    rows = table[(table["city"] == city) & (table["date"].dt.date == _today())]
    if rows.empty:
        return None
    r = rows.iloc[0]
    return {
        "temp_c": round(float(r["temp"]), 1), "humidity_pct": round(float(r["rh"]), 1),
        "wind_kmh": round(float(r["wind"]), 1),
        # u and v say where the wind blows to; a direction names where it comes from
        "wind_deg": round(math.degrees(math.atan2(-r["wind_u"], -r["wind_v"])) % 360),
        "uv_index": None, "observed_at": str(_today()), "source": "forecast",
    }


def get_weather(city: str) -> dict | None:
    if city not in CITY_COORDS:
        return None
    hit = _cache.get(city)
    live = bool(hit and hit[1] and hit[1].get("source") != "forecast")
    if hit and _now() - hit[0] < (TTL_SECONDS if live else RETRY_SECONDS):
        return hit[1]
    try:
        result = _fetch(city)
    except Exception as e:
        log.warning("get_weather(%s) failed: %s", city, e)
        result = None
    if result is None:
        try:
            result = _stored(city)
        except Exception as e:
            log.warning("stored weather for %s failed: %s", city, e)
    _cache[city] = (_now(), result)
    return result


# ---- the hours and days ahead ---------------------------------------------------

# WMO weather codes, as Open-Meteo uses them: (kind the page animates, words)
SKY = {0: ("clear", "clear sky"), 1: ("clear", "mostly clear"), 2: ("cloud", "partly cloudy"),
       3: ("cloud", "overcast"), 45: ("fog", "fog"), 48: ("fog", "freezing fog"),
       51: ("rain", "light drizzle"), 53: ("rain", "drizzle"), 55: ("rain", "heavy drizzle"),
       56: ("rain", "freezing drizzle"), 57: ("rain", "freezing drizzle"),
       61: ("rain", "light rain"), 63: ("rain", "rain"), 65: ("rain", "heavy rain"),
       66: ("rain", "freezing rain"), 67: ("rain", "freezing rain"),
       71: ("snow", "light snow"), 73: ("snow", "snow"), 75: ("snow", "heavy snow"), 77: ("snow", "snow grains"),
       80: ("rain", "light showers"), 81: ("rain", "showers"), 82: ("rain", "violent showers"),
       85: ("snow", "snow showers"), 86: ("snow", "heavy snow showers"),
       95: ("storm", "thunderstorm"), 96: ("storm", "thunderstorm with hail"), 99: ("storm", "thunderstorm with hail")}
WET = ("rain", "storm", "snow")
WET_DAY_MM = 1.0
HOT_FEELS_C, COLD_NIGHT_C = 38, 10
FOGGY_HOURS = 3


def _clock_now() -> datetime:
    return datetime.now(IST).replace(tzinfo=None)


@lru_cache(maxsize=1)
def _stored_hours() -> pd.DataFrame:
    return pd.read_parquet(STORED_HOURS)


def _hours_for(city: str) -> tuple[pd.DataFrame, datetime, str, dict] | None:
    """(hours, when the forecast was fetched, live or stored, sun times by date)."""
    data = _download(city)
    if data and data.get("hourly"):
        daily = data.get("daily") or {}
        sun = {d: {"sunrise": up[11:16], "sunset": down[11:16]} for d, up, down in
               zip(daily.get("time", []), daily.get("sunrise", []), daily.get("sunset", []))}
        fetched = datetime.fromtimestamp(_raw[city][0], IST).replace(tzinfo=None) if city in _raw else _clock_now()
        return hour_table(data["hourly"]), fetched, "live", sun
    if not STORED_HOURS.exists():
        return None
    rows = _stored_hours()
    rows = rows[rows["city"] == city]
    if rows.empty or _clock_now() - rows["issued"].iloc[0] > MAX_STORED_AGE:
        return None
    return rows, rows["issued"].iloc[0].to_pydatetime(), "stored", {}


def _number(value, places: int = 0):
    if pd.isna(value):
        return None
    return round(float(value), places) if places else round(float(value))


def _hour(row) -> dict:
    kind, words = SKY.get(int(row.code) if not pd.isna(row.code) else -1, ("cloud", "no description"))
    return {"time": row.time.isoformat(timespec="minutes"), "temp_c": _number(row.temp), "feels_c": _number(row.feels),
            "humidity_pct": _number(row.rh), "wind_kmh": _number(row.wind), "wind_deg": _number(row.wind_deg),
            "gusts_kmh": _number(row.gusts), "uv": _number(row.uv), "rain_mm": _number(row.rain, 1),
            "rain_chance_pct": _number(row.rain_chance), "sky": words, "kind": kind}


def _day(day: date, hours: list[dict], sun: dict) -> dict:
    """The day in one row. Its sky is what matters most about it: rain that amounts to
    something, then fog that lasts, then what most of the daylight hours look like."""
    values = lambda key: [h[key] for h in hours if h[key] is not None]
    top = lambda key: max(values(key), default=None)
    wet = [h for h in hours if h["kind"] in WET]
    total = round(sum(values("rain_mm")), 1)
    foggy = [h for h in hours if h["kind"] == "fog"]
    light = [h for h in hours if 7 <= int(h["time"][11:13]) < 19] or hours
    if wet and total >= WET_DAY_MM:
        order = ("snow", "storm")
        main = max(wet, key=lambda h: (h["kind"] in order, h["rain_mm"] or 0))
    elif len(foggy) >= FOGGY_HOURS:
        main = foggy[0]
    else:
        dry = [h for h in light if h["kind"] not in WET] or light
        common = Counter(h["sky"] for h in dry).most_common(1)[0][0]
        main = next(h for h in dry if h["sky"] == common)
    temps, feels = values("temp_c"), values("feels_c") or values("temp_c")
    return {"date": str(day), "temp_max_c": max(temps), "temp_min_c": min(temps), "feels_max_c": max(feels),
            "rain_mm": total, "rain_chance_pct": top("rain_chance_pct"),
            "rain_hours": [h["time"][11:16] for h in wet if (h["rain_mm"] or 0) >= 0.1],
            "wind_max_kmh": top("wind_kmh"), "gusts_max_kmh": top("gusts_kmh"), "uv_max": top("uv"),
            "humidity_pct": round(sum(values("humidity_pct")) / max(1, len(values("humidity_pct")))),
            "sky": main["sky"], "kind": main["kind"],
            "feel": "hot" if max(feels) >= HOT_FEELS_C else "cold" if min(temps) <= COLD_NIGHT_C else "mild",
            "sunrise": sun.get("sunrise"), "sunset": sun.get("sunset")}


def get_forecast(city: str) -> dict | None:
    """The hours from midnight today and up to seven days, or None. Each hour is named by its
    start, and its rain is what falls during it."""
    if city not in CITY_COORDS:
        return None
    try:
        found = _hours_for(city)
    except Exception as e:
        log.warning("weather forecast for %s failed: %s", city, e)
        return None
    if found is None:
        return None
    table, issued, source, sun = found
    now = _clock_now()
    table = table[(table["time"] >= pd.Timestamp(now.date())) &
                  (table["time"] < pd.Timestamp(now.date() + timedelta(days=DAYS)))]
    hours = [_hour(r) for r in table.itertuples()]
    by_day: dict[str, list[dict]] = {}
    for h in hours:
        by_day.setdefault(h["time"][:10], []).append(h)
    days = [_day(date.fromisoformat(d), rows, sun.get(d, {})) for d, rows in by_day.items() if len(rows) >= 23]
    if not days or days[0]["date"] != str(now.date()):
        return None
    return {"city": city, "source": source, "issued_at": issued.isoformat(timespec="minutes"),
            "now": now.isoformat(timespec="minutes"), "days": days, "hours": hours}


def rain_over(hours: list[dict]) -> dict:
    """What a stretch of hours adds up to. The chance is the highest single hour's: the
    hours are not independent, so theirs cannot be multiplied into one for the stretch."""
    chances = [h["rain_chance_pct"] for h in hours if h["rain_chance_pct"] is not None]
    wettest = max(hours, key=lambda h: (h["rain_mm"] or 0, h["rain_chance_pct"] or 0))
    top, total = max(chances, default=None), round(sum(h["rain_mm"] or 0 for h in hours), 1)
    if top is None:
        verdict = "rain is expected" if total >= 0.1 else "no rain is expected"
    else:
        verdict = ("rain is likely" if top >= 60 else "rain is possible" if top >= 25
                   else "rain is unlikely")
    return {"verdict": verdict, "highest_hourly_chance_pct": top, "total_mm": total,
            "wettest_hour": wettest["time"] if total >= 0.1 else None}
