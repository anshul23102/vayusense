"""The newest data lives outside main's history, so publishing daily does not grow the repository.

The refresh pushes the files below as a single commit on the `data` branch, replacing the
previous one, and pins that commit with each file's checksum in data/published.json on main.
Building the image downloads exactly the pinned files. The copy in main is a snapshot for
tests and local work.

    python -m vayudata.published fetch          replace the local files with the pinned ones
    python -m vayudata.published check          are the local files complete enough to publish?
    python -m vayudata.published pin COMMIT     pin the local files as that commit's
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
PIN = "data/published.json"
RAW = "https://raw.githubusercontent.com/anshul23102/vayusense"
FILES = ["data/processed/daily_city.parquet", "data/processed/station_league.parquet",
         "data/processed/forecasts.parquet", "data/processed/weather_days.parquet",
         "benchmark/forecast_bench.json", "benchmark/analysis.json",
         "benchmark/forecast_drivers.json", "data/processed/forecast_ledger.parquet",
         "data/processed/weather_hours.parquet"]
HORIZON = 13             # days the blend must reach past the archive (vayucast/panel.py)
MIN_SERIES, MIN_BLENDED = 190, 0.6


TRIES = 7                # with doubling pauses, about two minutes in all


def _download(url: str, get=requests.get, sleep=time.sleep) -> bytes:
    """One busy moment at GitHub must not cost a night's refresh or a deploy."""
    for attempt in range(TRIES):
        try:
            r = get(url, timeout=120)
            r.raise_for_status()
            return r.content
        except requests.RequestException as e:
            code = getattr(e.response, "status_code", None)
            if attempt == TRIES - 1 or (code and code < 500 and code != 429):
                raise
            sleep(2 * 2 ** attempt)


def _sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def pin(commit: str, root: Path = ROOT) -> None:
    files = {name: _sha((root / name).read_bytes()) for name in FILES}
    (root / PIN).write_text(json.dumps({"commit": commit, "files": files}, indent=1) + "\n")


def fetch(root: Path = ROOT, get=_download) -> str | None:
    """Nothing is written unless every file arrived and matches its checksum."""
    if not (root / PIN).exists():
        return None
    pinned = json.loads((root / PIN).read_text())
    contents = {}
    for name, sha in pinned["files"].items():
        if name not in FILES:
            raise ValueError(f"{name} is not a data file")
        contents[name] = get(f"{RAW}/{pinned['commit']}/{name}")
        if _sha(contents[name]) != sha:
            raise ValueError(f"{name} does not match its checksum")
    for name, content in contents.items():
        (root / name).write_bytes(content)
    return pinned["commit"]


def tables(root: Path = ROOT) -> tuple:
    return (pd.read_parquet(root / FILES[0], columns=["city", "date"]), pd.read_parquet(root / FILES[2]),
            json.loads((root / FILES[4]).read_text()))


def check(daily: pd.DataFrame, forecasts: pd.DataFrame, bench: dict) -> None:
    """Raises when the forecasts are not fit to go live without anyone looking at them."""
    series = bench["series"]
    blended = sum("blend" in s["mae"] for s in series)
    needed = pd.to_datetime(daily["date"]).max() + pd.Timedelta(days=HORIZON)
    rows = forecasts[["value", "low", "high"]]
    problems = [message for bad, message in [
        (len(series) < MIN_SERIES, f"only {len(series)} series were scored"),
        (blended < MIN_BLENDED * len(series), f"the blend covers only {blended} series"),
        (pd.to_datetime(forecasts["date"]).max() < needed, f"forecasts stop before {needed.date()}"),
        (bool(rows.isna().any().any()) or bool((rows < 0).any().any()), "missing or negative forecasts"),
    ] if bad]
    if problems:
        raise ValueError("; ".join(problems))


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "fetch":
        print(f"data: {fetch() or 'no pin, using the copy in the repository'}")
    elif action == "check":
        check(*tables())
        print("fit to publish")
    elif action == "pin":
        pin(sys.argv[2])
    else:
        raise SystemExit(__doc__)
