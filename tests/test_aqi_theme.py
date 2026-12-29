"""The page takes its colours from the AQI, and stays readable at every level."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).resolve().parents[1]
node = shutil.which("node") or "/opt/homebrew/bin/node"
LEVELS = [0, 25, 50, 75, 100, 150, 200, 250, 300, 350, 400, 450, 500]
TEXT, DIM, INK = (243, 246, 253), (169, 180, 208), (11, 18, 38)      # INK: words on the accent button


def _themes(tmp_path):
    """Every theme, with the severity colours the page itself uses."""
    page = (ROOT / "app/templates/index.html").read_text()
    colours = "".join(re.search(rf"^{start}.*$", page, re.M)[0] + "\n" for start in (
        "const RAMP=", "const BANDS=", r"function bandOf\(", r"function severityColor\("))
    script = tmp_path / "t.js"
    script.write_text("const window={};\n" + (ROOT / "app/static/aqi-theme.js").read_text() + colours +
                      f"console.log(JSON.stringify({LEVELS}.map(a=>window.aqiThemeFor(a,severityColor(a)))"
                      ".concat([window.aqiThemeFor(null)])))")
    out = subprocess.run([node, str(script)], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _light(c):
    c = [v / 255 for v in c]
    c = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in c]
    return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]


def _contrast(a, b):
    a, b = sorted((_light(a), _light(b)))
    return (b + .05) / (a + .05)


def test_text_and_accents_can_be_read_at_every_level(tmp_path):
    for level, t in zip(LEVELS + [None], _themes(tmp_path)):
        brightest = [b + (g - b) * t["glowAlpha"] for b, g in zip(t["bg"], t["glow"])]
        for ground in (t["bg"], t["panel"], brightest):
            assert _contrast(TEXT, ground) >= 7 and _contrast(DIM, ground) >= 4.5, level
            assert _contrast(t["accent"], ground) >= 4.5, level
        assert _contrast(INK, t["accent"]) >= 4.5, level


def test_the_background_itself_changes_from_band_to_band(tmp_path):
    themes = dict(zip(LEVELS, _themes(tmp_path)))
    grounds = [themes[a]["bg"] for a in (25, 75, 150, 250, 350, 450)]
    for a, b in zip(grounds, grounds[1:]):
        assert max(abs(x - y) for x, y in zip(a, b)) >= 4
    assert themes[25]["glowAlpha"] < themes[250]["glowAlpha"] < themes[450]["glowAlpha"]


@pytest.mark.parametrize("path", ["/", "/dashboard", "/city/delhi"])
def test_no_page_draws_falling_particles(path):
    text = TestClient(app).get(path).text
    assert 'id="haze"' not in text and "nightFactor" not in text


@pytest.mark.parametrize("path", ["/dashboard", "/city/delhi"])
def test_the_pages_with_a_city_follow_its_index(path):
    text = TestClient(app).get(path).text
    assert "/static/aqi-theme.js" in text and "applyAqiTheme(aqi,[r,g,b])" in text
    css = text[text.index("<style>"):text.index("</style>")]
    assert not re.search(r"rgba\((157,193,255|127,176,255)", css)      # a fixed blue would not follow


def test_both_pages_give_a_band_the_same_colour(tmp_path):
    out = []
    for name in ("index.html", "summary.html"):
        page = (ROOT / "app/templates" / name).read_text()
        parts = [re.search(r"^const RAMP=.*$", page, re.M)[0]]
        if name == "index.html":
            parts += [re.search(p, page, re.M)[0] for p in (r"^const BANDS=.*$", r"^function bandOf\(.*$")]
        start = page.index("function severityColor(")
        parts.append(page[start:page.index("let ATMOSPHERE_RGB")])
        script = tmp_path / (name + ".js")
        script.write_text("\n".join(parts) + f"\nconsole.log(JSON.stringify({LEVELS + [51, 101, 201, 301, 401]}.map(severityColor)))")
        got = subprocess.run([node, str(script)], capture_output=True, text=True)
        assert got.returncode == 0, got.stderr
        out.append(json.loads(got.stdout))
    assert out[0] == out[1]
