"""Weather risk classification. Pure functions, no I/O.

Boundary convention (documented in the README):
- A value equal to a lower bound belongs to the higher category
  (35 mph wind is High, 0.25 in/hr rain is High).
- Wind of 55 mph or more is No Travel.
- Rain above 1.00 and snow above 3.0 are No Travel, so exactly 1.00 and
  exactly 3.0 are still Severe.
- Load rules use strictly greater than (30,000 lb and 40,000 lb exactly
  do not trigger them).
"""

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = 0, 1, 2, 3, 4
LEVEL_NAMES = ["Low", "Moderate", "High", "Severe", "No Travel"]


def wind_level(mph):
    if mph >= 55:
        return NO_TRAVEL
    if mph >= 45:
        return SEVERE
    if mph >= 35:
        return HIGH
    if mph >= 25:
        return MODERATE
    return LOW


def rain_level(in_per_hr):
    if in_per_hr > 1.00:
        return NO_TRAVEL
    if in_per_hr >= 0.50:
        return SEVERE
    if in_per_hr >= 0.25:
        return HIGH
    if in_per_hr >= 0.10:
        return MODERATE
    return LOW


def snow_level(in_per_hr):
    if in_per_hr > 3.0:
        return NO_TRAVEL
    if in_per_hr >= 2.0:
        return SEVERE
    if in_per_hr >= 1.0:
        return HIGH
    if in_per_hr >= 0.5:
        return MODERATE
    return LOW


def classify(wind_mph, rain_in_hr, snow_in_hr, load_lb):
    """Overall risk for one checkpoint.

    Takes the worst of wind, rain and snow, after applying the load rules
    to the wind level.
    """
    wind = wind_level(wind_mph)

    if 45 <= wind_mph < 55 and load_lb > 30000:
        wind = NO_TRAVEL
    elif 35 <= wind_mph < 45 and load_lb > 40000:
        wind = max(wind, SEVERE)

    rain = rain_level(rain_in_hr)
    snow = snow_level(snow_in_hr)
    level = max(wind, rain, snow)
    return {
        "level": level,
        "label": LEVEL_NAMES[level],
        "wind": wind,
        "rain": rain,
        "snow": snow,
    }
