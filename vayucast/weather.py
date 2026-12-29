"""Daily weather and CAMS values for each city, from Open-Meteo (no key, non-commercial use).

`lead` says how old the forecast was: 0 is reanalysis (what really happened), 1 to 7 is what
was forecast that many days before. A backtest must only use leads that were known in time.

    python -m vayucast.weather        fetch everything that is missing
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from vayudata.cities import CITY_QUERIES

STORE = Path("data/external")
REANALYSIS = "https://archive-api.open-meteo.com/v1/archive"
PREVIOUS_RUNS = "https://previous-runs-api.open-meteo.com/v1/forecast"
FORECAST = "https://api.open-meteo.com/v1/forecast"
CAMS = "https://air-quality-api.open-meteo.com/v1/air-quality"
VARIABLES = ["wind_speed_10m", "wind_direction_10m", "precipitation", "temperature_2m",
             "relative_humidity_2m"]
CAMS_VARIABLES = {"pm2_5": "pm25", "pm10": "pm10", "nitrogen_dioxide": "no2",
                  "sulphur_dioxide": "so2", "ozone": "o3", "carbon_monoxide": "co"}
# asked for as well when looking ahead: what a person wants to know, and the model does not use
AHEAD_VARIABLES = ["precipitation_probability", "weather_code", "apparent_temperature",
                   "uv_index", "wind_gusts_10m"]
LEADS = (1, 3, 7)
MIN_HOURS = 18
TIMEZONE = "Asia/Kolkata"


def _send(url, params):
    r = requests.get(url, params=params, timeout=120)
    return r.status_code, r.json()


def get_json(url, params, send=_send, sleep=time.sleep, tries=40) -> dict:
    """One request, waiting out the free tier's rate limits."""
    for _ in range(tries):
        try:
            status, body = send(url, params)
        except (requests.RequestException, ValueError):
            sleep(30)
            continue
        if status == 200:
            return body
        reason = str(body.get("reason", ""))
        if status != 429 and status < 500:
            raise RuntimeError(f"{url}: {status} {reason}")
        print(f"waiting: {reason}", flush=True)
        sleep(3600 if "Daily" in reason else 900 if "Hourly" in reason else 65)
    raise RuntimeError(f"{url}: still refused after {tries} tries")


def cached(path: Path, url: str, params: dict, parse, get=get_json, until=None) -> pd.DataFrame:
    """`until`: the last day the file must reach; an older copy is fetched again."""
    path = Path(path)
    if path.exists():
        frame = pd.read_parquet(path)
        if until is None or (len(frame) and frame["date"].max() >= pd.Timestamp(until)):
            return frame
    frame = parse(get(url, params))
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(path, index=False)
    return frame


def half_years(start: str, end: str) -> list[tuple[str, str]]:
    """The server drops requests that take too long, so long spans are asked for in pieces."""
    first = pd.date_range(start, end, freq="6MS")
    last = [d - pd.Timedelta(days=1) for d in first[1:]] + [pd.Timestamp(end)]
    return [(str(a.date()), str(b.date())) for a, b in zip(first, last)]


def to_daily(payload: dict, city: str, leads: tuple) -> pd.DataFrame:
    hourly = payload["hourly"]
    day = pd.to_datetime(pd.Series(hourly["time"])).dt.normalize()
    frames = []
    for lead in leads:
        suffix = f"_previous_day{lead}" if f"{VARIABLES[0]}_previous_day{lead}" in hourly else ""
        h = pd.DataFrame({v: pd.to_numeric(pd.Series(hourly[v + suffix]), errors="coerce")
                          for v in VARIABLES})
        h["date"] = day
        h = h.dropna()
        # direction is where the wind comes from, so it blows the opposite way
        radians = np.radians(h["wind_direction_10m"])
        h["wind_u"] = -h["wind_speed_10m"] * np.sin(radians)
        h["wind_v"] = -h["wind_speed_10m"] * np.cos(radians)
        d = h.groupby("date").agg(
            wind=("wind_speed_10m", "mean"), wind_u=("wind_u", "mean"),
            wind_v=("wind_v", "mean"), rain=("precipitation", "sum"),
            temp=("temperature_2m", "mean"), rh=("relative_humidity_2m", "mean"),
            hours=("wind_speed_10m", "size")).reset_index()
        d = d[d["hours"] >= MIN_HOURS].drop(columns="hours")
        frames.append(d.assign(city=city, lead=lead))
    return pd.concat(frames, ignore_index=True)


