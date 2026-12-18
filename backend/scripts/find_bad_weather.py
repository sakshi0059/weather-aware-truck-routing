"""Find where and when the forecast is rough, to pick a good demo trip.

Run from the backend folder:  python scripts/find_bad_weather.py
Uses only Open-Meteo. Prints the worst hour per place for the next 7 days.
"""
import requests

PLACES = {
    "Snoqualmie Pass, WA": (47.42, -121.41),
    "Stevens Pass, WA": (47.74, -121.09),
    "Donner Summit, CA": (39.32, -120.33),
    "Rock Springs, WY": (41.59, -109.20),
    "Laramie, WY": (41.31, -105.59),
    "Casper, WY": (42.87, -106.31),
    "Cheyenne, WY": (41.14, -104.82),
    "Great Falls, MT": (47.50, -111.30),
    "Bismarck, ND": (46.81, -100.78),
    "Fargo, ND": (46.88, -96.79),
    "Rapid City, SD": (44.08, -103.23),
    "Sioux Falls, SD": (43.55, -96.73),
    "Minneapolis, MN": (44.98, -93.27),
    "Duluth, MN": (46.79, -92.10),
    "Amarillo, TX": (35.22, -101.83),
    "Flagstaff, AZ": (35.20, -111.65),
    "Denver, CO": (39.74, -104.99),
    "Buffalo, NY": (42.89, -78.88),
    "Erie, PA": (42.13, -80.09),
    "Chicago, IL": (41.88, -87.63),
}

names = list(PLACES)
resp = requests.get(
    "https://api.open-meteo.com/v1/forecast",
    params={
        "latitude": ",".join(str(PLACES[n][0]) for n in names),
        "longitude": ",".join(str(PLACES[n][1]) for n in names),
        "hourly": "wind_speed_10m,snowfall,rain,showers",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timezone": "UTC",
        "forecast_days": 7,
    },
    timeout=60,
)
resp.raise_for_status()
rows = []
for name, data in zip(names, resp.json()):
    h = data["hourly"]
    wi = max(range(len(h["time"])), key=lambda i: h["wind_speed_10m"][i])
    si = max(range(len(h["time"])), key=lambda i: h["snowfall"][i] or 0)
    rows.append((h["wind_speed_10m"][wi], name, h["time"][wi], h["snowfall"][si] or 0, h["time"][si]))

print(f"{'Place':22} {'max wind mph':>12}  {'when (UTC)':16} {'max snow in/hr':>14}  when (UTC)")
for wind, name, wt, snow, st in sorted(rows, reverse=True):
    print(f"{name:22} {wind:12.0f}  {wt:16} {snow:14.2f}  {st}")
print("\nRisk starts at 25 mph wind (Moderate) and 0.5 in/hr snow (Moderate).")
