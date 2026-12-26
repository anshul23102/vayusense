"""Download station files from the public OpenAQ archive into data/raw, once.

Layout: data/raw/<location_id>/<YYYY-MM>.parquet, with the list of source files beside it.
A month is downloaded again only when the archive lists different files, and a month with a
failed file has no list, so the next run retries it. Values are stored exactly as published;
units and quality are dealt with later, so a rule change never needs a new download.

`python -m vayudata.fetch` downloads every location in data/stations.csv since 2018.
"""
from __future__ import annotations

import concurrent.futures as cf
import gzip
import io
import json
import re
import shutil
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
import requests

from vayudata.stations import REGISTRY

S3 = "https://openaq-data-archive.s3.amazonaws.com"
NS = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
RAW = Path("data/raw")
PARAMS = {"pm25", "pm10", "no2", "o3", "so2", "co"}
COLUMNS = ["location_id", "sensors_id", "datetime", "parameter", "units", "value"]
_MONTH = re.compile(r"year=(\d{4})/month=(\d{2})/")
_local = threading.local()


@dataclass
class Report:
    files: int = 0
    rows: int = 0
    failed: list = field(default_factory=list)


def _list_keys(prefix: str) -> list[str]:
    """Every object key under `prefix` in the public bucket."""
    keys, token = [], None
    while True:
        params = {"list-type": "2", "prefix": prefix, "max-keys": "1000"}
        if token:
            params["continuation-token"] = token
        for attempt in range(7):
            try:
                r = requests.get(S3, params=params, timeout=30)
                r.raise_for_status()
                break
            except requests.RequestException:
                if attempt == 6:
                    raise
                time.sleep(0.5 * 2 ** attempt)
        root = ET.fromstring(r.text)
        keys += [c.find("s3:Key", NS).text for c in root.findall("s3:Contents", NS)]
        more = root.find("s3:NextContinuationToken", NS)
        if more is None:
            return keys
        token = more.text


def _read_file(key: str) -> pd.DataFrame:
    if not hasattr(_local, "session"):
        _local.session = requests.Session()
    for attempt in range(7):
        try:
            r = _local.session.get(f"{S3}/{key}", timeout=60)
            r.raise_for_status()
            return pd.read_csv(io.BytesIO(gzip.decompress(r.content)))
        except (requests.RequestException, OSError):
            if attempt == 6:
                raise
            time.sleep(0.5 * 2 ** attempt)


def fetch_months(location_ids, start="2018-01", raw_dir=RAW, list_keys=_list_keys,
                 read_file=_read_file, workers=96, min_free_gb=3, log=None) -> Report:
    raw_dir = Path(raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    report = Report()

    def read(key):
        try:
            df = read_file(key)
            return key, df.loc[df["parameter"].isin(PARAMS), COLUMNS]
        except Exception:
            return key, None

    with cf.ThreadPoolExecutor(workers) as pool:
        for n, location in enumerate(location_ids, 1):
            months: dict[str, list[str]] = {}
            try:
                keys = list_keys(f"records/csv.gz/locationid={location}/")
            except Exception:
                report.failed.append(f"listing locationid={location}")
                continue
            for key in keys:
                found = _MONTH.search(key)
                if found and f"{found[1]}-{found[2]}" >= start:
                    months.setdefault(f"{found[1]}-{found[2]}", []).append(key)
            pending = {}
            for month, wanted in sorted(months.items()):
                target = raw_dir / str(location) / f"{month}.parquet"
                wanted = sorted(wanted)
                listing = target.with_suffix(".json")
                if not (target.exists() and listing.exists()
                        and json.loads(listing.read_text()) == wanted):
                    pending[month] = wanted
            if pending and shutil.disk_usage(raw_dir).free < min_free_gb * 1e9:
                raise RuntimeError(f"less than {min_free_gb} GB of disk left; download stopped")
            # all of a station's files at once, so every worker stays busy
            results = dict(pool.map(read, [k for wanted in pending.values() for k in wanted]))
            for month, wanted in pending.items():
                frames = [results[k] for k in wanted if results[k] is not None]
                failed = [k for k in wanted if results[k] is None]
                report.failed += failed
                report.files += len(frames)
                if not frames:
                    continue
                stored = pd.concat(frames, ignore_index=True)
                stored["value"] = pd.to_numeric(stored["value"], errors="coerce")
                report.rows += len(stored)
                target = raw_dir / str(location) / f"{month}.parquet"
                listing = target.with_suffix(".json")
                target.parent.mkdir(exist_ok=True)
                listing.unlink(missing_ok=True)
                stored.to_parquet(target.with_suffix(".tmp"), index=False)
                target.with_suffix(".tmp").replace(target)
                if not failed:
                    listing.write_text(json.dumps(wanted))
            if log:
                log(f"{n}/{len(location_ids)} locations, {report.files} files, "
                    f"{report.rows} rows, {len(report.failed)} failed")
    return report


def main():
    ids = pd.read_csv(REGISTRY).location_id.tolist()
    report = fetch_months(ids, log=lambda m: print(m, flush=True))
    Path(RAW, "failed.txt").write_text("\n".join(report.failed))
    print(f"DONE files={report.files} rows={report.rows} failed={len(report.failed)}")


if __name__ == "__main__":
    main()
