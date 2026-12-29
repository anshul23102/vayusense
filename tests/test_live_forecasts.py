"""Forecasts moved by today's reading, their reasons, the index outlook and the track record."""
import json
import math
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from agents import nowcast, tools
from app import cpcb_feed
from vayucast import drivers, ledger, live_correction as lc

SHARES = {f"{g}-{h}": [0.0, 0.5] for g in range(1, 7) for h in range(g + 1, 8)}


def _rows(start="2026-12-22", value=100.0):
    first = date.fromisoformat(start)
    return [{"date": str(first + timedelta(days=i)), "value": value, "low": 80.0, "high": 120.0} for i in range(7)]


@pytest.fixture
def feed(monkeypatch):
    """Sets what the government feed says; PM2.5 score 300 stands for 120 ug/m3."""
    monkeypatch.setattr(nowcast, "_table", lambda: {"shares": {"pm25": SHARES}, "test": []})

    def say(score, at="2026-12-25T12:00:00+05:30"):
        got = None if score is None else {"subs": {"pm25": score}, "last_updated": at, "stations": 9}
        monkeypatch.setattr(cpcb_feed, "get_city", lambda *a, **k: got)
    return say


def test_only_the_days_after_today_move_and_by_the_learned_share(feed):
    feed(300)
    rows = _rows()
    done = nowcast.bring_up_to_date("Delhi", "pm25", rows, 100.0)
    assert done["days_since_archive"] == 4
    assert [r["value"] for r in rows[:4]] == [100.0] * 4
    assert rows[4]["value"] == pytest.approx(math.sqrt(121 * 101) - 1, abs=0.1)
    assert rows[4]["low"] < rows[4]["value"] < rows[4]["high"]


@pytest.mark.parametrize("score,at", [
    (None, None), (300, "2026-12-21T12:00:00+05:30"), (300, "2026-12-29T12:00:00+05:30"), (1, "2026-12-25T12:00:00+05:30")])
def test_no_feed_no_gap_too_old_or_an_absurd_reading_changes_nothing(feed, score, at):
    feed(score, at)
    rows = _rows()
    assert nowcast.bring_up_to_date("Delhi", "pm25", rows, 100.0) is None
    assert rows == _rows()


def test_the_test_and_the_app_expect_the_same_value_for_now():
    assert lc.expected_now([1.0, 2.0, 4.0], 2, 6) == pytest.approx(0.25 * 4 + 0.75 * 2)


def test_the_rebuilt_feed_uses_only_hours_before_the_reading():
    hours = pd.date_range("2026-01-01", periods=72, freq="h")
    values = np.where(hours < "2026-01-03", 30.0, 250.0)
    got = lc.feed_history(pd.DataFrame({"station_id": 1, "parameter": "pm25", "hour": hours, "value": values}), "2026-01-01")
    midnight = got[(got["day"] == "2026-01-03") & (got["hour"] == 0)]
    assert midnight["seen"].item() == pytest.approx(30, abs=1)


def test_the_shares_are_recovered_from_made_up_misses():
    x = np.random.default_rng(0).normal(0, 0.3, 4000)
    rows = pd.DataFrame({"parameter": "pm25", "gap": 1, "h": 2, "miss_now": x, "miss": 0.1 + 0.6 * x})
    assert lc.fit(rows)["pm25"]["1-2"] == pytest.approx([0.1, 0.6], abs=1e-3)


def test_the_stored_table_is_learned_before_it_is_scored_and_helps():
    table = json.loads(lc.TABLE.read_text())
    assert table["learned_on"][1] < table["scored_on"][0]
    late = [r for r in table["test"] if r["gap"] >= 3 and r["days_after_today"] == 1]
    assert all(r["mae_corrected"] < r["mae_forecast"] for r in late)


def test_knowing_today_narrows_the_range_but_never_moves_the_middle(feed, monkeypatch):
    feed(300)
    wide, tight = _rows(), _rows()
    nowcast.bring_up_to_date("Delhi", "pm25", wide, 100.0)
    monkeypatch.setattr(nowcast, "_table", lambda: {"shares": {"pm25": SHARES}, "widths": {"pm25": {k: 0.5 for k in SHARES}}})
    nowcast.bring_up_to_date("Delhi", "pm25", tight, 100.0)
    a, b = wide[4], tight[4]
    assert b["value"] == a["value"] and tight[:4] == _rows()[:4]
    assert a["low"] < b["low"] < b["value"] < b["high"] < a["high"]
    assert math.log1p(b["high"]) - math.log1p(b["value"]) == pytest.approx(
        0.5 * (math.log1p(a["high"]) - math.log1p(a["value"])), abs=0.002)


