"""The structured hand-off between the two agents, and the analysis tool."""
import json
from types import SimpleNamespace

from agents import agent, checker, tools


def _ctx(state=None):
    return SimpleNamespace(state={} if state is None else state)


def test_each_tool_result_is_handed_on_as_a_fact():
    ctx = _ctx()
    agent.start_turn(ctx)
    agent.record_fact(SimpleNamespace(name="get_city_snapshot"), {"city": "Delhi"}, ctx, '{"daily_mean": 92.4}')
    assert json.loads(ctx.state["facts"]) == [
        {"tool": "get_city_snapshot", "args": {"city": "Delhi"}, "result": {"daily_mean": 92.4}}]


def test_facts_do_not_carry_over_to_the_next_question():
    ctx = _ctx({"facts": '[{"tool": "old"}]'})
    agent.start_turn(ctx)
    assert ctx.state["facts"] == "[]"


def test_both_agents_are_wired_to_the_hand_off():
    analyst = agent.data_analyst_agent
    assert analyst.before_agent_callback is agent.start_turn
    assert analyst.after_tool_callback is agent.record_fact
    assert "{facts?}" in agent.health_advisor_agent.instruction
    assert tools.get_analysis in [t.__wrapped__ for t in analyst.tools]


def test_analysis_tool_gives_the_weather_adjusted_change_and_the_record():
    out = json.loads(tools.get_analysis("delhi"))
    pm25 = next(t for t in out["changes"] if t["parameter"] == "pm25")
    assert {"adjusted_pct", "observed_pct", "verdict", "stations"} <= set(pm25)
    assert out["warning_record_one_day_ahead"]["precision"] > 0.5
    assert out["warnings"] and "has_passed" in out["warnings"][0]
    assert len(out["latest_very_poor_spells"]) <= 3


def test_analysis_tool_rejects_an_unknown_city():
    assert "error" in json.loads(tools.get_analysis("Atlantis"))


def test_evidence_is_the_tool_results_and_the_question():
    response = SimpleNamespace(response={"result": '{"daily_mean": 92.4}'})
    events = [
        SimpleNamespace(author="user", content=SimpleNamespace(parts=[SimpleNamespace(text="Is 150 bad?")]),
                        get_function_responses=lambda: []),
        SimpleNamespace(author="data_analyst", content=None, get_function_responses=lambda: [response]),
        SimpleNamespace(author="health_advisor", content=SimpleNamespace(parts=[SimpleNamespace(text="It is 999.")])),
    ]
    assert checker.check("150 and 92, not 999.", checker.evidence(events))["unsupported"] == ["999"]


def test_the_forecast_says_what_its_range_means():
    weather = tools.range_note("weather_model")
    other = tools.range_note("damped_trend")
    assert "4 times in 5" in weather
    assert "not a confidence interval" in other
    assert json.loads(tools.get_forecast("Pune", "pm25", 3))["range_note"]
