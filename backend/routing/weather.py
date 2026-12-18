"""Open-Meteo hourly forecast lookups for route checkpoints.

Units are requested in mph and inches so risk.py can use them as they are.
Rain is rain + showers (liquid, in/hr). Snow is snowfall (in/hr).
The origin timezone is worked out offline with timezonefinder (no network call).
"""
import hashlib
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import requests
from django.core.cache import cache

from .services import RoutingError

log = logging.getLogger(__name__)

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY = "wind_speed_10m,rain,showers,snowfall"
CHUNK = 40          # locations per request, sent in parallel
TIMEOUT = 30
CACHE_SECONDS = 15 * 60
MAX_FORECAST_DAYS = 15
RETRY_STATUSES = (429, 500, 502, 503, 504)
RETRY_DELAY_S = 1.5


def _key(lat, lon):
    return (round(lat, 2), round(lon, 2))


def _parse_time(text):
    return datetime.strptime(text, "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)


def _cache_key(loc, start_date, end_date):
    return "wx:" + hashlib.md5(f"{loc[0]},{loc[1]},{start_date},{end_date}".encode()).hexdigest()


def _fetch_chunk(chunk, start_date, end_date):
    """One Open-Meteo request for up to CHUNK locations. Returns a list of entries.

    Retries once after a short pause on a network error, 429 or 5xx.
    """
    params = {
        "latitude": ",".join(str(c[0]) for c in chunk),
        "longitude": ",".join(str(c[1]) for c in chunk),
        "hourly": HOURLY,
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timezone": "UTC",
        "start_date": start_date,
        "end_date": end_date,
    }
    resp = None
    for attempt in range(2):
        try:
            resp = requests.get(OPEN_METEO_URL, params=params, timeout=TIMEOUT)
        except requests.RequestException as exc:
            log.warning("Open-Meteo request failed (attempt %s): %r", attempt + 1, exc)
            if attempt == 0:
                time.sleep(RETRY_DELAY_S)
                continue
            raise RoutingError(f"Weather service unreachable: {exc}", status=502)
        if resp.status_code in RETRY_STATUSES and attempt == 0:
            log.warning("Open-Meteo %s, retrying: %s", resp.status_code, resp.text[:200])
            time.sleep(RETRY_DELAY_S)
            continue
        break

    if resp.status_code != 200:
        log.warning("Open-Meteo %s: %s", resp.status_code, resp.text[:200])
    if resp.status_code == 429:
        raise RoutingError(
            "The weather service rate limit was reached. Wait a minute and try again, "
            "or use a larger sample spacing.",
            status=429,
        )
    if resp.status_code != 200:
        raise RoutingError(f"Weather service error ({resp.status_code}): {resp.text[:150]}", status=502)
    try:
        data = resp.json()
    except ValueError:
        raise RoutingError("Weather service returned an unreadable response", status=502)
    return [data] if isinstance(data, dict) else data


def fetch_hourly(points, start_date, end_date):
    """Hourly weather for unique (lat, lon) points.

    Returns {(lat, lon): {"t0": datetime, "wind": [...], "rain": [...], "snow": [...]}}
    """
    unique = sorted({_key(lat, lon) for lat, lon in points})
    result, missing = {}, []
    for lat, lon in unique:
        hit = cache.get(_cache_key((lat, lon), start_date, end_date))
        if hit:
            hit["t0"] = _parse_time(hit["t0"])
            result[(lat, lon)] = hit
        else:
            missing.append((lat, lon))

    chunks = [missing[i:i + CHUNK] for i in range(0, len(missing), CHUNK)]
    if chunks:
        with ThreadPoolExecutor(max_workers=min(len(chunks), 6)) as pool:
            fetched = list(pool.map(lambda c: _fetch_chunk(c, start_date, end_date), chunks))
        for chunk, data in zip(chunks, fetched):
            for loc, entry in zip(chunk, data):
                h = entry["hourly"]
                zero = lambda v: 0.0 if v is None else float(v)
                rec = {
                    "t0": h["time"][0],
                    "wind": [zero(v) for v in h["wind_speed_10m"]],
                    "rain": [zero(a) + zero(b) for a, b in zip(h["rain"], h["showers"])],
                    "snow": [zero(v) for v in h["snowfall"]],
                }
                cache.set(_cache_key(loc, start_date, end_date), rec, CACHE_SECONDS)
                result[loc] = dict(rec, t0=_parse_time(rec["t0"]))
    return result


def weather_at(lat, lon, when, hourly):
    """Wind (mph), rain and snow (in/hr) at the hour nearest to `when` (UTC)."""
    rec = hourly[_key(lat, lon)]
    idx = round((when - rec["t0"]).total_seconds() / 3600)
    idx = max(0, min(idx, len(rec["wind"]) - 1))
    return {"wind_mph": rec["wind"][idx], "rain_in_hr": rec["rain"][idx], "snow_in_hr": rec["snow"][idx]}


_tf = None


def _finder():
    """TimezoneFinder is loaded on first use to keep startup memory low."""
    global _tf
    if _tf is None:
        from timezonefinder import TimezoneFinder
        _tf = TimezoneFinder()
    return _tf


def origin_timezone(lat, lon):
    """IANA timezone name for a point (used to read a departure time as local time).

    Computed offline from the coordinates, so it cannot fail because of a network
    problem or a rate limit.
    """
    key = "tz:" + hashlib.md5(f"{round(lat, 1)},{round(lon, 1)}".encode()).hexdigest()
    hit = cache.get(key)
    if hit:
        return hit
    name = _finder().timezone_at(lat=lat, lng=lon)
    if not name:
        raise RoutingError(
            "Could not work out the origin's timezone. Send the departure time with a "
            "UTC offset, e.g. 2026-12-13T08:00:00-06:00",
            status=502,
        )
    cache.set(key, name, 60 * 60 * 24 * 30)
    return name


def date_window(etas, today=None, extend_to=None):
    """(start_date, end_date) strings covering all ETAs, validated against forecast range.

    extend_to widens the window (for the 48 hour heatmap) but is clamped to the
    forecast limit instead of raising an error.
    """
    today = today or datetime.now(timezone.utc).date()
    start = min(etas).date()
    end = max(etas).date()
    limit = today + timedelta(days=MAX_FORECAST_DAYS)
    if end > limit:
        raise RoutingError(
            f"Forecast is only available up to {MAX_FORECAST_DAYS} days ahead. "
            "Pick an earlier departure or a shorter trip."
        )
    if start < today - timedelta(days=90):
        raise RoutingError("Departure is too far in the past for weather data")
    if extend_to is not None:
        end = max(end, min(extend_to.date(), limit))
    return start.isoformat(), end.isoformat()