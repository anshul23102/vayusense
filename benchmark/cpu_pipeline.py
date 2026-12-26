"""The data build of vayudata.build, rewritten for speed in Polars. Used by the CPU benchmark.

Same rules, same thresholds, same output tables. The unit conversions and limits are imported
from vayudata, so there is one definition of each.
"""
from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import polars as pl

from vayudata import limits
from vayudata.aggregate import FLAG_COLUMNS, KEYS, MIN_HOURS
from vayudata.build import BROKEN_PROVIDERS, JUMP, JUMP_SENSORS, LEAGUE_DAYS, LEAGUE_SILENT, FeedChanged
from vayudata.quality import EXCLUDING, FLAGS
from vayudata.units import CO_IMPOSSIBLE_MEDIAN, CO_LOOKS_LIKE_MILLIGRAMS, GOVERNMENT_FEEDS, factor

CLEAN_LABEL = (pl.col("units").str.strip_chars().str.to_lowercase()
               .str.replace_all("\u00b5", "u").str.replace_all("\u03bc", "u")
               .str.replace_all("\u00b3", "3"))


def _limit(table: dict, parameter: str = "parameter") -> pl.Expr:
    return pl.col(parameter).replace_strict(table, default=None, return_dtype=pl.Float64)


def _read(files: list[Path]) -> pl.DataFrame:
    return pl.concat([pl.scan_parquet(f) for f in files], how="diagonal_relaxed").collect()


def _clean_readings(raw: pl.DataFrame) -> pl.DataFrame:
    """Raw readings with CO labels corrected and values in canonical units."""
    government = pl.col("provider").is_null() | pl.col("provider").is_in(list(GOVERNMENT_FEEDS))
    month = pl.col("datetime").str.slice(0, 7)
    co_ug = (pl.col("parameter") == "co") & government & (CLEAN_LABEL == "ug/m3")
    d = raw.with_columns(pl.col("value").cast(pl.Float64).fill_nan(None))
    median = pl.when(co_ug).then(pl.col("value")).median().over(
        "sensors_id", month, co_ug.alias("co_ug"))
    d = d.with_columns(units=pl.when(co_ug & (median < CO_LOOKS_LIKE_MILLIGRAMS))
                       .then(pl.lit("mg/m3")).otherwise(pl.col("units")))
    d = d.drop_nulls("value").with_columns(government=government)
    combos = d.select("parameter", "units", "government").unique()
    combos = combos.with_columns(factor=pl.Series(
        [factor(p, u, g) for p, u, g in combos.iter_rows()], dtype=pl.Float64))
    d = d.join(combos, on=["parameter", "units", "government"], how="left",
               nulls_equal=True, maintain_order="left")
    d = d.with_columns(value=pl.col("value") * pl.col("factor"))
    broken = ((pl.col("parameter") == "co")
              & (pl.col("value").median().over("sensors_id", month, "parameter")
                 > CO_IMPOSSIBLE_MEDIAN))
    return d.with_columns(broken=broken.fill_null(False))


def _jumps(clean: pl.DataFrame) -> pl.DataFrame:
    keys = ["parameter", "sensors_id"]
    m = (clean.filter((pl.col("value") > 0) & ~pl.col("broken"))
         .group_by(*keys, month=pl.col("datetime").str.slice(0, 7))
         .agg(median=pl.col("value").median(), size=pl.len())
         .filter(pl.col("size") >= 20).sort(*keys, "month"))
    ratio = pl.col("median") / pl.col("median").shift().over(keys)
    return (m.filter((ratio > JUMP) | (ratio < 1 / JUMP))
            .select("parameter", pl.col("sensors_id").alias("sensor"), "month"))


def _to_hourly(clean: pl.DataFrame, station_id: int, city: str) -> pl.DataFrame:
    hour = (pl.col("datetime").str.to_datetime(format="%+", time_zone="UTC", strict=False)
            .dt.convert_time_zone("Asia/Kolkata").dt.replace_time_zone(None).dt.truncate("1h"))
    d = (clean.with_columns(hour=hour).drop_nulls("hour")
         .unique(["parameter", "hour", "datetime", "value"], keep="first", maintain_order=True))
    possible = (pl.col("value") >= 0) & (pl.col("value") <= _limit(limits.IMPOSSIBLE_ABOVE))
    good = pl.when(possible & ~pl.col("broken")).then(pl.col("value"))
    return (d.group_by("parameter", "hour")
            .agg(good=good.mean(), any=pl.col("value").mean(), bad_scale=pl.col("broken").all())
            .select(station_id=pl.lit(station_id, pl.Int64), city=pl.lit(city),
                    parameter="parameter", hour="hour",
                    value=pl.col("good").fill_null(pl.col("any")), bad_scale="bad_scale"))


