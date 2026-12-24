"""Standard values and headline figures, transcribed by hand from the sources.

Guideline tables lose their rows and columns when text is pulled out of a PDF,
so these say each value in a sentence. tests/test_agents_layer.py checks them
against the limits the app uses."""

CORPUS = [
    {
        "id": "who_pm25_annual",
        "source": "WHO Global Air Quality Guidelines, 2021",
        "text": "WHO's 2021 annual guideline value for PM2.5 is 5 micrograms per cubic metre "
                "(µg/m3) -- half the previous 2005 guideline of 10 µg/m3.",
    },
    {
        "id": "who_co_24h",
        "source": "WHO Global Air Quality Guidelines, 2021",
        "text": "WHO's 2021 guidelines introduced a new 24-hour guideline value for carbon "
                "monoxide (CO) of 4 mg/m3, with an interim target of 7 mg/m3. The existing "
                "8-hour (10 mg/m3), 1-hour (35 mg/m3) and 15-minute (100 mg/m3) levels were "
                "carried over unchanged.",
    },
    {
        "id": "who_pm10_annual",
        "source": "WHO Global Air Quality Guidelines, 2021",
        "text": "WHO's 2021 annual guideline value for PM10 is 15 µg/m3, a 25% reduction "
                "from the 2005 guideline of 20 µg/m3.",
    },
    {
        "id": "who_no2_annual",
        "source": "WHO Global Air Quality Guidelines, 2021",
        "text": "WHO's 2021 annual guideline value for nitrogen dioxide (NO2) is 10 µg/m3, "
                "four times lower than the previous 2005 guideline of 40 µg/m3.",
    },
    {
        "id": "who_o3",
        "source": "WHO Global Air Quality Guidelines, 2021",
        "text": "WHO's ozone (O3) guideline is 100 µg/m3 for an 8-hour mean, with a "
                "60 µg/m3 peak-season mean.",
    },
    {
        "id": "who_24h",
        "source": "WHO Global Air Quality Guidelines, 2021 (24-hour values)",
        "text": "WHO's 2021 24-hour guideline values: PM2.5 15 µg/m3, PM10 45 µg/m3, "
                "NO2 25 µg/m3, SO2 40 µg/m3, O3 100 µg/m3 (8-hour).",
    },
    {
        "id": "who_burden",
        "source": "WHO, ambient (outdoor) air quality and health fact sheet",
        "text": "Ambient (outdoor) air pollution is estimated to have caused 4.2 million "
                "premature deaths worldwide in 2019, with 89% of those deaths occurring "
                "in low- and middle-income countries.",
    },
    {
        "id": "who_coverage",
        "source": "WHO, ambient (outdoor) air quality and health fact sheet",
        "text": "In 2019, 99% of the world's population was living in places where WHO "
                "air quality guideline levels were not met.",
    },
    {
        "id": "who_causes",
        "source": "WHO, ambient (outdoor) air quality and health fact sheet",
        "text": "Of outdoor air pollution related premature deaths, 68% were due to "
                "ischaemic heart disease and stroke, 14% due to chronic obstructive "
                "pulmonary disease, 14% due to acute lower respiratory infections, and "
                "4% due to lung cancers.",
    },
    {
        "id": "cpcb_pm25",
        "source": "CPCB National Ambient Air Quality Standards (NAAQS), 2009",
        "text": "India's National Ambient Air Quality Standards set PM2.5 at 40 µg/m3 "
                "annual and 60 µg/m3 24-hour -- 8x and 4x looser than WHO's 2021 "
                "guideline, respectively.",
    },
    {
        "id": "cpcb_pm10",
        "source": "CPCB National Ambient Air Quality Standards (NAAQS), 2009",
        "text": "India's NAAQS for PM10: 60 µg/m3 annual, 100 µg/m3 24-hour.",
    },
    {
        "id": "cpcb_no2",
        "source": "CPCB National Ambient Air Quality Standards (NAAQS), 2009",
        "text": "India's NAAQS for nitrogen dioxide (NO2): 40 µg/m3 annual (industrial/"
                "residential zones), 80 µg/m3 24-hour.",
    },
    {
        "id": "cpcb_so2",
        "source": "CPCB National Ambient Air Quality Standards (NAAQS), 2009",
        "text": "India's NAAQS for sulphur dioxide (SO2): 50 µg/m3 annual (industrial/"
                "residential zones), 80 µg/m3 24-hour.",
    },
    {
        "id": "cpcb_co",
        "source": "CPCB National Ambient Air Quality Standards (NAAQS), 2009",
        "text": "India's NAAQS for carbon monoxide (CO): 2 mg/m3 over an 8-hour mean, "
                "4 mg/m3 over a 1-hour mean.",
    },
    {
        "id": "cpcb_o3",
        "source": "CPCB National Ambient Air Quality Standards (NAAQS), 2009",
        "text": "India's NAAQS for ozone (O3): 100 µg/m3 over an 8-hour mean, 180 µg/m3 "
                "over a 1-hour mean.",
    },
    {
        "id": "who_vs_cpcb",
        "source": "Comparison: WHO 2021 guideline vs CPCB NAAQS 2009",
        "text": "A city can be legally compliant with India's air quality standards "
                "(CPCB NAAQS) while still being multiple times above WHO's 2021 "
                "health-based guideline -- the two are not measuring the same bar.",
    },
]
