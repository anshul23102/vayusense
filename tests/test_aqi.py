"""India's National Air Quality Index (CPCB). Breakpoints from the government's
launch release: https://www.pib.gov.in/newsite/printrelease.aspx?relid=110654"""
import pytest

from agents.aqi import ARCHIVE_UNITS, category, overall_aqi, pollutant_aqi, to_cpcb_unit


@pytest.mark.parametrize("param,value,unit,expected", [
    ("pm25", 30, "ugm3", 50), ("pm25", 31, "ugm3", 51), ("pm25", 45, "ugm3", 75),
    ("pm25", 60, "ugm3", 100), ("pm25", 90, "ugm3", 200), ("pm25", 120, "ugm3", 300),
    ("pm25", 250, "ugm3", 400),
    ("pm10", 100, "ugm3", 100), ("pm10", 250, "ugm3", 200), ("pm10", 430, "ugm3", 400),
    ("no2", 80, "ugm3", 100), ("no2", 180, "ugm3", 200),
    ("o3", 100, "ugm3", 100), ("o3", 168, "ugm3", 200),
    ("so2", 80, "ugm3", 100), ("so2", 380, "ugm3", 200),
    ("co", 1.0, "mgm3", 50), ("co", 2.0, "mgm3", 100), ("co", 10, "mgm3", 200),
])
def test_published_breakpoints(param, value, unit, expected):
    assert pollutant_aqi(param, value, unit) == expected


def test_a_value_between_two_printed_bands_is_rounded_not_dropped():
    assert pollutant_aqi("pm25", 30.4, "ugm3") == 50
    assert pollutant_aqi("pm25", 30.5, "ugm3") == 51


def test_above_the_last_breakpoint_is_severe_and_stops_at_500():
    assert pollutant_aqi("pm25", 251, "ugm3") == 401
    assert pollutant_aqi("pm25", 999, "ugm3") == 500


def test_unknown_or_negative_returns_none():
    assert pollutant_aqi("xyz", 10, "ugm3") is None
    assert pollutant_aqi("pm25", -1, "ugm3") is None


def test_gas_units_are_converted_to_the_table_units():
    assert round(to_cpcb_unit("no2", 100, "ppb")) == 188
    assert round(to_cpcb_unit("co", 1, "ppm"), 2) == 1.15


def test_overall_is_the_worst_sub_index():
    aqi, dominant, subs = overall_aqi({"pm25": 90, "pm10": 100, "no2": 20}, ARCHIVE_UNITS)
    assert aqi == 200 and dominant == "pm25" and set(subs) == {"pm25", "pm10", "no2"}


@pytest.mark.parametrize("concs", [
    {"pm25": 90, "no2": 20},                 # only two pollutants
    {"no2": 20, "so2": 10, "o3": 30},        # no particulate matter
])
def test_no_index_without_three_pollutants_and_particulate_matter(concs):
    with pytest.raises(ValueError):
        overall_aqi(concs, ARCHIVE_UNITS)


def test_category_names_and_bounds():
    assert [category(a)["label"] for a in (50, 51, 101, 201, 301, 401)] == [
        "Good", "Satisfactory", "Moderately polluted", "Poor", "Very poor", "Severe"]
    assert category(150)["key"] == "moderate" and category(350)["key"] == "very_poor"


def test_archive_units_cover_all_params():
    assert set(ARCHIVE_UNITS) == {"pm25", "pm10", "no2", "o3", "so2", "co"}
    assert ARCHIVE_UNITS["co"] == "mgm3"
