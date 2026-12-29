"""Data-access tools exposed to the VayuSense ADK agents.

All tools read the processed parquet in data/processed/, produced by the
OpenAQ ingestion pipeline (see benchmark/). The same clean, aggregate, trend
and anomaly logic exists as a pandas version (used by the scripts and the
nightly refresh) and a cuDF version (the Colab GPU benchmark).
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache, wraps
from pathlib import Path
from threading import RLock

import pandas as pd

from app import cpcb_feed, live
from vayucast import ledger

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "processed"

# WHO 2021 Global Air Quality Guideline levels, in each pollutant's own
# ARCHIVE_UNITS scale so the ratio below is unit-consistent (µg/m³ for all but
# CO, which the archive stores in mg/m³).
# Averaging time is 24-hour for pm25/pm10/no2/so2/co; O3 has no 24-hour AQG,
# so 100 is its 8-hour level and is compared as the nearest published bound.
WHO_24H = {"pm25": 15.0, "pm10": 45.0, "no2": 25.0, "so2": 40.0, "o3": 100.0,
           "co": 4.0}

# Archive data lags real time (OpenAQ publishes days late), so every snapshot says
# how old it is and the agents must repeat that instead of saying "today".
STALE_AFTER_DAYS = 3

# Every city is in India and India has no daylight saving, so a fixed UTC+5:30 offset is
# exact. 'Today' and 'tomorrow' must follow the user's calendar: with UTC, a user who asks
# after midnight in India is told it is still yesterday.
IST = timezone(timedelta(hours=5, minutes=30))

from . import nowcast
from .aqi import ARCHIVE_UNITS, CATEGORIES, category as _aqi_category, concentration_for, daily_index, overall_aqi as _overall_aqi, pollutant_aqi, unit_label


def once(maxsize: int = 1):
    """lru_cache that also makes callers who arrive together wait for one answer. On its own
    lru_cache lets each of them do the whole work, which a small server cannot afford."""
    def wrap(fn):
        cached, lock = lru_cache(maxsize=maxsize)(fn), RLock()

        @wraps(fn)
        def call(*args):
            with lock:
                return cached(*args)
        call.cache_clear = cached.cache_clear
        return call
    return wrap


@once()
def _daily() -> pd.DataFrame:
    df = pd.read_parquet(DATA_DIR / "daily_city.parquet")
    df["date"] = pd.to_datetime(df["date"])
    return df


@once()
def _league() -> pd.DataFrame:
    return pd.read_parquet(DATA_DIR / "station_league.parquet")


@once()
def _forecasts() -> pd.DataFrame:
    return pd.read_parquet(DATA_DIR / "forecasts.parquet")


@once()
def _bench() -> dict:
    path = Path(__file__).resolve().parent.parent / "benchmark" / "forecast_bench.json"
    return json.loads(path.read_text())


def list_cities() -> str:
    """List the cities available in the VayuSense dataset."""
    return json.dumps(sorted(_daily()["city"].dropna().unique().tolist()))


OTHER_NAMES = {"new delhi": "Delhi", "dilli": "Delhi", "bombay": "Mumbai", "bangalore": "Bengaluru", "banglore": "Bengaluru",
               "calcutta": "Kolkata", "madras": "Chennai", "vizag": "Visakhapatnam", "baroda": "Vadodara",
               "cochin": "Kochi", "poona": "Pune", "gauhati": "Guwahati"}


def city_name(city: str) -> str | None:
    """The dataset's own spelling of a city, or None when it is not covered. Checked before
    anything is fetched or cached under a name a visitor typed."""
    wanted = str(city).strip().lower()
    wanted = OTHER_NAMES.get(wanted, wanted).lower()
    return next((c for c in json.loads(list_cities()) if c.lower() == wanted), None)


_CODES = {"ozone": "o3", "carbonmonoxide": "co", "nitrogendioxide": "no2", "sulphurdioxide": "so2",
          "sulfurdioxide": "so2"}


def pollutant_code(name: str) -> str:
    """The dataset's code for a pollutant however it is written: "PM2.5" and "pm 2.5" are pm25."""
    plain = str(name).lower().translate(str.maketrans("\u2082\u2083\u2085", "235", " ._-"))
    return _CODES.get(plain, plain)


_places: tuple | None = None  # (data, city in small letters -> its row numbers)


def city_rows(city: str) -> pd.DataFrame:
    """A city's rows of the daily table, without searching the whole table each time."""
    global _places
    df, places = _daily(), _places
    if places is None or places[0] is not df:
        found = df.groupby("city", observed=True).indices
        places = _places = (df, {str(c).lower(): rows for c, rows in found.items()})
    return df.take(places[1].get(city.lower(), []))


