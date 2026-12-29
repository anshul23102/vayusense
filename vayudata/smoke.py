"""Does the app work with the data that is about to be published?

    python -m vayudata.smoke

Opens every city on every route with the new files and no live feed. The test suite is not
used for this: some tests expect particular days and rankings, which change with the data,
and a good refresh must not be thrown away because a ranking moved."""
from __future__ import annotations

import json
import sys

CITY_ROUTES = ["/api/snapshot?city={c}", "/api/aqi?city={c}", "/api/outlook?city={c}&days=3",
               "/api/forecast?city={c}&parameter=pm25&days=3", "/api/trend?city={c}&parameter=pm25",
               "/api/stations?city={c}", "/api/trust?city={c}&parameter=pm25", "/api/analysis?city={c}",
               "/api/yoy?city={c}", "/api/calendar?city={c}", "/api/alerts?city={c}", "/api/track_record?city={c}",
               "/api/forecast_bench?city={c}&parameter=pm25", "/api/weather/forecast?city={c}"]
ROUTES = ["/healthz", "/", "/dashboard", "/api/cities", "/api/alerts", "/api/yoy_ranking", "/api/benchmark",
          "/api/track_record", "/api/health_guidance"]
MUST_ANSWER = ("/api/snapshot", "/api/calendar", "/api/analysis", "/api/alerts", "/api/track_record")
MOST = 0.75        # of the cities must have an answer on the others: a few have one sparse station


def problems(client, fresh: bool = True) -> list[str]:
    """`fresh` is false when the data is too old for its forecasts to reach past today."""
    found = [f"{path} gave {code}" for path in ROUTES if (code := client.get(path).status_code) != 200]
    cities = client.get("/api/cities").json()
    names = cities if isinstance(cities, list) else cities.get("cities", [])
    if len(names) < 30:
        found.append(f"only {len(names)} cities")
    for name in names:
        slug = name.lower().replace(" ", "-")
        if (code := client.get(f"/city/{slug}").status_code) != 200:
            found.append(f"/city/{slug} gave {code}")
    for route in CITY_ROUTES:
        codes = {name: client.get(route.format(c=name)).status_code for name in names}
        broken = [n for n, code in codes.items() if code >= 500]
        missing = [n for n, code in codes.items() if code != 200]
        path = route.split("?")[0]
        if broken:
            found.append(f"{path} broke for {', '.join(broken)}")
        elif path in MUST_ANSWER and missing:
            found.append(f"{path} has nothing for {', '.join(missing)}")
        elif len(missing) > (1 - MOST) * len(names) and (fresh or path not in ("/api/outlook", "/api/forecast")):
            found.append(f"{path} has nothing for {len(missing)} of {len(names)} cities")
    if not any(client.get(f"/api/analysis?city={n}").json().get("trends") for n in names):
        found.append("no city has a comparison between two years")
    return found


def main() -> None:
    from fastapi.testclient import TestClient

    from agents import tools
    from app import cpcb_feed, live, main as app

    cpcb_feed.get_city = lambda *a, **k: None
    live.get_live_city = lambda *a, **k: None
    client = TestClient(app.app, raise_server_exceptions=False)
    newest = json.loads(tools.get_archive_snapshot("Delhi"))
    found = problems(client, fresh=newest.get("data_age_days", 99) <= 5)
    for problem in found:
        print(problem)
    if found:
        sys.exit(f"{len(found)} problems: not fit to publish")
    print("every city works with this data")


if __name__ == "__main__":
    main()
