"""Time the pandas data build against the Polars one on the raw store, and check they agree.

    python -m benchmark.cpu_benchmark [--work DIR] [--polars-runs 3] [--pandas-runs 1]

Each run is a separate process, reading the same files. Nothing under data/ is written.
"""
from __future__ import annotations

import argparse
import json
import platform
import resource
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TABLES = ["daily_city", "daily_station", "station_league"]


def one_run(engine: str, out: Path) -> None:
    import pandas as pd

    from vayudata.fetch import RAW
    from vayudata.stations import REGISTRY

    if engine == "pandas":
        from vayudata.build import build
    else:
        from benchmark.cpu_pipeline import build
    start = time.perf_counter()
    build(pd.read_csv(REGISTRY), RAW, out / "tables", out / "hourly")
    seconds = time.perf_counter() - start
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_bytes = peak if platform.system() == "Darwin" else peak * 1024
    (out / "time.json").write_text(json.dumps({"seconds": seconds, "peak_gb": peak_bytes / 1e9}))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", type=Path, default=None)
    ap.add_argument("--polars-runs", type=int, default=3)
    ap.add_argument("--pandas-runs", type=int, default=1)
    ap.add_argument("--one", choices=["pandas", "polars"])
    args = ap.parse_args()
    work = args.work or Path(tempfile.mkdtemp(prefix="cpu_benchmark_"))
    if args.one:
        return one_run(args.one, work)

    results = {}
    for engine, runs in (("polars", args.polars_runs), ("pandas", args.pandas_runs)):
        results[engine] = []
        for i in range(runs):
            out = work / f"{engine}{i}"
            out.mkdir(parents=True, exist_ok=True)
            subprocess.run([sys.executable, "-m", "benchmark.cpu_benchmark", "--one", engine,
                            "--work", str(out)], cwd=ROOT, check=True)
            results[engine].append(json.loads((out / "time.json").read_text()))
            print(f"{engine} run {i + 1}: {results[engine][-1]}", flush=True)

    from benchmark.cpu_pipeline import differences

    report = {"runs": results, "machine": platform.platform(), "differences": {
        t: differences(work / "pandas0" / "tables", work / "polars0" / "tables", t)
        for t in TABLES}}
    builds = [json.loads((work / f"{e}0" / "hourly" / "build_report.json").read_text())
              for e in ("pandas", "polars")]
    report["flags"] = {"pandas": builds[0]["flags"], "polars": builds[1]["flags"]}
    report["reports_identical"] = builds[0] == builds[1]
    mean = {e: sum(r["seconds"] for r in results[e]) / len(results[e]) for e in results}
    report["speedup"] = mean["pandas"] / mean["polars"]
    (work / "cpu_benchmark_results.json").write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