INDEX_SPREAD_DAYS = 3


def together(levels: dict[str, tuple[float, date]]) -> dict[str, float]:
    """The levels that may share one index: those within a few days of the newest. A pollutant
    whose monitors went silent months ago says nothing about the day the index is dated."""
    newest = max(day for v, day in levels.values() if v > 0 or not any(x for x, _ in levels.values()))
    return {p: v for p, (v, day) in levels.items() if (newest - day).days <= INDEX_SPREAD_DAYS}


def get_city_snapshot(city: str) -> str:
    """Get the latest air-quality snapshot for a city: most recent daily mean per
    pollutant, the 7-day rolling trend, WHO guideline comparison, anomaly flags, and a trust grade
    (A best, C weakest) with the number of monitoring stations behind the value.

    Args:
        city: City name, e.g. "Delhi".
    """
    known = city_name(city)
    official = cpcb_feed.get_city(known) if known else None
    if official is None:
        return _snapshot(known or city, live.get_live_city(known) if known else None)
    # one live source: OpenAQ is not asked, a single reading there would compete with the feed
    data = json.loads(_snapshot(known, None))
    subs = official["subs"]
    dominant = max(subs, key=subs.get)
    if "advice_level" in data:
        behind = {"concs": {p: {"value": concentration_for(p, v), "unit": ARCHIVE_UNITS[p]} for p, v in subs.items()}}
        daily = {p: v["daily_mean"] for p, v in data["pollutants"].items()}
        data["advice_level"] = _advice(data["aqi"], daily, behind, _aqi_category(subs[dominant])["key"])
    data["live_index"] = {"aqi": subs[dominant], "category": _aqi_category(subs[dominant])["label"],
                          "dominant": dominant, "sub_index": subs, "stations": official["stations"],
                          "as_of": official["last_updated"],
                          "note": "from CPCB's hourly feed; these are index scores, not concentrations"}
    return json.dumps(data)


def get_live_ranking(top_n: int = 5, cleanest: bool = False) -> str:
    """Rank cities by their current index from CPCB's hourly feed. Use this for which city
    is worst or best NOW. The values are index scores, never concentrations.

    Args:
        top_n: How many cities to return (default 5).
        cleanest: True to start from the cleanest city instead of the worst.
    """
    rows, missing = [], []
    for i, city in enumerate(json.loads(list_cities())):
        got = cpcb_feed.get_city(city, allow_fetch=i == 0)  # one download serves them all
        if got is None:
            missing.append(city)
            continue
        dominant = max(got["subs"], key=got["subs"].get)
        aqi = got["subs"][dominant]
        rows.append({"city": city, "aqi": aqi, "category": _aqi_category(aqi)["label"],
                     "dominant": dominant, "stations": got["stations"], "as_of": got["last_updated"]})
    if not rows:
        return json.dumps({"error": "the hourly feed is unavailable; get_active_alerts_tool covers "
                                    "every city from the latest daily means, which are days old"})
    rows.sort(key=lambda r: r["aqi"], reverse=not cleanest)
    return json.dumps({"ranking": rows[:max(1, int(top_n))], "cities_with_live_index": len(rows),
                       "cities_without_live_index": len(missing), "no_live_index": missing,
                       "note": "from CPCB's hourly feed; these are index scores, not concentrations"})


def get_archive_snapshot(city: str) -> str:
    """The same snapshot without asking OpenAQ, for work that loops over every city."""
    return _snapshot(city, None)


