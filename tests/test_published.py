"""The daily refresh publishes a pinned copy of the data; the image downloads exactly that copy."""
import json
from pathlib import Path

import pandas as pd
import pytest
import yaml

from vayudata import published

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def repo(tmp_path):
    for name in published.FILES:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"new {name}".encode())
    return tmp_path


def _copies(repo):
    return {f"{published.RAW}/abc123/{name}": (repo / name).read_bytes() for name in published.FILES}


def test_the_pinned_files_replace_the_ones_in_the_repository(repo):
    published.pin("abc123", root=repo)
    remote = _copies(repo)
    for name in published.FILES:
        (repo / name).write_text("old")
    assert published.fetch(root=repo, get=remote.__getitem__) == "abc123"
    assert all((repo / n).read_bytes() == f"new {n}".encode() for n in published.FILES)


def test_a_file_that_does_not_match_its_pin_changes_nothing(repo):
    published.pin("abc123", root=repo)
    remote = _copies(repo)
    remote[f"{published.RAW}/abc123/{published.FILES[-1]}"] = b"tampered"
    for name in published.FILES:
        (repo / name).write_text("old")
    with pytest.raises(ValueError):
        published.fetch(root=repo, get=remote.__getitem__)
    assert all((repo / n).read_text() == "old" for n in published.FILES)


def test_without_a_pin_the_repository_copy_is_used(tmp_path):
    assert published.fetch(root=tmp_path, get=None) is None


def _tables(end="2026-12-21", series=200, blend=180, value=50.0, last="2026-12-28"):
    daily = pd.DataFrame({"city": ["Delhi"], "date": pd.to_datetime([end])})
    bench = {"series": [{"mae": {"naive": 1.0, **({"blend": 1.0} if i < blend else {})}}
                        for i in range(series)]}
    forecasts = pd.DataFrame({"method": "blend", "date": pd.date_range(end=last, periods=7).astype(str),
                              "value": value, "low": value - 10, "high": value + 10})
    return daily, forecasts, bench


def test_complete_forecasts_are_fit_to_publish():
    published.check(*_tables())


@pytest.mark.parametrize("wrong", [
    {"series": 100}, {"blend": 20}, {"last": "2026-12-25"}, {"value": float("nan")}])
def test_incomplete_forecasts_are_refused(wrong):
    with pytest.raises(ValueError):
        published.check(*_tables(**wrong))


def test_the_data_in_the_repository_is_fit_to_publish():
    published.check(*published.tables(ROOT))


def test_the_image_downloads_the_pinned_data():
    text = (ROOT / "deploy/Dockerfile").read_text()
    assert text.index("COPY . .") < text.index("python -m vayudata.published fetch")


def test_the_workflow_runs_daily_and_publishes_only_after_the_checks():
    text = (ROOT / ".github/workflows/refresh.yml").read_text()
    flow = yaml.safe_load(text)
    minute, hour, *rest = flow[True]["schedule"][0]["cron"].split()  # YAML reads "on" as true
    assert rest == ["*", "*", "*"] and "workflow_dispatch" in flow[True]
    order = [text.index(s) for s in ("vayudata.published fetch", "vayudata.build", "refresh_check",
                                     "vayudata.published check", "vayudata.smoke", "refs/heads/data",
                                     "vayudata.published pin", "HEAD:main")]
    assert order == sorted(order)
    assert flow["defaults"]["run"]["shell"] == "bash"   # pipefail, so a refused check stops the run
    assert "-f origin HEAD:main" not in text and "skip" not in text.split("Publish")[1]
