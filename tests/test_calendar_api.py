from app.main import _daily_overall, calendar_api

VALID = {"good", "satisfactory", "moderate", "poor", "very_poor", "severe"}


def test_daily_overall_shape():
    days = _daily_overall("Delhi")
    assert len(days) >= 300          # Delhi archive: 2025-02-19 onward
    assert days == sorted(days, key=lambda d: d["date"])
    assert all(isinstance(d["aqi"], int) and d["aqi"] > 0 for d in days[:50])
    assert all(d["key"] in VALID for d in days[:50])


def test_calendar_year_filter():
    out = calendar_api(city="Delhi", year=2025)
    assert out["year"] == 2025
    assert len(out["days"]) >= 300
    assert all(d["date"].startswith("2025-") for d in out["days"])
    assert 2025 in out["years_available"]
    assert out["basis"] == "CPCB-method daily AQI from the archive"


def test_calendar_multi_year_city():
    out = calendar_api(city="Chennai", year=2022)
    assert {2022, 2025, 2026}.issubset(set(out["years_available"]))
    assert len(out["days"]) >= 100
    assert all(d["date"].startswith("2022-") for d in out["days"])


def test_years_that_only_measured_pm25_have_no_index():
    # CPCB needs three pollutants; the 2023 and 2024 archive holds PM2.5 alone
    out = calendar_api(city="Chennai", year=2024)
    assert out["days"] == [] and 2024 not in out["years_available"]


def test_calendar_unknown_city():
    out = calendar_api(city="Atlantis", year=2025)
    assert out.status_code == 404
    assert b"Atlantis" in out.body