def _snapshot(city: str, reading: dict | None) -> str:
    d = city_rows(city)
    if d.empty:
        return json.dumps({"error": f"no data for city '{city}'", "available": json.loads(list_cities())})
    out = {"city": str(d["city"].iloc[0]), "pollutants": {}}
    levels = {}     # unrounded: rounding twice can move the index by one
    for param, grp in d.groupby("parameter"):
        grp = grp.sort_values("date").reset_index(drop=True)
        # Some stations fault into reporting a literal 0.0 for a pollutant
        # for an extended stretch (seen live: Kochi's CO channel did this
        # for months while its other pollutants had simply gone silent) --
        # prefer the latest row that isn't this failure mode, so the agent
        # doesn't tell a user "CO is 0 and falling" based on a dead sensor.
        nonzero = grp[grp["mean"] > 0]
        last = nonzero.iloc[-1] if not nonzero.empty else grp.iloc[-1]
        last_idx = int(last.name)
        levels[param] = (float(last["mean"]), last["date"].date())
        prev7 = grp["roll7"].iloc[last_idx - 7] if last_idx >= 7 else None
        who = WHO_24H.get(param)
        out["pollutants"][param] = {
            "latest_date": str(last["date"].date()),
            "daily_mean": round(float(last["mean"]), 1),
            "rolling_7d": round(float(last["roll7"]), 1),
            "trend": ("rising" if prev7 is not None and last["roll7"] > prev7 * 1.05
                      else "falling" if prev7 is not None and last["roll7"] < prev7 * 0.95
                      else "stable"),
            "who_24h_guideline": who,
            "times_who_limit": round(float(last["mean"]) / who, 1) if who else None,
            "is_anomaly_day": bool(last["anomaly"]),
        }
        if "trust" in grp.columns and pd.notna(last["trust"]):
            # A: several stations that agree; B: some concern; C: one station or much flagged
            out["pollutants"][param].update(
                trust=str(last["trust"]), stations=int(last["n_stations"]),
                stations_available=int(last["n_available"]))
    concs = together(levels)
    as_of = max(v["latest_date"] for v in out["pollutants"].values())
    age_days = (_today() - date.fromisoformat(as_of)).days
    out["today"] = str(_today())
    out["data_as_of"] = as_of
    out["data_age_days"] = max(age_days, 0)
    out["data_is_stale"] = age_days > STALE_AFTER_DAYS
    try:
        aqi_val, dominant, _subs = _overall_aqi(concs, ARCHIVE_UNITS)
        out["aqi"] = aqi_val
        out["aqi_category"] = _aqi_category(aqi_val)["label"]
        out["aqi_dominant"] = dominant
        out["aqi_basis"] = "CPCB National AQI method applied to daily averages"
    except ValueError:
        pass
    if reading:
        out["live"] = {
            "oldest_reading_at": reading["last_updated"], "stations": reading["stations"],
            "latest_readings": {p: round(float(m["value"]), 1) for p, m in reading["concs"].items()},
            "note": "single latest readings, newer than the daily means above and not comparable "
                    "with them or with 24-hour guidelines"}
    if "aqi" in out:
        out["advice_level"] = _advice(out["aqi"], concs, reading)
    return json.dumps(out)


def _advice(aqi_val: int, daily: dict, reading: dict | None, live_key: str | None = None) -> dict:
    """How careful health advice should be: the worse of daily means and live readings."""
    from .health_guidance import advice_level  # imported here: it imports this module
    key = _aqi_category(aqi_val)["key"]
    best = {**advice_level(key, daily, ARCHIVE_UNITS), "based_on": "daily means"}
    if reading:
        concs = {p: m["value"] for p, m in reading["concs"].items()}
        units = {p: m["unit"] for p, m in reading["concs"].items()}
        now = advice_level(live_key or key, concs, units)
        order = [c["key"] for c in CATEGORIES]
        if order.index(now["key"]) > order.index(best["key"]):
            best = {**now, "based_on": "live readings"}
    return best


def get_trend(city: str, parameter: str, days: int = 30) -> str:
    """Get recent daily values + 7-day rolling average for one pollutant in a city.

    Args:
        city: City name, e.g. "Delhi".
        parameter: Pollutant code: pm25, pm10, no2, o3, so2, co.
        days: Number of trailing days to return (default 30).
    """
    city, parameter = city_name(city) or city, pollutant_code(parameter)
    # Clamp before .tail(): a negative value makes pandas drop the first N rows
    # and return the whole remaining history instead of a trailing window.
    days = max(1, min(int(days), 3650))
    d = city_rows(city)
    d = d[d["parameter"] == parameter].sort_values("date").tail(days)
    if d.empty:
        return json.dumps({"error": f"no {parameter} data for {city}"})
    series = [
        {"date": str(row["date"].date()), "mean": round(float(row["mean"]), 1),
         "roll7": round(float(row["roll7"]), 1)}
        for _, row in d.iterrows()
    ]
    return json.dumps({"city": city, "parameter": parameter, "unit": unit_of(parameter), "series": series})


def unit_of(parameter: str) -> str:
    return unit_label(ARCHIVE_UNITS.get(parameter, "ugm3"))


