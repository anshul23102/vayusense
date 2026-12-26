"""Nobody looks at this project every week, so it has to survive a bad download, a new year,
a retired model and a data file that is wrong."""
from pathlib import Path

import pandas as pd
import pytest
import requests
import yaml

from vayuanalysis import run as analysis
from vayudata import published, smoke, watch

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"


class Reply:
    def __init__(self, code, content=b"data"):
        self.status_code, self.content = code, content

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code), response=self)


def test_a_busy_file_server_is_asked_again():
    replies, slept = [Reply(503), Reply(429), Reply(200)], []
    assert published._download("u", get=lambda *a, **k: replies.pop(0), sleep=slept.append) == b"data"
    assert len(slept) == 2 and slept[1] > slept[0]


def test_a_missing_file_fails_at_once():
    slept = []
    with pytest.raises(requests.HTTPError):
        published._download("u", get=lambda *a, **k: Reply(404), sleep=slept.append)
    assert slept == []


def test_a_server_that_stays_down_is_given_up_on():
    with pytest.raises(requests.HTTPError):
        published._download("u", get=lambda *a, **k: Reply(503), sleep=lambda s: None)


@pytest.mark.parametrize("latest, years", [("2026-12-22", (2025, 2026)), ("2027-01-03", (2025, 2026)),
                                           ("2027-07-10", (2025, 2026)), ("2027-10-01", (2026, 2027))])
def test_a_new_year_is_compared_only_once_most_of_it_has_been_measured(latest, years):
    assert analysis.trend_years(pd.Timestamp(latest)) == years


class App:
    """An app where one path misbehaves."""
    def __init__(self, bad="", code=200):
        self.bad, self.code = bad, code

    def get(self, path):
        code = self.code if self.bad and path.startswith(self.bad) else 200
        body = [f"C{i}" for i in range(36)] if path == "/api/cities" else {"trends": [1]}
        return type("R", (), {"status_code": code, "json": lambda self: body})()


def test_data_every_city_works_with_is_fit():
    assert smoke.problems(App()) == []


@pytest.mark.parametrize("path, code", [("/api/snapshot", 404), ("/api/aqi", 500), ("/dashboard", 500), ("/city/", 404)])
def test_data_that_breaks_a_page_is_not_published(path, code):
    assert smoke.problems(App(path, code))


GOOD = {"data_age_days": 5, "source": "live"}


def _site(snapshot=GOOD, answer=None, health=200):
    def ask(path, question=None):
        if path == "/healthz":
            return health, {}
        return (200, snapshot) if question is None else (200, answer or {"answer": "Yes, it will be better."})
    return ask


def test_a_healthy_site_raises_nothing():
    assert watch.problems(_site(), sleep=lambda s: None) == []


@pytest.mark.parametrize("site, word", [
    (_site(health=503), "not answering"),
    (_site({**GOOD, "data_age_days": 20}), "20 days old"),
    (_site({**GOOD, "source": "archive"}), "live readings"),
    (_site(answer={"answer": "data only", "plain": True}), "chat"),
    (_site(answer={"error": "x"}), "chat")])
def test_the_daily_check_names_what_is_wrong(site, word):
    found = watch.problems(site, sleep=lambda s: None)
    assert len(found) == 1 and word in found[0]


def _load(name):
    return yaml.safe_load((WORKFLOWS / name).read_text())


def test_a_failed_night_gets_a_second_chance_and_schedules_stay_on():
    refresh, check = _load("refresh.yml"), _load("site-check.yml")
    assert len(refresh[True]["schedule"]) == 2            # yaml reads the key "on" as True
    text = (WORKFLOWS / "site-check.yml").read_text()
    # GitHub turns schedules off after 60 days without a commit
    assert "refresh.yml/enable" in text and "site-check.yml/enable" in text
    assert check["permissions"]["actions"] == "write"


def test_new_data_is_judged_by_the_app_not_by_tests_that_expect_old_days():
    steps = " ".join(s.get("run", "") for s in _load("refresh.yml")["jobs"]["refresh"]["steps"])
    assert "vayudata.smoke" in steps and "pytest" not in steps


def test_every_package_is_pinned_where_the_site_is_built():
    assert "-r requirements.lock" in (ROOT / "deploy" / "Dockerfile").read_text()
    lock = (ROOT / "requirements.lock").read_text().splitlines()
    wanted = [l.split("[")[0].split("==")[0] for l in (ROOT / "requirements.txt").read_text().splitlines()
              if l and not l.startswith("#")]
    pinned = {l.split("==")[0].split("[")[0] for l in lock if "==" in l and not l.lstrip().startswith("#")}
    assert set(wanted) <= pinned and len(pinned) > 50


def test_the_last_stand_in_is_a_name_google_keeps_current():
    from agents import model
    assert model.FALLBACKS[-1].endswith("-latest")
