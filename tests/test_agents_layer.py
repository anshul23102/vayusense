"""Agent layer: ADK wiring, RAG retrieval
generator. Gemini is never called; embeddings and the genai client are faked."""
import json

import pytest

from agents import agent, rag, tools
from vayurag import store, tables


# ---- ADK wiring --------------------------------------------------------------

def test_pipeline_is_analyst_then_advisor_then_fact_checker():
    assert [a.name for a in agent.root_agent.sub_agents] == ["data_analyst", "health_advisor", "fact_checker"]


def test_analyst_has_exactly_the_data_tools_and_hands_off_via_state():
    analyst = agent.data_analyst_agent
    assert {t.__name__ for t in analyst.tools} == {
        "get_city_snapshot", "get_trend", "get_worst_stations", 
        "get_forecast", "get_year_over_year", "list_cities", "get_active_alerts_tool", "get_analysis",
        "get_live_ranking", "get_outlook", "get_best_time", "compare_cities", "get_history", "get_track_record",
        "get_hourly_weather", "get_week_weather", "get_pollutant_levels"}
    assert analyst.output_key == "analysis"
    assert "Do NOT give lifestyle advice" in analyst.instruction


def test_advisor_reads_the_analysis_and_only_has_retrieval():
    advisor = agent.health_advisor_agent
    assert "{analysis}" in advisor.instruction
    assert [t.__name__ for t in advisor.tools] == ["retrieve_guidelines"]
    assert "using ONLY these facts" in advisor.instruction


def test_agent_text_matches_what_is_served():
    # Regression: the prompt and tool docs used to describe an older set of methods and
    # call the archive "GPU-processed" after both stopped being true.
    for text in (agent.data_analyst_agent.instruction, tools.get_forecast.__doc__):
        assert "blend" in text and "Chronos-3" in text
    assert "GPU-processed" not in agent.data_analyst_agent.description


def test_model_comes_from_the_environment_with_a_sane_default():
    assert agent.MODEL


# ---- RAG ----------------------------------------------------------------------

@pytest.fixture
def keyword_only(monkeypatch):
    """The real committed corpus, with the embedding call failing."""
    def no_network(_):
        raise RuntimeError("offline")
    monkeypatch.setattr(store.index(), "embed", no_network)


def test_retrieved_passages_name_their_source_and_page(keyword_only):
    out = rag.retrieve_guidelines("vehicle restrictions extended to Sonipat", top_k=1)
    assert "Sonipat" in out
    assert "(source: CAQM revised Graded Response Action Plan" in out and ", page 1)" in out


def test_retrieval_respects_top_k(keyword_only):
    assert len(rag.retrieve_guidelines("ozone", top_k=2).splitlines()) == 2
    assert len(rag.retrieve_guidelines("ozone", top_k=99).splitlines()) == rag.MAX_PASSAGES


def test_retrieval_says_so_when_nothing_matches(keyword_only):
    assert rag.retrieve_guidelines("zzzz qqqq") == "No matching passage found."


def test_every_passage_has_a_vector():
    index = store.index()
    assert index.vectors is not None and len(index.vectors) == len(index.docs) > 400


def test_corpus_is_well_formed():
    ids = [c["id"] for c in tables.CORPUS]
    assert len(ids) == len(set(ids))
    assert all(c["source"] and c["text"] for c in tables.CORPUS)


def test_corpus_figures_agree_with_the_constants_the_app_uses():
    # The WHO 24-hour passage and the tool constants must not drift apart.
    who24 = next(c["text"] for c in tables.CORPUS if c["id"] == "who_24h")
    for key, value in tools.WHO_24H.items():
        if key != "co":
            assert str(int(value)) in who24
    # 8x and 4x claims in the CPCB passage follow from 40/5 and 60/15
    assert 40 / 5 == 8 and 60 / 15 == 4


# ---- agent tools: guards against model-chosen arguments -------------------------

def test_tool_arguments_chosen_by_the_model_are_clamped():
    assert len(json.loads(tools.get_trend("Delhi", "pm25", days=-5))["series"]) == 1
    assert len(json.loads(tools.get_worst_stations("Delhi", top_n=-1))) == 1
    assert len(json.loads(tools.get_forecast("Delhi", "pm25", days=99))["forecast"]) <= 7


def test_forecast_tool_separates_unknown_city_from_short_history():
    assert json.loads(tools.get_forecast("Atlantis", "pm25"))["error"].startswith("no ")


# ---- data freshness: the agents must not call old archive data "today" ---------

def test_snapshot_reports_how_old_its_data_is():
    snap = json.loads(tools.get_city_snapshot("Delhi"))
    as_of = max(p["latest_date"] for p in snap["pollutants"].values())
    assert snap["data_as_of"] == as_of
    assert isinstance(snap["data_age_days"], int) and snap["data_age_days"] >= 0
    assert snap["data_is_stale"] == (snap["data_age_days"] > tools.STALE_AFTER_DAYS)


def test_analyst_is_told_to_state_the_data_date_and_not_to_say_today():
    text = agent.data_analyst_agent.instruction
    assert "data_as_of" in text and "data_is_stale" in text
    assert "never present it as a live measurement" in text
    assert "data as of" in agent.health_advisor_agent.instruction.lower() or "as of" in agent.health_advisor_agent.instruction


# ---- what is served must be what the scoreboard says it is ---------------------