def _damped_fallback(city: str, parameter: str, days: int, d: pd.DataFrame) -> str:
    """In-process damped-trend projection: the zero-dependency fallback used when
    the precomputed Forecast Bench artifacts are unavailable for this series."""
    roll7 = d["roll7"].to_numpy()
    last_date = d["date"].iloc[-1]
    last_value = float(roll7[-1])

    # Weekly trend: average daily change over the last 7 days (smoother than day-over-day noise).
    slope = float(roll7[-1] - roll7[-8]) / 7.0

    # Recent daily noise around the rolling average, for an honest uncertainty band.
    recent = d.tail(21)
    residual_std = float((recent["mean"] - recent["roll7"]).std()) if len(recent) >= 7 else last_value * 0.15
    residual_std = max(residual_std, last_value * 0.05)

    # Historical bounds for this city+parameter, so the projection can't run away.
    hist_max = float(d["mean"].max())
    hist_min = float(d["mean"].min())
    clamp_hi = hist_max * 1.1
    clamp_lo = max(0.0, hist_min * 0.5)

    phi = 0.85  # damping factor: each further day trusts the trend less
    forecast = []
    cumulative_phi = 0.0
    for t in range(1, days + 1):
        cumulative_phi += phi ** t
        projected = last_value + slope * cumulative_phi
        projected = min(max(projected, clamp_lo), clamp_hi)
        band = residual_std * (1 + 0.25 * t)  # widen the band a little further out
        forecast.append({
            "date": str((last_date + pd.Timedelta(days=t)).date()),
            "value": round(projected, 1),
            "low": round(max(0.0, projected - band), 1),
            "high": round(projected + band, 1),
        })

    return json.dumps({
        "city": city,
        "parameter": parameter,
        "last_date": str(last_date.date()),
        "last_value": round(last_value, 1),
        "trend_per_day": round(slope, 2),
        "method": "damped_trend",
        "method_label": "Damped trend",
        "backtest_mae": None,
        "methods_compared": 1,
        "fallback": True,
        "forecast": forecast,
        "methodology": (
            "Damped-trend statistical projection (Holt's damped trend, phi=0.85) applied to "
            "the 7-day rolling average, clamped to the city's historical range. This is a "
            "short-term illustrative projection based on recent trend only, not a "
            "meteorological forecast, and grows less reliable beyond 3-5 days."
        ),
    })


def range_note(method: str) -> str:
    """What the low and high around a forecast mean; it differs by method."""
    if method in ("weather_model", PREFERRED_METHOD):
        return "low to high should contain the actual value about 4 times in 5"
    return "low to high is a rough spread from past errors, not a confidence interval with a known probability"


# Served wherever it is stored, also where gaps in the latest days left it without a score. The bench's 24 days are too few to pick a winner per
# series: over a year this blend removed more error (17%) than picking winners did (13%).
PREFERRED_METHOD = "blend"
REACH = 13          # days stored past the archive's end, so that a late archive still leaves a week


def _served_method(series_rows: pd.DataFrame, mae: dict) -> str | None:
    """The method actually served for a series: the blend, or without one the
    lowest-error method whose forecasts are stored. A method can score best without having stored forecasts
    for a series; serving the best one that exists, and saying so, beats silently
    substituting a generic fallback that has no measured error."""
    available = set(series_rows["method"])
    if PREFERRED_METHOD in available:
        return PREFERRED_METHOD
    candidates = {m: v for m, v in mae.items() if m in available}
    return min(candidates, key=candidates.get) if candidates else None


def _why_served(served: str, winner: str, entry: dict, bench: dict) -> str:
    label, mae = bench["methods"].get(served, served), entry["mae"].get(served)
    unit = unit_of(entry["parameter"])
    if served == PREFERRED_METHOD and mae is None:
        return (f"Served by {label}, chosen because it had the lowest error of the methods compared "
                "in a year-long test across all cities and pollutants. This series has too few recent "
                "days to measure its error here, so none is given. ")
    if served == PREFERRED_METHOD:
        text = (f"Served by {label}, chosen because it had the lowest error of the methods compared "
                f"in a year-long test across all cities and pollutants. On this series' latest "
                f"held-out days its MAE was {mae} {unit} ({bench['fold_scheme']['note']}). ")
        if served != winner:
            text += (f"{bench['methods'][winner]} scored lower on those few days "
                     f"(MAE {entry['mae'][winner]} {unit}), too few to prefer it. ")
        return text
    if served == winner:
        return (f"Served by {label}, which beat {len(entry['mae']) - 1} competing methods "
                f"on held-out backtests of real data (MAE {mae} {unit}; "
                f"{bench['fold_scheme']['note']}). ")
    return (f"Served by {label}, the best-scoring method with stored forecasts "
            f"(MAE {mae} {unit}). {bench['methods'][winner]} scored lower, but no "
            "forecast from it is stored for this series. ")