def test_the_learned_width_holds_four_in_five():
    rng = np.random.default_rng(2)
    n = 4000
    rows = pd.DataFrame({"parameter": "pm25", "gap": 1, "h": 2, "date": pd.Timestamp("2026-01-05"), "blend": 50.0,
                         "blend_low": 20.0, "blend_high": 125.0, "actual": np.expm1(np.log1p(50.0) + rng.normal(0, 0.2, n))})
    middle = np.full(n, 50.0)
    widths = lc.fit_width(rows, middle)
    assert widths["pm25"]["1-2"] < 0.5
    scored = lc.score_width(rows, middle, widths)[0]
    assert scored["held"] == pytest.approx(0.8, abs=0.01) and scored["width"] < scored["width_before"] / 2


def test_the_reasons_add_up_to_the_whole_difference():
    rng = np.random.default_rng(1)
    names = [f for g in drivers.GROUPS.values() for f in g]
    asked = pd.DataFrame(rng.normal(size=(5, len(names))), columns=names)
    usual = pd.DataFrame(0.0, index=asked.index, columns=drivers.WEATHER)
    predict = lambda r: (r["wind"] * r["rain"] + r["lag1"] ** 2 + r["temp"]).to_numpy()
    parts = drivers.explain(predict, asked, usual)
    assert np.allclose(parts.sum(axis=1), predict(asked))
    assert np.allclose(parts["temperature and humidity"], asked["temp"])


def test_a_dry_day_in_a_dry_season_is_ordinary():
    days = pd.date_range("2026-01-01", periods=31)
    rows = pd.DataFrame({"city": "Delhi", "target_date": days, "rain": [0.0] * 28 + [40.0] * 3,
                         **{c: 5.0 for c in drivers.WEATHER if c != "rain"}})
    assert drivers.ordinary(rows, rows.iloc[[10]])["rain"].item() == 0


def _daily(values, end="2026-12-22"):
    return pd.DataFrame({"city": "Delhi", "parameter": "pm25", "date": pd.date_range(end=end, periods=len(values)), "mean": values})


def _issued(start="2026-12-21", value=100.0):
    return pd.DataFrame(_rows(start, value)).assign(city="Delhi", parameter="pm25", method="blend")


def test_a_published_forecast_is_filled_in_later_and_never_rewritten():
    first = ledger.update(None, _issued(), _daily([90.0], end="2026-12-20"))
    assert first["actual"].isna().all() and (first["start"] == 90).all()
    again = ledger.update(first, _issued(value=500.0), _daily([90.0, 110.0], end="2026-12-21"))
    assert len(again) == 7 and (again["value"] == 100).all()
    assert again["actual"].iloc[0] == 110


def test_a_few_days_are_called_too_few():
    led = ledger.update(None, _issued(), _daily([90.0, 110.0], end="2026-12-21"))
    got = ledger.summary(led)
    assert got["scored"] == 1 and not got["enough"] and ledger.warnings(led) == []
    assert got["error_removed_pct"] == 50.0


@pytest.fixture
def four_days_late(monkeypatch):
    end = tools._daily()["date"].max().date()
    monkeypatch.setattr(tools, "_today", lambda: end + timedelta(days=4))


def test_the_chart_reaches_past_today_when_the_archive_is_late(four_days_late):
    rows = json.loads(tools.get_forecast_for_chart("Delhi", "pm25", 3))["forecast"]
    assert [r["days_from_today"] for r in rows] == [-3, -2, -1, 0, 1, 2, 3]


def test_the_outlook_gives_the_index_for_each_day_ahead(four_days_late):
    out = json.loads(tools.get_outlook("delhi", 3))
    assert out["city"] == "Delhi" and [d["days_from_today"] for d in out["outlook"]] == [1, 2, 3]
    for d in out["outlook"]:
        assert d["aqi_low"] <= d["aqi"] <= d["aqi_high"]
        assert set(d["why"]["effect_pct"]) == set(drivers.GROUPS)


