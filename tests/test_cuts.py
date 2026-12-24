"""Features that did not serve the question "can I trust this number" stay gone."""
import pytest
from fastapi.testclient import TestClient

from agents import agent
from app.main import app

client = TestClient(app)


@pytest.mark.parametrize("url", [
    "/api/impact?city=Delhi", "/api/solutions?category=good", "/api/advisory?city=Delhi",
    "/api/advisory/all", "/api/monthly?city=Delhi", "/api/wind-grid", "/api/city-coords",
    "/city/delhi/card.png"])
def test_removed_endpoints_are_gone(url):
    assert client.get(url).status_code == 404


def test_the_chat_cannot_quote_cigarette_figures():
    names = [getattr(t, "__name__", "") for t in agent.data_analyst_agent.tools]
    assert "get_human_impact" not in names
    assert "cigarette" not in (agent.data_analyst_agent.instruction + agent.health_advisor_agent.instruction).lower()


@pytest.mark.parametrize("url", ["/", "/dashboard", "/city/delhi"])
def test_no_page_mentions_cigarettes_or_a_share_card(url):
    text = client.get(url).text.lower()
    assert "cigarette" not in text and "card.png" not in text