def _get_forecast_unanchored(city: str, parameter: str, days: int) -> str:
    """The stored forecast rows for a series, counted from the last day of DATA (not from today)."""
    days = max(1, min(int(days), REACH))
    d = city_rows(city)
    d = d[d["parameter"] == parameter].sort_values("date")
    if d.empty:
        return json.dumps({"error": f"no {parameter} data for {city}"})
    if len(d) < 14:
        return json.dumps({"error": f"not enough {parameter} history for {city} to forecast"})
    try:
        bench = _bench()
        entry = next(s for s in bench["series"]
                     if s["city"].lower() == city.lower() and s["parameter"] == parameter)
        winner = entry["winner"]
        fc = _forecasts()
        series_rows = fc[(fc["city"].str.lower() == city.lower()) & (fc["parameter"] == parameter)]
        served = _served_method(series_rows, entry["mae"])
        if served is None:
            raise LookupError("no stored forecast rows for this series")
        rows = series_rows[series_rows["method"] == served].sort_values("date").head(days)
        label = bench["methods"].get(served, served)
        mae_val = entry["mae"].get(served)
        # Same sensor-fault guard as get_city_snapshot(): don't present a
        # dead-channel zero reading as "where things stand now".
        d_nonzero = d[d["mean"] > 0]
        last_row = d_nonzero.iloc[-1] if not d_nonzero.empty else d.iloc[-1]
        return json.dumps({
            "city": city, "parameter": parameter,
            "last_date": str(last_row["date"].date()),
            "last_value": round(float(last_row["roll7"]), 1),
            "last_daily_mean": round(float(last_row["mean"]), 1),
            "method": served, "method_label": label,
            "scoreboard_winner": winner,
            "backtest_mae": None if mae_val is None else float(mae_val),
            "methods_compared": len(entry["mae"]),
            "forecast": [
                {"date": r.date, "value": float(r.value), "low": float(r.low), "high": float(r.high)}
                for r in rows.itertuples()
            ],
            "methodology": (
                _why_served(served, winner, entry, bench)
                + "A short-term statistical projection, "
                "not a meteorological forecast; reliability drops beyond 3-5 days."
            ),
        })
    except Exception:
        return _damped_fallback(city, parameter, min(days, 7), d)


def _today() -> date:
    return datetime.now(IST).date()


def _annotate_forecast(payload: dict, days: int | None, upcoming_only: bool) -> dict:
    """Say how far each projected date is from TODAY. Forecast rows are counted from the
    last day of data, so when the archive lags their dates can already be in the past;
    without this an agent reads 'the first row' as 'tomorrow'. For the agent
    (upcoming_only) the rows are re-counted from today: days=1 is tomorrow."""
    today = _today()
    rows = payload.get("forecast") or []
    for r in rows:
        r["days_from_today"] = (date.fromisoformat(r["date"]) - today).days
    upcoming = [r for r in rows if r["days_from_today"] >= 1]
    stale = not upcoming
    if upcoming_only:
        payload["forecast"] = (upcoming or rows)[:days]
    elif days is not None:
        payload["forecast"] = rows[:days]
    last = payload.get("last_date")
    age = (today - date.fromisoformat(last)).days if last else 0
    payload["today"] = str(today)
    payload["forecast_is_stale"] = stale
    if stale:
        payload["forecast_note"] = (
            f"The latest data ends {last}, so these projected dates have already passed "
            f"(today is {today}). This is NOT a forecast for tomorrow or the coming days. "
            "Say that plainly and do not present these values as upcoming.")
    elif age > STALE_AFTER_DAYS:
        payload["forecast_note"] = (
            f"Projected from data that ends {last}, {age} days ago, so it is less certain "
            "than a forecast from fresh data. Say so when you quote it.")
    else:
        payload["forecast_note"] = None
    return payload


def _live_forecast(city: str, parameter: str) -> dict:
    """The stored days, moved by today's government reading where there is one, and no further
    from today than the test found worth showing."""
    parameter = pollutant_code(parameter)
    raw = json.loads(_get_forecast_unanchored(city, parameter, REACH))
    if raw.get("method") == PREFERRED_METHOD:
        raw["live_update"] = nowcast.bring_up_to_date(raw["city"], parameter, raw["forecast"], raw["last_daily_mean"])
    if "forecast" in raw:
        raw["unit"] = unit_of(parameter)
        behind = (_today() - date.fromisoformat(raw["last_date"])).days
        last = str(_today() + timedelta(days=nowcast.shown_days(behind)))
        raw["forecast"] = [r for r in raw["forecast"] if r["date"] <= last]
    return raw


def get_forecast_for_chart(city: str, parameter: str, days: int = 3) -> str:
    """The rows from the last measured day up to `days` days after today, so the line on the
    chart reaches the future however late the archive runs. Not an agent tool."""
    days = max(1, min(int(days), 7))
    raw = _live_forecast(city_name(city) or city, parameter)
    if "error" in raw:
        return json.dumps(raw)
    out = _annotate_forecast(raw, None, upcoming_only=False)
    if not out["forecast_is_stale"]:
        out["forecast"] = [r for r in out["forecast"] if r["days_from_today"] <= days]
    return json.dumps(out)


