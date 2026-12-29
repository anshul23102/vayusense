"""Advice for one person's situation: any mix of people and plans, never softer for someone at
risk or in worse air, always with a source, and never softened by the model."""
import logging
from itertools import combinations
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agents import personal_advice as advice
from agents import situation
from app import main

client = TestClient(main.app)
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _no_limits_and_fixed_air(monkeypatch):
    main._ask_hits.clear()
    main._advice_hits.clear()
    level = lambda key, label, aqi: {"aqi": aqi, "category": main.aqi_category(aqi), "dominant": "pm25", "source": "live",
                                     "advice": {"key": key, "label": label, "raised_by": None}}
    monkeypatch.setattr(main, "_air_for_advice", lambda city: {
        "now": level("poor", "Poor", 250), "tomorrow": {**level("moderate", "Moderately polluted", 150), "range": [110, 190]}})


def _model(monkeypatch, **reply):
    seen = []

    async def answer(prompt):
        seen.append(prompt)
        return {"who": [], "doing": "none", "day": "none", "other_condition": "", "note": [], **reply}
    monkeypatch.setattr(situation, "_generate", answer)
    return seen


def _busy(monkeypatch):
    async def fail(prompt):
        raise TimeoutError
    monkeypatch.setattr(situation, "_generate", fail)


def test_every_step_and_sign_names_a_passage_that_exists():
    ids = {s[4] for s in advice.STEPS} | {s[2] for s in advice.SIGNS} | {advice.OZONE_STEP[0]}
    for i in ids:
        assert advice._source(i)["title"] and advice._source(i)["url"].startswith("https://")


def test_every_mix_gets_advice_that_never_softens():
    groups = [[], *([p] for p in advice.PEOPLE), *(list(c) for c in combinations(advice.PEOPLE, 2))]
    for plan in advice.PLANS:
        for who in groups:
            scores = [advice.verdict_for(who, plan, level) for level in advice.LEVELS]
            assert scores == sorted(scores), (who, plan)                                # worse air
            healthy = [advice.verdict_for([], plan, level) for level in advice.LEVELS]
            assert all(a >= b for a, b in zip(scores, healthy)), (who, plan)            # more risk
            for level in advice.LEVELS:
                got = advice.advise(who, plan, level)
                assert got["headline"] and "112" in got["emergency"]
                assert len(got["steps"]) <= advice.MOST_STEPS
                assert got["steps"] or advice.LEVELS.index(level) < 2, (who, plan, level)
        assert advice.verdict_for(["asthma"], plan, "severe") == 3


def test_the_health_ministrys_line_is_kept():
    # above 200: no running for anyone, and people at higher risk cut time outside
    for level in ("poor", "very_poor", "severe"):
        assert advice.verdict_for([], "exercise", level) == 3
        assert advice.verdict_for(["pregnant"], "walk", level) >= 2


def test_two_conditions_are_stricter_than_one_and_it_says_whose_rule_that_is():
    one, two = (advice.advise(w, "walk", "moderate") for w in (["asthma"], ["asthma", "pregnant"]))
    assert two["verdict"] > one["verdict"]
    assert any("VayuSense's own rule" in w for w in two["why"])
    assert any("do not list this" in w for w in advice.advise(["diabetes"], "walk", "moderate")["why"])


def test_no_mask_is_suggested_for_a_small_child():
    assert not any("N95" in s["text"] for s in advice.advise(["under5"], "walk", "severe")["steps"])
    assert any("N95" in s["text"] for s in advice.advise([], "walk", "severe")["steps"])


@pytest.mark.parametrize("text, who, doing", [
    ("My mother is 68 years old with COPD and wants to walk in the park", {"older", "lung"}, "walk"),
    ("I am pregnant with asthma and ride a scooter", {"pregnant", "asthma"}, "ride"),
    ("my 3 year old has no asthma", {"under5"}, None),
    ("meri dadi ko dama hai", {"older", "asthma"}, None),
    ("I don't smoke, going for a run", set(), "exercise"),
    ("10 year old with diabetes, football", {"child", "diabetes"}, "exercise"),
])
def test_plain_words_are_understood_without_a_model(text, who, doing):
    got = advice.read_words(text)
    assert (set(got["who"]), got["doing"]) == (who, doing)