def _percentiles(rows: np.ndarray, count: np.ndarray, q: float) -> np.ndarray:
    """np.nanpercentile along each row of an already sorted array, without its Python loop."""
    position = q * (count - 1)
    below = np.floor(position).astype(int)
    above = np.minimum(below + 1, count - 1)
    pick = np.arange(len(rows))
    a, b, t = rows[pick, below], rows[pick, above], position - below
    return np.where(t >= 0.5, b - (b - a) * (1 - t), a + (b - a) * t)


def _neighbours(out: pl.DataFrame) -> np.ndarray:
    flagged = np.zeros(out.height, bool)
    part = out.with_row_index("row").select(
        "row", "city", "parameter", "station_id", "hour",
        usable=pl.when(~pl.col("impossible")).then(pl.col("value")))
    for (_, parameter), group in part.group_by("city", "parameter"):
        stations = group["station_id"].unique()
        if len(stations) <= limits.NEIGHBOUR_MIN:
            continue
        _, row = np.unique(group["hour"].to_numpy(), return_inverse=True)
        _, col = np.unique(group["station_id"].to_numpy(), return_inverse=True)
        values = np.full((row.max() + 1, col.max() + 1), np.nan)
        values[row, col] = group["usable"].to_numpy()
        floor = limits.NEIGHBOUR_FLOOR[parameter]
        odd = np.zeros(values.shape, bool)
        for j in range(values.shape[1]):
            rows = np.flatnonzero(~np.isnan(values[:, j]))
            others = np.delete(values[rows], j, axis=1)
            count = (~np.isnan(others)).sum(axis=1)
            enough = count >= limits.NEIGHBOUR_MIN
            rows, others, count = rows[enough], np.sort(others[enough], axis=1), count[enough]
            if not len(rows):
                continue
            low, mid, high = (_percentiles(others, count, q) for q in (0.25, 0.5, 0.75))
            agree = (high - low) <= 0.3 * mid + floor / 4
            gap = np.abs(values[rows, j] - mid)
            odd[rows, j] = agree & (gap > np.maximum(floor, 2 * mid))
        flagged[group["row"].to_numpy()] = odd[row, col]
    return flagged


def _flag(hourly: pl.DataFrame) -> pl.DataFrame:
    out = hourly.sort(*KEYS, "hour")
    value = pl.col("value")
    one_hour = pl.duration(hours=1)
    possible = (value >= 0) & (value <= _limit(limits.IMPOSSIBLE_ABOVE))
    same = pl.all_horizontal(pl.col(k) == pl.col(k).shift() for k in KEYS)
    out = out.with_columns(
        impossible=~possible.fill_null(False) | pl.col("bad_scale").fill_null(False),
        follows=(same & (pl.col("hour") - pl.col("hour").shift() == one_hour)).fill_null(False))
    out = out.with_columns(
        run=(~(pl.col("follows") & (value == value.shift()).fill_null(False))).cum_sum(),
        step=pl.when(pl.col("follows")).then(value - value.shift()),
        back=pl.when(pl.col("follows").shift(-1, fill_value=False)).then(value - value.shift(-1)),
        usual=None)
    out = out.with_columns(usual=pl.col("step").abs().median().over(KEYS).fill_null(0))
    jump = pl.max_horizontal(_limit(limits.SPIKE_FLOOR), limits.SPIKE_TIMES * pl.col("usual"))
    out = out.with_columns(
        stuck=pl.len().over("run") >= limits.STUCK_HOURS,
        spike=((pl.col("step").abs() > jump) & (pl.col("back").abs() > jump)
               & (pl.col("step").sign() == pl.col("back").sign())).fill_null(False),
        all_zero=((pl.len() >= 2) & ((value == 0).sum() == pl.len()))
        .over("station_id", "hour"),
        at_limit=(value >= _limit(limits.AT_LIMIT)).fill_null(False))
    pm = (out.filter(pl.col("parameter").is_in(["pm25", "pm10"]))
          .group_by("station_id", "hour")
          .agg(pm25=value.filter(pl.col("parameter") == "pm25").mean(),
               pm10=value.filter(pl.col("parameter") == "pm10").mean())
          .filter(pl.col("pm25") > 1.2 * pl.col("pm10") + 10)
          .select("station_id", "hour", disordered=pl.lit(True)))
    out = out.join(pm, on=["station_id", "hour"], how="left", maintain_order="left")
    out = out.with_columns(
        pm_order=pl.col("disordered").fill_null(False) & pl.col("parameter").is_in(["pm25", "pm10"]))
    out = out.with_columns(neighbour=pl.Series(_neighbours(out)))
    out = out.with_columns(valid=~pl.any_horizontal(EXCLUDING))
    return out.select("station_id", "city", "parameter", "hour", "value", "bad_scale",
                      *FLAGS, "valid")


