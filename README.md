<div align="center">

<img src="docs/readme/banner.svg" alt="VayuSense: know when the air is safe" width="100%">

### AI decision intelligence for the air 36 Indian cities breathe, right now.

[![Live Demo](https://img.shields.io/badge/live_demo-Render-46E3B7?style=for-the-badge&logo=render&logoColor=white)](https://vayusense-kggf.onrender.com)
[![Tests](https://github.com/anshul23102/vayusense/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/anshul23102/vayusense/actions/workflows/tests.yml)

[![Python](https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Google ADK](https://img.shields.io/badge/Google-ADK-4285F4?style=flat-square&logo=google&logoColor=white)](https://google.github.io/adk-docs/)
[![Gemini 2.5 Flash](https://img.shields.io/badge/Gemini-2.5%20Flash-8E75FF?style=flat-square&logo=googlegemini&logoColor=white)](https://ai.google.dev/)
[![NVIDIA RAPIDS](https://img.shields.io/badge/NVIDIA-cuDF%20%2F%20RAPIDS-76B900?style=flat-square&logo=nvidia&logoColor=white)](https://rapids.ai/)
[![Docker](https://img.shields.io/badge/Docker-2496ED?style=flat-square&logo=docker&logoColor=white)](deploy/Dockerfile)

**Team BloodWyrm (solo) · Anshul Jain · IIIT Delhi**
Gen AI Academy APAC 2026, Cohort 2: *"AI for Better Living and Smarter Communities"*

</div>

---

## 📖 Table of contents

- [The problem](#-the-problem)
- [What VayuSense actually does](#-what-vayusense-actually-does)
- [The three pages](#%EF%B8%8F-the-three-pages)
- [Architecture](#%EF%B8%8F-architecture)
- [Multi-agent design (Google ADK + Gemini)](#-multi-agent-design-google-adk--gemini)
- [How far to trust a number](#-how-far-to-trust-a-number)
- [The Forecast Bench](#-the-forecast-bench)
- [Analysis: what changed, and what is coming](#-analysis-what-changed-and-what-is-coming)
- [GPU benchmark (offline)](#-gpu-benchmark-offline)
- [The immersive design system](#-the-immersive-design-system)
- [Technology stack](#-technology-stack)
- [Repository layout](#-repository-layout)
- [API reference](#-api-reference)
- [Testing](#-testing)
- [Running locally](#-running-locally)
- [Deployment](#%EF%B8%8F-deployment)
- [Design decisions and known limitations](#%EF%B8%8F-design-decisions-and-known-limitations)
- [Roadmap](#%EF%B8%8F-roadmap)
- [Credits](#-credits)

---

## 🌫️ The problem

Delhi NCR, and most of urban India, breathes some of the most dangerous air of any populated region on Earth. Parents, schools, clinics, and city officials all make daily decisions that depend on air quality: *should sports practice happen outdoors today, should a clinic stock extra nebulizers this week, which ward needs a public advisory.*

The raw data to answer these questions already exists in public sensor networks, but it's fragmented across stations, buried in raw CSVs, and unreadable to anyone who isn't a data analyst.

**VayuSense closes that gap.** It takes more than 86 million raw sensor readings, flags the faulty ones, reasons over them with a grounded three-agent AI pipeline, and turns all of it into one direct, human answer to the question *"is it safe right now?"*, wrapped in an interface designed to feel like a living instrument, not a spreadsheet.

## 🎯 What VayuSense actually does

| | |
|---|---|
| 🗺️ **36 cities, live** | Every major Indian state except Goa (verified zero OpenAQ stations there before deciding not to fake a data point), 6 pollutants. Live readings where a feed has them (34 of the 36 cities on 29 December 2026), otherwise the latest archived day, shown with its date |
| **Advice for your situation** | Any mix of age, health conditions and plan, for now or tomorrow. Rules decide the verdict and every step links to the Health Ministry or US EPA page behind it. Typed descriptions are read by Gemini, which may add a short checked note but cannot soften the verdict. Emergency words skip the AI and show 112 |
| 🤖 **A grounded AI analyst + advisor** | Ask a plain-language question, get a numbers-first analysis and a safety-first recommendation. Every figure is looked up in the data used, and any that is not found there is named |
| 📈 **Forecasts that compete in public** | Six forecasting methods, backtested identically. The app serves the blend that did best over a year, or the best-scoring other method where no blend is stored |
| 🔍 **Trust on show** | Each daily figure carries its date, a grade and the number of stations behind it; each forecast carries a range and its past error |
| 🚨 **Early-warning system** | Category breaches, WHO-guideline exceedances, and statistically detected anomalies surfaced across all 36 cities, worst-first |

---

## 🖼️ The three pages

| Page | What is on it |
|---|---|
| `/` | What the project answers, with Delhi's latest figure, its age, its station count and the forecast's past error, all read from the live endpoints |
| `/dashboard` | The worst city in the latest data, all 36 cities by category, unusual jumps, and the cities that improved or worsened most since last year |
| `/city/<slug>` | The current index with what it rests on, a trust panel (date, grade, stations, forecast range), alerts, hotspots, pollutants, health guidance, trend and forecast, calendar, forecast bench, analysis and the chat |

The headline index is an estimate from the single latest readings when a city has live data, and is labelled as one: the index itself is defined on 24-hour averages. When there is no live data the page uses the latest archived daily means and gives their date.

The chat shows what it is reading as it works, draws cards from the tools' own results (forecast, comparison, best hours, history), names the official documents it used, and says how many figures in the answer were found in the data. Advice can be asked for a child, an older adult, someone with asthma and so on, in any language, by typing or by voice where the browser supports it. An answer can be stopped, copied or asked again, and the conversation survives a reload in the same tab.

---

## 🏗️ Architecture

```mermaid
flowchart TD
    A["OpenAQ public archive (AWS S3)\n86M+ raw sensor readings, 36 cities, 6 pollutants"] --> B
    B["Ingestion pipeline: clean → resample daily → 7-day trend → anomaly flag\n(pandas on CPU; an earlier version of these steps was benchmarked\nwith cuDF/RAPIDS on a T4, 48.39× faster, mean of 8 runs)"] --> C
    C["Processed parquet datasets\ndaily_city.parquet · station_league.parquet · forecasts.parquet"] --> D
    C --> E
    D["Google ADK agent pipeline (Gemini 2.5 Flash)\ndata_analyst → health_advisor → fact_checker"] --> F
    E["Forecast Bench (offline)\nnaive, damped trend, gradient boosting, Transformer,\nweather-aware gradient boosting, blend with Chronos-3"] --> F
    F["FastAPI application (app/main.py)\nlanding + dashboard + city pages + REST API + chat SSE"] --> G
    G["Docker container\ndeployed on Render"]
```

## 🤝 Multi-agent design (Google ADK + Gemini)

VayuSense uses a **sequential pipeline** (`agents/agent.py`): an analyst, an advisor, and a fact checker that only calls the model when a figure has no source:

```mermaid
sequenceDiagram
    participant U as User
    participant DA as data_analyst_agent
    participant HA as health_advisor_agent
    participant FC as fact_checker
    participant T as Tools

    U->>DA: "Is it safe for outdoor sports in Delhi?"
    DA->>T: get_city_snapshot / get_trend / get_forecast / ...
    T-->>DA: figures from the data
    DA-->>DA: writes a facts-only analysis (no advice yet)
    DA->>HA: analysis (via ADK session state, output_key="analysis")
    HA->>FC: draft answer
    FC->>FC: plain code looks for every figure in the tool results
    FC-->>U: the draft as it is, or a corrected one if a figure had no source
```

1. **`data_analyst_agent`** gathers facts before saying anything, using seventeen tools, choosing by what the question needs: `get_city_snapshot`, `get_outlook` (the index for the coming days and why), `get_best_time` (which hours are usually cleanest), `compare_cities`, `get_history` (any past day or period), `get_track_record`, `get_trend`, `get_worst_stations`, `get_forecast`, `get_year_over_year`, `list_cities`, `get_active_alerts_tool`, `get_live_ranking` (cities ranked by CPCB's hourly feed), `get_hourly_weather` and `get_week_weather` (rain, heat and wind by the hour and by the day), `get_pollutant_levels` (each pollutant's concentration) and `get_analysis` (the change since last year after allowing for weather, very poor warnings and spells). It compares pollutant levels to WHO 24-hour guidelines as a multiple ("6.2× the WHO limit"), reports the 7-day trend, anomaly days, hotspots, year-over-year change, and a hedged forecast, and is explicitly instructed **not** to give advice, only facts.
2. **`health_advisor_agent`** receives that report, and the tools' own results as JSON, through ADK session state and turns it into a one-line verdict plus 2–4 concrete recommendations (timing, N95 masks, indoor alternatives, extra caution for children/elderly/respiratory-or-heart conditions), while staying strictly grounded in the analyst's numbers. It can also call `retrieve_guidelines(query)` to quote an official document on what to do, on rules and action plans, or on why a threshold is what it is.

This facts-first, advice-second separation keeps every recommendation auditable.

3. **`fact_checker`** runs `agents/checker.py` on the draft. If every figure is in the tool results, it costs nothing. If one is not, the model is asked once to correct the answer from the data, and the page replaces the first version.

**When Gemini is busy**, `agents/model.py` sends the same request to a second model, so a "high demand" error, an empty reply or a 20 second silence does not reach the visitor.

**Every figure is checked.** The final answer is checked again and the page lists any figure it cannot find. The check is plain code, not another model call. It shows that a figure was not made up, not that it is used correctly, and it cannot catch an invented explanation.

### The documents it quotes

`vayurag/` holds 519 passages: WHO's 2021 air quality guidelines and summary, the Pollution Board's 2019 air quality report, the Health Ministry's 2025 advisory (a scan, so some characters are garbled), the National Clean Air Programme, CAQM's September 2026 action plan announcement, US EPA's AQI guides, and hand-checked standard values (guideline tables do not survive text extraction). Each passage keeps its source and page. The WHO text is CC BY-NC-SA 3.0 IGO.

Finding the right passage, measured on 30 questions written by the author (`python -m vayurag.evaluate`), 15 used to choose the method and 15 kept back. "Found" means an answering passage is in the top three:

| Method | Found, tuning half | Found, kept-back half |
|---|---|---|
| Keywords (BM25) | 53% | 60% |
| Embeddings (used) | 80% | 80% |
| Both, fused | 67% | 93% |

Embeddings were chosen on the tuning half. With 15 questions a half, one question is 7 points, so this does not settle embeddings against fusion. A second-pass reranker was tried and did not help. Keywords are the fallback when the embedding service is unavailable.

On sixteen questions put to the live agents (`python -m agents.evaluate`, Gemini 2.5 Flash, 26 December 2026), covering advice, comparisons, history, forecasts, documents, Hindi, small talk, an attempt to override the instructions and a city with no data, fifteen were answered, all using the right tools. The sixteenth met the free tier's rate limit on both the main and the stand-in model. Of 115 figures, 112 were found in the data; the other three were the digits in the Hindi spellings of PM2.5 and N95, which the checker has since learned to ignore. The prompts were improved with most of these questions in view, so this is a check, not an independent test, and results vary from run to run.

Fourteen new questions, written with their rules after the prompts were finished and before any was asked (`--fresh`, `benchmark/agents_fresh.json`), are the fairer test: all fourteen were answered with the right tools, and all 84 figures were found in the data. The wording rule passed thirteen; the other, about London, was a correct "outside what we cover". Reading the answers by hand still found four faults the rules had missed: the accuracy for all cities given as Shillong's own, a month's worst day named without saying a third of the month had no data, a station listed only as "Hyderabad" taken for the whole city, and thanks answered with a greeting. All four are fixed, so these questions are now used up as a test.

**When Gemini is out of quota.** The free tier allows 15 calls a minute per model, about four or five questions. The stand-in model is tried first; if both are out and the quota returns within 20 seconds, the question waits. Otherwise the answer is written by code from the live index, tomorrow's forecast and the advice table, and says so. Eight questions asked at the same moment all got such an answer.

**Hotspots.** Stations are compared on the days they share with the rest of their city. A plain yearly average had put a station that stopped reporting in April at the top of Hyderabad's list, because its record was mostly winter.

Each browser session keeps a stable `session_id` shared by the analyst and the advisor across turns, so follow-ups like *"what about Mumbai?"* or *"and tomorrow?"* resolve against the most recently discussed city/pollutant/timeframe, no need to repeat context. A **New chat** control lets a user deliberately start fresh.

## 🧪 How far to trust a number

The data is built by `vayudata/` from the public OpenAQ archive, 2018 onwards (2023 and 2024 are nearly empty at the source):

- **86,015,010 raw readings** up to 20 December 2026, one value from one sensor at one time, with no repeats (`python -m vayudata.count`). Averaged by the hour, with faulty ones left out, they become about 24 million clean hourly values, which every daily figure rests on.
- **One unit everywhere:** CO in mg/m³, everything else in µg/m³. Government feeds labelled CO, NO2 and SO2 as "ppb" until 7 December 2026 when the values were already in mg/m³ or µg/m³.
- **Faults are flagged before averaging:** impossible values, frozen readings, isolated spikes and all-zero hours are left out; readings at an instrument's limit, PM2.5 above PM10 and disagreement with neighbouring stations are marked.
- **City value:** the median of station daily values, with a trust grade (A, B or C) from how many stations reported and how much they agreed.
- **A second, learned fault detector** only warns and removes nothing. On planted faults from July 2026 onwards the rules scored precision 0.98 and recall 0.69, while the model scored 0.95 and 0.19, well short of its 0.7 recall target. Both miss slow sensor drift almost entirely (recall 0.04). See `benchmark/fault_detector.json`.

## 🔮 The Forecast Bench

Most projects bolt on an ML forecast; VayuSense makes its forecasters **compete in public**, across **213 series** (36 cities × 6 pollutants, less three in Imphal with too little usable history):

| # | Method | How it works | Series won |
|---|---|---|---|
| 1 | **Weather-aware blend with Chronos-3** | The average of the weather-aware model below and [Chronos-3 mini](https://huggingface.co/amazon/chronos-3-mini), a pretrained forecasting model given the last 180 days and the same weather forecast | **77** |
| 2 | **Naive persistence** | Tomorrow equals today: the baseline every honest evaluation needs | 51 |
| 3 | **Weather-aware gradient boosting** | One model for all cities and pollutants. Predicts the change from today from recent history, the season and the weather forecast for the target day, with a calibrated 80% range | 26 |
| 4 | **Transformer (global)** | One 2-layer Transformer encoder (d_model 64, 4 heads, 60-day context) shared across all 36 cities and 6 pollutants, trained offline in PyTorch with a 45-day leakage margin | 25 |
| 5 | **Damped trend** | Holt's damped-trend (φ=0.85) on the 7-day rolling average, clamped to historical range | 23 |
| 6 | **Gradient boosting** | scikit-learn `HistGradientBoosting` on lag/rolling-mean/seasonality features, one model per series | 11 |

These are the live site's figures on 29 December 2026. They are worked out again every night, so they move a little; the snapshot in `main` is older and differs.

The methods are scored on identical held-out days: 8 windows of 3 days over the archive's latest 24 days, which at the moment are in the smog season. The app **serves the blend** wherever it is stored, and cites it in the scoreboard (`/api/forecast_bench`), the trend chart and the chat answers. In 39 series, gaps in the latest days leave it without a score of its own, and the app says so rather than quote one. On the 174 series recent enough to score it, the blend has a mean error of 7.14 and the weather-aware model 7.52, against 8.37 for naive persistence. That mean mixes pollutants, so read it as a comparison of methods and not as a typical miss.

### Brought up to date by today's reading

The archive runs about four days late, so "tomorrow" is really a forecast about five days ahead. The government's hourly feed knows today. `vayucast/live_correction.py` learns how much of today's miss carries over to the coming days and moves the stored forecast by that share. Learned on June to November 2025 and tested on December 2025 to December 2026, with the feed rebuilt from station hours, it cut tomorrow's error by 13% for PM2.5, 13% for PM10, 10% for NO2, 5% for SO2 when the archive is four days behind.

On the same test, the forecast index put tomorrow in the right one of six categories 72% of the time and within one category 99%, against 67% for assuming no change. The full table is in `benchmark/live_correction.json`.

Knowing today also makes tomorrow less uncertain, so the range is narrowed by a width learned on June to November 2025 and scored on the year after. Four days behind, tomorrow's PM2.5 range is 21% narrower and held the actual value 79% of the time, PM10 19% narrower and 79%; the index's own range held 81%. It is not equally good everywhere: across the 228 combinations of pollutant, delay and day ahead, the lowest was 73%.

### Seven days from today

Because the archive runs late, seven days from today can be thirteen days from its end. The first seven days from the archive use the model above; later ones come from a second model taught on all thirteen, because one shared model made the near days worse. Each day had to earn its place under a rule written before the results were seen (`benchmark/week_ahead_score.py`): name the right category more often than both simple guesses, by more than chance, and hold the actual index in its 80% range at least 75% of the time. All seven passed, over about 3,000 cases each from December 2025 to December 2026, with the archive four or five days behind and only weather forecasts that existed on the day:

| Days from today | Right category | "Same as today" | "Last week's average" | Within one category | Range held | Poor or worse days foreseen |
|---|---|---|---|---|---|---|
| 1 | 72% | 68% | 62% | 99% | 81% | 54% |
| 2 | 68% | 62% | 62% | 99% | 82% | 53% |
| 3 | 69% | 60% | 62% | 98% | 79% | 50% |
| 4 | 67% | 58% | 60% | 99% | 79% | 48% |
| 5 | 67% | 58% | 60% | 98% | 79% | 48% |
| 6 | 67% | 56% | 60% | 98% | 81% | 51% |
| 7 | 66% | 57% | 60% | 98% | 82% | 48% |

Where a city's archive runs later still, fewer days are left: six at seven days behind, five at eight, four at nine. Those passed the same rule. Beyond that no forecast is shown.

Two weak spots: it foresees only about half of the days that turn out Poor or worse, and in Visakhapatnam day seven was no better than assuming no change. The app reads the number of days it may show from `benchmark/week_ahead.json`, so a day that fails the test is not shown. To repeat it: `python -m benchmark.week_ahead --work DIR --part weather`, then `--part chronos`, `python -m vayucast.live_correction --work DIR` and `python -m benchmark.week_ahead_score --work DIR`.

**Why it says so.** Each blended forecast carries exact Shapley values of its weather model for wind, rain, temperature and humidity, and recent levels, measured against usual weather for that city and season (`vayucast/drivers.py`). They explain the weather-aware half of the blend, not Chronos-3, and they describe the model, not proven causes.

**A public track record.** Forecasts are stored on the day they are published and scored once the day has passed (`vayucast/ledger.py`). It says "too few to judge" until ten days of issue have been scored.

**Best hours.** `vayudata/hours.py` finds when PM2.5 is usually lowest in each city and month. With hours chosen on 2025, the best three-hour window was 16% below the day's mean on 2026 days, and 8 to 11 pm was 15% above it.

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

### Why the blend is served

A second year-long test compared the methods on the same 82,309 forecasts: every fifth day, 1 to 7 days ahead, December 2025 to December 2026, with settings chosen on earlier months. Chronos-3's training data ends in January 2025, so it had not seen this period.

| Method | Error removed compared with "no change" |
|---|---|
| **Blend** | **17.4%** |
| Chronos-3 mini with weather | 16.8% |
| Weather-aware gradient boosting | 13.9% |
| Picking the best recent method for each series | 13.5% |
| Damped trend | -3.9% |
| Gradient boosting per series | -27.2% |

The blend beat the weather-aware model in all 13 months; its error is about 4% smaller. Its 80% range held the actual value 83% of the time. Picking a winner per series from a few recent days did worse than using one good model everywhere, so the app no longer does that where the blend is available. Per-series gradient boosting was refitted monthly here rather than for every forecast, which counts against it, and the Transformer is left out because it was trained on part of this period. The test is `python -m benchmark.fair_test`.

Three limits. The backtest assumes the data for a day is available that day, while the public archive runs a few days late. Satellite fire counts (NASA FIRMS, 2018 to 2025) were tried and added nothing measurable. A trial that trained only on 2025 onwards did clearly worse (5% mean error removed against 13%), so this model also learns from older years.

The other forecasters learn from 2025 onwards, because the public archive has almost nothing for 2023 and 2024. The Transformer's training cutoff is 2026-11-05. `python -m ml.freshness` reports when the model or the forecast cache has fallen behind. Weather comes from [Open-Meteo](https://open-meteo.com/) (free for non-commercial use). All training and backtesting runs offline; the live app only reads precomputed files.

## 🔎 Analysis: what changed, and what is coming

Built by `python -m vayuanalysis.run` into `benchmark/analysis.json`, served at `/api/analysis` and shown on each city page.

**Emissions or weather?** 2026 is compared with 2025 on the same calendar days, using only stations that reported through both years. A linear model in logs allows for wind, rain, temperature, humidity and season; what remains for the year is the change the weather does not explain. The range comes from resampling two-week blocks. A city needs three such stations for a verdict, which leaves 115 of 176 city and pollutant pairs. For PM2.5 that is 6 that fell, 2 that rose and 12 with no clear change. A change left over is a sign that something other than weather moved (emissions, or also instruments), not proof of which.

Longer comparisons are not possible fairly: only one station reported in both 2019 and 2026, so any multi-year trend mixes real change with a different set of stations.

**Very poor spells.** At least two days with city PM2.5 above 120 µg/m³, allowing one cleaner day between: 294 since 2018.

**Early warning.** A classifier gives the chance of a very poor day one to three days ahead. Its cut-off was chosen on June to November 2025 and tested on December 2025 to December 2026. As the live site showed it on 29 December 2026:

| Days ahead | Warnings that came true | Very poor days warned of | First day of a spell warned of |
|---|---|---|---|
| 1 | 70% | 66% | 27% |
| 2 | 65% | 62% | 27% |
| 3 | 63% | 62% | 27% |

"Very poor today, so very poor tomorrow" does about as well one day ahead (68% and 67%) but never catches a first day. The warning's gain is on first days, of which it still misses nearly three in four, and a little further ahead.

## ⚡ GPU benchmark (offline)

A notebook compares the clean, aggregate, trend and anomaly steps in pandas on a CPU with cuDF/RAPIDS on an NVIDIA T4, on a snapshot of 19,858,185 readings: 15.373 s against 0.318 s, a **48.39×** speedup (mean of 8 runs each, ±1.71×). The notebook and every run are in [benchmark/](benchmark/).

The app and the data build (`vayudata/`) run on CPU with pandas. The GPU is used only in this benchmark.

### The same build, faster on a CPU

`benchmark/cpu_pipeline.py` is today's data build rewritten in [Polars](https://pola.rs). On an 8-core Apple M2 laptop with 86,015,010 raw readings it took 72 s (mean of 3 runs), against 589 s for pandas (1 run): **8.2×**. Part of the gain comes from replacing one slow percentile step, not from Polars itself. The tables matched except for one column, daily 8-hour maxima, where the comparison exposed a bug in the pandas version that has since been fixed. The nightly refresh still uses the pandas build. Run it with `python -m benchmark.cpu_benchmark`; the timings are in `benchmark/cpu_benchmark_results.json`.

---

## 🎨 The immersive design system

Every screen shares one language: **the air's actual severity drives the interface itself**, not just the numbers on it. All of it is additive, degrades gracefully, and is fully suppressed under `prefers-reduced-motion: reduce`.

| Feature | What it does |
|---|---|
| 🌈 **Severity color ramp** | Six anchor colors (good → severe) computed once and reused everywhere: ring strokes, alert badges, the page's own colours |
| 🌫️ **Living Atmosphere** | A soft background glow that tints toward the current city's severity color and deepens with scroll depth |
| 🫁 **Breathing Motion** | The logo and AQI ring pulse faster but *shallower* as air gets worse: labored breathing as a metaphor, not decoration |
| 🌆 **Smog Vignette** | Screen edges darken with severity: visibility itself as the metaphor, distinct from color or motion |
| 💓 **Live data pulse** | The AQI ring and stat cards glow once, in the current severity color, the instant fresh data actually lands |
| 🔄 **Smooth city-switch transition** | The whole hero dips and restores on an actual city change, never on a mere pollutant switch |
| **Page follows the AQI** | Background, panels, buttons, links and the trend line take their colour from the city's index, from a clear green-blue night to a heavy red one, and are checked for readable contrast at every level |
| 🚨 **Early-warning alerts** | Category breaches, WHO exceedances, and z-score anomalies computed across all 36 cities and surfaced worst-first |
| 🗺️ **Curated landing grid** | The landing page shows the eight worst cities in the latest data and links to the dashboard for all 36 |
| 💬 **Live Reasoning Trace** | Ask VayuSense's tool calls render as they actually happen, not batched after the fact |

Every one of these was built from a real, measured signal (AQI, weather, time, scroll position); nothing here is animation for its own sake.

---

## 🧰 Technology stack

<table>
<tr><td valign="top">

**Google**
- Gemini 2.5 Flash: the analyst and the advisor, and the fact checker when a figure has no source
- Google ADK: sequential multi-agent orchestration + session memory

</td><td valign="top">

**NVIDIA**
- cuDF / RAPIDS: GPU dataframe processing
- T4 GPU (Google Colab): benchmark hardware (the web app and data build do not use a GPU)

</td><td valign="top">

**ML bench (offline)**
- scikit-learn `HistGradientBoosting`
- PyTorch: the global Transformer forecaster (trained and run offline on CPU; the server reads its stored forecasts and does not install PyTorch)
- Rolling-origin backtesting, identical folds per method

</td></tr>
<tr><td valign="top">

**Application layer**
- FastAPI: backend API + server-rendered pages
- Plain HTML, CSS and JavaScript, with Plotly for the trend chart: no frontend framework
- Onest, one typeface throughout
- pandas + PyArrow: local data access
- Live readings fetched on request and cached: CPCB's hourly feed first, OpenAQ second
- Docker: containerized deployment

</td><td valign="top">

**Live context**
- Open-Meteo: current weather and the week ahead per city
- CPCB's hourly feed from [data.gov.in](https://www.data.gov.in): the live index

</td><td valign="top">

**Data source**
- [OpenAQ](https://openaq.org): global, public, open air-quality archive, accessed via its AWS Open Data S3 bucket

</td></tr>
</table>

## 📁 Repository layout

```
ingest/           Station list for live readings
benchmark/        cuDF vs pandas GPU benchmark notebook, results, forecast bench
agents/           ADK agent definitions (analyst, advisor, fact checker), tools, alerts
app/              FastAPI application: routes, pages, static assets
data/             Processed datasets (parquet)
deploy/           Dockerfile and data refresh notes
docs/             Design specs and README assets
ml/               Local forecasters, the Transformer and the bench
vayudata/         Data build: units, stations, quality flags, daily tables
vayucast/         Weather-aware model, blend with Chronos-3, live correction, track record
vayuanalysis/     Weather-adjusted change, very poor spells, early warning
vayurag/          Official documents and passage search
tests/            pytest suite (run in CI by .github/workflows/tests.yml)
render.yaml       Render blueprint for the web service
```

<details>
<summary><b>📂 Expand full tree</b></summary>

```
vayusense/
├── agents/
│   ├── agent.py          # ADK sequential pipeline definition
│   ├── tools.py           # data tools
│   ├── more_tools.py       # best hours, comparisons, history
│   ├── nowcast.py          # moves the forecast by today's live reading
│   ├── checker.py          # finds figures without a source
│   ├── model.py            # Gemini with a stand-in when busy
│   ├── alerts.py           # early-warning system (category/WHO/anomaly)
│   ├── aqi.py              # India's CPCB AQI, category bands
│   └── ...
├── app/
│   ├── main.py             # FastAPI routes + REST API
│   ├── weather.py          # Open-Meteo current weather, or the day's stored forecast
│   └── templates/
│       ├── landing.html    # public landing page
│       ├── summary.html    # /dashboard
│       └── index.html      # /city/<slug> instrument panel
├── ml/
│   ├── bench.py            # local forecaster training + backtest
│   └── backtest.py         # rolling-origin backtest harness
├── vayudata/               # data build: units, stations, quality flags, fault detector
├── vayucast/               # weather-aware model, blend, live correction, track record
├── vayuanalysis/           # weather-adjusted change, spells, early warning
├── vayurag/                # official documents and passage search
├── ingest/                 # station list for live readings
├── benchmark/              # GPU benchmark notebook + recorded results
├── docs/
│   ├── superpowers/specs/   # design specs of the larger features
│   └── readme/              # README banner + assets
├── tests/                  # pytest suite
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
| `/dashboard` | GET | All cities at a glance |
| `/city/<slug>` | GET | Dedicated, shareable per-city instrument panel; URL and tab title stay in sync with in-page city switches |

</details>

<details>
<summary><b>Core data API</b></summary>

| Route | Method | Description |
|---|---|---|
| `/api/cities` | GET | List of all tracked cities |
| `/api/aqi?city=` | GET | CPCB AQI (live-preferred, archive fallback), category, sub-AQIs, full national ranking |
| `/api/snapshot?city=` | GET | Latest pollutant levels, trend, WHO comparison, CPCB AQI |
| `/api/trust?city=&parameter=` | GET | Date, grade and station count behind each level; forecast range and past error |
| `/api/calendar?city=&year=` | GET | AQI for each archived day of a year that has enough pollutants |
| `/api/yoy?city=` / `/api/yoy_ranking` | GET | Trailing 7-day AQI vs the same week last year, per city and nationally |
| `/api/trend?city=&parameter=&days=` | GET | Daily + 7-day rolling series for one pollutant |
| `/api/stations?city=` | GET | Worst pollution hotspots by monitoring station |
| `/api/alerts?city=` | GET | Early-warning alerts: category breaches, WHO exceedances, anomalies |
| `/api/export?city=&format=` | GET | Daily archive export, CSV or JSON |

</details>

<details>
<summary><b>Forecasting</b></summary>

| Route | Method | Description |
|---|---|---|
| `/api/forecast?city=&parameter=&days=` | GET | Short-term projection from the served method, with cited error |
| `/api/outlook?city=&days=` | GET | Index forecast for the coming days, with range and reasons |
| `/api/track_record?city=` | GET | How published forecasts turned out |
| `/api/forecast_bench?city=&parameter=` | GET | Full backtest scoreboard across all methods |
| `/api/analysis?city=` | GET | Weather-adjusted change since last year, very poor spells, early warnings |
| `/api/benchmark` | GET | Recorded GPU-vs-CPU benchmark results (live-served, never hardcoded) |

</details>

<details>
<summary><b>Guidance, weather & live context</b></summary>

| Route | Method | Description |
|---|---|---|
| `/api/health_guidance` | GET | Full rule-based guidance table (6 conditions × 6 categories) |
| `/api/advice` | POST | Advice for one situation: `city`, `who` (list), `doing`, `day`, and optional `text`. Typed text is not logged |
| `/api/weather?city=` | GET | Real-time temperature, humidity, wind speed/direction, UV |
| `/api/weather/forecast?city=` | GET | Weather by the hour and by the day for a week |
| `/healthz` | GET | Whether the server is up |

</details>

<details>
<summary><b>AI chat</b></summary>

| Route | Method | Description |
|---|---|---|
| `/api/ask` | POST | Ask a question, get the full answer, checked against the data (non-streaming) |
| `/api/ask/stream` | POST | Same pipeline, streamed via SSE, powers the Live Reasoning Trace |

</details>

## ✅ Testing

The tests cover the data build (units, quality flags, aggregation, fault detector), the AQI computation, the weather-aware forecaster, the agent tools and ADK wiring, RAG retrieval, forecasting, alerts, live-data overlay, the data-sync safeguards and the HTTP layer (with Gemini faked so nothing needs the network or a key).

```bash
pip install -r requirements.txt -r ml/requirements-ml.txt
pytest -q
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
#   OPENAQ_API_KEY=your_openaq_key    (optional, for live readings)
#   DATA_GOV_IN_API_KEY=your_key      (optional, CPCB's hourly feed from data.gov.in)

uvicorn app.main:app --reload --port 8090
```

Then open `http://localhost:8090` for the landing page or `http://localhost:8090/dashboard` for the dashboard.

## ☁️ Deployment

VayuSense runs as a single Docker container (`deploy/Dockerfile`, non-root user, pinned dependencies) on [Render](https://vayusense-kggf.onrender.com), described by `render.yaml`. It is on the free plan, which sleeps after 15 minutes without visitors and takes about a minute to wake.

- Render deploys each push to `main`. Add `[skip render]` to the commit message to push without deploying.
- Set `GOOGLE_API_KEY` (Gemini) and, for live readings, `DATA_GOV_IN_API_KEY` and `OPENAQ_API_KEY` in the service's environment on Render. Neither is stored in this repository.
- The server installs `requirements.txt` only. Training and tests also need `ml/requirements-ml.txt`.
- Live readings update by themselves. The archive and forecasts are rebuilt every night on GitHub and published when the checks pass: see `deploy/nightly-refresh.md`.

### Runs by itself

- **Every night** the data and forecasts are rebuilt, opened in the app for all 36 cities, and published only if everything works. A second run the same morning covers a failed first one. Until a run succeeds, the site keeps the last good data.
- **Every day**, and after each nightly run, a separate check asks the public site for its data, a live reading and one chat answer. If something is wrong, the run fails and GitHub emails the owner.
- **Versions are locked** in `requirements.lock` and `ml/requirements-ml.lock`, including indirect packages, so a new release elsewhere cannot change a nightly build. To update them:

```bash
uv pip compile requirements.txt --python-version 3.11 --python-platform x86_64-manylinux_2_28 --no-header --no-annotate -o requirements.lock
uv pip compile requirements.txt ml/requirements-ml.txt -c requirements.lock --torch-backend cpu --python-version 3.11 --python-platform x86_64-manylinux_2_28 --no-header --no-annotate -o ml/requirements-ml.lock
```

Then put the comments and the PyTorch `--extra-index-url` line back at the top of the files.
- **If a Gemini model is retired** the next one answers, ending with a name Google keeps pointed at a current model. If none answers, the chat replies from the data.
- The data in `main` is a snapshot. `python -m vayudata.published fetch` replaces it with the copy the live site uses.

An earlier deployment ran on Google Cloud Run until its free-trial credit ended. The GPU benchmark runs separately, offline, on a Colab T4.

## ⚖️ Design decisions and known limitations

Stated up front because they are the first things worth asking about.

- **The index is India's CPCB National AQI** (Good, Satisfactory, Moderately polluted, Poor, Very poor, Severe), with the breakpoints from the government's [launch release](https://www.pib.gov.in/newsite/printrelease.aspx?relid=110654). It is applied to daily averages, or to single live readings, while CPCB defines it on 24-hour values (8-hour for ozone and carbon monoxide). As CPCB requires, there is no index without three pollutants, one of them PM2.5 or PM10. The 2023 and 2024 archive holds PM2.5 alone, so those years have no index.
- **Health advice is stricter than the index where WHO's guidelines call for it.** It steps up when a pollutant passes 1, 2, 3.5, 8 or 15 times its WHO 24-hour guideline, and is never milder than the CPCB category.
- **Live versus archive.** CPCB's hourly feed is asked first. Where it has nothing for a city, a reading from OpenAQ from the last 24 hours is used, and after that the archive (`source` says which). In the archive, a pollutant more than three days older than the city's newest one is left out of the index. OpenAQ allows 60 requests a minute, so the other cities in the ranking are read in the background and fill in over a few minutes. The archive lags real time by several days.
- **The forecasts are short-horizon statistical projections** (up to 7 days from today). Only the weather-aware model and the blend use weather, and they are only as good as the weather forecast they are given.
- **The bench has an honest limit.** The error shown for one series comes from its latest 24 days, a small sample. Where the blend is not available, picking the best method on the same folds it was scored on makes that error slightly optimistic.
- **Chat sessions and rate limits live in process memory.** Fine for the single small instance this runs on; with several instances, conversation memory and the per-IP limit would need a shared store such as Redis.
- **Hosting is a free instance.** It sleeps when idle, so the first visit after a quiet spell is slow.

## 🗺️ Roadmap

- [ ] Push-notification early warnings (email/SMS) when a saved city crosses a category boundary
- [ ] Wider live-sensor coverage as more OpenAQ stations come online per city
- [ ] A public API key tier for third-party integrations
- [ ] Localized guidance copy (Hindi and regional languages)

## 🙏 Credits

Built solo for the Gen AI Academy APAC Cohort 2 Hackathon by **Anshul Jain** (Team BloodWyrm), IIIT Delhi.
Air quality data courtesy of the [OpenAQ](https://openaq.org) project · Weather data courtesy of [Open-Meteo](https://open-meteo.com) · Live index from the Central Pollution Control Board through [data.gov.in](https://www.data.gov.in).

<div align="center">

The code is under the [MIT License](LICENSE). It does not cover the air quality and weather data or the official documents, which stay under their providers' terms.

**[Run it locally](#-running-locally) · [GPU benchmark results](benchmark/benchmark_results.json) · [Deployment notes](deploy/nightly-refresh.md)**

</div>
