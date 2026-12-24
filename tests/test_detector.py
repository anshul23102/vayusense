import numpy as np
import pandas as pd

from vayudata import detector
from vayudata.inject import KINDS, inject
from vayudata.quality import flag


def _city(hours=24 * 120, stations=5, seed=0):
    rng = np.random.default_rng(seed)
    t = pd.date_range("2025-01-01", periods=hours, freq="h")
    base = 80 + 40 * np.sin(2 * np.pi * t.hour / 24) + 20 * np.sin(2 * np.pi * np.arange(hours) / 500)
    frames = [pd.DataFrame({"station_id": s, "city": "A", "parameter": "pm25", "hour": t,
                            "value": base * rng.lognormal(0, 0.12, hours)})
              for s in range(stations)]
    return flag(pd.concat(frames, ignore_index=True))


def test_injection_labels_exactly_the_altered_rows():
    clean = _city()
    for kind in KINDS:
        dirty, labels = inject(clean, [kind], seed=1)
        changed = ~np.isclose(dirty["value"], clean["value"])
        assert labels.any() and (changed == labels.to_numpy()).all(), kind


def test_a_scale_error_is_caught_and_clean_data_mostly_is_not():
    data = _city()
    split = pd.Timestamp("2025-04-01")
    model = detector.fit(data[data.hour < split], trees=60)
    test = data[data.hour >= split].reset_index(drop=True)
    assert model.suspect(test).mean() < 0.03
    dirty = test.copy()
    bad = (dirty.station_id == 2) & dirty.hour.between("2025-04-10", "2025-04-11 23:00")
    dirty.loc[bad, "value"] *= 5
    found = model.suspect(dirty)
    assert found[bad].mean() > 0.9


def test_training_stops_before_the_held_out_months():
    data = _city(hours=24 * 60)
    until = pd.Timestamp("2025-02-01")
    model = detector.fit(data, until=until, trees=10)
    assert model.trained_until < until


def test_series_too_short_for_a_fault_are_skipped_not_crashed_on():
    short = _city(hours=30)
    dirty, labels = inject(short, ["drift"], seed=1)
    assert not labels.any() and dirty["value"].equals(short["value"])
