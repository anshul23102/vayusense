# Phase 1: Trustworthy Data Implementation Plan

> Execution: native, task by task, test first (superpowers:executing-plans).

**Goal:** Correct units and Indian days, station-level data with quality flags, a measured fault
detector, and station-weighted city values with a trust grade.

**Architecture:** A new `vayudata/` package turns raw archive files into station-hourly rows with
flags, then station-daily and city-daily tables. The app keeps reading `daily_city.parquet`.

**Tech Stack:** Python 3.11, pandas, numpy, scikit-learn, pytest.

**Spec:** `docs/superpowers/specs/2026-12-23-phase1-trustworthy-data-design.md`

## Global Constraints

- Unknown unit combination stops the build. Never a silent wrong number.
- Readings are flagged, never deleted.
- Days and hours are Indian time (Asia/Kolkata).
- Station day needs at least 16 valid hours. City day is the median of station days.
- City values use government reference monitors only.
- History starts 2018-01-01.
- Canonical units: CO mg/m3, all other pollutants ug/m3.
- No commit, push or deploy until the user says so.

## Review Focus

1. A file with a new or misspelt unit label: build stops and names it.
2. A real severe episode (Delhi PM2.5 near 900 at several stations): stays in the averages.
3. A city with a single station: still gets a value, grade C.
4. A reading between 18:30 and 24:00 UTC: lands on the next Indian date.
5. The same station-hour delivered twice (old and new station id): counted once.

---

### Task 1: Unit normalisation

**Files:** Create `vayudata/__init__.py`, `vayudata/units.py`; Test `tests/test_units.py`;
Modify `benchmark/extend_2026.py` (`run_pipeline`).

**Produces:** `normalise(df: pd.DataFrame) -> pd.DataFrame` (columns `parameter`, `units`,
`value`, optional `provider`; returns a copy with `value` in canonical units and `units` set to
`mg/m3` or `ug/m3`); `class UnknownUnit(ValueError)`.

- [ ] Failing tests: CPCB `ppb` CO 0.87 stays 0.87; `ug/m3` CO 810 becomes 0.81; CPCB `ppb` NO2 21
  stays 21; other provider `ppb` NO2 10 becomes 10 x 46.01 / 24.45; `ppm` O3 0.027 converts
  through ppb; label `particles/cm3` raises `UnknownUnit` naming parameter and label.
- [ ] Run `pytest tests/test_units.py`; expect failure (no module).
- [ ] Implement; run; expect pass.
- [ ] Failing test: `run_pipeline` on rows from both sides of 8 December gives CO daily means
  within 2 times of each other. Call `normalise` in `run_pipeline`; run; expect pass.

### Task 2: Indian days

**Files:** Create `vayudata/timeutil.py`; Test `tests/test_timeutil.py`;
Modify `benchmark/extend_2026.py` (`run_pipeline`).

**Produces:** `ist_hour_and_day(stamps: pd.Series) -> tuple[pd.Series, pd.Series]` (naive IST hour
and midnight; unreadable stamps give NaT).

- [ ] Failing tests: `2026-12-09T19:00:00+00:00` is hour 00:00 (the 10th), day the 10th;
  `2026-12-10T00:30:00+05:30` is day the 10th; `"junk"` gives NaT.
- [ ] Implement, use in `run_pipeline`, run the whole suite.

### Task 3: Station registry

**Files:** Create `vayudata/stations.py`; Test `tests/test_stations.py`.

**Produces:** `discover(cities: dict) -> pd.DataFrame` (pages through results; columns
`location_id, city, name, provider, is_reference, lat, lon`);
`join_nearby(locations, metres=200) -> pd.DataFrame` (adds `station_id`, the lowest joined id).

- [ ] Tests: two pages are both read (fake HTTP); 150 m apart join, 250 m apart do not; ids in
  different cities never join.

### Task 4: Fetch and raw store

**Files:** Create `vayudata/fetch.py`; Test `tests/test_fetch.py`.

**Produces:** `fetch_months(location_ids, start="2018-01", raw_dir=Path("data/raw")) -> Report`
writing `data/raw/<location_id>/<YYYY-MM>.parquet`.

- [ ] Tests (fake S3): a stored complete month is not downloaded again; the current month is;
  one failed file is listed in the report and its month is not marked complete.

### Task 5: Quality rules

**Files:** Create `vayudata/quality.py`, `vayudata/limits.py`; Test `tests/test_quality.py`.

**Produces:** `flag(hourly: pd.DataFrame) -> pd.DataFrame` with boolean columns `impossible,
stuck, spike, pm_order, all_zero, at_limit, neighbour` and `valid` (false for impossible, stuck,
spike, all_zero). Input columns `station_id, city, parameter, hour, value`.

- [ ] One test per flag, one for "constant 5 hours is not stuck, 6 is", and one for Review Focus 2.
  Limits are written in `limits.py`, each with its source.

### Task 6: City values and trust grade

**Files:** Create `vayudata/aggregate.py`; Test `tests/test_aggregate.py`.

**Produces:** `station_daily(flagged) -> pd.DataFrame`; `city_daily(station_daily) -> pd.DataFrame`
with today's `daily_city` columns plus `n_stations, n_available, flagged_share, spread,
max_8h, trust`.

- [ ] Tests: 15 valid hours gives no station day; a 96-reading and a 24-reading station count
  equally; one station gives grade C; duplicate station-hour counted once (Review Focus 5).

### Task 7: Build command and full history download

**Files:** Create `vayudata/build.py`; Test `tests/test_build.py`; delete the old refresh and
expand scripts and `hourly_recent.parquet`, updating `app/data_sync.py`.

**Produces:** `python -m vayudata.build [--no-fetch]`; writes `daily_city.parquet`,
`daily_station.parquet`, `station_league.parquet`; raises on a 20 times monthly median jump.

- [ ] Tests: end to end on a tiny fake raw store; the jump guard names the sensor.
- [ ] Run the real build (download approved in the design). Check "Done when" items 1 to 3.

### Task 8: Fault detector and its evaluation

**Files:** Create `vayudata/detector.py`, `vayudata/inject.py`, `vayudata/evaluate.py`;
Test `tests/test_detector.py`.

**Produces:** `fit(flagged_train) -> Detector`; `Detector.suspect(flagged) -> pd.Series[bool]`;
`inject(clean, kinds, seed) -> tuple[pd.DataFrame, pd.Series]`;
`python -m vayudata.evaluate` writing `benchmark/fault_detector.json` and a review sheet of 100
real flags in `benchmark/flag_review/`.

- [ ] Tests: injection labels exactly the altered rows; a 5 times scale error on a synthetic city
  is caught; training never sees the held-out months.

### Task 9: Reconnect the app

**Files:** Modify `agents/tools.py`, `app/templates/index.html`, `README.md`; rerun
`ml.train_transformer` and `ml.bench`.

- [ ] Test: `get_city_snapshot` returns `trust` and `n_stations` per pollutant.
- [ ] Show grade and station count on screen; full suite passes; check the page in the browser.
