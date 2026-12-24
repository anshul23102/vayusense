import json
from datetime import date

from agents import alerts


def _snap(data_date: str, age: int):
    return json.dumps({
        "city": "Imphal", "aqi": 180, "aqi_category": "Moderately polluted", "aqi_dominant": "so2",
        "data_as_of": data_date, "data_age_days": age,
        "pollutants": {"so2": {"latest_date": data_date, "times_who_limit": 2.7}},
    })


def _wire(monkeypatch, data_date: str, today: date):
    age = (today - date.fromisoformat(data_date)).days
    monkeypatch.setattr(alerts, "list_cities", lambda: json.dumps(["Imphal"]))
    monkeypatch.setattr(alerts, "get_archive_snapshot", lambda city: _snap(data_date, age))
    monkeypatch.setattr(alerts, "_today", lambda: today)
    monkeypatch.setattr(alerts, "_anomaly_alerts", lambda city: [])


def test_a_city_silent_for_months_raises_no_alert(monkeypatch):
    _wire(monkeypatch, "2025-07-27", date(2026, 12, 24))
    assert alerts.get_active_alerts() == []


def test_a_few_days_old_reading_still_alerts_and_says_its_date(monkeypatch):
    _wire(monkeypatch, "2026-12-20", date(2026, 12, 24))
    found = alerts.get_active_alerts()
    assert {a["type"] for a in found} == {"category_breach", "who_breach"}
    assert all("20 Dec 2026" in a["message"] for a in found)


def test_an_old_pollutant_in_a_current_city_is_left_out(monkeypatch):
    _wire(monkeypatch, "2026-12-20", date(2026, 12, 24))
    snap = json.loads(_snap("2026-12-20", 4))
    snap["pollutants"]["so2"]["latest_date"] = "2025-07-27"
    monkeypatch.setattr(alerts, "get_archive_snapshot", lambda city: json.dumps(snap))
    assert [a["type"] for a in alerts.get_active_alerts()] == ["category_breach"]


def test_a_multi_word_category_still_raises_its_alert(monkeypatch):
    _wire(monkeypatch, "2026-12-20", date(2026, 12, 24))
    found = alerts.get_active_alerts()
    breach = next(a for a in found if a["type"] == "category_breach")
    assert breach["severity"] == "moderate" and "Moderately polluted" in breach["message"]
