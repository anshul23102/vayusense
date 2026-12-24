# Phase 1 design: trustworthy data

Date: 23 December 2026. Status: waiting for approval.

## Why

VayuSense is becoming a trust layer: "Can I trust this number, and how sure is tomorrow?"
Phase 1 answers the first half. Every number the app shows must be in the right unit, belong to
the right Indian day, and carry a measure of how far it can be trusted. Phase 2 (forecasting)
and Phase 4 (agents) build on these outputs.

## What the probe showed (sampled stations, 23 December)

- Until 7 December 2026 the feed labels CO, NO2 and SO2 "ppb". The values are really mg/m3 for CO
  and ug/m3 for NO2 and SO2: medians match the correctly labelled data after the switch.
- From 8 December 2026 all are labelled ug/m3, and CO is about 1000 times the old number.
- The 2021 sample was labelled ug/m3 correctly. The label cannot be trusted on its own.
- The archive holds substantial history for 2018 to 2022 and from 2025, with very little in
  2023 and 2024. The app uses almost only 2025 onwards.
- Old and new data for the same place often sit under different station ids.
- About half of 15-minute PM2.5 readings repeat the previous one, so "repeated value" alone is
  not a fault.
- Station discovery asks for at most 100 locations and does not page. Delhi hit the limit.

## Goals

1. Correct units, or a loud failure. Never a silent wrong number.
2. Days defined in Indian time.
3. Keep station-level data, and flag doubtful readings without deleting them.
4. A detector for faulty sensors, with measured precision and recall.
5. City values that do not jump when a station drops out, with a trust grade.
6. Add the 2018 to 2022 history.
7. The current app keeps working.

Not in this phase: weather inputs, new forecast models, agents, RAG, interface redesign,
switching to the Indian AQI, hosting.

Failure would look like: real severe pollution episodes being removed as "faults".

## Approaches

| | What | Trade-off |
|---|---|---|
| A | Patch the current scripts (units, Indian days) | Small, but keeps no station data, so no fault detection |
| **B (pick)** | A small data package with layers: raw, station hourly with flags, city daily | More work; gives the trust layer its foundation and is testable |
| C | B plus a database | Nothing here needs one; parquet files are enough |

## Design

### 1a. Correct data

- New package `vayudata/`: `fetch`, `units`, `stations`, `quality`, `aggregate`, `build`.
  The older refresh and expand scripts are deleted once `build` replaces them.
- **Raw layer** (`data/raw/`, not committed): downloaded archive files, stored per station and
  month, so a rebuild never downloads twice.
- **Units:** one table keyed on provider, pollutant, unit label and date range. CPCB "ppb" rows
  are mapped as measured above. True ppb or ppm from other providers is converted properly.
  An unknown combination stops the build.
- **Jump guard:** if a sensor's monthly median moves more than 20 times, the build stops and names it.
- **Time:** convert to IST before taking the hour and the day.
- **Stations:** page through discovery, and join old and new ids within 200 m into one station.
  City values use government reference monitors only; other sensors are kept but marked.
- **History:** 2018 onwards. The estimate is a few GB of small files; 18 GB of disk is free.

### 1b. Quality rules (flags, never deletion)

| Flag | Meaning |
|---|---|
| `impossible` | Negative, or above a per-pollutant physical limit |
| `stuck` | Same value for 6 hours or more |
| `spike` | A one-hour jump far outside that station's usual change, gone the next hour |
| `pm_order` | PM2.5 clearly above PM10 |
| `all_zero` | Every pollutant exactly zero |
| `at_limit` | Sitting on the instrument's maximum (kept in averages) |
| `neighbour` | Far from nearby stations while they agree with each other |

`impossible`, `stuck`, `spike` and `all_zero` are left out of averages.

### 1c. Fault detector (the ML part)

- For each pollutant, a gradient boosting model predicts a station's hourly value from nearby
  stations, the station's own past, hour and month. It learns the normal spread as well
  (quantiles). A reading far outside that range gets `model_suspect`.
- Trained only on readings that pass the rules.
- **Test 1, planted faults:** insert stuck stretches, spikes, slow drift, scale errors and dead
  zeros into clean held-out months. Report precision and recall per fault type, compared with
  the rules alone. Targets: precision 0.8, recall 0.7. Results are reported even if missed.
- **Test 2, real flags:** 100 sampled real flags in a review sheet with a plot of each station and
  its neighbours, for a person to mark as fault or real.
- The detector only warns. It removes nothing from averages until Test 2 supports that.

### City values and trust

- Station day: needs at least 16 valid hours.
- City day: the median of station days, so every station counts once.
- Also stored: stations used, stations available, share of readings flagged, spread between
  stations, and daily 8-hour maximum for CO and O3.
- Trust grade: A (3 or more stations, little flagged, they agree), B (2 stations, or some
  concern), C (1 station, or much flagged).

### Outputs

- `daily_city.parquet` keeps today's columns and gains the trust columns, so the app still works.
- `daily_station.parquet` is new; `station_league.parquet` is built from it.
- Station hourly data stays local. `hourly_recent.parquet` is removed, as nothing reads it.
- At the end: rerun the forecast bench and retrain the Transformer once, so stored forecasts
  match the corrected data.
- The app shows the trust grade and station count next to each city value. Nothing else changes
  on screen.

## Done when

1. City CO in the week before and after 8 December differs by less than 2 times.
2. A reading at 00:30 IST lands on that Indian date.
3. Every city day has a station count and a trust grade.
4. The detector report exists with precision and recall per fault type.
5. All tests pass, including new ones for units (using real rows from both sides of the switch),
   day boundaries, each flag, station joining and city weighting.

## Left to the builder

File layout inside `vayudata/`, per-pollutant limits (each written down with its source), and
exact grade thresholds (chosen from the data and recorded).

## Risks

- No true fault labels exist. Planted faults are easier than real ones, hence Test 2.
- 2020 and 2021 include lockdowns; Phase 2 must mark them.
- Some cities have one station, where neighbour checks cannot run.
