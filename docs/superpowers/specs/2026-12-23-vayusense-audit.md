# VayuSense audit, 23 December 2026

Status: audit and proposed phases. No design is approved yet.

## The problem, restated

Showing air quality and short forecasts for Indian cities is already done by the CPCB SAMEER app,
IQAir and others (SAMEER also shows the next three days). "Another AQI dashboard with a chatbot" is
not a distinct problem.

A distinct problem that the data here supports: **before anyone can act on a reading or a forecast,
they need to know whether the reading can be trusted and how sure the forecast is.** Evidence: the
raw feed changed units this month, and the current pipeline would accept it silently (finding 1).
AP reporting (17 December 2025) describes gaps and weak public trust in India's monitoring data.

## Findings, most serious first

### Data

1. **The feed changed units and the pipeline ignores units.** Sampled Indian station files:
   December 2025 and November 2026 label CO, NO2, SO2 "ppb" with CO median about 0.8. December 2026
   labels them µg/m³ with CO median 810. `run_pipeline` averages `value` without reading `units`, and
   the app treats CO as mg/m³. The next refresh would make CO about 1000 times too high.
   The old "ppb" labels look wrong too (values match mg/m³ and µg/m³); this needs confirming per sensor.
2. **Days are UTC days, not Indian days.** `run_pipeline` floors UTC timestamps, so each "day" runs
   05:30 to 05:30 IST.
3. **City means are weighted by reading count**, so a station reporting every 15 minutes counts four
   times as much as an hourly one, and the city value jumps when stations drop out.
4. **Quality control is thin.** Only: 0 to 2000 range, and all-zero days. There are city-day ozone
   means above 400 (11 rows), a max daily NO2 of 344 and ozone of 1540; Agartala ozone has a standard
   deviation of 125. No check for stuck sensors, spikes, PM2.5 above PM10, or disagreement with
   neighbouring stations. No minimum hours per day (2.5% of city-days have under 24 readings).
5. **Station-level history is thrown away**, so hotspots and station checks cannot be done later.
6. **hourly_recent.parquet (2.7M rows) is read by no feature.**

### Forecasting

7. **No model beats "tomorrow equals today" overall.** PM2.5 MAE: naive 14.5, gradient boosting 17.0,
   Transformer 17.2, damped trend 20.0. PM10: naive 24.9 and all others worse. Median skill over
   naive across 216 series is 0.0.
8. **The inputs explain why.** Models see only the pollutant's own past and the calendar. No wind,
   rain, temperature, boundary layer height or fire activity, although the app already calls
   Open-Meteo for display.
9. **The backtest is small and one season**: 8 folds of 3 days (24 days), while 7 days are served.
10. **The winner is picked on the same folds used to report its error**, so the quoted error is
    optimistic.
11. **Intervals are not calibrated**: a residual standard deviation widened by a fixed rule, never
    checked for coverage.
12. **The Transformer is trained once on a fixed 45-day holdout** and uses no exogenous inputs.

### Agents and retrieval

13. **RAG is 16 hand-written passages** with no chunking, no documents, no evaluation, no
    "nothing relevant found" threshold.
14. **The two agents are a fixed chain with a free-text hand-off.** Nothing checks that numbers in
    the answer match the tool results.
15. **No agent evaluation set.** Tests fake the model, so answer quality is unmeasured.
16. **The analyst prompt is stale** (says five methods, quotes ARIMA_PLUS as an example).

### Product claims and leftovers

17. **US EPA AQI is shown for India**, where the official index is CPCB's National AQI. EPA
    breakpoints are also applied to daily means for CO and O3, which are defined over 8 hours.
18. **"Human impact"** (cigarettes, years of life lost) uses the average of all history and rough
    coefficients, shown as if personal. Weak and hard to defend.
19. **Parts that do not serve an ML goal**: solutions panel, share card image, mood and atmosphere
    visuals, wind animation map, rule-based advisory generator, BigQuery ARIMA_PLUS (stale,
    cannot run without cloud), GPU benchmark (not used in production), Cloud Run deployment files,
    docs/deck with an unpacked PowerPoint.
20. **Hosting is down** and nothing refreshes the data.

## Done today

The sky-photo (Gemini vision) feature is removed. 237 tests pass. Not committed.

## Proposed phases

0. Audit (this file).
1. Trustworthy data: unit normalisation, IST days, station-level hourly table, quality flags
   (stuck, spike, PM2.5 above PM10, neighbour disagreement), station-weighted city means with
   coverage.
2. Forecasting that beats persistence: weather and fire inputs, one global gradient boosting model
   on the change from today, quantile output with conformal calibration, a year-long rolling
   backtest, skill against persistence as the headline number. Compare with a free CAMS baseline.
3. Analysis: weather-normalised trends (was it emissions or wind?), episode detection, early warning
   of "severe" days scored by precision and recall.
4. Agents and RAG: structured hand-off, a planner that picks tools, a number checker, a real
   document corpus with hybrid search and reranking, and an evaluation set.
5. Cut and rebuild the interface around trust and uncertainty. Then hosting.

## Open decision

Which question VayuSense answers first. See the chat.
