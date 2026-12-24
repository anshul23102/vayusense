"""What gets deployed, and whether the README still describes it."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read(name):
    return (ROOT / name).read_text()


def test_the_server_does_not_install_pytorch():
    assert not re.search(r"(?m)^torch\b", read("requirements.txt"))
    assert re.search(r"(?m)^torch==", read("ml/requirements-ml.txt"))


def test_the_app_serves_its_pages_without_pytorch():
    code = (
        "import sys; sys.modules['torch'] = None\n"
        "from fastapi.testclient import TestClient\n"
        "from app.main import app\n"
        "c = TestClient(app)\n"
        "for u in ['/', '/dashboard', '/city/delhi', '/api/trust?city=Delhi',\n"
        "          '/api/forecast?city=Delhi&parameter=pm25&days=3',\n"
        "          '/api/forecast_bench?city=Delhi&parameter=pm25', '/api/analysis?city=Delhi']:\n"
        "    assert c.get(u).status_code == 200, u\n"
    )
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]


def test_render_asks_for_both_keys_without_storing_them():
    for key in ("GOOGLE_API_KEY", "OPENAQ_API_KEY"):
        assert re.search(rf"- key: {key}\s*\n\s*sync: false", read("render.yaml")), key


def test_readme_names_only_tools_that_exist():
    from agents.agent import data_analyst_agent, health_advisor_agent

    real = {t.__name__ for agent in (data_analyst_agent, health_advisor_agent) for t in agent.tools}
    named = set(re.findall(r"`((?:get|list|retrieve)_\w+)", read("README.md")))
    assert named - real == set()


def test_readme_describes_the_current_hosting():
    text = read("README.md")
    assert "never been used" not in text
    assert "deployed on Google Cloud Run" not in text
    assert "vayusense-kggf.onrender.com" in text
    assert "OPENAQ_API_KEY" in text