def _station_daily(flagged: pl.DataFrame) -> pl.DataFrame:
    d = flagged.sort(*KEYS, "hour").with_columns(
        date=pl.col("hour").dt.truncate("1d"),
        ok=pl.when(pl.col("valid")).then(pl.col("value")),
        flagged=pl.any_horizontal(FLAG_COLUMNS))
    d = d.with_columns(eight=pl.col("ok").rolling_mean_by("hour", "8h", min_samples=6).over(KEYS))
    return (d.group_by(*KEYS, "date")
            .agg(mean=pl.col("ok").mean(), max=pl.col("ok").max(), count=pl.col("ok").count(),
                 flagged_share=pl.col("flagged").mean(), max_8h=pl.col("eight").max())
            .filter(pl.col("count") >= MIN_HOURS).sort(*KEYS, "date"))


def _city_daily(stations: pl.DataFrame) -> pl.DataFrame:
    keys = ["city", "parameter", "date"]
    q = lambda p: pl.col("mean").quantile(p, "linear")  # noqa: E731
    out = (stations.group_by(keys)
           .agg(q(0.75).alias("q75"), q(0.25).alias("q25"), mean=pl.col("mean").median(),
                max=pl.col("max").max(), count=pl.col("count").sum(),
                n_stations=pl.col("station_id").n_unique(),
                flagged_share=pl.col("flagged_share").mean(),
                max_8h=pl.col("max_8h").median()))
    # column order as pandas writes it
    out = out.select(*keys, "mean", "max", "count", "n_stations", "flagged_share", "max_8h",
                     spread=((pl.col("q75") - pl.col("q25"))
                             / pl.when(pl.col("mean") != 0).then(pl.col("mean"))).fill_null(0))
    month = pl.col("date").dt.truncate("1mo").alias("month")
    available = (stations.group_by("city", "parameter", month)
                 .agg(n_available=pl.col("station_id").n_unique()))
    out = (out.with_columns(month)
           .join(available, on=["city", "parameter", "month"], how="left").drop("month"))
    poor = (pl.col("n_stations") == 1) | (pl.col("flagged_share") >= 0.2)
    fine = ((pl.col("n_stations") >= 3) & (pl.col("flagged_share") < 0.05)
            & (pl.col("spread") <= 0.5))
    out = out.with_columns(trust=pl.when(poor).then(pl.lit("C")).when(fine).then(pl.lit("A"))
                           .otherwise(pl.lit("B")))
    series = ["city", "parameter"]
    out = out.sort(keys).with_columns(
        roll7=pl.col("mean").rolling_mean(7, min_samples=1).over(series),
        mu=pl.col("mean").mean().over(series), sigma=pl.col("mean").std().over(series))
    out = out.with_columns(zscore=(pl.col("mean") - pl.col("mu")) / pl.col("sigma"))
    return out.with_columns(
        anomaly=(pl.col("zscore").fill_nan(None).abs() > 2.0).fill_null(False))


def _station_league(references: pl.DataFrame, end) -> pl.DataFrame:
    """vayudata.build.station_league in Polars."""
    year = references.filter((pl.col("parameter") == "pm25") & (pl.col("date") > end - timedelta(days=365)))
    middle = year.group_by("city", "date").agg(middle=pl.col("mean").median())
    typical = middle.group_by("city").agg(typical=pl.col("middle").mean())
    good = (pl.col("days") >= LEAGUE_DAYS) & (pl.col("last") > end - timedelta(days=LEAGUE_SILENT))
    return (year.join(middle, on=["city", "date"]).group_by("city", "location")
            .agg(own=pl.col("mean").sum(), middle=pl.col("middle").sum(),
                 days=pl.col("date").n_unique(), last=pl.col("date").max())
            .filter(pl.col("middle") > 0).join(typical, on="city")
            .filter(good | ~good.any().over("city"))
            .select("city", "location", value=pl.col("own") / pl.col("middle") * pl.col("typical"))
            .sort("value", "city", "location", descending=[True, False, False]))


