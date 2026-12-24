"""Every figure in an answer must come from the tool results behind it."""
from agents.checker import check

EVIDENCE = ['{"daily_mean": 92.4, "who_24h_guideline": 15, "times_who_limit": 6.2, '
            '"latest_date": "2026-08-19", "precision": 0.671}']


def test_figures_in_the_evidence_pass_including_rounded_ones():
    answer = "As of 19 August 2026, PM2.5 is 92 µg/m³, about 6x the WHO limit of 15."
    assert check(answer, EVIDENCE) == {"checked": 5, "unsupported": []}


def test_an_invented_figure_is_reported():
    assert check("PM2.5 is 140 µg/m³ today.", EVIDENCE)["unsupported"] == ["140"]


def test_a_fraction_may_be_quoted_as_a_percentage():
    assert check("67% of warnings came true.", EVIDENCE)["unsupported"] == []


def test_names_and_standard_periods_are_not_figures():
    answer = "1. Wear an N95 mask.\n2. PM10, NO2 and O3 use 24-hour or 8-hour means; PM2.5 too."
    assert check(answer, EVIDENCE) == {"checked": 0, "unsupported": []}


def test_thousands_separators_are_read_as_one_number():
    assert check("4,200,000 deaths", ["about 4200000 premature deaths"])["unsupported"] == []


def test_exponents_in_units_are_not_figures():
    answer = r"60 $\mu\text{g/m}^3$, or 60 µg/m^{3}."
    assert check(answer, ["60"]) == {"checked": 2, "unsupported": []}


def test_a_clock_time_from_the_data_is_not_a_missing_figure():
    seen = ["{'as_of': '2026-12-24T09:30:00+00:00', 'pm25': 365.6}"]
    assert check("At 09:30 UTC PM2.5 was 365.6.", seen)["unsupported"] == []


def test_a_clock_time_the_data_does_not_have_is_still_flagged():
    seen = ["{'as_of': '2026-12-24T09:30:00+00:00'}"]
    assert check("Readings were taken at 14:45.", seen)["unsupported"] == ["14", "45"]
