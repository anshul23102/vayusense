"""Faults found in the last audit, 27 December 2026."""
import json
from pathlib import Path

import pandas as pd
import yaml

from agents import tools

ROOT = Path(__file__).resolve().parent.parent


def _unscored():
    """A series whose latest days have gaps, so the blend is stored but has no recent score."""
    stored = set(map(tuple, tools._forecasts().query("method == 'blend'")[["city", "parameter"]].to_numpy()))
    newest = tools._daily().groupby(["city", "parameter"])["date"].max()
    recent = newest[newest >= newest.max() - pd.Timedelta(days=2)].index
    return next((s["city"], s["parameter"]) for s in tools._bench()["series"]
                if "blend" not in s["mae"] and (s["city"], s["parameter"]) in stored
                and (s["city"], s["parameter"]) in recent)


def _day_after_the_data(monkeypatch):
    end = tools._daily()["date"].max().date()
    monkeypatch.setattr(tools, "_today", lambda: end)


def test_the_blend_is_served_where_recent_gaps_left_it_without_a_score(monkeypatch):
    _day_after_the_data(monkeypatch)
    city, parameter = _unscored()
    out = json.loads(tools.get_forecast(city, parameter, 3))
    assert out["method"] == "blend" and "fallback" not in out
    assert out["backtest_mae"] is None                      # no error is invented for it
    assert "year-long test" in out["methodology"] and "None" not in out["methodology"]
    assert "4 times in 5" in out["range_note"]
    assert all("why" in row for row in out["forecast"])
    bench = json.loads(tools.get_forecast_bench(city, parameter))
    assert bench["series"]["served"] == "blend"


def test_the_outlook_claims_a_tested_range_only_for_the_blend(monkeypatch):
    _day_after_the_data(monkeypatch)
    assert "4 times in 5" in json.loads(tools.get_outlook("Delhi", 3))["note"]
    fc = tools._forecasts()
    monkeypatch.setattr(tools, "_forecasts", lambda: fc[fc["method"] != "blend"])
    out = json.loads(tools.get_outlook("Delhi", 3))
    assert out["outlook"] and "4 times in 5" not in out["note"]


def test_the_page_prints_no_error_it_does_not_have():
    page = (ROOT / "app" / "templates" / "index.html").read_text()
    assert "f.typical_error==null" in page
    assert "too few recent days" in page


def test_the_site_is_also_checked_after_every_refresh():
    # the check's own schedule did not start on its first day; the refresh's schedule does
    load = lambda name: yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text())
    job = load("refresh.yml")["jobs"]["site"]
    assert job["uses"] == "./.github/workflows/site-check.yml"
    assert job["needs"] == "refresh" and "!cancelled()" in job["if"]   # a failed refresh is checked too
    assert job["permissions"]["actions"] == "write"
    on = load("site-check.yml")[True]
    assert "workflow_call" in on and "schedule" in on


def test_the_reading_never_waits_for_the_chart_and_no_advice_comes_before_it():
    page = (ROOT / "app" / "templates" / "index.html").read_text()
    refresh = page[page.index("async function refresh(){"):page.index("async function renderTrust(){")]
    assert "Plotly" not in refresh and "await renderTrend" not in refresh    # the chart library can fail alone
    assert "ADVICE={key:'satisfactory'" not in page                          # "outdoor plans are fine", unasked
    assert 'id="scoreCity">Delhi<' not in page
