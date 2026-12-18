import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from rest_framework.decorators import api_view
from rest_framework.response import Response

from . import geo, recommendation, risk, services, weather

INTERVALS = (10, 25, 50)
MAX_LOAD_LB = 150000


def _public_path(points):
    return [[round(lat, 5), round(lon, 5)] for lat, lon in geo.simplify(points)]


def _parse_departure(text):
    """Returns a datetime. Naive means 'local time at the origin'."""
    if not text:
        raise services.RoutingError("Departure date and time is required")
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        raise services.RoutingError(
            "Departure must be an ISO date time, e.g. 2026-12-13T08:00 (origin local time)"
        )


def _localize(dt, origin):
    """Departure in UTC plus the origin timezone name."""
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc), None
    name = weather.origin_timezone(origin["lat"], origin["lon"])
    return dt.replace(tzinfo=ZoneInfo(name)).astimezone(timezone.utc), name


def _parse_load(value):
    try:
        load = float(value)
    except (TypeError, ValueError):
        raise services.RoutingError("Load weight must be a number (lb)")
    if load < 0 or load > MAX_LOAD_LB:
        raise services.RoutingError(f"Load weight must be between 0 and {MAX_LOAD_LB:,} lb")
    return load


HEATMAP_HOURS = 48
HEATMAP_SPACING_MI = 25


