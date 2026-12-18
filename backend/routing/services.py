"""OpenRouteService integration: geocoding and truck routes.

The public ORS API only allows alternative_routes for trips under 100 km,
which is useless for long-haul trucking. So route options are built by
asking for the direct truck route, then two more routes forced through a via
point placed to the left and right of the route's midpoint.
"""
import hashlib
import logging
import os
from concurrent.futures import ThreadPoolExecutor

import requests
from django.conf import settings
from django.core.cache import cache

from . import geo

log = logging.getLogger(__name__)

# api.openrouteservice.org was removed in Nov 2026. HeiGIT now hosts the services
# under api.heigit.org (see account.heigit.org for keys).
ORS_DIRECTIONS_URL = os.getenv(
    "ORS_DIRECTIONS_URL", "https://api.heigit.org/openrouteservice/v2/directions"
)
ORS_GEOCODE_URL = os.getenv("ORS_GEOCODE_URL", "https://api.heigit.org/pelias/v1/search")
PROFILE = "driving-hgv"
TIMEOUT = 30

# Via point offsets, as a fraction of the direct route length, tried in order.
OFFSET_FRACTIONS = [0.12, 0.22, 0.32]
MIN_DEVIATION_MI = 8


class RoutingError(Exception):
    """A problem the user can understand (bad address, no route, bad key)."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _headers():
    if not settings.ORS_API_KEY:
        raise RoutingError("ORS_API_KEY is not set in backend/.env", status=500)
    return {"Authorization": settings.ORS_API_KEY, "Content-Type": "application/json"}


def geocode(text):
    """Return {"label", "lat", "lon"} for a US location."""
    text = (text or "").strip()
    if not text:
        raise RoutingError("Location is empty")

    key = "geocode:" + hashlib.md5(text.lower().encode()).hexdigest()
    cached = cache.get(key)
    if cached:
        return cached

    try:
        resp = requests.get(
            ORS_GEOCODE_URL,
            params={
                "text": text,
                "boundary.country": "US",
                "size": 1,
                "api_key": settings.ORS_API_KEY,
            },
            headers=_headers(),
            timeout=TIMEOUT,
        )
    except requests.RequestException as exc:
        raise RoutingError(f"Geocoding service unreachable: {exc}", status=502)

    if resp.status_code in (401, 403):
        raise RoutingError("The routing API rejected the API key", status=500)
    if resp.status_code != 200:
        log.warning("Geocode failed: %s %s", resp.status_code, resp.text[:300])
        raise RoutingError(f"Geocoding failed (status {resp.status_code})", status=502)

    try:
        data = resp.json()
    except ValueError:
        raise RoutingError(
            f"Geocoding returned an unreadable response (status {resp.status_code})",
            status=502,
        )
    features = data.get("features", [])
    if not features:
        raise RoutingError(f"Could not find a US location for '{text}'")

    lon, lat = features[0]["geometry"]["coordinates"]
    result = {"label": features[0]["properties"].get("label", text), "lat": lat, "lon": lon}
    cache.set(key, result, 60 * 60 * 24)
    return result


def _directions(coords_latlon):
    """One truck route through the given (lat, lon) points."""
    body = {
        "coordinates": [[lon, lat] for lat, lon in coords_latlon],
        # -1 means no snapping limit, so via points in empty land still work
        "radiuses": [-1] * len(coords_latlon),
        "instructions": False,
    }
    try:
        resp = requests.post(
            f"{ORS_DIRECTIONS_URL}/{PROFILE}/geojson",
            json=body,
            headers=_headers(),
            timeout=TIMEOUT,
        )
    except requests.RequestException as exc:
        raise RoutingError(f"Routing service unreachable: {exc}", status=502)

    if resp.status_code in (401, 403):
        raise RoutingError("The routing API rejected the API key", status=500)
    if resp.status_code == 429:
        raise RoutingError("Routing rate limit reached, try again in a minute", status=429)
    if resp.status_code != 200:
        log.warning("ORS directions failed: %s %s", resp.status_code, resp.text[:300])
        raise RoutingError("No route found between these locations", status=404)

    feature = resp.json()["features"][0]
    summary = feature["properties"]["summary"]
    points = [(lat, lon) for lon, lat in feature["geometry"]["coordinates"]]
    return {
        "points": points,
        "distance_mi": summary["distance"] / geo.METERS_PER_MILE,
        "duration_s": summary["duration"],
        "way_points": feature["properties"].get("way_points", []),
    }


def _drop_spur(route):
    """Trim a dead-end spur created by a via point, keeping totals consistent."""
    wp = route.get("way_points") or []
    if len(wp) != 3:
        return route
    before = geo.cumulative_miles(route["points"])[-1]
    points, removed = geo.trim_spur(route["points"], wp[1])
    if removed <= 0 or before <= 0:
        return route
    ratio = max(0.0, (before - removed) / before)
    return {
        "points": points,
        "distance_mi": route["distance_mi"] * ratio,
        "duration_s": route["duration_s"] * ratio,
        "way_points": [],
    }


def _try_side(start, end, direct, cum, side):
    """First via route on one side of the direct route that is clearly different."""
    total = cum[-1]
    for fraction in OFFSET_FRACTIONS:
        via = geo.midpoint_offset(direct["points"], cum, total * fraction, side)
        try:
            candidate = _drop_spur(_directions([start, via, end]))
        except RoutingError:
            continue  # via point unroutable, try a different offset
        if geo.max_deviation_mi(candidate["points"], direct["points"]) >= MIN_DEVIATION_MI:
            return candidate
    return None


ROUTE_CACHE_SECONDS = 60 * 60


def get_route_options(origin, destination, count=3):
    """Up to `count` distinct truck routes between two {"lat","lon"} dicts.

    Routes do not depend on departure time or load, so they are cached for an
    hour. That keeps repeat searches fast and saves OpenRouteService quota.
    """
    key = "routes:" + hashlib.md5(
        f"{origin['lat']:.3f},{origin['lon']:.3f},{destination['lat']:.3f},{destination['lon']:.3f},{count}".encode()
    ).hexdigest()
    hit = cache.get(key)
    if hit:
        return hit
    routes = _build_route_options(origin, destination, count)
    cache.set(key, routes, ROUTE_CACHE_SECONDS)
    return routes


def geocode_pair(a, b):
    """Geocode origin and destination at the same time."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        fa, fb = pool.submit(geocode, a), pool.submit(geocode, b)
        return fa.result(), fb.result()