AGES = {"under5", "child", "older"}


@pytest.mark.parametrize("text, age", [
    ("My mother is 68 and has asthma. She wants to walk to the market.", "older"), ("I'm 72", "older"), ("I am 65, want to jog", "older"),
    ("My dad, 70, has COPD", "older"), ("my father (81) wants to walk", "older"), ("mother 68 asthma", "older"),
    ("She does not smoke and is 68", "older"), ("he's almost 75 now", "older"), ("Ramesh is 70", "older"), ("aged 66", "older"),
    ("age: 63, diabetic", "older"), ("she is sixty eight", "older"), ("my uncle just turned sixty", "older"), ("she is in her late 70s", "older"),
    ("someone over 60", "older"), ("65-year-old man", "older"), ("80 years, heart patient", "older"), ("meri maa 68 saal ki hai", "older"),
    ("papa ki umar 70 hai", "older"), ("her blood pressure is high and she is 68", "older"), ("My aunt is 60", "older"),
    ("Priya is 9 and wants to play", "child"), ("he is 17", "child"), ("ten year old playing football", "child"), ("beta 8 saal ka hai", "child"),
    ("Aarav is 3", "under5"), ("two year old at the park", "under5"), ("18 months old", "under5"),
    ("he will be 70 soon", "older"), ("my 7yo has a football match", "child"), ("he is 2.5 years old", "under5")])
def test_an_age_is_understood_however_it_is_written(text, age):
    assert set(advice.read_words(text)["who"]) & AGES == {age}


@pytest.mark.parametrize("text", [
    "The AQI in Delhi is 68, can I walk?", "PM2.5 is 68", "it is 68 today", "the temperature is 9", "she is 68 kg", "my wife is 5 months pregnant",
    "the market is 10 km away", "my office is 10 minutes away", "her oxygen is 92", "his weight is 70", "I am 35 and healthy", "I am 59",
    "my wife is 30", "we are 4 friends", "run at 6 pm", "I have lived here for 8 years", "she is one of the runners", "his BP is 90", "my father 10 km walk",
    "I walk 70 minutes", "a 5 km run", "is 100% humidity bad", "she is 18", "the meeting is at 7",
    "The risk is 3 out of 5?", "is 65 a safe index?", "my bus is 5 stops away", "the ride is 15 rupees"])
def test_other_numbers_are_not_taken_for_ages(text):
    assert not set(advice.read_words(text)["who"]) & AGES


def test_two_ages_are_both_understood():
    assert set(advice.read_words("my kids are 3 and 7")["who"]) == {"under5", "child"}


def test_a_missed_age_no_longer_softens_the_advice_without_a_model(monkeypatch):
    _busy(monkeypatch)
    got = client.post("/api/advice", json={"city": "Delhi", "text": "My mother is 68 and has asthma. She wants to walk to the market."}).json()
    assert got["who"] == ["older", "asthma"] and got["read_by"] == "words" and got["headline"] == "Stay indoors"


@pytest.mark.parametrize("text, urgent", [
    ("my dad has chest pain", True), ("I can\u2019t breathe", True), ("her lips are turning blue", True),
    ("he fainted", True), ("no chest pain, just a cough", False), ("I want to walk", False)])
def test_an_emergency_is_noticed(text, urgent):
    assert advice.is_urgent(text) is urgent


def test_an_emergency_never_waits_for_the_model(monkeypatch):
    seen = _model(monkeypatch)
    got = client.post("/api/advice", json={"city": "Delhi", "text": "my father has chest pain"}).json()
    assert got["urgent"] and not seen
    # and nothing beside it says the air is fine
    assert got["headline"] == "Get medical help now" and not (got["steps"] or got["signs"] or got["why"] or got["note"])


def test_chosen_buttons_need_no_model(monkeypatch):
    seen = _model(monkeypatch)
    got = client.post("/api/advice", json={"city": "delhi", "who": ["heart", "nonsense"], "doing": "exercise"}).json()
    assert got["who"] == ["heart"] and got["verdict"] == 3 and got["note"] == [] and not seen


