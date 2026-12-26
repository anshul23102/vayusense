import pytest

from app import main
from app.main import alerts_api


@pytest.fixture
def two_cities(monkeypatch):
    """Clean or late data can leave no alert at all, so the filter gets its own."""
    monkeypatch.setattr(main, "get_active_alerts", lambda: [{"city": "Delhi"}, {"city": "Pune"}])


def test_alerts_api_shape():
    out = alerts_api()
    assert "alerts" in out and "count" in out and "generated_at" in out
    assert out["count"] == len(out["alerts"])


def test_alerts_api_city_filter(two_cities):
    all_alerts = alerts_api()
    some_city = all_alerts["alerts"][0]["city"]
    filtered = alerts_api(city=some_city)
    assert filtered["count"] >= 1
    assert all(a["city"] == some_city for a in filtered["alerts"])


def test_alerts_api_city_filter_case_insensitive(two_cities):
    all_alerts = alerts_api()
    some_city = all_alerts["alerts"][0]["city"]
    filtered = alerts_api(city=some_city.upper())
    assert filtered["count"] >= 1


def test_alerts_api_unknown_city_is_an_error_not_an_all_clear():
    # an empty list would read as "nothing wrong there" for a city that is not measured
    assert main.alerts_api(city="Nowhereville").status_code == 404