def _provisional_via(start, end, fraction, side):
    """A via point beside the straight line between the two places.

    Used to start the via routes before the direct route has come back.
    """
    d = geo.haversine_mi(start, end)
    bearing = geo.bearing_deg(start, end)
    mid = geo.destination_point(start, bearing, d / 2)
    return geo.destination_point(mid, (bearing + 90 * side) % 360, d * fraction)


def _via_route(start, end, via):
    try:
        return _drop_spur(_directions([start, via, end]))
    except RoutingError:
        return None


def _build_route_options(origin, destination, count):
    start = (origin["lat"], origin["lon"])
    end = (destination["lat"], destination["lon"])

    # Fire the direct route and both via routes together. Waiting for the direct
    # route first would double the time, because every call is a network wait.
    with ThreadPoolExecutor(max_workers=3) as pool:
        f_direct = pool.submit(_directions, [start, end])
        f_via = {
            side: pool.submit(_via_route, start, end, _provisional_via(start, end, OFFSET_FRACTIONS[0], side))
            for side in (+1, -1)
        }
        direct = f_direct.result()
        guesses = {side: f.result() for side, f in f_via.items()}

        # Keep a guess only if it really differs from the direct route.
        # Otherwise search again around the direct route's own midpoint.
        cum = geo.cumulative_miles(direct["points"])
        candidates, retry = {}, {}
        for side, cand in guesses.items():
            if cand and geo.max_deviation_mi(cand["points"], direct["points"]) >= MIN_DEVIATION_MI:
                candidates[side] = cand
            else:
                retry[side] = pool.submit(_try_side, start, end, direct, cum, side)
        for side, fut in retry.items():
            candidates[side] = fut.result()

    routes = [direct]
    for side in (+1, -1):
        cand = candidates.get(side)
        if cand is None or len(routes) >= count:
            continue
        if all(geo.max_deviation_mi(cand["points"], r["points"]) >= MIN_DEVIATION_MI for r in routes):
            routes.append(cand)
    return routes
