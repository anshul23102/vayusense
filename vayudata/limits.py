"""Thresholds for the quality rules. Canonical units: CO mg/m3, everything else ug/m3.

These are chosen limits, not regulatory ones. Each says what it rests on, so it can be argued
with.
"""

# Above this a reading is treated as impossible.
IMPOSSIBLE_ABOVE = {
    "pm25": 2000,  # the project's earlier filter; twice a BAM-1020's standard 0-1000 range
    "pm10": 2000,  # same
    "no2": 1000,   # about five times India's 1-hour peaks seen in this data
    "so2": 2000,   # about ten times India's 80 ug/m3 24-hour standard, times two
    "o3": 800,     # above the worst ozone episodes on record (about 600-700 ug/m3)
    "co": 100,     # about 25 times India's 4 mg/m3 1-hour standard
}
# Particle monitors in India are mostly beta-attenuation instruments with a standard range of
# 0-1000 ug/m3 (Met One BAM-1020 specification); readings at the top of that range are "at
# least this much".
AT_LIMIT = {"pm25": 985, "pm10": 985}
# A spike must jump by more than this, and by more than SPIKE_TIMES the station's usual
# hour-to-hour change. Chosen so ordinary rush-hour swings do not qualify.
SPIKE_FLOOR = {"pm25": 150, "pm10": 250, "no2": 100, "so2": 80, "o3": 100, "co": 4}
SPIKE_TIMES = 8
STUCK_HOURS = 6
# Neighbour rule: needs this many other stations, which agree with each other, and a gap of
# more than both NEIGHBOUR_FLOOR and twice their median.
NEIGHBOUR_MIN = 3
NEIGHBOUR_FLOOR = {"pm25": 100, "pm10": 150, "no2": 80, "so2": 50, "o3": 80, "co": 3}
