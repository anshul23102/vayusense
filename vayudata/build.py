"""Rebuild every processed table from the raw store.

    python -m vayudata.build                 download what is new, then rebuild
    python -m vayudata.build --no-fetch      rebuild from what is on disk
    python -m vayudata.build --out DIR       write the tables somewhere else

A change in what the feed publishes stops the build before anything is written.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from vayudata.aggregate import add_trend, city_daily, station_daily
from vayudata.fetch import RAW, fetch_months
from vayudata.quality import FLAGS, flag, to_hourly
from vayudata.stations import REGISTRY
from vayudata.units import broken_co_scale, normalise, relabel_milligram_co

OUT = Path("data/processed")
HOURLY = Path("data/hourly")
JUMP = 20          # a monthly median moving more than this many times is a jump
JUMP_SENSORS = 10  # this many sensors jumping together means the feed changed
# PM2.5 of 0.04 and CO of 0.0007 in the units it declares: about 1000 times too small
BROKEN_PROVIDERS = {"Clean Air Catalyst"}


LEAGUE_DAYS = 60          # days with a reading in the past year
LEAGUE_SILENT = 30        # days without one before a station is left out


class FeedChanged(RuntimeError):
    """Many sensors changed scale at once: a unit or format change, not faults."""


def _jumps(raw: pd.DataFrame) -> pd.DataFrame:
    """Months in which a sensor's median moved more than JUMP times."""
    month = raw["datetime"].str[:7]
    medians = (raw[raw["value"] > 0].groupby(["parameter", "sensors_id", month])["value"]
               .agg(["median", "size"]).reset_index())
    medians.columns = ["parameter", "sensor", "month", "median", "readings"]
    medians = medians[medians["readings"] >= 20]
    before = medians.groupby(["parameter", "sensor"])["median"].shift()
    ratio = medians["median"] / before
    return medians[(ratio > JUMP) | (ratio < 1 / JUMP)][["parameter", "sensor", "month"]]


def station_league(stations: pd.DataFrame) -> pd.DataFrame:
    """PM2.5 per station over the past year, comparable within a city. A plain average ranks a
    station that reported only in winter as the worst, so its days are measured against the
    city's middle station on the same days, then put back on the scale of the city's year. Stations with
    a short record or silent for a month are left out, unless the city has no others."""
    end = stations["date"].max()
    r = stations[(stations["parameter"] == "pm25") & stations["is_reference"]
                 & (stations["date"] > end - pd.Timedelta("365D"))]
    middle = r.groupby(["city", "date"])["mean"].median().rename("middle").reset_index()
    r = r.merge(middle, on=["city", "date"])
    g = r.groupby(["city", "location"]).agg(
        own=("mean", "sum"), middle=("middle", "sum"), days=("date", "nunique"), last=("date", "max")).reset_index()
    g = g[g["middle"] > 0]
    g["value"] = g["own"] / g["middle"] * g["city"].map(middle.groupby("city")["middle"].mean())
    good = (g["days"] >= LEAGUE_DAYS) & (g["last"] > end - pd.Timedelta(days=LEAGUE_SILENT))
    g = g[good | ~g["city"].isin(g.loc[good, "city"])]
    return g.sort_values(["value", "city", "location"], ascending=[False, True, True])[["city", "location", "value"]]


def build(registry: pd.DataFrame, raw_dir=RAW, out_dir=OUT, hourly_dir=HOURLY, log=None) -> dict:
    raw_dir, out_dir, hourly_dir = Path(raw_dir), Path(out_dir), Path(hourly_dir)
    hourly_dir.mkdir(parents=True, exist_ok=True)
    registry = registry[~registry["provider"].isin(BROKEN_PROVIDERS)]
    provider = dict(zip(registry["location_id"], registry["provider"]))
    jumps, days, counts = [], [], {f: 0 for f in FLAGS}
    counts["hours"] = 0

    for city, group in registry.groupby("city"):
        frames = []
        for station, ids in group.groupby("station_id")["location_id"]:
            files = [f for i in ids for f in sorted((raw_dir / str(i)).glob("*.parquet"))]
            if not files:
                continue
            raw = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
            raw["provider"] = raw["location_id"].map(provider)
            raw = relabel_milligram_co(raw)
            clean = normalise(raw.dropna(subset=["value"]))
            jumps.append(_jumps(clean[(clean["value"] >= 0) & ~broken_co_scale(clean)]))
            frames.append(to_hourly(raw, station_id=station, city=city))
        if not frames:
            continue
        flagged = flag(pd.concat(frames, ignore_index=True))
        flagged.to_parquet(hourly_dir / f"{city}.parquet", index=False)
        for name in FLAGS:
            counts[name] += int(flagged[name].sum())
        counts["hours"] += len(flagged)
        days.append(station_daily(flagged))
        if log:
            log(f"{city}: {len(frames)} stations, {len(flagged):,} station-hours, "
                f"{(~flagged['valid']).mean():.1%} left out")

    jumps = pd.concat(jumps, ignore_index=True).drop_duplicates()
    together = jumps.groupby(["parameter", "month"])["sensor"].nunique()
    changed = together[together >= JUMP_SENSORS]
    if len(changed):
        raise FeedChanged("; ".join(f"{p} changed scale on {n} sensors in {m}"
                                    for (p, m), n in changed.items()))

    stations = pd.concat(days, ignore_index=True)
    info = registry.drop_duplicates("station_id").set_index("station_id")
    reference = registry.groupby("station_id")["is_reference"].any()
    stations["location"] = stations["station_id"].map(info["name"])
    stations["is_reference"] = stations["station_id"].map(reference)

    city = add_trend(city_daily(stations[stations["is_reference"]]))
    league = station_league(stations)

    out_dir.mkdir(parents=True, exist_ok=True)
    city.to_parquet(out_dir / "daily_city.parquet", index=False)
    stations.to_parquet(out_dir / "daily_station.parquet", index=False)
    league.to_parquet(out_dir / "station_league.parquet", index=False)
    report = {"flags": counts, "station_days": len(stations), "city_days": len(city),
              "sensor_jumps": jumps.to_dict("records")}
    (hourly_dir / "build_report.json").write_text(json.dumps(report, default=int, indent=1))
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    registry = pd.read_csv(REGISTRY)
    if not args.no_fetch:
        fetch_months(registry["location_id"].tolist(), log=lambda m: print(m, flush=True))
    report = build(registry, out_dir=args.out, log=lambda m: print(m, flush=True))
    print(json.dumps({k: v for k, v in report.items() if k != "sensor_jumps"}, indent=1))
    print("sensor jumps:", len(report["sensor_jumps"]))


if __name__ == "__main__":
    main()