def cams_to_daily(payload: dict, city: str) -> pd.DataFrame:
    hourly = payload["hourly"]
    h = pd.DataFrame({ours: pd.to_numeric(pd.Series(hourly[theirs]), errors="coerce")
                      for theirs, ours in CAMS_VARIABLES.items()})
    h["co"] = h["co"] / 1000          # the archive keeps CO in mg/m3
    h["date"] = pd.to_datetime(pd.Series(hourly["time"])).dt.normalize()
    long = h.melt("date", var_name="parameter", value_name="value").dropna()
    d = long.groupby(["date", "parameter"])["value"].agg(["mean", "size"]).reset_index()
    d = d[d["size"] >= MIN_HOURS].rename(columns={"mean": "cams"}).drop(columns="size")
    return d.assign(city=city)


def _where(city: str) -> dict:
    lat, lon = CITY_QUERIES[city]["coordinates"].split(",")
    return {"latitude": lat, "longitude": lon, "timezone": TIMEZONE}


WORKERS = 4


def _jobs(store: Path, end: date):
    """(label, arguments for `cached`) for every file the store should hold."""
    names = ",".join(VARIABLES)
    cities = sorted(CITY_QUERIES)
    for city in cities:
        yield f"{city} CAMS", (
            store / "cams" / f"{city}.parquet", CAMS,
            {**_where(city), "hourly": ",".join(CAMS_VARIABLES), "domains": "cams_global",
             "start_date": "2025-09-01", "end_date": str(end)},
            partial(cams_to_daily, city=city), str(end - timedelta(days=1)))
    # the air quality archive has almost nothing for 2024, so past forecasts start at 2025
    for start, stop in half_years("2025-01-01", str(end)):
        for city in cities:
            # one lead per request: several together take longer than the server allows
            for lead in LEADS:
                yield f"{city} {start} lead {lead}", (
                    store / "forecast_runs" / f"{city}_{start}_{lead}.parquet", PREVIOUS_RUNS,
                    {**_where(city), "start_date": start, "end_date": stop,
                     "hourly": ",".join(f"{v}_previous_day{lead}" for v in VARIABLES)},
                    partial(to_daily, city=city, leads=(lead,)),
                    str(pd.Timestamp(stop).date() - timedelta(days=1)))
    for city in cities:
        yield f"{city} reanalysis", (
            store / "reanalysis" / f"{city}.parquet", REANALYSIS,
            {**_where(city), "hourly": names, "start_date": "2020-01-01", "end_date": "2022-12-31"},
            partial(to_daily, city=city, leads=(0,)))


DAYS_FILE = Path("data/processed/weather_days.parquet")
HOURS_FILE = Path("data/processed/weather_hours.parquet")


def hour_table(hourly: dict) -> pd.DataFrame:
    """One row per hour, named by the time it STARTS. Open-Meteo stamps rain, its chance and the
    weather code with the hour's end (15:00 is the rain from 14:00 to 15:00) and the rest with
    the moment itself, so those three move back by one row and the last row, which has none, goes."""
    column = lambda name: pd.to_numeric(pd.Series(hourly.get(name) or [None] * len(hourly["time"])), errors="coerce")
    t = pd.DataFrame({
        "time": pd.to_datetime(pd.Series(hourly["time"])),
        "temp": column("temperature_2m"), "feels": column("apparent_temperature"),
        "rh": column("relative_humidity_2m"), "wind": column("wind_speed_10m"),
        "wind_deg": column("wind_direction_10m"), "gusts": column("wind_gusts_10m"), "uv": column("uv_index"),
        "rain": column("precipitation").shift(-1), "rain_chance": column("precipitation_probability").shift(-1),
        "code": column("weather_code").shift(-1)})
    return t.iloc[:-1].dropna(subset=["temp", "rain"]).reset_index(drop=True)


