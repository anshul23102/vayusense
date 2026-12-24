"""Which monitoring locations belong to which city, and which ids are the same station.

`python -m vayudata.stations` writes data/stations.csv.
"""
from __future__ import annotations

import math
import os
import time
from pathlib import Path

import pandas as pd
import requests
from dotenv import load_dotenv

from vayudata.cities import CITY_QUERIES
from vayudata.units import GOVERNMENT_FEEDS

API = "https://api.openaq.org/v3/locations"
PAGE_SIZE = 1000
REGISTRY = Path("data/stations.csv")


def _metres(lat1, lon1, lat2, lon2) -> float:
    a, b, c, d = map(math.radians, (lat1, lon1, lat2, lon2))
    h = math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(h))


def _api_get(params: dict) -> dict:
    load_dotenv()
    headers = {"X-API-Key": os.environ.get("OPENAQ_API_KEY", "")}
    for attempt in range(6):
        r = requests.get(API, params=params, headers=headers, timeout=90)
        if r.status_code != 429:
            r.raise_for_status()
            return r.json()
        time.sleep(15 * (attempt + 1))
    raise RuntimeError("OpenAQ kept rate limiting the station search")


def discover(cities: dict, get=_api_get) -> pd.DataFrame:
    """Every location around every city. One found from two cities goes to the nearer."""
    best: dict[int, dict] = {}
    for city, query in cities.items():
        lat0, lon0 = map(float, query["coordinates"].split(","))
        page = 1
        while True:
            results = get({"coordinates": query["coordinates"], "radius": query["radius"],
                           "limit": PAGE_SIZE, "page": page}).get("results", [])
            for x in results:
                lat, lon = x["coordinates"]["latitude"], x["coordinates"]["longitude"]
                provider = x["provider"]["name"]
                row = {"location_id": x["id"], "city": city, "name": x["name"], "provider": provider,
                       "is_reference": bool(x.get("isMonitor")) or provider in GOVERNMENT_FEEDS,
                       "lat": lat, "lon": lon, "_distance": _metres(lat0, lon0, lat, lon)}
                if x["id"] not in best or row["_distance"] < best[x["id"]]["_distance"]:
                    best[x["id"]] = row
            if len(results) < PAGE_SIZE:
                break
            page += 1
    out = pd.DataFrame(best.values()).drop(columns="_distance")
    return out.sort_values("location_id").reset_index(drop=True)


def join_nearby(locations: pd.DataFrame, metres: float = 200) -> pd.DataFrame:
    """Adds `station_id`: ids in one city within `metres` share the lowest of them."""
    parent = {i: i for i in locations.location_id}

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for _, group in locations.groupby("city"):
        rows = list(group[["location_id", "lat", "lon"]].itertuples(index=False, name=None))
        for n, (i, lat, lon) in enumerate(rows):
            for j, lat2, lon2 in rows[n + 1:]:
                if _metres(lat, lon, lat2, lon2) <= metres:
                    a, b = root(i), root(j)
                    parent[max(a, b)] = min(a, b)
    return locations.assign(station_id=[root(i) for i in locations.location_id])


def main():
    out = join_nearby(discover(CITY_QUERIES))
    REGISTRY.parent.mkdir(exist_ok=True)
    out.to_csv(REGISTRY, index=False)
    ref = out[out.is_reference]
    print(f"{len(out)} locations, {out.station_id.nunique()} stations, "
          f"{ref.station_id.nunique()} of them reference, in {out.city.nunique()} cities")
    counts = ref.groupby("city").station_id.nunique().sort_values()
    print("reference stations per city:", counts.to_dict())


if __name__ == "__main__":
    main()
