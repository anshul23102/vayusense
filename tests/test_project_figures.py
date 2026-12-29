"""The figures the site and the README give about the project match what they describe."""
import json
import re
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

from agents.agent import data_analyst_agent, root_agent
from app.main import app
from vayudata.count import count

ROOT = Path(__file__).resolve().parents[1]
SIZE = json.loads((ROOT / "benchmark" / "archive_size.json").read_text())
LANDING = (ROOT / "app" / "templates" / "landing.html").read_text()
README = (ROOT / "README.md").read_text()
NUMBERS = {2: "two", 3: "three", 4: "four", 16: "sixteen", 17: "seventeen", 18: "eighteen", 19: "nineteen"}


def test_a_reading_is_one_value_and_missing_ones_do_not_count(tmp_path):
    for i, values in enumerate([[1.0, None, 2.0], [3.0]]):
        (tmp_path / str(i)).mkdir()
        pd.DataFrame({"value": values, "datetime": [f"2026-01-0{i + 1}T00:00:00+05:30"] * len(values)}).to_parquet(
            tmp_path / str(i) / "a.parquet")
    assert count(tmp_path) == {"raw_readings": 3, "counted_through": "2026-01-02"}


def test_the_reading_count_is_the_same_everywhere():
    n, millions = SIZE["raw_readings"], SIZE["raw_readings"] // 10**6
    assert f'js-archive-readings-full">{n:,}<' in LANDING and f'js-archive-readings">{millions}M<' in LANDING
    assert f"{millions}M+ raw sensor readings" in README and f"more than {millions} million raw" in README
    archive = TestClient(app).get("/api/benchmark").json()["archive"]
    assert archive["raw_readings"] == n > archive["clean_hours"] > 0


def test_the_number_of_agents_and_tools_is_right():
    agents, tools = len(root_agent.sub_agents), len(data_analyst_agent.tools)
    assert f"<b>{agents}</b> AI agents" in LANDING and f"{NUMBERS[agents].title()} AI agents" in LANDING
    assert f"{NUMBERS[agents]}-agent AI pipeline" in README and f"using {NUMBERS[tools]} tools" in README
    named = re.search(r"using \w+ tools, choosing.*", README).group(0)
    assert all(f"`{t.__name__}`" in named for t in data_analyst_agent.tools)
