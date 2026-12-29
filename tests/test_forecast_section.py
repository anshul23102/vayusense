"""The week-ahead section: what the scene is told to draw follows the forecast."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app" / "static" / "forecast.js"
DAY = {"sunrise": "06:00", "sunset": "18:00"}
HOUR = {"temp_c": 25, "feels_c": 25, "rain_mm": 0, "kind": "clear", "sky": "clear sky", "wind_kmh": 10, "wind_deg": 270}
node = shutil.which("node") or "/opt/homebrew/bin/node"


def scene(tmp_path, hour=None, aqi=100, clock=12):
    stub = ("const window={};const document={createElement:()=>({getContext:()=>({})})};\n")
    script = tmp_path / "s.js"
    script.write_text(stub + JS.read_text() + "\nconsole.log(JSON.stringify(window.forecastScene("
                      f"{json.dumps(HOUR | (hour or {}))},{json.dumps(DAY)},{json.dumps(aqi)},{clock})))")
    out = subprocess.run([node, str(script)], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_rain_falls_only_when_forecast_and_harder_when_there_is_more(tmp_path):
    wet = lambda mm: scene(tmp_path, {"kind": "rain", "sky": "rain", "rain_mm": mm})["rain"]
    assert scene(tmp_path)["rain"] == 0 < wet(0.5) < wet(4)


@pytest.mark.parametrize("hour,on,off", [
    ({"temp_c": 43, "feels_c": 45}, "heat", "cold"), ({"temp_c": 4, "feels_c": 2}, "cold", "heat")])
def test_heat_and_cold(tmp_path, hour, on, off):
    got = scene(tmp_path, hour)
    assert got[on] > 0.9 and got[off] == 0


def test_dirtier_air_hides_more_and_an_unknown_index_is_not_drawn_as_dirty(tmp_path):
    assert scene(tmp_path, aqi=60)["haze"] < scene(tmp_path, aqi=250)["haze"] < scene(tmp_path, aqi=430)["haze"]
    assert scene(tmp_path, aqi=None)["haze"] < 0.2


def test_the_sun_follows_the_day_and_rain_leans_with_the_wind(tmp_path):
    assert scene(tmp_path, clock=12)["sun"] > 0.99 and scene(tmp_path, clock=0)["sun"] < 0
    assert scene(tmp_path, {"wind_deg": 270})["wind"] > 0 > scene(tmp_path, {"wind_deg": 90})["wind"]


def test_every_city_page_has_the_section_and_a_still_version():
    text = TestClient(app).get("/city/mumbai").text
    assert 'id="forecast"' in text and 'href="#forecast"' in text and "/static/forecast.js" in text
    assert "reduceMotion" in JS.read_text()
