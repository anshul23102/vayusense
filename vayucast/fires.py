"""Satellite fire detections near each city, from NASA FIRMS (MODIS, yearly India files).

Those files need no account and run from 2018 to 2025. There is none for the current year.

    python -m vayucast.fires          fetch the yearly files that are missing
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import requests

from vayudata.cities import CITY_QUERIES

STORE = Path("data/external/fires")
URL = "https://firms.modaps.eosdis.nasa.gov/data/country/modis/{year}/modis_{year}_India.csv"
YEARS = range(2018, 2026)
RADIUS_KM = 300
MIN_CONFIDENCE = 30


def centres() -> dict:
    return {c: tuple(float(x) for x in q["coordinates"].split(","))
            for c, q in CITY_QUERIES.items()}


def city_features(fires: pd.DataFrame, cities: dict) -> pd.DataFrame:
    """One row per city and day that had a fire within RADIUS_KM."""
    f = fires[(fires["confidence"] >= MIN_CONFIDENCE) & (fires["type"] == 0)]
    frames = []
    for city, (lat, lon) in cities.items():
        north = (f["latitude"] - lat) * 111.0
        east = (f["longitude"] - lon) * 111.0 * np.cos(np.radians(lat))
        near = np.hypot(north, east) <= RADIUS_KM
        if not near.any():
            continue
        g = pd.DataFrame({
            "date": pd.to_datetime(f.loc[near, "acq_date"]), "frp": f.loc[near, "frp"],
            # the quarter of the compass the fire lies in, seen from the city
            "frp_west": f.loc[near, "frp"].where(-east[near] > north[near].abs(), 0.0),
            "frp_north": f.loc[near, "frp"].where(north[near] >= east[near].abs(), 0.0)})
        d = g.groupby("date").agg(fires=("frp", "size"), fire_frp=("frp", "sum"),
                                  fire_frp_west=("frp_west", "sum"),
                                  fire_frp_north=("frp_north", "sum")).reset_index()
        frames.append(d.assign(city=city))
    columns = ["date", "fires", "fire_frp", "fire_frp_west", "fire_frp_north", "city"]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=columns)


def fetch(store: Path = STORE, log=print) -> None:
    store.mkdir(parents=True, exist_ok=True)
    for year in YEARS:
        path = store / f"modis_{year}_India.csv"
        if path.exists():
            continue
        r = requests.get(URL.format(year=year), timeout=300)
        r.raise_for_status()
        path.write_bytes(r.content)
        log(f"{year}: {len(r.content) / 1e6:.1f} MB")


def load(store: Path = STORE) -> pd.DataFrame:
    columns = ["latitude", "longitude", "acq_date", "frp", "confidence", "type"]
    return pd.concat([pd.read_csv(p, usecols=columns) for p in sorted(store.glob("modis_*.csv"))],
                     ignore_index=True)


if __name__ == "__main__":
    fetch(log=lambda m: print(m, flush=True))
