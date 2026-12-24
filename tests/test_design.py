"""Design audit: what the pages no longer carry, and what replaced it."""
import pytest
from fastapi.testclient import TestClient

from app import live
from app.main import app

client = TestClient(app)


def page(path):
    return client.get(path).text


def test_level_strip_stays_on_the_archive_when_the_headline_does(monkeypatch):
    thin = {"concs": {"pm25": {"value": 40.0, "unit": "µg/m³"}},
            "last_updated": "2026-12-24T09:30:00+00:00", "stations": 1}
    monkeypatch.setattr(live, "get_live_city", lambda city: None)
    before = client.get("/api/snapshot?city=Delhi").json()
    monkeypatch.setattr(live, "get_live_city", lambda city: thin)
    after = client.get("/api/snapshot?city=Delhi").json()
    assert after["pollutants"]["pm25"] == before["pollutants"]["pm25"]


@pytest.mark.parametrize("path", ["/dashboard", "/city/delhi"])
def test_no_ranked_list_or_side_rail(path):
    text = page(path)
    for gone in ("India's cities, ranked", "citiesTable", "see full ranking", "storyRail",
                 "mobileChapter", "aqiRank", "Right now</div>"):
        assert gone not in text, gone


def test_dashboard_shows_every_city_on_one_board():
    text = page("/dashboard")
    assert 'id="cityBoard"' in text and 'id="jumps"' in text
    assert 'class="alertRow"' not in text


def test_city_page_states_each_level_once_above_the_pollutant_cards():
    text = page("/city/delhi")
    assert 'id="kpis"' not in text
    assert 'id="trust"' in text and 'id="pollGrid"' in text


@pytest.mark.parametrize("path", ["/", "/dashboard", "/city/delhi"])
def test_cards_do_not_tilt_under_the_cursor(path):
    text = page(path)
    assert "rotateY(" not in text and "TILT_SELECTOR" not in text


def test_landing_page_does_not_call_old_data_current():
    text = page("/")
    for claim in ("worst right now", "right now at", "leads today", "tracked live", "full ranking"):
        assert claim not in text, claim


def test_calendar_year_buttons_wrap_on_a_phone():
    assert 'id="calYears" style="display:flex;flex-wrap:wrap' in page("/city/delhi")
