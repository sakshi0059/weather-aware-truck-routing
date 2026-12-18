from django.test import SimpleTestCase

from .risk import HIGH, LOW, MODERATE, NO_TRAVEL, SEVERE, classify


class RiskTests(SimpleTestCase):
    def test_wind_boundaries(self):
        self.assertEqual(classify(24.9, 0, 0, 0)["level"], LOW)
        self.assertEqual(classify(25, 0, 0, 0)["level"], MODERATE)
        self.assertEqual(classify(35, 0, 0, 0)["level"], HIGH)
        self.assertEqual(classify(45, 0, 0, 0)["level"], SEVERE)
        self.assertEqual(classify(55, 0, 0, 0)["level"], NO_TRAVEL)

    def test_rain_boundaries(self):
        self.assertEqual(classify(0, 0.09, 0, 0)["level"], LOW)
        self.assertEqual(classify(0, 0.10, 0, 0)["level"], MODERATE)
        self.assertEqual(classify(0, 0.25, 0, 0)["level"], HIGH)
        self.assertEqual(classify(0, 0.50, 0, 0)["level"], SEVERE)
        self.assertEqual(classify(0, 1.00, 0, 0)["level"], SEVERE)
        self.assertEqual(classify(0, 1.01, 0, 0)["level"], NO_TRAVEL)

    def test_snow_boundaries(self):
        self.assertEqual(classify(0, 0, 0.4, 0)["level"], LOW)
        self.assertEqual(classify(0, 0, 0.5, 0)["level"], MODERATE)
        self.assertEqual(classify(0, 0, 1.0, 0)["level"], HIGH)
        self.assertEqual(classify(0, 0, 2.0, 0)["level"], SEVERE)
        self.assertEqual(classify(0, 0, 3.0, 0)["level"], SEVERE)
        self.assertEqual(classify(0, 0, 3.1, 0)["level"], NO_TRAVEL)

    def test_load_rules(self):
        self.assertEqual(classify(50, 0, 0, 30000)["level"], SEVERE)
        self.assertEqual(classify(50, 0, 0, 30001)["level"], NO_TRAVEL)
        self.assertEqual(classify(40, 0, 0, 40000)["level"], HIGH)
        self.assertEqual(classify(40, 0, 0, 40001)["level"], SEVERE)
        self.assertEqual(classify(60, 0, 0, 1000)["level"], NO_TRAVEL)

    def test_worst_condition_wins(self):
        self.assertEqual(classify(10, 0.3, 0.6, 0)["level"], HIGH)


# ---------- geometry ----------
from unittest.mock import patch

from . import geo, services


class GeoTests(SimpleTestCase):
    # Dallas to Denver is roughly 660 miles in a straight line
    DALLAS = (32.7767, -96.7970)
    DENVER = (39.7392, -104.9903)

    def test_haversine(self):
        d = geo.haversine_mi(self.DALLAS, self.DENVER)
        self.assertTrue(640 < d < 680)

    def test_cumulative_and_point_at_mile(self):
        pts = [(0, 0), (0, 1), (0, 2)]
        cum = geo.cumulative_miles(pts)
        mid = geo.point_at_mile(pts, cum, cum[-1] / 2)
        self.assertAlmostEqual(mid[1], 1.0, places=3)
        self.assertEqual(geo.point_at_mile(pts, cum, -5), pts[0])
        self.assertEqual(geo.point_at_mile(pts, cum, 10**6), pts[-1])

    def test_checkpoints_include_end_and_eta(self):
        pts = [(0, 0), (0, 1)]  # about 69 miles
        cps = geo.make_checkpoints(pts, duration_s=3600, interval_mi=25)
        self.assertEqual([c["mile"] for c in cps][:3], [0, 25, 50])
        self.assertAlmostEqual(cps[-1]["eta_offset_s"], 3600)
        self.assertEqual(cps[0]["eta_offset_s"], 0)

    def test_midpoint_offset_is_perpendicular(self):
        pts = [(0, 0), (0, 2)]  # due east
        cum = geo.cumulative_miles(pts)
        right = geo.midpoint_offset(pts, cum, 20, +1)
        left = geo.midpoint_offset(pts, cum, 20, -1)
        self.assertLess(right[0], 0)   # right of eastbound is south
        self.assertGreater(left[0], 0)  # left of eastbound is north
        self.assertAlmostEqual(geo.haversine_mi(right, (0, 1)), 20, delta=0.5)

    def test_deviation_detects_duplicates(self):
        ref = [(0, 0), (0, 2)]
        same = [(0, 0), (0, 2)]
        far = [(0, 0), (0.5, 1), (0, 2)]
        self.assertLess(geo.max_deviation_mi(same, ref), 1)
        self.assertGreater(geo.max_deviation_mi(far, ref), 20)


