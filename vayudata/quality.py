"""Station-hourly values and the flags that say how far each can be trusted.

Readings are flagged, never deleted. `valid` is what goes into averages: it is false for
impossible, stuck, spike and all_zero. The other flags are warnings.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from vayudata import limits
from vayudata.timeutil import ist_hour_and_day
from vayudata.units import broken_co_scale, normalise

KEYS = ["station_id", "city", "parameter"]
EXCLUDING = ["impossible", "stuck", "spike", "all_zero"]
FLAGS = EXCLUDING + ["pm_order", "at_limit", "neighbour"]


def _possible(parameter: pd.Series, value: pd.Series) -> pd.Series:
    return (value >= 0) & (value <= parameter.map(limits.IMPOSSIBLE_ABOVE).astype(float))


def to_hourly(raw: pd.DataFrame, station_id: int, city: str) -> pd.DataFrame:
    """Raw readings of one station (all its ids) to hourly means in canonical units.

    Impossible readings are left out of an hour's mean; an hour with nothing else keeps their
    mean and is marked `bad_scale` or left for `flag` to catch.
    """
    d = normalise(raw.dropna(subset=["value"]))
    d["hour"], _ = ist_hour_and_day(d["datetime"])
    d = d.dropna(subset=["hour"]).drop_duplicates(["parameter", "hour", "datetime", "value"])
    broken = broken_co_scale(d) if "sensors_id" in d.columns else False
    d["good"] = d["value"].where(_possible(d["parameter"], d["value"]) & ~broken)
    hourly = d.groupby(["parameter", "hour"], as_index=False, observed=True).agg(
        good=("good", "mean"), any=("value", "mean"))
    hourly["value"] = hourly["good"].fillna(hourly["any"])
    hourly["station_id"], hourly["city"] = station_id, city
    # an hour made only of readings from a broken month
    month_broken = d.assign(broken=broken).groupby(["parameter", "hour"], observed=True)["broken"].all()
    hourly["bad_scale"] = month_broken.reindex(
        pd.MultiIndex.from_frame(hourly[["parameter", "hour"]])).to_numpy()
    return hourly[["station_id", "city", "parameter", "hour", "value", "bad_scale"]]


def _neighbours(out: pd.DataFrame) -> np.ndarray:
    flagged = np.zeros(len(out), bool)
    usable = out["value"].where(~out["impossible"])
    for (_, parameter), group in out.groupby(["city", "parameter"], sort=False):
        if group["station_id"].nunique() <= limits.NEIGHBOUR_MIN:
            continue
        wide = usable.loc[group.index].to_frame().assign(
            hour=group["hour"], station=group["station_id"]
        ).pivot(index="hour", columns="station", values="value")
        values = wide.to_numpy()
        floor = limits.NEIGHBOUR_FLOOR[parameter]
        odd = np.zeros(values.shape, bool)
        for j in range(values.shape[1]):
            rows = np.flatnonzero(~np.isnan(values[:, j]))
            others = np.delete(values[rows], j, axis=1)
            enough = (~np.isnan(others)).sum(axis=1) >= limits.NEIGHBOUR_MIN
            rows, others = rows[enough], others[enough]
            if not len(rows):
                continue
            low, mid, high = np.nanpercentile(others, [25, 50, 75], axis=1)
            agree = (high - low) <= 0.3 * mid + floor / 4
            gap = np.abs(values[rows, j] - mid)
            odd[rows, j] = agree & (gap > np.maximum(floor, 2 * mid))
        rows = wide.index.get_indexer(group["hour"])
        cols = wide.columns.get_indexer(group["station_id"])
        flagged[group.index] = odd[rows, cols]
    return flagged


def flag(hourly: pd.DataFrame) -> pd.DataFrame:
    """Adds one boolean column per rule, and `valid`. One city at a time or many."""
    out = hourly.sort_values(KEYS + ["hour"]).reset_index(drop=True)
    value, parameter = out["value"], out["parameter"].astype(str)
    out["impossible"] = ~_possible(parameter, value)
    if "bad_scale" in out.columns:
        out["impossible"] |= out["bad_scale"].fillna(False).astype(bool)

    hour = out["hour"]
    same_series = (out[KEYS].eq(out[KEYS].shift())).all(axis=1)
    follows = same_series & (hour.diff() == pd.Timedelta("1h"))

    run = (~(follows & value.eq(value.shift()))).cumsum()
    out["stuck"] = run.map(run.value_counts()) >= limits.STUCK_HOURS

    step = value.diff().where(follows)
    usual = step.abs().groupby([out[k] for k in KEYS], sort=False).transform("median")
    jump = np.maximum(parameter.map(limits.SPIKE_FLOOR).astype(float),
                      limits.SPIKE_TIMES * usual.fillna(0))
    # `back` is the value minus the next hour's, so a spike has both with the same sign
    back = (value - value.shift(-1)).where(follows.shift(-1, fill_value=False))
    out["spike"] = (step.abs() > jump) & (back.abs() > jump) & (np.sign(step) == np.sign(back))

    by_hour = [out["station_id"], hour]
    counts = out.groupby(by_hour, sort=False)["value"].transform("size")
    zeros = value.eq(0).groupby(by_hour, sort=False).transform("sum")
    out["all_zero"] = (counts >= 2) & (zeros == counts)

    pm = out[parameter.isin(["pm25", "pm10"])]
    wide = pm.assign(parameter=pm["parameter"].astype(str)).pivot_table(
        index=["station_id", "hour"], columns="parameter", values="value")
    out["pm_order"] = False
    if {"pm25", "pm10"} <= set(wide.columns):
        bad = wide.index[wide["pm25"] > 1.2 * wide["pm10"] + 10]
        keys = pd.MultiIndex.from_arrays([out["station_id"], hour])
        out["pm_order"] = keys.isin(bad) & parameter.isin(["pm25", "pm10"])

    out["at_limit"] = value >= parameter.map(limits.AT_LIMIT).astype(float)
    out["neighbour"] = _neighbours(out)
    out["valid"] = ~out[EXCLUDING].any(axis=1)
    return out
