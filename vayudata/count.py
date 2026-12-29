"""Count the raw readings behind the archive, for the figure the site and the README give.

    python -m vayudata.count        needs the raw store that `python -m vayudata.build` downloads

One reading is one value from one sensor at one time. The nightly refresh does not count again:
the archive only grows, so the figure stays true as a minimum and carries the day it reaches.
"""
from __future__ import annotations

import json
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.parquet as pq

from vayudata.fetch import RAW

OUT = Path("benchmark/archive_size.json")


def count(raw_dir=RAW) -> dict:
    readings, last = 0, ""
    for f in sorted(Path(raw_dir).rglob("*.parquet")):
        t = pq.read_table(f, columns=["value", "datetime"])
        readings += t.num_rows - t["value"].null_count
        last = max(last, pc.max(t["datetime"]).as_py() or "")
    return {"raw_readings": readings, "counted_through": last[:10]}


if __name__ == "__main__":
    size = count()
    OUT.write_text(json.dumps(size, indent=1) + "\n")
    print(size)
