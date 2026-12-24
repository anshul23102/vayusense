"""Design audit: what the pages no longer carry, and what replaced it."""
import shutil
import subprocess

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


def test_city_page_sections_use_the_full_width():
    text = page("/city/delhi")
    assert ".sectionHead p{color:var(--dim);font-size:14px;margin-top:4px}" in text
    for capped in ("gap:22px;max-width:560px", 'class="s6"><div class="objCard cardIn"',
                   "line-height:1.6;max-width:520px"):
        assert capped not in text, capped


def test_calendar_shows_more_months_when_there_is_room():
    text = page("/city/delhi")
    assert "function calMonthsShown()" in text


def test_chat_suggestions_can_be_built(tmp_path):
    """A name this function needs was once deleted with the city ranking; the error
    was swallowed and the pollutant cards below silently stopped appearing."""
    node = shutil.which("node") or "/opt/homebrew/bin/node"
    text = page("/city/delhi")
    start = text.index("function computeInitialSuggestions()")
    body = text[start:text.index("function renderAskSuggestions()", start)]
    for city in ("Delhi", "Mumbai"):
        script = tmp_path / f"{city}.js"
        script.write_text(f"const CITY='{city}';\n{body}\nconsole.log(computeInitialSuggestions()[1])")
        out = subprocess.run([node, str(script)], capture_output=True, text=True)
        assert out.returncode == 0, out.stderr
        assert out.stdout.startswith(f"Compare {city} vs ") and f"vs {city} " not in out.stdout


@pytest.mark.parametrize("path,caps", [
    ("/city/delhi", ["max-width:280px"]),
    ("/dashboard", ["max-width:280px", "max-width:520px", 'style="max-width:640px"']),
    ("/", [".lead{color:var(--dim);font-size:17px;max-width:640px"]),
])
def test_no_text_is_capped_to_half_the_page(path, caps):
    text = page(path)
    for cap in caps:
        assert cap not in text, cap


def test_calendar_days_are_tinted_not_solid_blocks():
    text = page("/city/delhi")
    assert "background:${RAMP[d.key]}" not in text
    assert 'class="calDay" style="--c:${RAMP[d.key]};--fill:${calFill(d.key)}%"' in text
