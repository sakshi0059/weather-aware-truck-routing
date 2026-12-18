"""Geometry helpers. Pure functions, no I/O.

Coordinates are (lat, lon) tuples unless a name says otherwise.
"""
import math

EARTH_RADIUS_MI = 3958.8
METERS_PER_MILE = 1609.344


def haversine_mi(a, b):
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(math.sqrt(h))


def bearing_deg(a, b):
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    y = math.sin(lon2 - lon1) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(lon2 - lon1)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def destination_point(start, bearing, distance_mi):
    """Point reached from start, travelling distance_mi along a bearing."""
    lat1, lon1 = map(math.radians, start)
    brng = math.radians(bearing)
    d = distance_mi / EARTH_RADIUS_MI
    lat2 = math.asin(math.sin(lat1) * math.cos(d) + math.cos(lat1) * math.sin(d) * math.cos(brng))
    lon2 = lon1 + math.atan2(
        math.sin(brng) * math.sin(d) * math.cos(lat1),
        math.cos(d) - math.sin(lat1) * math.sin(lat2),
    )
    return (math.degrees(lat2), (math.degrees(lon2) + 540) % 360 - 180)


def cumulative_miles(points):
    """Running distance in miles at every point of a polyline."""
    out = [0.0]
    for i in range(1, len(points)):
        out.append(out[-1] + haversine_mi(points[i - 1], points[i]))
    return out


def point_at_mile(points, cum, mile):
    """Interpolated (lat, lon) at a given distance along the polyline."""
    if mile <= 0:
        return points[0]
    if mile >= cum[-1]:
        return points[-1]
    lo, hi = 0, len(cum) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if cum[mid] <= mile:
            lo = mid
        else:
            hi = mid
    span = cum[hi] - cum[lo]
    t = 0 if span == 0 else (mile - cum[lo]) / span
    return (
        points[lo][0] + (points[hi][0] - points[lo][0]) * t,
        points[lo][1] + (points[hi][1] - points[lo][1]) * t,
    )


def midpoint_offset(points, cum, offset_mi, side):
    """A point perpendicular to the route at its midpoint.

    side is +1 (right of travel) or -1 (left of travel).
    """
    total = cum[-1]
    mid = point_at_mile(points, cum, total / 2)
    before = point_at_mile(points, cum, max(total / 2 - 5, 0))
    after = point_at_mile(points, cum, min(total / 2 + 5, total))
    heading = bearing_deg(before, after)
    return destination_point(mid, (heading + 90 * side) % 360, offset_mi)


def _dist_to_segment_mi(p, a, b):
    """Distance from p to segment a-b, using a local flat projection.

    Accurate enough for the short segments of a road polyline.
    """
    k = math.cos(math.radians(p[0]))
    px, py = p[1] * k, p[0]
    ax, ay = a[1] * k, a[0]
    bx, by = b[1] * k, b[0]
    dx, dy = bx - ax, by - ay
    seg_len2 = dx * dx + dy * dy
    t = 0 if seg_len2 == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / seg_len2))
    cx, cy = ax + t * dx, ay + t * dy
    return haversine_mi(p, (cy, cx / k))


def max_deviation_mi(candidate, reference, samples=25):
    """How far the candidate strays from the reference route.

    Samples points along the candidate and takes the largest distance to the
    nearest reference segment. Used to reject near-duplicate routes.
    """
    cum = cumulative_miles(candidate)
    step = max(1, len(reference) // 600)
    ref = reference[::step]
    if ref[-1] != reference[-1]:
        ref.append(reference[-1])
    worst = 0.0
    for i in range(samples + 1):
        p = point_at_mile(candidate, cum, cum[-1] * i / samples)
        nearest = min(_dist_to_segment_mi(p, ref[j], ref[j + 1]) for j in range(len(ref) - 1))
        worst = max(worst, nearest)
    return worst


def make_checkpoints(points, duration_s, interval_mi):
    """Checkpoints every interval_mi miles, always including the last point.

    ETA offset is estimated by spreading the route duration evenly over the
    route distance (see README for this assumption).
    """
    cum = cumulative_miles(points)
    total = cum[-1]
    miles = []
    m = 0.0
    while m < total:
        miles.append(m)
        m += interval_mi
    miles.append(total)

    result = []
    for m in miles:
        lat, lon = point_at_mile(points, cum, m)
        frac = 0 if total == 0 else m / total
        result.append({
            "mile": round(m, 2),
            "lat": lat,
            "lon": lon,
            "eta_offset_s": duration_s * frac,
        })
    return result


def simplify(points, tolerance_mi=0.05):
    """Douglas-Peucker line simplification (iterative, no recursion limit).

    Used only for what we send to the map. Risk math runs on the full path.
    """
    n = len(points)
    if n < 3:
        return list(points)
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        lo, hi = stack.pop()
        worst, idx = 0.0, None
        a, b = points[lo], points[hi]
        for i in range(lo + 1, hi):
            d = _dist_to_segment_mi(points[i], a, b)
            if d > worst:
                worst, idx = d, i
        if idx is not None and worst > tolerance_mi:
            keep[idx] = True
            stack.append((lo, idx))
            stack.append((idx, hi))
    return [p for p, k in zip(points, keep) if k]


def trim_spur(points, via_idx, max_gap_mi=0.1):
    """Remove an out-and-back spur at a via point.

    A via point can snap to a dead-end road. The route then drives in and
    straight back out along the same vertices. Returns (new_points,
    removed_mi); removed_mi is 0 when there is no spur.
    """
    n = len(points)
    m = 0
    while (
        via_idx - (m + 1) >= 0
        and via_idx + (m + 1) < n
        and haversine_mi(points[via_idx - (m + 1)], points[via_idx + (m + 1)]) <= max_gap_mi
    ):
        m += 1
    if m == 0:
        return list(points), 0.0
    junction = via_idx - m
    removed = 0.0
    for i in range(junction, via_idx + m):
        removed += haversine_mi(points[i], points[i + 1])
    return points[: junction + 1] + points[via_idx + m + 1:], removed
