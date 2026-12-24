import re
from pathlib import Path

import pytest

from app.main import city_aqi

PAGES = ["index.html", "summary.html", "landing.html"]


@pytest.mark.parametrize("page", PAGES)
def test_no_page_still_speaks_the_us_index(page):
    html = (Path("app/templates") / page).read_text()
    assert not re.findall(r"US EPA|EPA-method|[Hh]azardous|[Uu]nhealthy", html)


@pytest.mark.parametrize("page", ["index.html", "landing.html"])
def test_page_bands_match_the_server(page):
    html = (Path("app/templates") / page).read_text()
    for low, high, key in [(0, 50, "good"), (51, 100, "satisfactory"), (101, 200, "moderate"),
                           (201, 300, "poor"), (301, 400, "very_poor")]:
        assert f"[{low},{high},'{key}'" in html


def test_ranking_rows_carry_the_category_key_for_colouring():
    row = city_aqi(city="Delhi")["ranking"][0]
    assert row["key"] in {"good", "satisfactory", "moderate", "poor", "very_poor", "severe"}


@pytest.mark.parametrize("page", ["index.html", "summary.html"])
def test_alert_badge_shows_the_category_name_not_its_key(page):
    html = (Path("app/templates") / page).read_text()
    assert "a.severity.replace('_',' ').toUpperCase()" in html