def get_forecast(city: str, parameter: str, days: int = 3) -> str:
    """Project the next few days of a pollutant's daily mean. Serves a blend of
    a weather-aware model and the pretrained Chronos-3, the best of the methods in a year-long
    test, or the best-scoring other method where the blend is not available, and cites that
    method's measured historical error (backtest_mae, null when recent days were too few to measure it). A statistical projection of pollution levels; later days are less certain.

    Rows are counted from TODAY: days=1 is tomorrow. Every row has days_from_today.
    If forecast_is_stale is true the projection starts from old data and CANNOT answer a
    question about tomorrow: say so and give forecast_note's reason instead.

    Args:
        city: City name, e.g. "Delhi".
        parameter: Pollutant code: pm25, pm10, no2, o3, so2, co.
        days: How many days ahead to project (default 3, max 7).
    """
    days = max(1, min(int(days), 7))
    city = city_name(city) or city
    raw = _live_forecast(city, parameter)
    if "error" in raw:
        return json.dumps(raw)
    out = _annotate_forecast(raw, days, upcoming_only=True)
    out["range_note"] = range_note(out["method"])
    if out.get("live_update"):
        out["live_update"]["note"] = ("today's government feed was used to move these days; "
                                      "forecast_had_expected is what the older data led us to expect for now")
    if out["method"] == PREFERRED_METHOD:
        reasons = {r["date"]: r for r in _drivers()
                   if (r["city"], r["parameter"], r["made_from"]) == (out["city"], out["parameter"], raw["last_date"])}
        for row in out["forecast"]:
            if row["date"] in reasons:
                row["why"] = {k: v for k, v in reasons[row["date"]].items() if k not in ("city", "parameter", "date", "made_from")}
        out["why_note"] = ("effect_pct is how much each input raises (+) or lowers (-) the level compared with "
                           "ordinary weather for the season and a flat recent level, in the weather-aware half of the blend")
    return json.dumps(out)


OUTLOOK_PARAMETERS = ("pm25", "pm10", "no2", "so2", "o3", "co")


def get_outlook(city: str, days: int = 3) -> str:
    """Forecast India's CPCB air quality index and its category for the coming days, with the
    pollutant behind it and the main reasons. Use this for "will the air be good / bad / safe
    tomorrow or this week" and for the best or worst of the coming days. Use get_forecast for
    the level of one pollutant.

    Args:
        city: City name, e.g. "Delhi".
        days: How many days ahead (default 3, max 7).
    """
    known = city_name(city)
    if known is None:
        return json.dumps({"error": f"no data for city '{city}'"})
    days = max(1, min(int(days), 7))
    by_date: dict[str, dict[str, dict]] = {}
    methods: dict[str, str] = {}
    behind: dict[str, int] = {}
    updated = None
    for parameter in OUTLOOK_PARAMETERS:
        got = json.loads(get_forecast(known, parameter, days))
        if "error" in got or got.get("forecast_is_stale"):
            continue
        updated = updated or got.get("live_update")
        methods[parameter] = got["method"]
        behind[parameter] = (_today() - date.fromisoformat(got["last_date"])).days
        for row in got["forecast"]:
            by_date.setdefault(row["date"], {})[parameter] = row
    out = []
    # particles usually set the index: past the day their forecast ends it would look falsely clean
    particles = {"pm25", "pm10"} & set(methods)
    for day, rows in sorted(by_date.items())[:days]:
        if not particles or not particles <= set(rows):
            break
        try:
            aqi, dominant, _ = _overall_aqi({p: r["value"] for p, r in rows.items()}, ARCHIVE_UNITS)
        except ValueError:
            continue
        lead = rows[dominant]
        ends = [pollutant_aqi(dominant, lead[k], ARCHIVE_UNITS[dominant]) for k in ("low", "high")]
        out.append({"date": day, "days_from_today": lead["days_from_today"], "aqi": aqi,
                    "category": _aqi_category(aqi)["label"], "main_pollutant": dominant,
                    "aqi_low": ends[0], "aqi_high": ends[1], "why": lead.get("why"),
                    "tested": nowcast.day_accuracy(lead["days_from_today"], behind[dominant])
                    if methods[dominant] == PREFERRED_METHOD else None})
    if not out:
        return json.dumps({"error": f"no forecast that reaches past today for {known}"})
    tested = nowcast.index_test()
    if updated:         # levels of one pollutant, which a reader would compare with the index
        updated = {k: v for k, v in updated.items() if k not in ("now_24h_estimate", "forecast_had_expected", "note")}
    now = json.loads(get_city_snapshot(known)).get("live_index")
    if now:
        now = {k: now[k] for k in ("aqi", "category", "dominant", "as_of", "stations")}
        for day in out:
            gap = day["aqi"] - now["aqi"]
            day["compared_with_now"] = "about the same" if abs(gap) < 10 else "better" if gap < 0 else "worse"
    tested_range = all(methods[d["main_pollutant"]] == PREFERRED_METHOD for d in out)
    return json.dumps({
        "city": known, "today": str(_today()), "index_now": now, "outlook": out,
        "live_update": updated, "track_record_in_test": tested,
        "tested_note": "tested: how forecasts this many days ahead did over a year. Say that later days are less "
                       "certain, and quote right_category_pct when asked how sure a day is. Only about "
                       "poor_or_worse_days_foreseen_pct of days that turned out Poor or worse were forecast as "
                       "such, so never promise that a day will stay below Poor",
        "note": "a projection of the daily index. aqi_low to aqi_high follows the main pollutant's range, "
                + ("which should hold about 4 times in 5" if tested_range else "a rough spread from past errors")})


