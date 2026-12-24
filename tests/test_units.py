"""Unit normalisation. The government feed labelled CO, NO2 and SO2 'ppb' until 7 December
2026 although the values were mg/m3 (CO) and ug/m3 (NO2, SO2); from 8 December the labels are
correct and CO is in ug/m3. Canonical units here: CO mg/m3, everything else ug/m3."""
import pandas as pd
import pytest

from vayudata.units import UnknownUnit, normalise, relabel_milligram_co


def _one(parameter, units, value, provider=None):
    row = {"parameter": parameter, "units": units, "value": value}
    if provider:
        row["provider"] = provider
    return normalise(pd.DataFrame([row])).iloc[0]


@pytest.mark.parametrize("provider", [None, "CPCB", "caaqm", "data.gov.in"])
@pytest.mark.parametrize("parameter, value, unit", [("co", 0.87, "mg/m3"), ("no2", 21.0, "ug/m3"),
                                                    ("so2", 10.0, "ug/m3")])
def test_government_ppb_label_is_wrong_so_values_are_kept(provider, parameter, value, unit):
    out = _one(parameter, "ppb", value, provider)
    assert (out["value"], out["units"]) == (value, unit)


@pytest.mark.parametrize("label", ["\u00b5g/m\u00b3", "\u03bcg/m\u00b3", "ug/m3"])
def test_co_in_micrograms_becomes_milligrams(label):
    out = _one("co", label, 810.0, "CPCB")
    assert out["value"] == pytest.approx(0.81)
    assert out["units"] == "mg/m3"


def test_other_pollutants_in_micrograms_are_unchanged():
    assert _one("pm25", "\u00b5g/m\u00b3", 57.7)["value"] == 57.7


def test_co_in_milligrams_is_unchanged():
    assert _one("co", "mg/m\u00b3", 0.6)["value"] == 0.6


def test_real_ppb_from_another_provider_is_converted():
    assert _one("no2", "ppb", 10.0, "AirNow")["value"] == pytest.approx(10 * 46.01 / 24.45)
    assert _one("co", "ppm", 1.0, "AirNow")["value"] == pytest.approx(28.01 / 24.45)
    assert _one("o3", "ppm", 0.027, "AirNow")["value"] == pytest.approx(27 * 48.00 / 24.45)


@pytest.mark.parametrize("parameter, label, provider", [
    ("pm25", "particles/cm\u00b3", None), ("pm25", "ppb", None), ("o3", "ppb", "CPCB"),
    ("no2", None, None)])
def test_unknown_combination_stops_and_names_it(parameter, label, provider):
    with pytest.raises(UnknownUnit, match=parameter):
        _one(parameter, label, 1.0, provider)


def test_input_is_not_modified():
    df = pd.DataFrame([{"parameter": "co", "units": "ug/m3", "value": 810.0}])
    normalise(df)
    assert df["value"].iloc[0] == 810.0


def test_government_ozone_in_ppm_is_real_ppm():
    # one station, 2022: median 0.0127 "ppm", about 25 ug/m3
    assert _one("o3", "ppm", 0.0127, "CPCB")["value"] == pytest.approx(12.7 * 48.0 / 24.45)


def _co_rows(sensor, month, value, units="\u00b5g/m\u00b3", provider="CPCB"):
    return pd.DataFrame({"sensors_id": sensor, "datetime": f"{month}-05T10:00:00+05:30",
                         "parameter": "co", "units": units, "value": [value] * 3,
                         "provider": provider})


def test_milligram_values_labelled_micrograms_are_relabelled_by_sensor_month():
    frame = pd.concat([_co_rows(1, "2021-11", 1.6), _co_rows(1, "2021-12", 900.0),
                       _co_rows(2, "2021-11", 750.0)], ignore_index=True)
    out = normalise(relabel_milligram_co(frame))
    assert out["value"].round(2).tolist() == [1.6] * 3 + [0.9] * 3 + [0.75] * 3


def test_other_providers_are_not_relabelled():
    frame = _co_rows(1, "2021-11", 1.6, provider="AirNow")
    assert relabel_milligram_co(frame)["units"].iloc[0] == "\u00b5g/m\u00b3"
