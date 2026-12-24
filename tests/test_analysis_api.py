from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_a_city_gets_its_change_its_spells_and_its_warnings():
    body = client.get("/api/analysis?city=delhi").json()
    assert body["city"] == "Delhi"
    assert any(t["parameter"] == "pm25" for t in body["trends"])
    assert all(e["city"] == "Delhi" for e in body["episodes"])
    assert {a["days_ahead"] for a in body["warnings"]} == {1, 2, 3}
    assert body["warning_record"]["1"]["model"]["precision"] > 0


def test_an_unknown_city_is_refused():
    assert client.get("/api/analysis?city=Atlantis").status_code == 404