def test_all_seven_days_are_shown_with_how_each_did_in_the_test(four_days_late):
    days = json.loads(tools.get_outlook("Delhi", 7))["outlook"]
    assert [d["days_from_today"] for d in days] == list(range(1, 8))
    assert all(d["tested"]["right_category_pct"] > d["tested"]["same_as_today_pct"] for d in days)


def test_a_day_that_did_not_pass_the_test_is_never_shown(four_days_late, monkeypatch):
    monkeypatch.setattr(nowcast, "shown_days", lambda behind=0: 2)
    assert [d["days_from_today"] for d in json.loads(tools.get_outlook("Delhi", 7))["outlook"]] == [1, 2]


@pytest.mark.parametrize("behind,reach", [(5, 7), (7, 6), (9, 4), (10, 0)])
def test_a_later_archive_reaches_less_far_and_an_untested_one_not_past_today(monkeypatch, behind, reach):
    end = date.fromisoformat(json.loads(tools._get_forecast_unanchored("Delhi", "pm25", 13))["last_date"])
    monkeypatch.setattr(tools, "_today", lambda: end + timedelta(days=behind))
    last = max(r["date"] for r in tools._live_forecast("Delhi", "pm25")["forecast"])
    assert last == str(end + timedelta(days=behind + reach))


def test_no_index_is_given_past_the_day_the_particle_forecast_ends(four_days_late, monkeypatch):
    whole = tools._live_forecast

    def shorter(city, parameter):
        raw = whole(city, parameter)
        return {**raw, "forecast": raw["forecast"][:-3]} if parameter == "pm25" else raw
    monkeypatch.setattr(tools, "_live_forecast", shorter)
    assert len(json.loads(tools.get_outlook("Delhi", 7))["outlook"]) == 4


def test_the_correction_covers_seven_days_however_late_the_archive():
    got = json.loads(lc.TABLE.read_text())
    assert all(f"{g}-{g + n}" in got["shares"]["pm25"] for g in range(1, lc.MAX_GAP + 1) for n in range(1, 8) if g + n <= 13)


def test_the_outlook_refuses_an_unknown_city_and_a_forecast_that_has_run_out(monkeypatch):
    assert "error" in json.loads(tools.get_outlook("Atlantis"))
    end = tools._daily()["date"].max().date()
    monkeypatch.setattr(tools, "_today", lambda: end + timedelta(days=30))
    assert "error" in json.loads(tools.get_outlook("Delhi"))


def test_reasons_made_from_older_data_are_not_shown_with_a_newer_forecast(four_days_late, monkeypatch):
    old = [{**r, "made_from": "2026-01-01"} for r in tools._drivers()]
    monkeypatch.setattr(tools, "_drivers", lambda: old)
    assert all("why" not in r for r in json.loads(tools.get_forecast("Delhi", "pm25", 3))["forecast"])


@pytest.mark.parametrize("now,said", [(500, "better"), (1, "worse")])
def test_the_outlook_compares_index_with_index_and_hands_over_no_bare_levels(four_days_late, monkeypatch, now, said):
    snapshot = {"live_index": {"aqi": now, "category": "x", "dominant": "pm25", "as_of": "t", "stations": 9}}
    monkeypatch.setattr(tools, "get_city_snapshot", lambda city: json.dumps(snapshot))
    out = json.loads(tools.get_outlook("Delhi", 1))
    assert out["index_now"]["aqi"] == now and out["outlook"][0]["compared_with_now"] == said
    assert "now_24h_estimate" not in json.dumps(out) and "forecast_had_expected" not in json.dumps(out)


def test_a_citys_track_record_is_its_own_and_the_yearly_test_says_whose_it_is():
    everyone, one = (json.loads(tools.get_track_record(c)) for c in ("", "Shillong"))
    assert 0 < one["published"]["waiting"] < everyone["published"]["waiting"]
    assert one["published"]["covers"] == "Shillong" and everyone["published"]["covers"] == "all cities together"
    assert "not Shillong alone" in one["year_long_test"]["covers"]
    assert everyone["year_long_test"]["covers"] == "all cities together"
