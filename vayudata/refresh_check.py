"""Should a rebuilt daily table replace the old one?

    python -m vayudata.refresh_check OLD NEW      prints refresh=true or refresh=false

A rebuild that lost a city or more than 1% of its rows is an error, not a refresh:
a download that half failed must never replace good data."""
from __future__ import annotations

import sys

import pandas as pd


def check(old_path, new_path) -> bool:
    old, new = (pd.read_parquet(p, columns=["city", "date"]) for p in (old_path, new_path))
    missing = set(old["city"]) - set(new["city"])
    if missing:
        raise ValueError(f"cities missing after the rebuild: {', '.join(sorted(missing))}")
    if len(new) < 0.99 * len(old):
        raise ValueError(f"rows fell from {len(old):,} to {len(new):,}")
    return bool(pd.to_datetime(new["date"]).max() > pd.to_datetime(old["date"]).max())


if __name__ == "__main__":
    print(f"refresh={str(check(*sys.argv[1:3])).lower()}")