class RouteOptionsTests(SimpleTestCase):
    ORIGIN = {"lat": 0.0, "lon": 0.0}
    DEST = {"lat": 0.0, "lon": 2.0}

    def _fake_directions(self, coords):
        # Straight line, or a bent line when a via point is present
        pts = [c for c in coords]
        dist = sum(geo.haversine_mi(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
        return {"points": pts, "distance_mi": dist, "duration_s": dist * 60}

    def test_returns_three_distinct_routes(self):
        with patch.object(services, "_directions", side_effect=self._fake_directions):
            routes = services.get_route_options(self.ORIGIN, self.DEST)
        self.assertEqual(len(routes), 3)
        self.assertLess(routes[0]["distance_mi"], routes[1]["distance_mi"])

    def test_skips_unroutable_via_points(self):
        calls = {"n": 0}

        def flaky(coords):
            calls["n"] += 1
            if len(coords) == 3 and calls["n"] % 2 == 0:
                raise services.RoutingError("no route")
            return self._fake_directions(coords)

        with patch.object(services, "_directions", side_effect=flaky):
            routes = services.get_route_options(self.ORIGIN, self.DEST)
        self.assertGreaterEqual(len(routes), 1)


# ---------- spur trimming and simplification ----------
class PathCleanupTests(SimpleTestCase):
    def test_trim_spur_removes_out_and_back(self):
        # straight line east with a dead-end spur to the north; the via point
        # sits at the tip of the spur (index 4)
        pts = [(0, 0), (0, 0.1), (0, 0.2), (0.05, 0.2), (0.1, 0.2),
               (0.05, 0.2), (0, 0.2), (0, 0.3), (0, 0.4)]
        via = 4
        new, removed = geo.trim_spur(pts, via)
        self.assertGreater(removed, 10)
        self.assertEqual(new, [(0, 0), (0, 0.1), (0, 0.2), (0, 0.3), (0, 0.4)])

    def test_trim_spur_leaves_clean_route(self):
        pts = [(0, 0), (0, 0.1), (0, 0.2), (0, 0.3), (0, 0.4)]
        new, removed = geo.trim_spur(pts, 2)
        self.assertEqual(removed, 0.0)
        self.assertEqual(new, pts)

    def test_simplify_keeps_shape_and_ends(self):
        pts = [(0, i * 0.01) for i in range(200)]  # dead straight
        out = geo.simplify(pts)
        self.assertEqual(out, [pts[0], pts[-1]])
        bent = [(0, 0), (0, 1), (1, 1)]
        self.assertEqual(geo.simplify(bent), bent)


# ---------- ranking ----------
from . import recommendation


def _route(rid, levels, miles_each=10, hours=10):
    cps = [{"mile": i * miles_each, "level": lv, "segment_mi": miles_each} for i, lv in enumerate(levels)]
    return {"id": rid, "duration_h": hours, "summary": recommendation.summarize(cps)}


class RankingTests(SimpleTestCase):
    def test_safety_beats_speed(self):
        a = _route(1, [0, 3, 2, 2], hours=12)        # 10 severe mi
        b = _route(2, [3, 3, 3, 3, 2], hours=10)     # 40 severe mi, faster
        ranked = recommendation.rank([b, a])
        self.assertEqual(ranked[0]["id"], 1)
        self.assertIn("Severe", ranked[0]["reason"])

    def test_high_miles_break_severe_tie(self):
        a = _route(1, [2, 2, 0, 0])
        b = _route(2, [2, 0, 0, 0])
        self.assertEqual(recommendation.rank([a, b])[0]["id"], 2)

    def test_time_breaks_full_tie(self):
        a = _route(1, [1, 1], hours=9)
        b = _route(2, [1, 1], hours=8)
        ranked = recommendation.rank([a, b])
        self.assertEqual(ranked[0]["id"], 2)
        self.assertIn("shortest travel time", ranked[0]["reason"])

    def test_no_travel_counts_as_severe_and_blocks(self):
        a = _route(1, [4, 0, 0])
        b = _route(2, [3, 0, 0])
        ranked = recommendation.rank([a, b])
        self.assertEqual(ranked[0]["id"], 2)
        self.assertTrue(a["summary"]["blocked"])

    def test_segment_miles_cover_route(self):
        cps = [{"mile": 0}, {"mile": 25}, {"mile": 50}, {"mile": 60}]
        seg = recommendation.segment_miles(cps, 60)
        self.assertAlmostEqual(sum(seg), 60)
        self.assertAlmostEqual(seg[0], 12.5)


# ---------- weather + analyze endpoint (network mocked) ----------
from datetime import datetime, timezone
from django.test import Client

from . import weather


class FakeResp:
    def __init__(self, data, status=200):
        self._d, self.status_code, self.text = data, status, "x"

    def json(self):
        return self._d


def _wx_entry(wind=10, rain=0, snow=0, hours=48):
    times = [f"2026-12-12T{h:02d}:00" if h < 24 else f"2026-12-13T{h-24:02d}:00" for h in range(hours)]
    return {"hourly": {
        "time": times,
        "wind_speed_10m": [wind] * hours,
        "rain": [rain] * hours,
        "showers": [0] * hours,
        "snowfall": [snow] * hours,
    }}


class WeatherTests(SimpleTestCase):
    def test_picks_hour_nearest_eta_and_handles_nulls(self):
        entry = _wx_entry()
        entry["hourly"]["wind_speed_10m"][5] = 50
        entry["hourly"]["rain"][6] = None
        with patch("routing.weather.requests.get", return_value=FakeResp([entry])):
            from django.core.cache import cache
            cache.clear()
            hourly = weather.fetch_hourly([(32.0, -96.0)], "2026-12-12", "2026-12-13")
        when = datetime(2026, 12, 12, 5, 20, tzinfo=timezone.utc)
        wx = weather.weather_at(32.0, -96.0, when, hourly)
        self.assertEqual(wx["wind_mph"], 50)
        wx6 = weather.weather_at(32.0, -96.0, datetime(2026, 12, 12, 6, 0, tzinfo=timezone.utc), hourly)
        self.assertEqual(wx6["rain_in_hr"], 0.0)

    def test_forecast_window_limits(self):
        today = datetime(2026, 12, 12, tzinfo=timezone.utc).date()
        far = datetime(2027, 1, 20, tzinfo=timezone.utc)
        with self.assertRaises(services.RoutingError):
            weather.date_window([far], today=today)


class AnalyzeEndpointTests(SimpleTestCase):
    def _post(self, load=42000, wind=40):
        def fake_geocode(t):
            return {"label": t, "lat": 0.0, "lon": 0.0 if "A" in t else 2.0}

        def fake_dir(coords):
            d = sum(geo.haversine_mi(coords[i], coords[i + 1]) for i in range(len(coords) - 1))
            return {"points": coords, "distance_mi": d, "duration_s": d * 60, "way_points": []}

        def fake_get(url, params=None, **kw):
            n = len(params["latitude"].split(","))
            return FakeResp([_wx_entry(wind=wind) for _ in range(n)])

        from django.core.cache import cache
        cache.clear()
        with patch.object(services, "geocode", side_effect=fake_geocode), \
             patch.object(services, "_directions", side_effect=fake_dir), \
             patch("routing.weather.requests.get", side_effect=fake_get), \
             patch("routing.weather.datetime") as dt:
            dt.now.return_value = datetime(2026, 12, 12, tzinfo=timezone.utc)
            dt.strptime = datetime.strptime
            return Client().post(
                "/api/analyze/",
                {"origin": "A", "destination": "B", "departure": "2026-12-12T08:00:00Z",
                 "load_lb": load, "interval_mi": 25},
                content_type="application/json", HTTP_HOST="localhost",
            )

    def test_end_to_end_structure_and_load_rule(self):
        r = self._post(load=42000, wind=40)  # 35-44 mph + >40,000 lb => Severe
        self.assertEqual(r.status_code, 200, r.content)
        j = r.json()
        self.assertEqual(len(j["routes"]), 3)
        self.assertIn(j["recommended_route_id"], [1, 2, 3])
        cp = j["routes"][0]["checkpoints"][0]
        self.assertEqual(cp["label"], "Severe")
        self.assertTrue(cp["eta"].startswith("2026-12-12T08:00"))
        self.assertGreater(j["routes"][0]["summary"]["severe_miles"], 0)

    def test_lighter_load_is_only_high(self):
        j = self._post(load=20000, wind=40).json()
        self.assertEqual(j["routes"][0]["checkpoints"][0]["label"], "High")

    def test_bad_input(self):
        r = Client().post("/api/analyze/", {"origin": "A", "destination": "B"},
                          content_type="application/json", HTTP_HOST="localhost")
        self.assertEqual(r.status_code, 400)


# ---------- departure timezone, heatmap, window ----------
class DepartureAndHeatmapTests(SimpleTestCase):
    def _post_body(self, body, tz="America/Chicago"):
        def fake_geocode(t):
            return {"label": t, "lat": 0.0, "lon": 0.0 if "A" in t else 2.0}

        def fake_dir(coords):
            d = sum(geo.haversine_mi(coords[i], coords[i + 1]) for i in range(len(coords) - 1))
            return {"points": coords, "distance_mi": d, "duration_s": d * 60, "way_points": []}

        def fake_get(url, params=None, **kw):
            n = len(params["latitude"].split(","))
            return FakeResp([_wx_entry(wind=10) for _ in range(n)])

        from django.core.cache import cache
        cache.clear()
        with patch.object(services, "geocode", side_effect=fake_geocode), \
             patch.object(services, "_directions", side_effect=fake_dir), \
             patch("routing.weather.requests.get", side_effect=fake_get), \
             patch("routing.weather.origin_timezone", return_value=tz), \
             patch("routing.weather.datetime") as dt:
            dt.now.return_value = datetime(2026, 12, 12, tzinfo=timezone.utc)
            dt.strptime = datetime.strptime
            return Client().post("/api/analyze/", body, content_type="application/json", HTTP_HOST="localhost")

    def test_naive_departure_is_origin_local_time(self):
        j = self._post_body({"origin": "A", "destination": "B", "departure": "2026-12-12T08:00",
                             "load_lb": 10000}).json()
        # 08:00 in Chicago (CST, UTC-6) is 14:00 UTC
        self.assertTrue(j["departure"].startswith("2026-12-12T14:00"))
        self.assertEqual(j["timezone"], "America/Chicago")

    def test_explicit_offset_is_respected(self):
        j = self._post_body({"origin": "A", "destination": "B",
                             "departure": "2026-12-12T08:00:00Z", "load_lb": 10000}).json()
        self.assertTrue(j["departure"].startswith("2026-12-12T08:00"))
        self.assertIsNone(j["timezone"])

    def test_heatmap_has_49_hours_per_point(self):
        j = self._post_body({"origin": "A", "destination": "B", "departure": "2026-12-12T08:00:00Z",
                             "load_lb": 10000}).json()
        hm = j["heatmap"]
        self.assertEqual(hm["hours"], 48)
        self.assertGreater(len(hm["points"]), 3)
        p = hm["points"][0]
        for key in ("levels", "wind_mph", "rain_in_hr", "snow_in_hr"):
            self.assertEqual(len(p[key]), 49)
        self.assertIn("total_ms", j["timing"])

    def test_window_extension_is_clamped_to_forecast_limit(self):
        today = datetime(2026, 12, 12, tzinfo=timezone.utc).date()
        eta = datetime(2026, 12, 26, 20, tzinfo=timezone.utc)
        start, end = weather.date_window([eta], today=today, extend_to=datetime(2026, 12, 28, 20, tzinfo=timezone.utc))
        self.assertEqual(end, "2026-12-27")  # today + 15 days


class HealthAndSpacingTests(SimpleTestCase):
    def test_health_endpoint(self):
        r = Client().get("/api/health/", HTTP_HOST="localhost")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"status": "ok"})

    def test_weather_rate_limit_gives_friendly_error(self):
        from django.core.cache import cache
        cache.clear()
        with patch("routing.weather.requests.get", return_value=FakeResp({}, status=429)):
            with self.assertRaises(services.RoutingError) as ctx:
                weather.fetch_hourly([(1.0, 1.0)], "2026-12-12", "2026-12-13")
        self.assertEqual(ctx.exception.status, 429)
        self.assertIn("rate limit", str(ctx.exception))

    def test_heatmap_reuses_checkpoints_and_reports_spacing(self):
        t = DepartureAndHeatmapTests()
        j = t._post_body({"origin": "A", "destination": "B", "departure": "2026-12-12T08:00:00Z",
                          "load_lb": 10000, "interval_mi": 10}).json()
        self.assertEqual(j["heatmap"]["spacing_mi"], 20)  # every 2nd checkpoint