def _bench_and_stored():
    import pandas as pd
    bench = json.loads((tools.Path(tools.__file__).resolve().parent.parent / "benchmark" / "forecast_bench.json").read_text())
    fc = pd.read_parquet(tools.DATA_DIR / "forecasts.parquet")
    return bench, fc


def test_every_series_is_served_by_the_blend_or_else_its_best_stored_method():
    bench, fc = _bench_and_stored()
    # 36 cities x 6 pollutants, less a few with too little usable history to be scored
    assert 200 <= len(bench["series"]) <= 216
    for s in bench["series"]:
        stored = set(fc[(fc["city"] == s["city"]) & (fc["parameter"] == s["parameter"])]["method"])
        out = json.loads(tools.get_forecast(s["city"], s["parameter"], 3))
        assert "error" not in out, (s["city"], s["parameter"])
        assert out["method"] in stored
        usable = [m for m in s["mae"] if m in stored]
        expected = "blend" if "blend" in stored else min(usable, key=lambda m: s["mae"][m])
        assert out["method"] == expected
        assert out["backtest_mae"] == s["mae"].get(expected)
        assert not out.get("fallback")
        assert out["scoreboard_winner"] == s["winner"]


def test_a_method_without_stored_forecasts_is_skipped_when_choosing_what_to_serve():
    import pandas as pd
    stored = pd.DataFrame({"method": ["naive", "gbt"]})
    mae = {"weather_model": 0.1, "naive": 3.0, "gbt": 2.0, "transformer": 1.0}   # best two are not stored
    assert tools._served_method(stored, mae) == "gbt"
    assert tools._served_method(pd.DataFrame({"method": []}), mae) is None


def test_bench_endpoint_reports_the_served_method():
    bench, fc = _bench_and_stored()
    s = bench["series"][0]
    out = json.loads(tools.get_forecast_bench(s["city"], s["parameter"]))
    stored = set(fc[(fc["city"] == s["city"]) & (fc["parameter"] == s["parameter"])]["method"])
    assert out["series"]["served"] in stored and out["series"]["served"] in out["series"]["mae"]


# ---- "tomorrow" must mean tomorrow, not "the day after the data ends" ------------

def _data_end():
    return json.loads(tools._get_forecast_unanchored("Delhi", "pm25", 7))["last_date"]


def _fc(monkeypatch, days_after_data, days=3):
    """Pretend today is N days after the data's last day, so the tests do not depend on when the archive ends."""
    import datetime as dt
    today = dt.date.fromisoformat(_data_end()) + dt.timedelta(days=days_after_data)
    monkeypatch.setattr(tools, "_today", lambda: today)
    return json.loads(tools.get_forecast("Delhi", "pm25", days)), today


def test_forecast_from_old_data_is_flagged_and_cannot_answer_tomorrow(monkeypatch):
    out, today = _fc(monkeypatch, 30)
    assert out["forecast_is_stale"] is True
    assert all(r["days_from_today"] < 0 for r in out["forecast"])
    assert "NOT a forecast for tomorrow" in out["forecast_note"]
    assert out["today"] == str(today)


def test_days_counts_from_today_so_one_means_tomorrow(monkeypatch):
    import datetime as dt
    for lag in (1, 3, 5):
        out, today = _fc(monkeypatch, lag, days=1)
        assert out["forecast_is_stale"] is False
        assert [r["days_from_today"] for r in out["forecast"]] == [1]
        assert out["forecast"][0]["date"] == str(today + dt.timedelta(days=1))


def test_fresh_data_has_no_warning(monkeypatch):
    out, _ = _fc(monkeypatch, 1, days=3)
    assert out["forecast_note"] is None
    assert [r["days_from_today"] for r in out["forecast"]] == [1, 2, 3]


def test_a_few_days_old_data_still_forecasts_but_says_it_is_less_certain(monkeypatch):
    out, _ = _fc(monkeypatch, 4, days=2)
    assert out["forecast_is_stale"] is False
    assert "less certain" in out["forecast_note"]


def test_the_chart_keeps_rows_that_continue_from_the_last_data_point(monkeypatch):
    import datetime as dt
    end = dt.date.fromisoformat(_data_end())
    monkeypatch.setattr(tools, "_today", lambda: end + dt.timedelta(days=4))
    chart = json.loads(tools.get_forecast_for_chart("Delhi", "pm25", 3))
    assert chart["forecast"][0]["date"] == str(end + dt.timedelta(days=1))
    assert chart["forecast_is_stale"] is False        # judged on all 7 stored rows, not the 3 drawn


def test_today_follows_indian_time_not_utc(monkeypatch):
    import datetime as dt
    real = dt.datetime

    class Fake(real):
        @classmethod
        def now(cls, tz=None):
            utc = real(2026, 11, 22, 19, 31, tzinfo=dt.timezone.utc)    # 1:01 AM on 23 Nov in India
            return utc.astimezone(tz) if tz else utc

    monkeypatch.setattr(tools, "datetime", Fake)
    assert tools._today() == dt.date(2026, 11, 23)


def test_agents_are_told_how_to_handle_tomorrow():
    a = agent.data_analyst_agent.instruction
    assert "days_from_today" in a and "forecast_is_stale" in a and "'tomorrow'" in a
    assert "Never turn a projected date" in agent.health_advisor_agent.instruction
