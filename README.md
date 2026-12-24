<div align="center">

<img src="docs/readme/banner.svg" alt="VayuSense: know when the air is safe" width="100%">

### AI decision intelligence for the air 36 Indian cities breathe, right now.

[![Live Demo](https://img.shields.io/badge/live_demo-offline_(trial_ended)-lightgrey?style=for-the-badge&logo=googlechrome&logoColor=white)](#-running-locally)
[![Cloud Run](https://img.shields.io/badge/built_for-Cloud%20Run-4285F4?style=for-the-badge&logo=googlecloud&logoColor=white)](deploy/Dockerfile)
[![Tests](https://github.com/anshul23102/vayusense/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/anshul23102/vayusense/actions/workflows/tests.yml)

[![Python](https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Google ADK](https://img.shields.io/badge/Google-ADK-4285F4?style=flat-square&logo=google&logoColor=white)](https://google.github.io/adk-docs/)
[![Gemini 2.5 Flash](https://img.shields.io/badge/Gemini-2.5%20Flash-8E75FF?style=flat-square&logo=googlegemini&logoColor=white)](https://ai.google.dev/)
[![BigQuery ML](https://img.shields.io/badge/BigQuery-ML%20ARIMA__PLUS-669DF6?style=flat-square&logo=googlebigquery&logoColor=white)](https://cloud.google.com/bigquery-ml/docs)
[![NVIDIA RAPIDS](https://img.shields.io/badge/NVIDIA-cuDF%20%2F%20RAPIDS-76B900?style=flat-square&logo=nvidia&logoColor=white)](https://rapids.ai/)
[![Docker](https://img.shields.io/badge/Docker-2496ED?style=flat-square&logo=docker&logoColor=white)](deploy/Dockerfile)

**Team BloodWyrm (solo) · Anshul Jain · IIIT Delhi**
Gen AI Academy APAC 2026, Cohort 2: *"AI for Better Living and Smarter Communities"*

</div>

---

## 📖 Table of contents

- [The problem](#-the-problem)
- [What VayuSense actually does](#-what-vayusense-actually-does)
- [Tour: every page, every feature](#-tour-every-page-every-feature)
  - [Landing page](#1-landing-page-)
  - [Live dashboard](#2-live-dashboard-dashboard)
  - [City instrument panel](#3-city-instrument-panel-cityslug)
  - [Ask VayuSense](#4-ask-vayusense-the-multi-agent-chat)
- [Architecture](#-architecture)
- [Multi-agent design (Google ADK + Gemini)](#-multi-agent-design-google-adk--gemini)
- [The Forecast Bench](#-the-forecast-bench)
- [Human impact methodology](#-human-impact-methodology)
- [Why GPU acceleration matters here](#-why-gpu-acceleration-matters-here)
- [The immersive design system](#-the-immersive-design-system)
- [Technology stack](#-technology-stack)
- [Repository layout](#-repository-layout)
- [API reference](#-api-reference)
- [Testing](#-testing)
- [Running locally](#-running-locally)
- [Deployment](#-deployment)
- [Roadmap](#-roadmap)
- [Credits](#-credits)

---

## 🌫️ The problem

Delhi NCR, and most of urban India, breathes some of the most dangerous air of any populated region on Earth. Parents, schools, clinics, and city officials all make daily decisions that depend on air quality: *should sports practice happen outdoors today, should a clinic stock extra nebulizers this week, which ward needs a public advisory.*

The raw data to answer these questions already exists in public sensor networks, but it's fragmented across stations, buried in raw CSVs, and unreadable to anyone who isn't a data analyst.

**VayuSense closes that gap.** It takes tens of millions of raw sensor readings, processes them with a pipeline that was benchmarked 48x faster on a GPU, reasons over them with a grounded two-agent AI pipeline, and turns all of it into one direct, human answer to the question *"is it safe right now?"*, wrapped in an interface designed to feel like a living instrument, not a spreadsheet.

## 🎯 What VayuSense actually does

| | |
|---|---|
| 🗺️ **36 cities, live** | Every major Indian state except Goa (verified zero OpenAQ stations there before deciding not to fake a data point), 6 pollutants each, ranked nationally every request |
| 🩺 **Health guidance, instantly** | Six-condition, six-category rule-based guidance table: zero LLM latency, because a parent asking "is it safe for my child" shouldn't wait on a model |
| 🤖 **A grounded AI analyst + advisor** | Ask a plain-language question, get a numbers-first analysis and a safety-first recommendation, never a hallucinated statistic |
| 📈 **Forecasts that compete in public** | Four forecasting methods (plus BigQuery ML ARIMA_PLUS when a current run exists), backtested identically, and the app serves the best-scoring one that has stored forecasts for each city/pollutant series |
| 🚬 **Human impact, not just AQI** | Cigarette-equivalent exposure and estimated life-expectancy impact: numbers a non-expert actually feels |
| 🌬️ **Real weather woven in** | Wind direction/speed, temperature, humidity, and UV per city, and the *ambient visuals themselves* respond to that live weather |
| 🚨 **Early-warning system** | Category breaches, WHO-guideline exceedances, and statistically detected anomalies surfaced across all 36 cities, worst-first |
| ⚡ **GPU-benchmarked pipeline** | The clean, aggregate, trend and anomaly pipeline runs **48.39×** faster on an NVIDIA T4 with cuDF/RAPIDS than pandas on CPU: the mean of 8 independent runs over 19.9M readings, with the per-run spread published |

---

## 🖼️ Tour: every page, every feature

VayuSense is one FastAPI app serving three distinct experiences, all sharing the same severity-driven visual language (see [the design system](#-the-immersive-design-system) below).

### 1. Landing page (`/`)

```
┌──────────────────────────────────────────────────────────────────┐
│  VayuSense        Why   How it works   GPU benchmark   [Dashboard]│
├──────────────────────────────────────────────────────────────────┤
│                                                                    │
│                    VAYUSENSE                                      │
│         ● GPU-accelerated · Multi-agent AI · 57.1M readings        │
│                                                                    │
│              Know when the air is safe.                           │
│     Every breath in Delhi carries a cost most dashboards          │
│           never show you. [See your city's air →]                 │
│                                                                    │
│   57.1M readings   48.39× faster   36 cities·6 pollutants   2 agents│
├──────────────────────────────────────────────────────────────────┤
│  WHAT'S ACTUALLY INSIDE: not a score, a whole instrument panel    │
│  [Live trends] [Health guidance] [Forecast bench] [Human impact]  │
├──────────────────────────────────────────────────────────────────┤
│  PICK A CITY: worst-AQI-8 cities shown, "+28 more" → search/dash  │
├──────────────────────────────────────────────────────────────────┤
│  THE REAL NUMBER: cigarette-equivalent exposure, life expectancy  │
│  GPU BENCHMARK: 48.39× cuDF vs pandas, live from /api/benchmark   │
└──────────────────────────────────────────────────────────────────┘
```

- A **live, worst-AQI-8 city grid** (not all 36, that's the dashboard's job), each tile bordered in its own severity color, plus a "+28 more cities tracked live" line with **Search a city** and **Open Live Dashboard** actions
- A **cursor-reactive aurora + haze particle field** in the background, tinted and sped up by the *worst active alert's* severity, with a search bar that jumps straight to any of the 36 cities
- A **GPU benchmark showcase**, pulling the live, current benchmark numbers straight from `/api/benchmark`, never a stale, hardcoded figure
- The archive-reading counter, speedup multiplier, and city/pollutant counts are all **real, live API values**, not marketing copy

### 2. Live dashboard (`/dashboard`)

```
┌──────────────────────────────────────────────────────────────────┐
│  VayuSense                                    [Search a city...] │
├──────────────────────────────────────────────────────────────────┤
│ RIGHT NOW               ● Overview  (chapter rail, desktop only) │
│ What does today's air actually cost you?           ○ Alerts     │
│                                                     ○ Compare    │
│  ╭──────────╮  MODERATE                            ○ Year/Year  │
│  │   87     │  #6 of 36 · Worst right now          ○ Live map   │
│  │ AQI EPA  │  Driven by PM2.5                                  │
│  ╰──────────╯  29°C · 78% · 23km/h · UV3                        │
│                HUMAN IMPACT: 3.9/day cigs · 7.8yrs impact         │
├──────────────────────────────────────────────────────────────────┤
│ EARLY WARNING: active alerts, worst-first, "Generate advisory"    │
├──────────────────────────────────────────────────────────────────┤
│ COMPARE: the full, honest 36-city leaderboard                    │
├──────────────────────────────────────────────────────────────────┤
│ YEAR OVER YEAR: trailing 7-day AQI vs same week last year         │
├──────────────────────────────────────────────────────────────────┤
│ LIVE: real wind vectors (Open-Meteo) + AQI heatmap (Leaflet)      │
└──────────────────────────────────────────────────────────────────┘
```

- The hero snapshot always shows the **actual worst city nationally, right now**, not a fixed default, with an explicit **"Worst right now"** badge so it reads as intentional
- A **live wind + AQI heatmap** built on Leaflet + `leaflet-velocity`, sampling real wind vectors across India and overlaying a red-to-green AQI heatmap on `geoBoundaries` state outlines
- The full, unfiltered **36-city ranking table** (correctly *not* curated here, since this is the command-center view)
- A **desktop chapter rail** (five stops: Overview → Alerts → Compare → Year/Year → Live map) that tracks scroll position, plus a **mobile chapter pill** carrying the same orientation on narrow viewports where the rail has no room

### 3. City instrument panel (`/city/<slug>`)

```
┌──────────────────────────────────────────────────────────────────┐
│ ← Dashboard   Overview Alerts Compare Hotspots Pollutants Health   │
│               Solutions Advisory Calendar Trends Ask       │
├──────────────────────────────────────────────────────────────────┤
│  ╭──────────╮  MODERATE  #6 of 36                    ● Overview  │
│  │   87     │  Driven by PM2.5 · see full ranking ↓   ○ Alerts   │
│  │ AQI EPA  │  updated 2026-07-29                      ○ Compare │
│  ╰──────────╯  29°C · 78% · 23km/h · UV3               ○ Hotspots│
│  HUMAN IMPACT: 3.9 cigs/day · 7.8yr impact              ⋮ (12 stops)│
├──────────────────────────────────────────────────────────────────┤
│ EARLY WARNING: alerts for this city, with generated advisories    │
│ COMPARE: rank-centered window (neighbors, not the national top-5) │
│ HOTSPOTS: worst monitoring stations by average PM2.5              │
│ POLLUTANTS: 6 sub-AQI cards, click one → retargets the trend chart│
│ HEALTH: 6 condition tabs, instant rule-based guidance, no LLM      │
│ SOLUTIONS: air purifier / car filter / N95 / stay-indoor, by AQI   │
│ ADVISORY: auto-generated public advisory text                     │
│ CALENDAR: every archived day, colored by AQI band, all years       │
│ TRENDS: monthly/annual averages, most/least-polluted callouts      │
│ FORECAST: 90-day chart, 7-day rolling mean, bench-winning forecast │
│ ASK: the multi-agent chat, scoped to this city                    │
└──────────────────────────────────────────────────────────────────┘
```

Every one of those twelve sections is a real rail stop: the chapter rail expands to match the nav exactly, filtering out the Forecast Bench stop automatically on cities where that section has no data to show yet.

Extra touches unique to this page:
- **Rank-centered ranking window**: the Compare section shows five cities *centered on this city's actual national rank*, comparable neighbors, not an unrelated national top-5, with "Show all 36 cities" one click away
- **Smooth city-switch transition**: picking a new city (search or dropdown) dips and restores the whole hero once, marking an actual place change; a mere pollutant-dropdown switch never triggers it
- A **live data pulse**: the AQI ring and every KPI card briefly glow in the current severity color the moment fresh data actually lands, on load and on every city switch
- A **shareable OG card**: `/city/<slug>/card.png` renders a branded PNG with the city's AQI, category, and human-impact numbers baked in, for link previews

### 4. Ask VayuSense (the multi-agent chat)

Embedded at the bottom of every city page (and reachable app-wide), with a **Live Reasoning Trace**: as the data-analyst agent actually calls its tools, a chip appears in real time for each one (`get_city_snapshot`, `get_trend`, `get_forecast`, and so on) before the health-advisor's answer streams in. No fabricated timing: it renders exactly what the SSE stream sends, as it happens.

```
┌──────────────────────────────────────────────────────────────────┐
│ ASK VAYUSENSE   ADK MULTI-AGENT   ANALYST → ADVISOR    [New chat] │
├──────────────────────────────────────────────────────────────────┤
│ Namaste! I analyze millions of readings before I answer.          │
│                                                                    │
│ [Is it safe for outdoor sports?] [Compare Delhi vs Mumbai]         │
│ [Which are the worst hotspots?]                                   │
│                                                                    │
│  ⚙ get_city_snapshot  ⚙ get_trend  ⚙ get_forecast   ← live chips  │
│  "Delhi's PM2.5 is 6.2× the WHO 24-hour limit today, trending..." │
├──────────────────────────────────────────────────────────────────┤
│ [Ask about air quality, health risk, timing...]         [Ask →]  │
└──────────────────────────────────────────────────────────────────┘
```

---

## 🏗️ Architecture

```mermaid
flowchart TD
    A["OpenAQ public archive (AWS S3)\n57.1M+ raw sensor readings, 36 cities, 6 pollutants"] --> B
    B["Ingestion pipeline: clean → resample daily → 7-day trend → anomaly flag\n(pandas in the scripts and nightly job; the cuDF/RAPIDS version of the same logic\nbenchmarked on a T4 at 48.39× faster, mean of 8 runs)"] --> C
    C["Processed parquet datasets\ndaily_city.parquet · station_league.parquet · forecasts.parquet"] --> D
    C --> E
    D["Google ADK agent pipeline (Gemini 2.5 Flash)\ndata_analyst_agent → health_advisor_agent"] --> F
    E["Forecast Bench (offline)\nnaive, damped trend, gradient boosting, Transformer,\nweather-aware gradient boosting (BigQuery ML ARIMA_PLUS when a current run exists)"] --> F
    F["FastAPI application (app/main.py)\nlanding + dashboard + city pages + REST API + chat SSE"] --> G
    G["Docker container\ndeployed on Google Cloud Run"]
```

## 🤝 Multi-agent design (Google ADK + Gemini)

VayuSense uses a **sequential two-agent pipeline** (`agents/agent.py`) that mirrors a human analyst-then-advisor workflow:

```mermaid
sequenceDiagram
    participant U as User
    participant DA as data_analyst_agent
    participant HA as health_advisor_agent
    participant T as Tools (agents/tools.py)

    U->>DA: "Is it safe for outdoor sports in Delhi?"
    DA->>T: get_city_snapshot / get_trend / get_forecast / ...
    T-->>DA: real numbers only, no invented data
    DA-->>DA: writes a facts-only analysis (no advice yet)
    DA->>HA: analysis (via ADK session state, output_key="analysis")
    HA-->>U: one-line verdict + 2–4 concrete, safety-first recommendations
```

1. **`data_analyst_agent`** gathers facts before saying anything, using nine tools, choosing by what the question needs: `get_city_snapshot`, `get_trend`, `get_worst_stations`, `get_human_impact`, `get_forecast`, `get_year_over_year`, `list_cities`, `get_active_alerts_tool` and `get_analysis` (the change since last year after allowing for weather, very poor warnings and spells). It compares pollutant levels to WHO 24-hour guidelines as a multiple ("6.2× the WHO limit"), reports the 7-day trend, anomaly days, hotspots, year-over-year change, and a hedged forecast, and is explicitly instructed **not** to give advice, only facts.
2. **`health_advisor_agent`** receives that report, and the tools' own results as JSON, through ADK session state and turns it into a one-line verdict plus 2–4 concrete recommendations (timing, N95 masks, indoor alternatives, extra caution for children/elderly/respiratory-or-heart conditions), while staying strictly grounded in the analyst's numbers. It can also call `retrieve_guidelines(query)` to quote an official document on what to do, on rules and action plans, or on why a threshold is what it is.

This facts-first, advice-second separation keeps every recommendation auditable.

**Every figure is checked.** After the answer, `agents/checker.py` looks for each number in the tool results behind it and the page lists any it cannot find. It is plain code, not another model call. It shows that a figure was not made up, not that it is used correctly, and it cannot catch an invented explanation.

### The documents it quotes

`vayurag/` holds 519 passages: WHO's 2021 air quality guidelines and summary, the Pollution Board's 2019 air quality report, the Health Ministry's 2025 advisory (a scan, so some characters are garbled), the National Clean Air Programme, CAQM's September 2026 action plan announcement, US EPA's AQI guides, and hand-checked standard values (guideline tables do not survive text extraction). Each passage keeps its source and page. The WHO text is CC BY-NC-SA 3.0 IGO.

Finding the right passage, measured on 30 questions written by the author (`python -m vayurag.evaluate`), 15 used to choose the method and 15 kept back. "Found" means an answering passage is in the top three:

| Method | Found, tuning half | Found, kept-back half |
|---|---|---|
| Keywords (BM25) | 53% | 60% |
| Embeddings (used) | 80% | 80% |
| Both, fused | 67% | 93% |

Embeddings were chosen on the tuning half. With 15 questions a half, one question is 7 points, so this does not settle embeddings against fusion. A second-pass reranker was tried and did not help. Keywords are the fallback when the embedding service is unavailable.

On eight questions put to the live agents (`python -m agents.evaluate`, Gemini 2.5 Flash), all eight called a tool the question needed, and 55 of 59 figures were found in the data. The other four were WHO limits quoted from memory and a ratio the model worked out itself. Results vary from run to run.

Each browser session keeps a stable `session_id` shared by both agents across turns, so follow-ups like *"what about Mumbai?"* or *"and tomorrow?"* resolve against the most recently discussed city/pollutant/timeframe, no need to repeat context. A **New chat** control lets a user deliberately start fresh.

## 🧪 How far to trust a number

The data is built by `vayudata/` from the public OpenAQ archive, 2018 onwards (2023 and 2024 are nearly empty at the source):

- **One unit everywhere:** CO in mg/m³, everything else in µg/m³. Government feeds labelled CO, NO2 and SO2 as "ppb" until 7 December 2026 when the values were already in mg/m³ or µg/m³.
- **Faults are flagged before averaging:** impossible values, frozen readings, isolated spikes and all-zero hours are left out; readings at an instrument's limit, PM2.5 above PM10 and disagreement with neighbouring stations are marked.
- **City value:** the median of station daily values, with a trust grade (A, B or C) from how many stations reported and how much they agreed.
- **A second, learned fault detector** only warns and removes nothing. On planted faults from July 2026 onwards the rules scored precision 0.98 and recall 0.69, while the model scored 0.95 and 0.19, well short of its 0.7 recall target. Both miss slow sensor drift almost entirely (recall 0.04). See `benchmark/fault_detector.json`.

## 🔮 The Forecast Bench

Most projects bolt on an ML forecast; VayuSense makes its forecasters **compete in public**, across **213 series** (36 cities × 6 pollutants, less three in Imphal with too little usable history):

| # | Method | How it works | Series won |
|---|---|---|---|
| 1 | **Weather-aware gradient boosting** | One model for all cities and pollutants. Predicts the change from today from recent history, the season and the weather forecast for the target day, with a calibrated 80% range | **79** |
| 2 | **Naive persistence** | Tomorrow equals today: the baseline every honest evaluation needs | 57 |
| 3 | **Transformer (global)** | One 2-layer Transformer encoder (d_model 64, 4 heads, 60-day context) shared across all 36 cities and 6 pollutants, trained offline in PyTorch with a 45-day leakage margin | 37 |
| 4 | **Damped trend** | Holt's damped-trend (φ=0.85) on the 7-day rolling average, clamped to historical range | 27 |
| 5 | **Gradient boosting** | scikit-learn `HistGradientBoosting` on lag/rolling-mean/seasonality features, one model per series | 13 |
| - | **BigQuery ML ARIMA_PLUS** | SQL-trained time-series models. Scored only when a BigQuery run covers the same period as the backtest; the last run (data to July 2026) is currently too old | not scored |

The local methods are scored on identical held-out days (8 windows of 3 days over the archive's latest 24 days, 27 November to 20 December 2026, the smog season). The app **serves the best-scoring method that has stored forecasts** for each series and cites it in the scoreboard (`/api/forecast_bench`), the trend chart and the chat answers. On the 181 series recent enough to score it, the weather-aware model has a mean error of 7.28, against 8.27 for naive persistence.

### A full year, not 24 days

24 days is a small sample, so the weather-aware model was also walked forward over December 2025 to December 2026: refit every month, and each forecast used only what was known that day, including the weather forecast as it stood then. The model version was chosen on June to November 2025, before this year was looked at.

| Pollutant | Error removed compared with "no change" | Actual value inside the 80% range |
|---|---|---|
| PM10 | 19% | 80% |
| PM2.5 | 17% | 80% |
| Ozone | 13% | 82% |
| SO2 | 12% | 80% |
| CO | 12% | 77% |
| NO2 | 11% | 80% |

It helps more the further ahead it looks: 7% one day ahead, 21% seven days ahead. It also had a lower error than the CAMS global model for every pollutant, even after scaling CAMS by its last 30 days of local error. CAMS is a much coarser model than a city's own stations, so that is a modest bar. Details are in `benchmark/weather_forecast.json`.

Three limits. The backtest assumes the data for a day is available that day, while the public archive runs a few days late. Satellite fire counts (NASA FIRMS, 2018 to 2025) were tried and added nothing measurable. A trial that trained only on 2025 onwards did clearly worse (5% mean error removed against 13%), so this model also learns from older years.

The other forecasters learn from 2025 onwards, because the public archive has almost nothing for 2023 and 2024. The Transformer's training cutoff is 2026-11-05. `python -m ml.freshness` reports when the model or the forecast cache has fallen behind. Weather comes from [Open-Meteo](https://open-meteo.com/) (free for non-commercial use). All training and backtesting runs offline; the live app only reads precomputed files.

## 🔎 Analysis: what changed, and what is coming

Built by `python -m vayuanalysis.run` into `benchmark/analysis.json`, served at `/api/analysis` and shown on each city page.

**Emissions or weather?** 2026 is compared with 2025 on the same calendar days, using only stations that reported through both years. A linear model in logs allows for wind, rain, temperature, humidity and season; what remains for the year is the change the weather does not explain. The range comes from resampling two-week blocks. A city needs three such stations for a verdict, which leaves 115 of 176 city and pollutant pairs. For PM2.5 that is 6 that fell, 2 that rose and 12 with no clear change. A change left over is a sign that something other than weather moved (emissions, or also instruments), not proof of which.

Longer comparisons are not possible fairly: only one station reported in both 2019 and 2026, so any multi-year trend mixes real change with a different set of stations.

**Very poor spells.** At least two days with city PM2.5 above 120 µg/m³, allowing one cleaner day between: 294 since 2018.

**Early warning.** A classifier gives the chance of a very poor day one to three days ahead. Its cut-off was chosen on June to November 2025 and tested on December 2025 to December 2026:

| Days ahead | Warnings that came true | Very poor days warned of | First day of a spell warned of |
|---|---|---|---|
| 1 | 67% | 71% | 33% |
| 2 | 63% | 69% | 34% |
| 3 | 61% | 68% | 33% |

"Very poor today, so very poor tomorrow" does almost as well one day ahead (68% and 68%) but never catches a first day. The warning is better than that rule mainly on first days and further ahead.

## 🚬 Human impact methodology

`get_human_impact` (`agents/tools.py`) converts a city's annual average PM2.5 into two metrics a non-expert actually feels:

- **Cigarette-equivalent exposure**: Berkeley Earth methodology: ~22 µg/m³ of sustained 24-hour PM2.5 ≈ smoking one cigarette
- **Estimated life-expectancy impact**: AQLI-style coefficient: ~0.98 years lost per additional 10 µg/m³ sustained above the WHO annual guideline of 5 µg/m³

Both are clearly labeled as illustrative, decision-support estimates, never a medical or actuarial diagnosis.

## ⚡ Why GPU acceleration matters here

The GPU benchmark was run on an earlier snapshot of the archive: **57,116,820** sensor readings from 262 stations across 36 cities and 6 pollutants (31 December 2022 to 19 November 2026). Turning that into a daily snapshot means cleaning, resampling to daily means, computing 7-day rolling trends and flagging anomaly days, over **19,858,185** rows in the benchmarked pipeline.

A single timing measurement can be skewed by GPU warm-up effects, other Colab tenants sharing the GPU, or one-off system noise, so this isn't a single run: it's the mean of **8 independent timed runs each**, CPU and GPU, with the full per-run distribution published, not just the average.

<div align="center">

| | pandas (CPU) | NVIDIA cuDF/RAPIDS (T4 GPU) | Speedup |
|---|:---:|:---:|:---:|
| **Pipeline time (mean of 8 runs)** | 15.373s | 0.318s | **48.39×** (±1.71× across runs) |

</div>

This isn't a cosmetic optimization: it's the difference between a nightly batch report and a dashboard that refreshes per city, per pollutant, the moment someone actually needs an answer. The benchmark notebook and raw output, including every individual run's timing, live in `benchmark/vayusense_gpu_benchmark.ipynb` / `benchmark/benchmark_results.json`, and the same numbers are served by the running app at `/api/benchmark` (the same file, `benchmark/benchmark_results.json`, is in the repository), never hardcoded into the UI.

**Where the GPU is used, and where it is not.** The measured 48x figure comes from the benchmark notebook, which runs the clean, aggregate, trend and anomaly steps in cuDF on a T4 against pandas. The app and the data build (`vayudata/`) run on CPU with pandas.

---

## 🎨 The immersive design system

Every screen shares one language: **the air's actual severity drives the interface itself**, not just the numbers on it. All of it is additive, degrades gracefully, and is fully suppressed under `prefers-reduced-motion: reduce`.

| Feature | What it does |
|---|---|
| 🌈 **Severity color ramp** | Six anchor colors (good → hazardous) computed once and reused everywhere: ring strokes, alert badges, rail dots, particle tint |
| 🌫️ **Living Atmosphere** | A soft background glow that tints toward the current city's severity color and deepens with scroll depth |
| 🫁 **Breathing Motion** | The logo and AQI ring pulse faster but *shallower* as air gets worse: labored breathing as a metaphor, not decoration |
| 🌆 **Smog Vignette** | Screen edges darken with severity: visibility itself as the metaphor, distinct from color or motion |
| 🧭 **Scroll-driven storytelling** | A chapter rail tracks scroll position through every section (12 stops on the city page, 5 on the dashboard), with header parallax and a scroll-linked atmosphere boost; a mobile chapter pill carries the same orientation below 900px where the rail has no room |
| 💓 **Live data pulse** | The AQI ring and stat cards glow once, in the current severity color, the instant fresh data actually lands |
| 🔄 **Smooth city-switch transition** | The whole hero dips and restores on an actual city change, never on a mere pollutant switch |
| 🌬️ **Wind-driven particles** | Background haze particles drift with the *real* reported wind direction and speed for the current city, not just a generic animation |
| 🌗 **Day/night ambient density** | Particle density/brightness follows real IST time-of-day, recomputed every 5 minutes |
| 🚨 **Early-warning alerts** | Category breaches, WHO exceedances, and z-score anomalies computed across all 36 cities and surfaced worst-first, with one-click AI-generated advisories |
| 🎯 **Rank-centered ranking window** | The per-city Compare section centers on *that city's* actual rank: comparable neighbors, not an arbitrary top-5 |
| 🗺️ **Curated landing grid** | The landing page shows the real worst-8 cities right now, not all 36 (that's the dashboard's job), with a clear path to "see all" |
| 💬 **Live Reasoning Trace** | Ask VayuSense's tool calls render as they actually happen, not batched after the fact |

Every one of these was built from a real, measured signal (AQI, wind, time, rank, scroll position); nothing here is animation for its own sake.

---

## 🧰 Technology stack

<table>
<tr><td valign="top">

**Google Cloud**
- Gemini 2.5 Flash: both agents
- Google ADK: sequential multi-agent orchestration + session memory
- BigQuery ML: ARIMA_PLUS forecasting
- Cloud Run: production deployment (Vertex AI mode, real Cloud Billing quota)

</td><td valign="top">

**NVIDIA**
- cuDF / RAPIDS: GPU dataframe processing
- T4 GPU (Google Colab): benchmark hardware (the production web app and nightly job do not use a GPU)

</td><td valign="top">

**ML bench (offline)**
- scikit-learn `HistGradientBoosting`
- PyTorch: the global Transformer forecaster (trained offline, served as a 441 KB weights file on CPU)
- Rolling-origin backtesting, identical folds per method

</td></tr>
<tr><td valign="top">

**Application layer**
- FastAPI: backend API + server-rendered pages
- Jinja2 + vanilla JS + Plotly-style charts: no heavy frontend framework
- Space Grotesk (headlines/numerals) + IBM Plex Sans (body)
- pandas + PyArrow: local data access
- httpx: request-time OpenAQ live layer, TTL-cached
- Pillow: server-rendered OG share cards
- Docker: containerized deployment

</td><td valign="top">

**Live context**
- Open-Meteo: real-time weather + wind per city
- Leaflet + `leaflet-velocity` + `leaflet-heat`: the dashboard's live wind/AQI map
- geoBoundaries: state outline data (CC BY 2.5 India)

</td><td valign="top">

**Data source**
- [OpenAQ](https://openaq.org): global, public, open air-quality archive, accessed via its AWS Open Data S3 bucket

</td></tr>
</table>

## 📁 Repository layout

```
ingest/           OpenAQ archive discovery and bulk download scripts
benchmark/        cuDF vs pandas GPU benchmark notebook, results, forecast bench
agents/           ADK agent definitions (analyst, advisor), tools, alerts
app/              FastAPI application: routes, Jinja2 templates, static assets
data/             Processed datasets (parquet)
deploy/           Dockerfile and deployment configuration
docs/             Pitch deck, architecture diagrams, design specs, README assets
ml/               Forecast training, backtesting, BigQuery ML integration
tests/            379 tests, pytest (run in CI by .github/workflows/tests.yml)
render.yaml       Render blueprint, written but never used for the live deployment
```

<details>
<summary><b>📂 Expand full tree</b></summary>

```
vayusense/
├── agents/
│   ├── agent.py          # ADK sequential pipeline definition
│   ├── tools.py           # data_analyst_agent's 9 tools
│   ├── alerts.py           # early-warning system (category/WHO/anomaly)
│   ├── aqi.py              # EPA-method AQI computation, category bands
│   └── ...
├── app/
│   ├── main.py             # FastAPI routes + REST API
│   ├── weather.py          # Open-Meteo current-weather fetcher
│   ├── wind.py             # live wind grid for the dashboard map
│   ├── card.py             # OG share-card PNG renderer
│   ├── data_sync.py        # cache invalidation on data refresh
│   └── templates/
│       ├── landing.html    # public landing page
│       ├── summary.html    # /dashboard
│       └── index.html      # /city/<slug> instrument panel
├── ml/
│   ├── bench.py            # local forecaster training + backtest
│   ├── backtest.py         # rolling-origin backtest harness
│   └── bq_arima.py         # BigQuery ML ARIMA_PLUS integration
├── vayudata/               # data build: units, stations, quality flags, fault detector
├── ingest/                 # station list for live readings
├── benchmark/              # GPU benchmark notebook + recorded results
├── docs/
│   ├── deck/                # hackathon submission deck
│   ├── superpowers/specs/   # every feature's design spec, written before code
│   └── readme/              # README banner + assets
├── tests/                  # 379 tests
├── deploy/Dockerfile
└── render.yaml
```

</details>

## 🔌 API reference

<details>
<summary><b>Pages</b></summary>

| Route | Method | Description |
|---|---|---|
| `/` | GET | Public landing page |
| `/dashboard` | GET | Main interactive dashboard |
| `/city/<slug>` | GET | Dedicated, shareable per-city instrument panel; URL and tab title stay in sync with in-page city switches |
| `/city/<slug>/card.png` | GET | Server-rendered OG share card (PNG) for that city |

</details>

<details>
<summary><b>Core data API</b></summary>

| Route | Method | Description |
|---|---|---|
| `/api/cities` | GET | List of all tracked cities |
| `/api/aqi?city=` | GET | EPA-method AQI (live-preferred, archive fallback), category, sub-AQIs, full national ranking |
| `/api/snapshot?city=` | GET | Latest pollutant levels, trend, WHO comparison, EPA AQI |
| `/api/calendar?city=&year=` | GET | Per-day AQI for every archived day of a year |
| `/api/monthly?city=` | GET | Monthly/annual averages, most/least-polluted months, YoY change |
| `/api/yoy?city=` / `/api/yoy_ranking` | GET | Trailing 7-day AQI vs the same week last year, per city and nationally |
| `/api/trend?city=&parameter=&days=` | GET | Daily + 7-day rolling series for one pollutant |
| `/api/stations?city=` | GET | Worst pollution hotspots by monitoring station |
| `/api/impact?city=` | GET | Cigarette-equivalent and life-expectancy impact estimates |
| `/api/alerts?city=` | GET | Early-warning alerts: category breaches, WHO exceedances, anomalies |
| `/api/export?city=&format=` | GET | Raw archive export, CSV or JSON |

</details>

<details>
<summary><b>Forecasting</b></summary>

| Route | Method | Description |
|---|---|---|
| `/api/forecast?city=&parameter=&days=` | GET | Short-term projection from the bench-winning method, with cited error |
| `/api/forecast_bench?city=&parameter=` | GET | Full backtest scoreboard across all methods |
| `/api/analysis?city=` | GET | Weather-adjusted change since last year, very poor spells, early warnings |
| `/api/benchmark` | GET | Recorded GPU-vs-CPU benchmark results (live-served, never hardcoded) |

</details>

<details>
<summary><b>Guidance, weather & live context</b></summary>

| Route | Method | Description |
|---|---|---|
| `/api/health_guidance` | GET | Full rule-based guidance table (6 conditions × 6 categories) |
| `/api/solutions?category=` | GET | Recommended protective actions for a given AQI category |
| `/api/advisory?city=` / `/api/advisory/all` | GET | Auto-generated public advisory text |
| `/api/weather?city=` | GET | Real-time temperature, humidity, wind speed/direction, UV |
| `/api/wind-grid` | GET | Live wind vector grid for the dashboard's map |
| `/api/city-coords` | GET | Lat/lon for every tracked city |

</details>

<details>
<summary><b>AI chat</b></summary>

| Route | Method | Description |
|---|---|---|
| `/api/ask` | POST | Ask a question, get the full analyst → advisor answer (non-streaming) |
| `/api/ask/stream` | POST | Same pipeline, streamed via SSE, powers the Live Reasoning Trace |

</details>

## ✅ Testing

**379 tests** covering the data build (units, quality flags, aggregation, fault detector), the AQI computation, the weather-aware forecaster, the agent tools and ADK wiring, RAG retrieval, forecasting, alerts, live-data overlay, the data-sync safeguards and the HTTP layer (with Gemini faked so nothing needs the network or a key).

```bash
pytest -q
# 379 passed
```

## 🚀 Running locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Create a .env file with:
#   GOOGLE_GENAI_USE_VERTEXAI=FALSE
#   GOOGLE_API_KEY=your_gemini_api_key
#   MODEL=gemini-2.5-flash

uvicorn app.main:app --reload --port 8090
```

Then open `http://localhost:8090` for the landing page or `http://localhost:8090/dashboard` for the dashboard.

## ☁️ Deployment

VayuSense ships as a single Docker container (`deploy/Dockerfile`, non-root user, pinned dependencies) and was deployed on **Google Cloud Run**, using Vertex AI mode for Gemini access. Cloud Run scales to zero and the service was capped at 3 instances. The nightly refresh job that ran there has been retired; see `deploy/nightly-refresh.md` for how the data is rebuilt now. The service account follows least privilege (`deploy/harden_refresh_sa.sh`).

The deployment ran on Google Cloud's free-trial credit, which has ended, so the public URL is not guaranteed to be up. Everything needed to run it is in this repository (the processed data and model weights are committed), and the local setup below takes a few minutes. `render.yaml` is a Render blueprint that was written as an alternative but has never been used or tested. The GPU benchmark runs separately, offline, on a Colab T4: the web app serves already-processed data and needs no GPU at request time.

## ⚖️ Design decisions and known limitations

Stated up front because they are the first things worth asking about.

- **AQI is computed from daily averages**, using the US EPA method, not from the 1-hour and 8-hour windows EPA specifies. It is labelled "EPA-method AQI from daily averages" everywhere it appears, and it is a decision-support number, not a regulatory one.
- **Live versus archive.** When OpenAQ has a reading from the last 24 hours the app uses it; otherwise it falls back to the archive and says so (`source` is returned with every figure). The archive lags real time by several days.
- **The forecasts are short-horizon statistical projections** (up to 7 days). Only the weather-aware model uses weather, and it is only as good as the weather forecast it is given.
- **The bench has two honest limits.** Picking the best of five methods on the same folds it was scored on makes the winner's error slightly optimistic. And BigQuery ML ARIMA_PLUS is only included when its run covers the same period as the backtest: scores from a run on older data were measured on a different window and are not comparable (comparing them once made it appear to win 104 series). Re-running it needs a Google Cloud project with billing.
- **Chat sessions and rate limits live in process memory.** Fine for the single small instance this runs on; with several instances, conversation memory and the per-IP limit would need a shared store such as Redis.
- **Hosting.** See Deployment: the free-trial credit that paid for the Cloud Run deployment has ended.

## 🗺️ Roadmap

- [ ] Push-notification early warnings (email/SMS) when a saved city crosses a category boundary
- [ ] Wider live-sensor coverage as more OpenAQ stations come online per city
- [ ] A public API key tier for third-party integrations
- [ ] Localized guidance copy (Hindi and regional languages)

## 🙏 Credits

Built solo for the Gen AI Academy APAC Cohort 2 Hackathon by **Anshul Jain** (Team BloodWyrm), IIIT Delhi.
Air quality data courtesy of the [OpenAQ](https://openaq.org) project · Weather data courtesy of [Open-Meteo](https://open-meteo.com) · State boundaries via [geoBoundaries](https://www.geoboundaries.org) (CC BY 2.5 India).

<div align="center">

**[Run it locally](#-running-locally) · [GPU benchmark results](benchmark/benchmark_results.json) · [Deployment notes](deploy/nightly-refresh.md)**

</div>