def build(registry: pd.DataFrame, raw_dir, out_dir, hourly_dir, log=None) -> dict:
    raw_dir, out_dir, hourly_dir = Path(raw_dir), Path(out_dir), Path(hourly_dir)
    hourly_dir.mkdir(parents=True, exist_ok=True)
    registry = registry[~registry["provider"].isin(BROKEN_PROVIDERS)]
    ids_of = registry[["location_id", "provider"]].drop_duplicates("location_id", keep="last")
    providers = pl.DataFrame({"location_id": ids_of["location_id"].to_numpy(),
                              "provider": ids_of["provider"].astype(object).where(
                                  ids_of["provider"].notna(), None).tolist()},
                             schema_overrides={"provider": pl.String})
    jumps, days, counts = [], [], {f: 0 for f in FLAGS}
    counts["hours"] = 0
    for city, group in registry.groupby("city"):
        frames = []
        for station, ids in group.groupby("station_id")["location_id"]:
            files = [f for i in ids for f in sorted((raw_dir / str(i)).glob("*.parquet"))]
            if not files:
                continue
            raw = _read(files).join(providers, on="location_id", how="left",
                                    maintain_order="left")
            clean = _clean_readings(raw)
            jumps.append(_jumps(clean.filter(pl.col("value") >= 0)))
            frames.append(_to_hourly(clean, int(station), city))
        if not frames:
            continue
        flagged = _flag(pl.concat(frames))
        flagged.write_parquet(hourly_dir / f"{city}.parquet")
        for name in FLAGS:
            counts[name] += int(flagged[name].sum())
        counts["hours"] += flagged.height
        days.append(_station_daily(flagged))
        if log:
            log(f"{city}: {len(frames)} stations, {flagged.height:,} station-hours")

    jumps = pl.concat(jumps).unique().sort("parameter", "sensor", "month")
    together = jumps.group_by("parameter", "month").agg(n=pl.col("sensor").n_unique())
    changed = together.filter(pl.col("n") >= JUMP_SENSORS).sort("parameter", "month")
    if changed.height:
        raise FeedChanged("; ".join(f"{p} changed scale on {n} sensors in {m}"
                                    for p, m, n in changed.iter_rows()))

    info = registry.drop_duplicates("station_id")
    reference = registry.groupby("station_id")["is_reference"].any()
    info = pl.DataFrame({"station_id": info["station_id"].to_numpy(),
                         "location": info["name"].tolist(),
                         "is_reference": reference.loc[info["station_id"]].to_numpy(bool)})
    stations = pl.concat(days).join(info, on="station_id", how="left", maintain_order="left")
    references = stations.filter(pl.col("is_reference"))
    city = _city_daily(references)
    league = _station_league(references, stations["date"].max())

    out_dir.mkdir(parents=True, exist_ok=True)
    city.write_parquet(out_dir / "daily_city.parquet")
    stations.write_parquet(out_dir / "daily_station.parquet")
    league.write_parquet(out_dir / "station_league.parquet")
    report = {"flags": counts, "station_days": stations.height, "city_days": city.height,
              "sensor_jumps": jumps.to_dicts()}
    (hourly_dir / "build_report.json").write_text(json.dumps(report, default=int, indent=1))
    return report


ORDER = {"daily_city": ["city", "parameter", "date"],
         "daily_station": ["station_id", "city", "parameter", "date"],
         "station_league": ["city", "location"]}


def differences(a, b, table: str, tolerance: float = 1e-9) -> list[str]:
    """Columns of one output table that differ between two builds."""
    x, y = (pd.read_parquet(Path(d) / f"{table}.parquet") for d in (a, b))
    if len(x) != len(y) or list(x.columns) != list(y.columns):
        return [f"shape {x.shape} {list(x.columns)} != {y.shape} {list(y.columns)}"]
    x, y = (t.sort_values(ORDER[table]).reset_index(drop=True) for t in (x, y))
    bad = []
    for column in x.columns:
        left, right = x[column], y[column]
        if pd.api.types.is_float_dtype(left):
            same = np.isclose(left.astype(float), right.astype(float), rtol=tolerance,
                              atol=tolerance, equal_nan=True)
        elif pd.api.types.is_datetime64_any_dtype(left):
            same = (left.to_numpy("datetime64[s]") == right.to_numpy("datetime64[s]"))
        else:
            same = (left.astype(str).to_numpy() == right.astype(str).to_numpy())
        if not same.all():
            bad.append(f"{column}: {int((~same).sum())} rows")
    return bad