@once()
def _drivers() -> list[dict]:
    path = Path(__file__).resolve().parents[1] / "benchmark" / "forecast_drivers.json"
    return json.loads(path.read_text()) if path.exists() else []


def get_track_record(city: str = "") -> str:
    """How the forecasts this app actually published turned out once the days were measured.
    Use this when asked how accurate or trustworthy the forecasts have been.

    Args:
        city: A city name, or empty for all cities together.
    """
    path = DATA_DIR / "forecast_ledger.parquet"
    if not path.exists():
        return json.dumps({"error": "no published forecasts on record yet"})
    known = city_name(city) if city else None
    if city and known is None:
        return json.dumps({"error": f"no data for city '{city}'"})
    everyone = "all cities together"
    out = {"covers": known or everyone, **ledger.summary(_ledger(), known)}
    out["note"] = ("error_removed_pct is measured against assuming the air stays as it was on the day of issue. "
                   "These are the stored forecasts, before any correction with today's live reading")
    if not out["enough"]:
        out["caution"] = "too few forecasts have been checked so far to draw a conclusion"
    tested = nowcast.index_test()
    if tested:
        tested = {"covers": f"{everyone}, not {known} alone" if known else everyone, **tested}
    return json.dumps({"year_long_test": tested, "published": out})


@once()
def _ledger() -> pd.DataFrame:
    return pd.read_parquet(DATA_DIR / "forecast_ledger.parquet")


def get_forecast_bench(city: str, parameter: str) -> str:
    """Get the forecast-bench scoreboard for one city+pollutant: each method's
    backtest MAE on held-out data and which method currently wins (and is served).

    Args:
        city: City name, e.g. "Delhi".
        parameter: Pollutant code: pm25, pm10, no2, o3, so2, co.
    """
    city, parameter = city_name(city) or city, pollutant_code(parameter)
    try:
        bench = _bench()
        entry = next((s for s in bench["series"]
                      if s["city"].lower() == city.lower() and s["parameter"] == parameter), None)
        if entry is None:
            return json.dumps({"error": f"no bench results for {city}/{parameter}"})
        try:
            fc = _forecasts()
            rows = fc[(fc["city"].str.lower() == city.lower()) & (fc["parameter"] == parameter)]
            served = _served_method(rows, entry["mae"])
        except Exception:
            served = None
        return json.dumps({
            "city": entry["city"], "parameter": parameter, "unit": unit_of(parameter),
            "series": {"winner": entry["winner"], "served": served or entry["winner"], "mae": entry["mae"]},
            "methods": bench["methods"], "fold_scheme": bench["fold_scheme"],
        })
    except FileNotFoundError:
        return json.dumps({"error": "bench artifacts not generated yet"})


def get_worst_stations(city: str, top_n: int = 5) -> str:
    """Get the stations with the highest PM2.5 over the past year in a city (pollution hotspots),
    each compared with the others on the same days.

    Args:
        city: City name.
        top_n: How many stations to return.
    """
    lg, city = _league(), city_name(city) or city
    # Reachable as an agent tool, so the argument is model-chosen: a negative
    # value would make .head() return everything but the last N rows.
    top_n = max(1, min(int(top_n), 50))
    d = lg[lg["city"].str.lower() == city.lower()].head(top_n)
    if d.empty:
        return json.dumps({"error": f"no station data for {city}"})
    # some feeds name a station only after its city, which reads as if it stood for all of it
    name = lambda r: (f"an unnamed station in {r.city}, neighbourhood not recorded"
                      if r.location.lower() == r.city.lower() else r.location)
    return json.dumps([{"station": name(r), "avg_pm25": round(float(r.value), 1)} for r in d.itertuples()])