def _heatmap(options, hourly, departure, load_lb, interval):
    """Weather along the corridor for 0 to 48 hours after departure.

    Reuses the checkpoint locations (every few checkpoints), so the heatmap needs
    no extra weather requests.
    """
    step = max(1, HEATMAP_SPACING_MI // interval)
    seen, points = set(), []
    for r in options:
        cps = r["checkpoints"]
        picked = cps[::step]
        if picked[-1] is not cps[-1]:
            picked = picked + [cps[-1]]
        for cp in picked:
            key = (round(cp["lat"], 2), round(cp["lon"], 2))
            if key in seen:
                continue
            seen.add(key)
            levels, wind, rain, snow = [], [], [], []
            for h in range(HEATMAP_HOURS + 1):
                wx = weather.weather_at(cp["lat"], cp["lon"], departure + timedelta(hours=h), hourly)
                res = risk.classify(wx["wind_mph"], wx["rain_in_hr"], wx["snow_in_hr"], load_lb)
                levels.append(res["level"])
                wind.append(round(wx["wind_mph"], 1))
                rain.append(round(wx["rain_in_hr"], 2))
                snow.append(round(wx["snow_in_hr"], 2))
            points.append({
                "lat": round(cp["lat"], 4), "lon": round(cp["lon"], 4),
                "levels": levels, "wind_mph": wind, "rain_in_hr": rain, "snow_in_hr": snow,
            })
    return {
        "hours": HEATMAP_HOURS,
        "spacing_mi": interval * step,
        "start": departure.isoformat(),
        "points": points,
    }


@api_view(["GET"])
def health(request):
    """Cheap check used by the host and by the page to wake a sleeping server."""
    return Response({"status": "ok"})


@api_view(["GET"])
def routes(request):
    """GET /api/routes/?origin=Dallas, TX&destination=Denver, CO  (routes only, for debugging)"""
    try:
        origin = services.geocode(request.query_params.get("origin"))
        destination = services.geocode(request.query_params.get("destination"))
        options = services.get_route_options(origin, destination)
    except services.RoutingError as exc:
        return Response({"error": str(exc)}, status=exc.status)

    return Response({
        "origin": origin,
        "destination": destination,
        "routes": [
            {
                "id": i + 1,
                "distance_mi": round(r["distance_mi"], 1),
                "duration_h": round(r["duration_s"] / 3600, 2),
                "path": _public_path(r["points"]),
            }
            for i, r in enumerate(options)
        ],
    })


@api_view(["GET", "POST"])
def analyze(request):
    """POST /api/analyze/

    Body: {"origin": "Dallas, TX", "destination": "Denver, CO",
           "departure": "2026-12-12T08:00:00Z", "load_lb": 42000, "interval_mi": 25}
    """
    if request.method == "GET":
        return Response({
            "usage": "POST JSON with origin, destination, departure (ISO), load_lb, interval_mi (10, 25 or 50)"
        })

    body = request.data
    timing = {}
    t0 = time.perf_counter()
    try:
        interval = int(body.get("interval_mi", 25))
        if interval not in INTERVALS:
            raise services.RoutingError("interval_mi must be 10, 25 or 50")
        departure_in = _parse_departure(body.get("departure"))
        load_lb = _parse_load(body.get("load_lb", 0))

        origin, destination = services.geocode_pair(body.get("origin"), body.get("destination"))
        timing["geocode_ms"] = round((time.perf_counter() - t0) * 1000)

        # The timezone lookup does not depend on the routes, so run them together
        t1 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=1) as pool:
            tz_job = pool.submit(_localize, departure_in, origin)
            options = services.get_route_options(origin, destination)
            departure, tz_name = tz_job.result()
        timing["routing_ms"] = round((time.perf_counter() - t1) * 1000)

        # Checkpoints and ETAs for every route
        for r in options:
            r["checkpoints"] = geo.make_checkpoints(r["points"], r["duration_s"], interval)
            for cp in r["checkpoints"]:
                cp["eta"] = departure + timedelta(seconds=cp["eta_offset_s"])

        # One batched weather lookup for all checkpoints of all routes
        etas = [cp["eta"] for r in options for cp in r["checkpoints"]]
        start, end = weather.date_window(
            etas + [departure], extend_to=departure + timedelta(hours=HEATMAP_HOURS)
        )
        wanted = [(cp["lat"], cp["lon"]) for r in options for cp in r["checkpoints"]]
        t2 = time.perf_counter()
        hourly = weather.fetch_hourly(wanted, start, end)
        timing["weather_ms"] = round((time.perf_counter() - t2) * 1000)
    except services.RoutingError as exc:
        return Response({"error": str(exc)}, status=exc.status)

    out = []
    for i, r in enumerate(options):
        total = r["checkpoints"][-1]["mile"]
        seg = recommendation.segment_miles(r["checkpoints"], total)
        cps = []
        for cp, miles in zip(r["checkpoints"], seg):
            wx = weather.weather_at(cp["lat"], cp["lon"], cp["eta"], hourly)
            res = risk.classify(wx["wind_mph"], wx["rain_in_hr"], wx["snow_in_hr"], load_lb)
            cps.append({
                "mile": cp["mile"],
                "lat": round(cp["lat"], 5),
                "lon": round(cp["lon"], 5),
                "eta": cp["eta"].isoformat(),
                "segment_mi": round(miles, 2),
                "wind_mph": round(wx["wind_mph"], 1),
                "rain_in_hr": round(wx["rain_in_hr"], 2),
                "snow_in_hr": round(wx["snow_in_hr"], 2),
                "level": res["level"],
                "label": res["label"],
            })
        out.append({
            "id": i + 1,
            "distance_mi": round(r["distance_mi"], 1),
            "duration_h": round(r["duration_s"] / 3600, 2),
            "arrival": (departure + timedelta(seconds=r["duration_s"])).isoformat(),
            "path": _public_path(r["points"]),
            "checkpoints": cps,
            "summary": recommendation.summarize(cps),
        })

    ranked = recommendation.rank(out)
    heatmap = _heatmap(options, hourly, departure, load_lb, interval)
    timing["total_ms"] = round((time.perf_counter() - t0) * 1000)
    return Response({
        "origin": origin,
        "destination": destination,
        "departure": departure.isoformat(),
        "load_lb": load_lb,
        "interval_mi": interval,
        "timezone": tz_name,
        "recommended_route_id": ranked[0]["id"],
        "routes": sorted(ranked, key=lambda r: r["id"]),
        "heatmap": heatmap,
        "timing": timing,
    })