def test_typed_words_set_the_people_the_plan_and_the_day(monkeypatch):
    _model(monkeypatch, who=[{"group": "other", "words": "sickle cell disease"}], other_condition="sickle cell disease", doing="walk", day="tomorrow",
           note=["Take a shaded path away from the main road."])
    got = client.post("/api/advice", json={"city": "Delhi", "text": "I have sickle cell disease, park tomorrow"}).json()
    assert (got["who"], got["doing"], got["day"]) == (["other"], "walk", "tomorrow")
    assert "sickle cell disease" in got["why"][0] and got["note"] and got["read_by"] == "ai"


def test_the_model_cannot_soften_the_verdict_or_play_doctor(monkeypatch):
    good = "Ask the school to hold practice in the hall."
    _model(monkeypatch, who=[{"group": "asthma", "words": "asthma"}], doing="exercise", note=[
        "It is safe to run for a while.", "You can go jogging after lunch.", "Take two puffs of salbutamol first.",
        "Pollution is 37% lower there.", "See https://example.com for more.", good])
    got = client.post("/api/advice", json={"city": "Delhi", "text": "asthma, football practice"}).json()
    assert got["verdict"] == 3
    assert situation.keep(["It is safe to run. " + good], 3, []) == [good]
    assert not any(w in " ".join(got["note"]) for w in ("safe", "jogging", "salbutamol", "37", "http"))


def test_a_group_the_model_cannot_quote_is_not_believed(monkeypatch):
    _model(monkeypatch, who=[{"group": "smoker", "words": "smoker"}, {"group": "pregnant", "words": "7 months pregnant"}, "heart"])
    got = client.post("/api/advice", json={"city": "Delhi", "text": "I am 7 months pregnant and ride a bike"}).json()
    assert got["who"] == ["pregnant"]


def test_the_note_is_asked_for_in_the_visitors_language():
    assert "Hinglish" in situation._language("Meri dadi ko dama hai, kal shaadi me jana hai")
    assert "English." in situation._language("I have asthma") and "Devanagari" in situation._language("\u092e\u0941\u091d\u0947 \u0926\u092e\u093e \u0939\u0948")


@pytest.mark.parametrize("line", [
    "She should only go out if she truly needs to.", "Kal bahar ja sakti hain.", "\u0906\u092a \u092c\u093e\u0939\u0930 \u091c\u093e \u0938\u0915\u0924\u0947 \u0939\u0948\u0902\u0964",
    "\u0ba8\u0bc0\u0b99\u0bcd\u0b95\u0bb3\u0bcd"])
def test_a_note_is_not_softer_in_any_language_it_is_shown_in(line):
    assert situation.keep([line], 3, []) == []


def test_without_a_model_the_words_are_still_used(monkeypatch):
    _busy(monkeypatch)
    got = client.post("/api/advice", json={"city": "Delhi", "text": "I am pregnant and want to go for a run"}).json()
    assert got["read_by"] == "words" and got["who"] == ["pregnant"] and got["verdict"] == 3
    got = client.post("/api/advice", json={"city": "Delhi", "text": "zxcv qwerty"}).json()
    assert got["read_by"] == "nothing" and got["headline"]


def test_nothing_typed_is_logged_or_cached(monkeypatch, caplog):
    _busy(monkeypatch)
    with caplog.at_level(logging.DEBUG):
        r = client.post("/api/advice", json={"city": "Delhi", "text": "my secretword and asthma"})
    assert "secretword" not in caplog.text and r.headers["cache-control"] == "no-store"
    assert client.get("/api/advice?text=asthma").status_code in (404, 405)       # never in an address


def test_bad_requests_and_limits(monkeypatch):
    _busy(monkeypatch)
    assert client.post("/api/advice", json={"city": "Atlantis"}).status_code == 404
    assert client.post("/api/advice", json={"city": "Delhi", "text": "x" * 301}).status_code == 422
    codes = [client.post("/api/advice", json={"city": "Delhi", "text": "asthma"}).status_code for _ in range(main.ASK_RATE_LIMIT + 1)]
    assert codes[-1] == 429 and codes[0] == 200
    assert client.post("/api/advice", json={"city": "Delhi", "who": ["asthma"]}).status_code == 200   # buttons still work


def test_the_page_says_where_typed_words_go():
    page = client.get("/city/delhi").text
    assert "sent to Google's Gemini" in page and 'id="advOut"' in page and "/static/advice.js" in page
    assert "Storage" not in (ROOT / "app/static/advice.js").read_text()