@once()
def _daily_index() -> dict[str, list[tuple[date, int]]]:
    """Every city's index for each archived day, oldest first."""
    table = daily_index(_daily())
    return {str(city).lower(): list(zip(g["date"].dt.date, g["aqi"].tolist()))
            for city, g in table.groupby("city")}


def daily_index_for(city: str) -> list[tuple[date, int]]:
    return _daily_index().get(city.lower(), [])


def get_year_over_year(city: str, window_days: int = 7) -> str:
    """Compare a city's recent average AQI against the same calendar window one
    year earlier, using the real archived daily AQI (not live data). Answers
    "how does this compare to last year" style questions.

    Args:
        city: City name, e.g. "Delhi".
        window_days: Size of the trailing comparison window in days (default 7).
    """
    import datetime as _dt

    city = city_name(city) or city
    days = daily_index_for(city)
    if not days:
        return json.dumps({"error": f"no data for city '{city}'"})
    by_date = dict(days)
    latest = days[-1][0]
    window_days = max(1, min(int(window_days), 30))

    def _window_avg(end: _dt.date) -> tuple[float | None, int]:
        start = end - _dt.timedelta(days=window_days - 1)
        vals = [by_date[d] for d in by_date if start <= d <= end]
        return (round(sum(vals) / len(vals), 1) if vals else None), len(vals)

    current_avg, current_n = _window_avg(latest)
    last_year_end = latest - _dt.timedelta(days=365)
    last_year_avg, last_year_n = _window_avg(last_year_end)

    if (_daily()["date"].max().date() - latest).days > 14:
        return json.dumps({"error": "no index from the last two weeks of data to compare with last year",
                           "city": city, "latest_date": str(latest)})
    enough = max(2, window_days // 2)
    if current_avg is None or last_year_avg is None or min(current_n, last_year_n) < enough:
        return json.dumps({
            "error": "not enough days with an index, now or in the same period last year, to compare",
            "city": city, "latest_date": str(latest),
        })

    pct_change = round((current_avg - last_year_avg) / last_year_avg * 100, 1)
    verdict = "worse" if pct_change > 3 else "better" if pct_change < -3 else "about the same"
    return json.dumps({
        "city": city,
        "window_days": window_days,
        "current_period": {"end": str(latest),
                            "start": str(latest - _dt.timedelta(days=window_days - 1)),
                            "avg_aqi": current_avg, "days_counted": current_n},
        "same_period_last_year": {"end": str(last_year_end),
                                   "start": str(last_year_end - _dt.timedelta(days=window_days - 1)),
                                   "avg_aqi": last_year_avg, "days_counted": last_year_n},
        "pct_change": pct_change,
        "verdict": verdict,
        "methodology": (
            f"Average CPCB-method daily AQI over the trailing {window_days} archived days, "
            "compared to the same calendar window exactly one year earlier, from the same "
            "processed archive used everywhere else in VayuSense."
        ),
    })


ANALYSIS_PATH = Path(__file__).resolve().parents[1] / "benchmark" / "analysis.json"


def get_analysis(city: str) -> str:
    """What changed and what may be coming for a city: the change between the two
    years in `years` (say which) after allowing for weather (with the change as measured), very poor PM2.5
    warnings one to three days ahead with their track record, and recent spells.

    Args:
        city: City name, e.g. "Delhi".
    """
    if not ANALYSIS_PATH.exists():
        return json.dumps({"error": "analysis not built"})
    city = city_name(city) or city
    report = json.loads(ANALYSIS_PATH.read_text())
    mine = lambda rows: [r for r in rows if r["city"].lower() == city.lower()]
    changes, warnings = mine(report["trends"]), mine(report["warnings"]["ahead"])
    spells = mine(report["episodes"]["list"])
    if not (changes or warnings or spells):
        return json.dumps({"error": f"no analysis for city '{city}'"})
    today = str(_today())
    keep = ("parameter", "years", "observed_pct", "adjusted_pct", "low_pct", "high_pct", "stations", "verdict")
    return json.dumps({
        "city": city, "data_until": report["data_until"], "today": today,
        "changes": [{k: r[k] for k in keep if k in r} for r in changes],
        "changes_note": "adjusted_pct is the change weather does not explain; it may come from emissions "
                        "or instruments",
        "very_poor_means_pm25_above": report["episodes"]["threshold_pm25"],
        "warnings": [{"date": w["date"], "probability": round(w["probability"], 2), "warn": w["warn"],
                      "issued_from_data_of": w["issued"], "has_passed": w["date"] < today} for w in warnings],
        "warning_record_one_day_ahead": report["warnings"]["scores_by_days_ahead"]["1"]["model"],
        "very_poor_spells_on_record": len(spells),
        "latest_very_poor_spells": spells[-3:],
    })