def write_hours(payloads: dict[str, dict], hours_file: Path, now: pd.Timestamp | None = None) -> None:
    """The hours ahead for every city: the app's stand-in for rain and hourly questions."""
    now = now or pd.Timestamp.now(tz=TIMEZONE).tz_localize(None)
    frames = []
    for city, payload in payloads.items():
        t = hour_table(payload["hourly"])
        frames.append(t[t["time"] >= now.normalize()].assign(city=city, issued=now.floor("min")))
    pd.concat(frames, ignore_index=True).to_parquet(hours_file, index=False)


def write_days(store: Path = STORE, days_file: Path = DAYS_FILE) -> None:
    """The same forecasts in one small table: the app's stand-in when live weather is refused."""
    frames = [pd.read_parquet(p) for p in sorted((store / "forecast_latest").glob("*.parquet"))]
    pd.concat(frames, ignore_index=True).drop(columns=["lead", "rain"]).to_parquet(days_file, index=False)


def fetch_latest(store: Path = STORE, get=get_json, log=print, days_file: Path = DAYS_FILE,
                 hours_file: Path | None = None) -> None:
    """The newest forecast for each city, marked lead -1. It fills the days ahead of us."""
    payloads = {}
    for city in sorted(CITY_QUERIES):
        payload = payloads[city] = get(FORECAST, {
            **_where(city), "hourly": ",".join(VARIABLES + AHEAD_VARIABLES), "past_days": 10, "forecast_days": 14})
        path = store / "forecast_latest" / f"{city}.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        to_daily(payload, city, (-1,)).to_parquet(path, index=False)
    write_days(store, days_file)
    write_hours(payloads, hours_file or Path(days_file).with_name(HOURS_FILE.name))
    log("latest forecasts fetched")


def fetch_observed(store: Path = STORE, start: str = "2025-01-01", today: date | None = None,
                   log=print) -> None:
    """Observed (reanalysis) weather for recent years, from one source throughout. Comparing two
    years needs this: mixing it with forecasts would read a model's bias as a change."""
    end = (today or date.today()) - timedelta(days=6)        # reanalysis runs a few days behind
    for i, city in enumerate(sorted(CITY_QUERIES), 1):
        cached(store / "observed" / f"{city}.parquet", REANALYSIS,
               {**_where(city), "hourly": ",".join(VARIABLES), "start_date": start,
                "end_date": str(end)},
               partial(to_daily, city=city, leads=(0,)), until=str(end - timedelta(days=1)))
        log(f"{i}/{len(CITY_QUERIES)} {city}")


def fetch_all(store: Path = STORE, today: date | None = None, log=print) -> None:
    end = (today or date.today()) - timedelta(days=1)
    jobs = list(_jobs(store, end))
    failed = []
    with ThreadPoolExecutor(WORKERS) as pool:
        futures = {pool.submit(cached, *args[:4], until=args[4] if len(args) > 4 else None): label
                   for label, args in jobs}
        for done, future in enumerate(as_completed(futures), 1):
            try:
                future.result()
                log(f"{done}/{len(jobs)} {futures[future]}")
            except RuntimeError as e:
                failed.append(futures[future])
                log(f"{done}/{len(jobs)} FAILED {futures[future]}: {e}")
    log(f"finished, {len(failed)} failed")


if __name__ == "__main__":
    say = lambda m: print(m, flush=True)
    fetch_all(log=say)
    # not a command of its own: with every file already saved it ended within half a second,
    # and Python crashed while closing on GitHub
    fetch_observed(log=say)
    fetch_latest(log=say)
